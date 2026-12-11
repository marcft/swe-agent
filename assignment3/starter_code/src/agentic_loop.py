"""The agent: five workers take tasks until none are left.

Each task goes through the attempts listed in config.STAGES, in order, until one passes. An attempt is
the model working in a fresh context. Attempts go in pairs: a start on a clean tree, then a repair
of the closest patch so far. Whenever the model calls submit, or has left its changes untouched for
a few turns, the hidden tests grade the working tree.
"""

import json
import sys
import threading
import time

from dispatcher import DispatcherError, DispatcherShutdown

from . import config, tools
from .llm import LLM, BudgetExceeded
from .sandbox import Sandbox

SYSTEM = """\
You are a software engineer fixing an issue in a repository (1 CPU, no network). Hidden tests decide whether the fix is right.

What the hidden tests check:
- Every behaviour listed in <requirements>, edge cases, error messages, defaults and return types included.
- The exact names, signatures and file paths in <interface>. Create or rename things so they match literally.
- Behaviour the task does not mention must keep working.

How to work:
- The first message already holds search results and file contents for the names in the task. Do not repeat those searches; read more code only where you need it, and start editing within the first few turns. Independent tool calls can go in one turn.
- Change source files with the edit tool. Do not rewrite a whole file to change part of it. Test files are reset before grading, so no part of the fix may live in them. Keep scratch files in /tmp.
- Implement every requirement, not only the main one. Before you submit, go through <requirements> and <interface> line by line and write down, for each line, the function that satisfies it. Fix every line that has no answer.
- Check that the code builds or imports, and run the existing tests for the files you changed: one package or one test file, never the whole suite. A first build can take minutes; let it finish instead of wrapping it in a timeout.

When every requirement is covered, call submit. It runs the hidden tests and reports how many fail. If some fail, you can keep working and submit again. If you leave your changes untouched for a few turns without submitting, the hidden tests are run for you."""

TASK = """\
The repository is at {workdir}, which is the working directory of every command.

<problem_statement>
{problem_statement}
</problem_statement>

<requirements>
{requirements}
</requirements>

<interface>
{interface}
</interface>

<context>
{context}
</context>"""

EARLIER = """

<earlier_attempt>
The repository already contains an earlier attempt, shown below as a diff. {failed} of {total} hidden tests still fail on it, so part of it is wrong or missing. Keep what is right and fix the rest.
{diff}
</earlier_attempt>"""

NUDGE = ("\n\n[harness] {turns} turns used and no file has changed. You have enough context: make your edits now, "
         "then submit. The hidden tests will tell you if something is missing.")
AUTO = "\n\n[harness] The hidden tests were just run on the repository as it is now. {result}"
CUT_OFF = ("[harness] Your reply was cut off at the output limit. Do not write long analysis or draft code in "
           "prose. Apply your changes with the edit tool, then call submit.")
NO_CALL = "[harness] That reply had no tool call. Keep working with the tools, and call submit when the fix is in place."
ALL_FAIL = ("All {total} hidden tests fail. That usually means the patch does not build or import, or a name, "
            "signature or file path from <interface> is missing or spelled differently. Check those first.")
SOME_FAIL = ("{failed} of {total} hidden tests fail. Something in <requirements> or <interface> is not met exactly, or "
             "existing behaviour broke. Go through them line by line: for each line name the function that implements "
             "it and compare edge cases, error messages, defaults and return types with the wording. Fix what does "
             "not match exactly, then submit again.")


def _log(msg: str):
    print(f"[agent] {msg}", file=sys.stderr, flush=True)


class Agent:
    def __init__(self, dispatcher):
        self.dispatcher = dispatcher
        self.llm = LLM()
        self.deadline = None            # set when the first task opens: that is when the run's clock starts
        self.finished = 0               # tasks done so far
        self.used = 0.0                 # seconds of worker time those tasks took
        self.lock = threading.Lock()

    def run(self):
        workers = [threading.Thread(target=self.work) for _ in range(config.WORKERS)]
        for w in workers:
            w.start()
        for w in workers:
            w.join()
        self.llm.report()

    def work(self):
        while True:
            if self.llm.spent >= config.BUDGET_USD or (self.deadline and time.monotonic() > self.deadline):
                return
            try:
                task = self.dispatcher.next_task()
            except (DispatcherShutdown, DispatcherError):
                return
            if task is None:
                return
            with self.lock:
                self.deadline = self.deadline or time.monotonic() + config.RUN_SECONDS
            solver = Solver(self, task)
            try:
                solver.solve()
            except DispatcherShutdown:
                return
            except BudgetExceeded:
                _log(f"task {solver.k}: budget reached")
            except Exception as e:      # one broken task must not take the run down
                _log(f"task {solver.k}: {type(e).__name__}: {e}")
            with self.lock:
                self.finished += 1
                self.used += time.monotonic() - solver.started
            try:
                self.dispatcher.done(solver.k, "solved" if solver.solved else "unsolved", solver.turn)
            except DispatcherShutdown:
                return
            except DispatcherError as e:
                _log(f"task {solver.k}: done refused: {e}")


class Solver:
    """One task: its sandbox, its trace, and the result of its last grading."""

    def __init__(self, agent: Agent, task: dict):
        self.agent, self.dispatcher, self.llm, self.task = agent, agent.dispatcher, agent.llm, task
        self.k = task["task"]
        self.sb = Sandbox(task["sandbox_url"], task["workdir"])
        self.log = agent.dispatcher.logger(self.k)
        self.started = time.monotonic()
        self.turn = 0                   # model calls so far, all attempts
        self.result = None              # (failed, total) from the last grading
        self.graded = ""                # diff signature of the tree that grading saw
        self.closest = None             # (failed, total) of the best tree graded so far; its diff is kept in /tmp

    @property
    def solved(self) -> bool:
        return self.result is not None and self.result[0] == 0

    def solve(self):
        tools.warm_up(self.sb)
        for n, tier in enumerate(config.STAGES):    # every attempt has a fresh context
            # The task may use an equal share of the workers' time that the finished tasks have left. It is read
            # again before every attempt, so a hard task gets more attempts when other tasks finish early.
            share = (config.WORKERS * config.RUN_SECONDS - self.agent.used) / max(1, config.TASKS - self.agent.finished)
            until = min(self.agent.deadline, self.started + share)
            if time.monotonic() >= until:
                break
            earlier = ""
            if self.closest and n % 2:  # attempts go in pairs: a fresh start, then a repair of the closest patch so far
                diff = self.sb.exec("git apply /tmp/closest.diff && git add -N . && git diff", timeout_s=120)["output"]
                earlier = EARLIER.format(failed=self.closest[0], total=self.closest[1], diff=tools.clip(diff, 20_000))
            self.attempt(tier, earlier, until)
            if self.solved:
                return
            self.sb.exec("git reset -q --hard && git clean -fdq", timeout_s=120)

    def attempt(self, tier: config.Tier, earlier: str = "", until: float = float("inf")):
        """One model works on the task until its hidden tests pass, a limit (turns, money, context, time) is reached or it stops changing the code."""
        intro = TASK.format(context=tools.context(self.sb, self.task), **self.task) + earlier
        messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": intro}]
        self.result = None
        start = last = tools.diff_signature(self.sb)
        silent = still = 0              # still: turns in a row that left the tree unchanged
        # an equal share of the money left, so that an early task cannot spend what later ones need
        money = (config.BUDGET_USD - self.llm.spent) / max(1, config.TASKS - self.agent.finished)
        for turn in range(1, tier.turns + 1):
            if time.monotonic() > until:
                break
            self.turn += 1
            message, finish, size, cost = self.llm.chat(tier, messages, tools.TOOLS, self.log, self.turn)
            money -= cost
            messages.append(message)
            calls = message.get("tool_calls")
            if not calls:               # the model wrote prose only: say so once or twice, then give up
                silent += 1
                if silent > 3:
                    break
                messages.append({"role": "user", "content": CUT_OFF if finish == "length" else NO_CALL})
                continue
            for call in calls:
                text = self.run_tool(call["function"]["name"], call["function"]["arguments"])
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": text})
                if self.solved:
                    return
            now = tools.diff_signature(self.sb)
            still = still + 1 if now == last else 0
            last = now
            if now == start:            # no change yet: remind the model to stop exploring
                late = turn - config.NUDGE_AFTER
                if late >= 0 and late % config.NUDGE_EVERY == 0:
                    messages[-1]["content"] += NUDGE.format(turns=turn)
            elif now and now != self.graded and still >= config.GRADE_AFTER:
                messages[-1]["content"] += AUTO.format(result=self.grade())   # the model stopped editing: grade for it
                if self.solved:
                    return
            if size > config.CACHE_TOKENS / config.WORKERS or money < 0 or still >= config.STUCK_AFTER:
                break
        self.grade()                    # out of turns or time: grade what is there, if it is new

    def run_tool(self, name: str, raw_args: str):
        """Runs one tool call and returns the text for the model."""
        try:
            args = json.loads(raw_args or "{}")
            if not isinstance(args, dict):
                raise ValueError
        except ValueError:
            return "The tool arguments were not valid JSON; nothing was run."
        self.log.tool_call(self.turn, name, args)
        if name == "bash":
            text, bad = tools.bash(self.sb, args)
        elif name == "edit":
            text, bad = tools.edit(self.sb, args)
        elif name == "submit":
            text, bad = self.grade(), False
        else:
            text, bad = f"There is no tool named {name}.", True
        self.log.tool_result(self.turn, name, text, bad)
        return text

    def grade(self):
        """Grade the working tree with the hidden tests, unless this exact tree was graded already."""
        signature = tools.diff_signature(self.sb)
        if not signature:
            return "The repository has no changes yet, so there is nothing to grade."
        if signature == self.graded:
            return "Nothing has changed since the last submission; the result stands."
        if not self.dispatcher.extract_patch(self.k):
            return "The repository has no changes yet, so there is nothing to grade."
        evaluation = self.dispatcher.evaluate(self.k)
        failed, total = evaluation["tests_failed"], evaluation["tests_total"]
        self.result, self.graded = (failed, total), signature
        _log(f"task {self.k} turn {self.turn}: {failed} of {total} hidden tests fail")
        if failed == 0:
            return "All hidden tests pass."
        if failed < total and (self.closest is None or failed < self.closest[0]):
            self.closest = (failed, total)      # the best tree so far, kept at the moment it was graded
            self.sb.exec("git diff --binary > /tmp/closest.diff", timeout_s=120)
        self.dispatcher.continue_task(self.k)
        return (ALL_FAIL if failed == total else SOME_FAIL).format(failed=failed, total=total)
