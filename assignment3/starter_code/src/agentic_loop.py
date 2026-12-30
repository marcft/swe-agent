"""The agent: five workers take tasks until none are left.

Each task gets up to config.ATTEMPTS attempts, until one passes. An attempt is
the model working in a fresh context on a clean tree, independent of the attempts before it.
Whenever the model has left its changes untouched for a few turns, the hidden tests grade the
working tree and the model is told how many fail.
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
- Find the code the task names with grep, read only what you need, and start editing within the first few turns. Independent tool calls can go in one turn.
- Change source files with small, targeted commands: a short Python script that replaces an exact piece of text, or a heredoc for a new file. Do not rewrite a whole file to change part of it, and check the result with git diff. Test files are reset before grading, so no part of the fix may live in them. Keep scratch files in /tmp.
- Implement every requirement, not only the main one. Go through <requirements> and <interface> line by line and write down, for each line, the function that satisfies it. Fix every line that has no answer.
- Check that the code builds or imports, and run the existing tests for the files you changed: one package or one test file, never the whole suite. A first build can take minutes; let it finish instead of wrapping it in a timeout.

The hidden tests are run for you whenever you have left your changes untouched for a few turns, and you are told how many fail. Keep working until none fail."""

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
</interface>"""

GRADED = "\n\n[harness] The hidden tests were just run on the repository as it is now. {result}"
NO_CALL = "[harness] That reply had no tool call. Keep working with the tools."
ALL_FAIL = ("All {total} hidden tests fail. That usually means the patch does not build or import, or a name, "
            "signature or file path from <interface> is missing or spelled differently. Check those first.")
SOME_FAIL = ("{failed} of {total} hidden tests fail. Something in <requirements> or <interface> is not met exactly, or "
             "existing behaviour broke. Go through them line by line: for each line name the function that implements "
             "it and compare edge cases, error messages, defaults and return types with the wording. Fix what does "
             "not match exactly.")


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

    @property
    def solved(self) -> bool:
        return self.result is not None and self.result[0] == 0

    def solve(self):
        for _ in range(config.ATTEMPTS):            # every attempt has a fresh context and a clean tree
            # The task may use an equal share of the workers' time that the finished tasks have left. It is read
            # again before every attempt, so a hard task gets more attempts when other tasks finish early.
            share = (config.WORKERS * config.RUN_SECONDS - self.agent.used) / max(1, config.TASKS - self.agent.finished)
            until = min(self.agent.deadline, self.started + share)
            if time.monotonic() >= until:
                break
            self.attempt(until)
            if self.solved:
                return
            self.sb.exec("git reset -q --hard && git clean -fdq", timeout_s=120)

    def attempt(self, until: float = float("inf")):
        """The model works on the task until its hidden tests pass, a limit (turns, context, time) is reached or it has stopped changing its patch."""
        intro = TASK.format(**self.task)
        messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": intro}]
        self.result = None
        last = tools.diff_signature(self.sb)
        still = 0                       # turns in a row that left the tree unchanged
        for turn in range(1, config.TURNS + 1):
            if time.monotonic() > until:
                break
            self.turn += 1
            message, size = self.llm.chat(messages, tools.TOOLS, self.log, self.turn)
            messages.append(message)
            for call in message.get("tool_calls", []):
                text = self.run_tool(call["function"]["name"], call["function"]["arguments"])
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": text})
            if messages[-1] is message:     # a reply without a tool call
                messages.append({"role": "user", "content": NO_CALL})
            now = tools.diff_signature(self.sb)
            still = still + 1 if now == last else 0
            last = now
            if still >= config.GRADE_AFTER:  # the model stopped editing: grade what is there, if it is new
                messages[-1]["content"] += self.grade(now)
                if self.solved:
                    return
            if size > config.CACHE_TOKENS / config.WORKERS or (now and still >= config.STUCK_AFTER):
                break
        self.grade(last)                # out of turns or time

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
        else:
            text, bad = f"There is no tool named {name}; the only tool is bash.", True
        self.log.tool_result(self.turn, name, text, bad)
        return text

    def grade(self, signature: str) -> str:
        """Grade the working tree with the hidden tests, unless it is unchanged or was graded already. Returns the note for the model."""
        if not signature or signature == self.graded or not self.dispatcher.extract_patch(self.k):
            return ""
        evaluation = self.dispatcher.evaluate(self.k)
        failed, total = evaluation["tests_failed"], evaluation["tests_total"]
        self.result, self.graded = (failed, total), signature
        _log(f"task {self.k} turn {self.turn}: {failed} of {total} hidden tests fail")
        if failed == 0:
            return ""
        self.dispatcher.continue_task(self.k)
        return GRADED.format(result=(ALL_FAIL if failed == total else SOME_FAIL).format(failed=failed, total=total))
