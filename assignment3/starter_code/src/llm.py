"""Model client: one interface, two transports.

    llm = LLM(cfg, governor)                 # reads CS2680_BASE_URL / CS2680_API_KEY / model ids
    chat = llm.chat("standard", system, tools)
    chat.add_user(text)
    reply = chat.call(task, logger, iteration)      # Reply(text, calls, usage, stop)
    chat.add_results([(call.id, "output", False)])

Transports
  chat      POST {base}/chat/completions through the openai package. This is the interface the
            course API documents, and the default whenever the native path is not there.
  messages  POST {base}/messages (the native Messages API of the stand-in provider) with the
            standard library. It reports cached input tokens and honours reasoning effort, which
            the provider's chat-completions shim does not, so it is used when it is reachable.
"auto" probes the native path once, before the run clock starts, and falls back to chat.

A Chat owns its history in the transport's wire format. History is append-only: nothing already
sent is rewritten, so a provider-side prefix cache keeps hitting.
Every call is priced through the governor and written to the course trace (dispatcher.logger).
"""
import json
import os
import random
import threading
import time
import urllib.error
import urllib.request

from .config import model_id

MASK_NOTE = "of this earlier output were dropped to save context; run the command again if you need them"
RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504, 529}


class LLMError(Exception):
    """A model call failed for good (after retries, or a request the API refuses)."""


class Cancelled(Exception):
    """The attempt this call belonged to was cancelled."""


class ToolCall:
    def __init__(self, id, name, args, error=""):
        self.id, self.name, self.args, self.error = id, name, args, error


class Reply:
    def __init__(self, text, calls, usage, stop, secs):
        self.text, self.calls, self.usage, self.stop, self.secs = text, calls, usage, stop, secs


def _seconds(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _parse_args(raw):
    if isinstance(raw, dict):
        return raw, ""
    try:
        v = json.loads(raw or "{}")
        if not isinstance(v, dict):
            return {}, "tool arguments must be a JSON object"
        return v, ""
    except ValueError as e:
        return {}, f"tool arguments were not valid JSON ({e}); send the call again"


class LLM:
    def __init__(self, cfg: dict, governor):
        self.cfg, self.gov = cfg, governor
        self.base = os.environ["CS2680_BASE_URL"].rstrip("/")
        self.key = os.environ["CS2680_API_KEY"]
        self.transport = cfg["transport"]
        self.dropped = {}                 # model id -> request parameters the API refused
        self.max_tokens = {}              # model id -> output limit, once the API has refused the configured one
        self._lock = threading.Lock()
        self._openai = None

    # -- setup ---------------------------------------------------------------
    def openai(self):
        with self._lock:
            if self._openai is None:
                from openai import OpenAI
                self._openai = OpenAI(base_url=self.base, api_key=self.key, max_retries=0,
                                      timeout=self.cfg["api_timeout_s"])
            return self._openai

    def detect(self) -> str:
        """Resolve "auto": native Messages if the endpoint answers, else chat completions."""
        if self.transport != "auto":
            return self.transport
        body = {"model": model_id("standard"), "max_tokens": 1, "messages": [{"role": "user", "content": "ping"}]}
        try:
            status, data = self._post_native(body, timeout=20)
            ok = status == 200 and isinstance(data, dict) and data.get("type") == "message"
        except Exception:
            ok = False
        self.transport = "messages" if ok else "chat"
        return self.transport

    def chat(self, tier: str, system: str, tools: list) -> "Chat":
        cls = MessagesChat if self.detect() == "messages" else CompletionsChat
        return cls(self, tier, system, tools)

    # -- raw native request --------------------------------------------------
    def _post_native(self, body: dict, timeout: float):
        req = urllib.request.Request(self.base + "/messages", data=json.dumps(body).encode(), method="POST",
                                     headers={"content-type": "application/json", "x-api-key": self.key,
                                              "anthropic-version": "2023-06-01"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status, json.load(resp)
        except urllib.error.HTTPError as e:
            raw = e.read().decode(errors="replace")
            try:
                data = json.loads(raw)
            except ValueError:
                data = {"error": {"message": raw[:300]}}
            if isinstance(data, dict):
                data["_retry_after"] = _seconds(e.headers.get("retry-after"))
            return e.code, data


class Chat:
    """Shared retry, pricing and trace logic; subclasses speak one wire format."""

    def __init__(self, llm: LLM, tier: str, system: str, tools: list):
        self.llm, self.tier, self.system, self.tools = llm, tier, system, tools
        self.model = model_id(tier)
        self.effort = llm.cfg.get(f"effort_{tier}", "")
        self.max_tokens = llm.max_tokens.get(self.model, llm.cfg["max_tokens"])
        self.messages = []
        self.cancel = None                # threading.Event set by the owner to stop this chat
        self.n_calls = 0
        self.tokens = {"input": 0, "cached": 0, "output": 0}
        self.last_input = 0               # prompt size of the latest call (context length)
        self.uncached_streak = 0          # consecutive large prompts that read nothing from a cache
        self.masking = False              # the API does not cache: old observations are shortened

    def _dropped(self):
        return self.llm.dropped.setdefault(self.model, set())

    def call(self, task, logger, iteration: int, deadline: float = None) -> Reply:
        """One model call. Failures that can pass (rate limits, overload, 5xx, dropped connections)
        are retried with backoff, first quickly and then every half minute, until `deadline` (the
        attempt's own): an outage is waited out instead of burning through the task list."""
        cfg = self.llm.cfg
        last, attempt = "", 0
        while True:
            if self.cancel is not None and self.cancel.is_set():
                raise Cancelled()
            now = time.time()
            timeout = cfg["api_timeout_s"]
            if deadline is not None:
                if now > deadline + 5 and attempt:
                    raise LLMError(f"no reply before the deadline: {last}")
                timeout = max(20.0, min(timeout, deadline - now + 30))
            t0, retry_after = time.time(), None
            if self.masking:
                self._mask_old(cfg["nocache_keep"], cfg["nocache_chars"])
            try:
                status, err, reply = self._once(timeout)
                if isinstance(err, tuple):
                    err, retry_after = err
            except Cancelled:
                raise
            except Exception as e:                       # connection reset, timeout, bad JSON
                status, err, reply = 0, f"{type(e).__name__}: {e}", None
            if reply is not None:
                reply.secs = time.time() - t0
                u = reply.usage
                self.n_calls += 1
                for k in self.tokens:
                    self.tokens[k] += u.get(k, 0)
                self.last_input = u.get("input", 0) + u.get("cached", 0)
                # Append-only history is only cheap when the API caches the prefix. Three large prompts
                # in a row with no cached token mean it does not: from then on shorten old observations.
                if self.last_input >= cfg["nocache_min_prompt"]:
                    self.uncached_streak = 0 if u.get("cached", 0) else self.uncached_streak + 1
                    if self.uncached_streak >= 3 and cfg["nocache_keep"] > 0:
                        self.masking = True
                u["cost"] = self.llm.gov.charge(self.tier, task, u)
                if logger is not None:
                    logger.api_request(iteration, self.last_input, u.get("output", 0),
                                       self.last_input + u.get("output", 0), self.model)
                return reply
            last = f"HTTP {status}: {err}"[:300]
            attempt += 1
            if status == 400 and self._negotiate(err):
                continue                                 # same request minus a parameter the API refuses
            if status not in RETRY_STATUS and status != 0:
                raise LLMError(last)
            if deadline is None and attempt >= cfg["api_retries"]:
                raise LLMError(f"gave up after {attempt} tries: {last}")
            backoff = min(2 ** attempt, 30) + random.random()
            if retry_after:
                backoff = max(backoff, min(float(retry_after), 60.0))
            if logger is not None:
                logger.api_retry(iteration, last, round(backoff, 1))
            end = time.time() + backoff
            while time.time() < end:                     # stay responsive to cancellation while waiting
                if self.cancel is not None and self.cancel.is_set():
                    raise Cancelled()
                time.sleep(min(1.0, max(0.05, end - time.time())))

    @staticmethod
    def _masked(text: str, limit: int):
        """None if `text` is short or already shortened, else its head and tail."""
        if not isinstance(text, str) or len(text) <= limit or MASK_NOTE in text:
            return None
        half = limit // 2
        return f"{text[:half]}\n[... {len(text) - limit} characters {MASK_NOTE} ...]\n{text[-half:]}"

    def _negotiate(self, err: str) -> bool:
        """A 400 that names an optional parameter: stop sending it to this model, try again."""
        text = (err or "").lower()
        if "max_tokens" in text and "max_completion_tokens" not in text and self.max_tokens > 2048:
            self.max_tokens //= 2                        # an output limit above what this model allows
            self.llm.max_tokens[self.model] = self.max_tokens
            return True
        for name, needles in (("effort", ("effort", "output_config")), ("auto_cache", ("cache_control",)),
                              ("max_tokens", ("max_completion_tokens",))):
            if name not in self._dropped() and any(n in text for n in needles):
                self._dropped().add(name)
                return True
        return False


class MessagesChat(Chat):
    def add_user(self, text: str):
        self.messages.append({"role": "user", "content": [{"type": "text", "text": text}]})

    def add_results(self, results: list, note: str = ""):
        content = [{"type": "tool_result", "tool_use_id": i, "content": t or "(no output)",
                    **({"is_error": True} if e else {})} for i, t, e in results]
        if note:
            content.append({"type": "text", "text": note})
        self.messages.append({"role": "user", "content": content})

    def _mask_old(self, keep: int, limit: int):
        blocks = [b for m in self.messages if m["role"] == "user" for b in m["content"] if b.get("type") == "tool_result"]
        for b in blocks[:-keep]:
            short = self._masked(b.get("content"), limit)
            if short is not None:
                b["content"] = short

    def _once(self, timeout: float):
        dropped = self._dropped()
        body = {"model": self.model, "max_tokens": self.max_tokens, "messages": self.messages,
                "system": [{"type": "text", "text": self.system, "cache_control": {"type": "ephemeral"}}],
                "tools": [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]}
                          for t in self.tools]}
        if "auto_cache" not in dropped:
            body["cache_control"] = {"type": "ephemeral"}
        if self.effort and "effort" not in dropped:
            body["output_config"] = {"effort": self.effort}
        status, data = self.llm._post_native(body, timeout)
        if status != 200:
            return status, (json.dumps(data.get("error", data))[:400], data.get("_retry_after")), None
        content = data.get("content") or []
        text = "".join(b.get("text", "") for b in content if b.get("type") == "text")
        calls = []
        for b in content:
            if b.get("type") == "tool_use":
                args, err = _parse_args(b.get("input"))
                calls.append(ToolCall(b["id"], b.get("name", ""), args, err))
        if content:                                     # an empty assistant turn may not be sent back
            self.messages.append({"role": "assistant", "content": content})     # verbatim, thinking blocks included
        u = data.get("usage") or {}
        usage = {"input": (u.get("input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0),
                 "cached": u.get("cache_read_input_tokens") or 0, "output": u.get("output_tokens") or 0}
        return 200, "", Reply(text, calls, usage, data.get("stop_reason") or "", 0.0)


class CompletionsChat(Chat):
    def add_user(self, text: str):
        self.messages.append({"role": "user", "content": text})

    def add_results(self, results: list, note: str = ""):
        for i, t, _e in results:
            self.messages.append({"role": "tool", "tool_call_id": i, "content": t or "(no output)"})
        if note:
            self.messages.append({"role": "user", "content": note})

    def _mask_old(self, keep: int, limit: int):
        results = [m for m in self.messages if m["role"] == "tool"]
        for m in results[:-keep]:
            short = self._masked(m.get("content"), limit)
            if short is not None:
                m["content"] = short

    def _once(self, timeout: float):
        import openai
        dropped = self._dropped()
        kw = {"model": self.model, "messages": [{"role": "system", "content": self.system}] + self.messages,
              "tools": [{"type": "function", "function": t} for t in self.tools]}
        kw["max_completion_tokens" if "max_tokens" in dropped else "max_tokens"] = self.max_tokens
        if self.effort and "effort" not in dropped:
            kw["reasoning_effort"] = self.effort
        try:
            resp = self.llm.openai().chat.completions.create(timeout=timeout, **kw)
        except openai.APIStatusError as e:
            return e.status_code, (str(e)[:400], _seconds(e.response.headers.get("retry-after"))), None
        except openai.APIConnectionError as e:
            return 0, f"connection: {e}", None
        choice = resp.choices[0]
        msg = choice.message
        raw_calls = msg.tool_calls or []
        calls, stored = [], []
        for c in raw_calls:
            args, err = _parse_args(c.function.arguments)
            calls.append(ToolCall(c.id, c.function.name, args, err))
            # arguments that did not parse (a reply cut off mid-call) are replayed as {}: an API that
            # re-parses the history would otherwise refuse every later request
            stored.append({"id": c.id, "type": "function",
                           "function": {"name": c.function.name, "arguments": "{}" if err else (c.function.arguments or "{}")}})
        entry = {"role": "assistant", "content": msg.content or (None if raw_calls else "(no text)")}
        if stored:
            entry["tool_calls"] = stored
        self.messages.append(entry)
        u = resp.usage
        prompt = getattr(u, "prompt_tokens", 0) or 0
        details = getattr(u, "prompt_tokens_details", None)
        cached = (getattr(details, "cached_tokens", 0) or 0) if details is not None else 0
        usage = {"input": prompt - cached, "cached": cached, "output": getattr(u, "completion_tokens", 0) or 0}
        stop = {"tool_calls": "tool_use", "length": "max_tokens", "stop": "end_turn"}.get(choice.finish_reason, choice.finish_reason or "")
        return 200, "", Reply(msg.content or "", calls, usage, stop, 0.0)
