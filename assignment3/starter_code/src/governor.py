"""Cost ledger and run-level limits.

Every model call is priced from the usage the API returns, with the course's price table, and
added here. The governor answers two questions for the rest of the harness: may new model work
start (budget, run clock), and must open tasks wrap up now.
"""
import threading
import time

from .config import PRICES


class Governor:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self._lock = threading.Lock()
        self.spent = 0.0
        self.by_task = {}
        self.by_tier = {}
        self.t_first = None            # when the first task was opened: the run clock

    def start_clock(self):
        with self._lock:
            if self.t_first is None:
                self.t_first = time.time()

    def elapsed(self) -> float:
        return 0.0 if self.t_first is None else time.time() - self.t_first

    def charge(self, tier: str, task, usage: dict) -> float:
        """usage: {"input": uncached input tokens, "cached": cache-read tokens, "output": tokens}."""
        pin, pcached, pout = PRICES[tier]
        cost = (usage.get("input", 0) * pin + usage.get("cached", 0) * pcached + usage.get("output", 0) * pout) / 1e6
        with self._lock:
            self.spent += cost
            self.by_task[task] = self.by_task.get(task, 0.0) + cost
            self.by_tier[tier] = self.by_tier.get(tier, 0.0) + cost
        return cost

    def task_cost(self, task) -> float:
        with self._lock:
            return self.by_task.get(task, 0.0)

    def budget_left(self) -> float:
        return self.cfg["run_budget_usd"] * self.cfg["budget_stop_frac"] - self.spent

    def may_spend(self, estimate: float = 0.0) -> bool:
        return self.budget_left() > estimate and not self.must_wrap_up()

    def must_wrap_up(self) -> bool:
        return self.elapsed() > self.cfg["run_limit_s"] * self.cfg["time_stop_frac"]
