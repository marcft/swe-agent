"""The agent: five workers take tasks until none are left.

Each task goes to the standard model first. Whenever the model calls submit, the hidden tests grade
the working tree. If the task still fails when the standard model runs out of turns or submissions,
the expert model gets one attempt in a fresh context. The same loop serves both models.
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
You are a software engineer fixing an issue in the repository in the current directory (1 CPU, no network).

Each turn costs several seconds, so make turns count:
- Put several tool calls in one turn when they do not depend on each other. They run in order.
- The first message already holds search results and file contents for the names in the task. Do not repeat those searches.
- Read only what you need, then edit. You should normally be editing by your third or fourth turn.

The fix:
- Hidden tests check the behaviour in <requirements> and use the exact names, signatures and file paths in <interface>. Follow them literally.
- Change source files only. Test files are replaced before grading, so editing or adding them has no effect.
- Change files with the edit tool. Do not rewrite a whole file to change part of it. Keep scratch files in /tmp.
- After editing, check that the code builds or imports, and run the closest existing test once: one package or one test file, never the whole suite. A first build can take minutes; let it finish instead of wrapping it in a timeout. Do not re-run a test without a change.
- Keep your reasoning short. Do not draft code in prose; put it in edits.

When the fix is in place, call submit. It runs the hidden tests and reports how many fail. If some fail, you can keep working and submit again."""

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
CUT_OFF = ("[harness] Your reply was cut off at the output limit. Do not write long analysis or draft code in "
           "prose. Apply your changes with the edit tool, then call submit.")
NO_CALL = "[harness] That reply had no tool call. Keep working with the tools, and call submit when the fix is in place."
ALL_FAIL = ("All {total} hidden tests fail. That usually means the patch does not build or import, or a name, "
            "signature or file path from <interface> is missing or spelled differently. Check those first.")
SOME_FAIL = ("{failed} of {total} hidden tests fail. Part of <requirements> is still unmet, or existing behaviour "
             "broke. Check your code against each requirement, fix what does not match, and submit again.")


def _log(msg: str):
    print(f"[agent] {msg}", file=sys.stderr, flush=True)


class Agent:
    def __init__(self, dispatcher):
        self.dispatcher = dispatcher
        self.llm = LLM()
        self.deadline = None            # set when the first task opens: that is when the run's clock starts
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
            try:
                self.dispatcher.done(solver.k, "solved" if solver.solved else "unsolved", solver.turn)
            except DispatcherShutdown:
                return
            except DispatcherError as e:
                _log(f"task {solver.k}: done refused: {e}")


class Solver:
    """One task: its sandbox, its trace, and the result of its last grading."""

    def __init__(self, agent: Agent, task: dict):
        self.dispatcher, self.llm, self.task = agent.dispatcher, agent.llm, task
        self.k = task["task"]
        self.sb = Sandbox(task["sandbox_url"], task["workdir"])
        self.log = agent.dispatcher.logger(self.k)
        self.deadline = min(agent.deadline, time.monotonic() + config.TASK_SECONDS)
        self.turn = 0                   # model calls so far, both tiers
        self.result = None              # (failed, total) from the last grading
        self.graded = ""                # diff signature of the tree that grading saw

    @property
    def solved(self) -> bool:
        return self.result is not None and self.result[0] == 0

    def solve(self):
        tools.warm_up(self.sb)
        self.attempt(config.STANDARD)
        if self.solved:
            return
        earlier = ""
        if self.result and 0 < self.result[0] < self.result[1]:     # a near miss: the expert repairs it
            diff = self.sb.exec("git diff", timeout_s=120)["output"]
            earlier = EARLIER.format(failed=self.result[0], total=self.result[1], diff=tools.clip(diff, 20_000))
        else:                                                       # nothing worth keeping: start clean
            self.sb.exec("git reset -q --hard && git clean -fdq", timeout_s=120)
        self.attempt(config.EXPERT, earlier)

    def attempt(self, tier: config.Tier, earlier: str = ""):
        """One model works on the task until its hidden tests pass or a limit is reached."""
        intro = TASK.format(context=tools.context(self.sb, self.task), **self.task) + earlier
        messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": intro}]
        start, edited, gradings, silent = tools.diff_signature(self.sb), False, 0, 0
        for turn in range(1, tier.turns + 1):
            if time.monotonic() > self.deadline:
                break
            self.turn += 1
            message, finish = self.llm.chat(tier, messages, tools.TOOLS, self.log, self.turn)
            messages.append(message)
            calls = message.get("tool_calls")
            if not calls:               # the model wrote prose only: say so once or twice, then give up
                silent += 1
                if silent > 3:
                    break
                messages.append({"role": "user", "content": CUT_OFF if finish == "length" else NO_CALL})
                continue
            for call in calls:
                text, graded = self.run_tool(call["function"]["name"], call["function"]["arguments"])
                gradings += graded
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": text})
                if self.solved:
                    return
            if gradings >= tier.submissions:
                break
            if not edited:              # until the first change, remind the model to stop exploring
                edited = tools.diff_signature(self.sb) != start
                late = turn - config.NUDGE_AFTER
                if not edited and late >= 0 and late % config.NUDGE_EVERY == 0:
                    messages[-1]["content"] += NUDGE.format(turns=turn)
        self.grade()                    # out of turns or time: grade what is there, if it is new

    def run_tool(self, name: str, raw_args: str):
        """Returns (text for the model, whether a grading ran)."""
        try:
            args = json.loads(raw_args or "{}")
            if not isinstance(args, dict):
                raise ValueError
        except ValueError:
            return "The tool arguments were not valid JSON; nothing was run.", False
        self.log.tool_call(self.turn, name, args)
        graded = False
        if name == "bash":
            text, bad = tools.bash(self.sb, args)
        elif name == "edit":
            text, bad = tools.edit(self.sb, args)
        elif name == "submit":
            text, graded = self.grade()
            bad = False
        else:
            text, bad = f"There is no tool named {name}.", True
        self.log.tool_result(self.turn, name, text, bad)
        return text, graded

    def grade(self):
        """Grade the working tree with the hidden tests, unless this exact tree was graded already."""
        signature = tools.diff_signature(self.sb)
        if not signature:
            return "The repository has no changes yet, so there is nothing to grade.", False
        if signature == self.graded:
            return "Nothing has changed since the last submission; the result stands.", False
        if not self.dispatcher.extract_patch(self.k):
            return "The repository has no changes yet, so there is nothing to grade.", False
        evaluation = self.dispatcher.evaluate(self.k)
        failed, total = evaluation["tests_failed"], evaluation["tests_total"]
        self.result, self.graded = (failed, total), signature
        if failed == 0:
            return "All hidden tests pass.", True
        self.dispatcher.continue_task(self.k)
        return (ALL_FAIL if failed == total else SOME_FAIL).format(failed=failed, total=total), True
