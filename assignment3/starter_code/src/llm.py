"""The model client: one paced, retried chat call, and a ledger of what every call cost."""

import os
import sys
import threading
import time

from . import config


class BudgetExceeded(Exception):
    """The run has spent its budget; no further model calls are made."""


class LLM:
    def __init__(self):
        from openai import OpenAI   # installed in the agent container

        self.client = OpenAI(base_url=os.environ["CS2680_BASE_URL"], api_key=os.environ["CS2680_API_KEY"],
                             max_retries=0, timeout=600)
        self.lock = threading.Lock()
        self.next_slot = 0.0
        self.spent = 0.0
        self.ledger = {}            # model id -> calls, fresh, cached and output tokens, dollars

    def _pace(self):
        """Space requests evenly across all workers, under the API's rate limit."""
        with self.lock:
            now = time.monotonic()
            slot = max(now, self.next_slot)
            self.next_slot = slot + 1 / config.REQUESTS_PER_S
        time.sleep(slot - now)

    def chat(self, tier, messages, tools, log, turn):
        """One completion. Returns (assistant message as a dict, finish reason, prompt tokens, dollars)."""
        if self.spent >= config.BUDGET_USD:
            raise BudgetExceeded()
        model = os.environ[tier.env]
        for attempt in range(config.RETRIES):
            self._pace()
            try:
                response = self.client.chat.completions.create(
                    model=model, messages=messages, tools=tools, max_tokens=tier.max_tokens)
                choice = response.choices[0]
                break
            except Exception as e:   # retry rate limits, server errors, dropped connections and empty replies
                status = getattr(e, "status_code", None)
                if attempt == config.RETRIES - 1 or (status and status < 500 and status != 429):
                    raise
                backoff = min(60, 2 ** attempt * 2)
                log.api_retry(turn, f"{type(e).__name__}: {e}"[:200], backoff)
                time.sleep(backoff)
        cost = self._record(model, tier, response.usage, log, turn)
        message = {"role": "assistant", "content": choice.message.content or ""}
        if choice.message.tool_calls:
            message["tool_calls"] = [{"id": c.id, "type": "function",
                                      "function": {"name": c.function.name, "arguments": c.function.arguments}}
                                     for c in choice.message.tool_calls]
        return message, choice.finish_reason, response.usage.prompt_tokens if response.usage else 0, cost

    def _record(self, model, tier, usage, log, turn):
        u = usage.model_dump() if usage else {}
        prompt, output = u.get("prompt_tokens") or 0, u.get("completion_tokens") or 0
        cached = u.get("cached_tokens") or (u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
        fresh_price, cached_price, output_price = tier.price
        cost = ((prompt - cached) * fresh_price + cached * cached_price + output * output_price) / 1e6
        with self.lock:
            self.spent += cost
            row = self.ledger.setdefault(model, {"calls": 0, "fresh": 0, "cached": 0, "output": 0, "usd": 0.0})
            row["calls"] += 1
            row["fresh"] += prompt - cached
            row["cached"] += cached
            row["output"] += output
            row["usd"] += cost
        log.api_request(turn, prompt, output, prompt + output, model)
        return cost

    def report(self):
        """One line per model on stderr: where the tokens and the money went."""
        for model, r in self.ledger.items():
            share = r["cached"] / max(1, r["cached"] + r["fresh"])
            print(f"[ledger] {model}: {r['calls']} calls, {r['fresh']} fresh + {r['cached']} cached input tokens "
                  f"({share:.1%} cached), {r['output']} output tokens, ${r['usd']:.4f}", file=sys.stderr, flush=True)
