"""Agent: the orchestrator. madsOpt.py builds Agent(dispatcher) and calls run().

Five worker threads keep five tasks open. Each task goes up a ladder (TaskRunner):

  rung 0  context pack, no model (context_pack.py)
  rung 1  standard-model attempts, in parallel trees when there are several
  rung 2  the expert, started by a failed grading or by a timer, in a fresh context that carries
          the task, the pack and what the earlier attempts produced
  rung 3  the expert continues its own trajectory after a failed grading, told what the two
          counts most likely mean

The hidden tests decide: a patch that passes ends the task at once and cancels everything else
running for it. Every task ends in done(k), whatever happened on the way.
"""
import json
import os
import queue
import shlex
import sys
import threading
import time

from . import config, context_pack, gate, prompts, trees
from .governor import Governor
from .llm import LLM
from .sandbox import Sandbox
from .solver import Attempt, Env, Outcome


def _debug(msg: str):
    print(f"[harness] {time.strftime('%H:%M:%S')} {msg}", file=sys.stderr, flush=True)


class TaskLog:
    """The course trace for one task (dispatcher.logger(k)), made thread-safe, plus a fuller
    harness trace next to it (harness.jsonl) for reading runs afterwards."""

    def __init__(self, dispatcher, k):
        self.k = k
        self._course = dispatcher.logger(k)
        self._lock = threading.Lock()
        self._it = 0
        self._fh = None
        try:
            d = os.path.join("madsOpt_logs", str(k))
            os.makedirs(d, exist_ok=True)
            self._fh = open(os.path.join(d, "harness.jsonl"), "a", buffering=1)
        except OSError:
            pass

    def next_iteration(self) -> int:
        with self._lock:
            self._it += 1
            return self._it

    @property
    def iterations(self) -> int:
        return self._it

    def event(self, kind: str, **fields):
        if self._fh is None:
            return
        with self._lock:
            try:
                self._fh.write(json.dumps({"t": round(time.time(), 2), "kind": kind, **fields}, default=str) + "\n")
            except (OSError, ValueError):
                pass

    def api_request(self, *a):
        with self._lock:
            self._course.api_request(*a)

    def api_retry(self, *a):
        with self._lock:
            self._course.api_retry(*a)

    def tool_call(self, it, name, args):
        with self._lock:
            self._course.tool_call(it, name, args)

    def tool_result(self, it, name, result, is_error):
        with self._lock:
            self._course.tool_result(it, name, str(result)[:20000], bool(is_error))

    def close(self):
        with self._lock:
            if self._fh is not None:
                self._fh.close()
                self._fh = None


class Slots:
    """The grading slots, counted on our side so that nothing queues inside the dispatcher."""

    def __init__(self, n: int):
        self.free = n
        self._cv = threading.Condition()

    def __enter__(self):
        with self._cv:
            while self.free <= 0:
                self._cv.wait()
            self.free -= 1

    def __exit__(self, *exc):
        with self._cv:
            self.free += 1
            self._cv.notify()


class Agent:
    def __init__(self, dispatcher):
        self.dispatcher = dispatcher
        self.cfg = config.load()
        self.gov = Governor(self.cfg)
        self.llm = LLM(self.cfg, self.gov)
        self.grading = Slots(self.cfg["grading_slots"])
        self.shutdown = threading.Event()
        self._open_lock = threading.Lock()
        self.no_more = False

    def run(self):
        transport = self.llm.detect()                 # before the first task: the run clock has not started
        _debug(f"transport={transport} overrides={os.environ.get('CS2680_HARNESS_OVERRIDES', '')}")
        workers = [threading.Thread(target=self._worker, name=f"worker{i}", daemon=True)
                   for i in range(self.cfg["workers"])]
        for w in workers:
            w.start()
        for w in workers:
            w.join()
        _debug(f"run over: spent ${self.gov.spent:.3f} (course prices), {self.gov.elapsed():.0f} s, by tier {self.gov.by_tier}")

    def _worker(self):
        from dispatcher import DispatcherError, DispatcherShutdown
        while not self.shutdown.is_set():
            try:
                with self._open_lock:
                    if self.no_more:
                        return
                    task = self.dispatcher.next_task()
                    if task is None:
                        self.no_more = True
                        return
                    self.gov.start_clock()
            except DispatcherShutdown:
                self.shutdown.set()
                return
            except DispatcherError as e:
                _debug(f"next_task refused: {e}")
                time.sleep(5)
                continue
            try:
                TaskRunner(self, task).run()
            except DispatcherShutdown:
                self.shutdown.set()
                return
            except Exception as e:
                _debug(f"task {task.get('task')}: runner died: {type(e).__name__}: {e}")


class TaskRunner:
    def __init__(self, agent: Agent, task: dict):
        self.agent, self.task, self.cfg = agent, task, agent.cfg
        self.k = task["task"]
        self.d = agent.dispatcher
        self.log = TaskLog(self.d, self.k)
        self.t0 = time.time()
        self.events = queue.Queue()
        self.attempts = {}                # name -> Attempt
        self.running = set()              # names with a live thread
        self.ready = []                   # (name, Outcome) patches waiting for a grading
        self.graded = []                  # (name, failed, total, patch)
        self.graded_patches = set()
        self.grading_now = False
        self.n_gradings = 0
        self.passed = False
        self.expert_started = False
        self.followups = {}               # attempt name -> repair rounds used
        self.sb = None
        self.pack = None
        self.env = None
        self.done_called = False

    # -- lifecycle -------------------------------------------------------------
    def run(self):
        from dispatcher import DispatcherShutdown
        reason = "done"
        try:
            self._solve()
        except DispatcherShutdown:
            self.done_called = True       # the dispatcher finalizes open tasks itself
            raise
        except Exception as e:
            reason = f"error: {type(e).__name__}"
            self.log.event("task_error", error=f"{type(e).__name__}: {e}")
            _debug(f"task {self.k}: {type(e).__name__}: {e}")
        finally:
            for a in self.attempts.values():
                a.cancel.set()
            if not self.done_called:
                self.log.event("task_end", passed=self.passed, gradings=self.n_gradings, cost=round(self.agent.gov.task_cost(self.k), 4),
                               secs=round(time.time() - self.t0, 1), graded=[(n, f, t) for n, f, t, _ in self.graded])
                try:
                    self.d.done(self.k, "solved" if self.passed else reason, self.log.iterations)
                finally:
                    self.log.close()

    def _solve(self):
        cfg, task = self.cfg, self.task
        self.sb = Sandbox(task["sandbox_url"], task["workdir"])
        hard = self.t0 + cfg["task_hard_s"]
        self.pack = context_pack.build(self.sb, task)
        self.env = Env(cfg, self.agent.llm, self.agent.gov, self.log, hard, task["workdir"])
        self.log.event("task_start", workdir=task["workdir"], pack_chars=len(self.pack["text"]), lang=self.pack["lang"],
                       base=self.pack["base"], pack_secs=round(time.time() - self.t0, 1), pack=self.pack["text"])
        if cfg["warmup"] and self.pack.get("warm"):
            self.sb.sh("(setsid nohup nice -n 10 sh -c " + shlex.quote(self.pack["warm"]) + " >/dev/null 2>&1 &); true", 15)
            self.log.event("warmup", command=self.pack["warm"])
        n_std = cfg["standard_candidates"]
        for i in range(n_std):
            tree = self.sb if i == 0 else self._tree(f"s{i}")
            if tree is not None:
                self._launch(Attempt(f"s{i}", "standard", task, tree, self.pack, self.env,
                                     cfg["standard_steps"], cfg["standard_secs"]))
        expert_at = self.t0 + (cfg["expert_timer_s"] if n_std else 0) if cfg["expert"] else None
        while True:
            now = time.time()
            if self.passed or now >= hard or self.agent.gov.must_wrap_up() or self.agent.shutdown.is_set():
                break
            if expert_at is not None and not self.expert_started and now >= expert_at:
                self._start_expert()
            if not self.grading_now and not self.ready:
                self._speculate()
            if not self.grading_now and self.ready:
                self._grade_next()
            if not self.running and not self.grading_now and not self.ready:
                if self._nothing_left(expert_at):
                    break
            wake = hard
            if expert_at is not None and not self.expert_started:
                wake = min(wake, expert_at)
            try:
                ev = self.events.get(timeout=max(0.2, min(wake - time.time(), 5.0)))
            except queue.Empty:
                continue
            self._handle(ev)
        for a in self.attempts.values():
            a.cancel.set()
        if not self.passed:
            self._last_chance(hard)

    def _nothing_left(self, expert_at) -> bool:
        """No thread, no grading, nothing queued: is there still a rung to climb?"""
        if self.cfg["expert"] and not self.expert_started and time.time() - self.t0 < self.cfg["task_soft_s"]:
            self._start_expert()
            return not self.running
        return True

    # -- attempts ----------------------------------------------------------------
    def _launch(self, attempt: Attempt, resume=None):
        self.attempts[attempt.name] = attempt
        self.running.add(attempt.name)

        def work():
            try:
                out = attempt.run() if resume is None else attempt.resume(*resume)
            except Exception as e:
                out = Outcome("error", detail=f"{type(e).__name__}: {e}")
            attempt.last_status = out.status
            self.events.put(("outcome", attempt.name, out))

        threading.Thread(target=work, name=f"t{self.k}-{attempt.name}", daemon=True).start()

    def _tree(self, name: str, apply_patch: str = ""):
        tree, note = trees.make(self.sb, self.pack, name, apply_patch)
        self.log.event("tree", name=name, ok=tree is not None, note=note[-400:])
        return tree

    def _start_expert(self):
        cfg = self.cfg
        self.expert_started = True
        if not self.agent.gov.may_spend(0.05):
            return
        brief, base_patch = self._brief()
        busy_main = any(self.attempts[n].sb.workdir == self.sb.workdir for n in self.running)
        used_main = any(a.sb.workdir == self.sb.workdir for a in self.attempts.values())
        tree = self.sb
        if busy_main or used_main:
            tree = self._tree("x0", base_patch)
            if tree is None:
                if busy_main:
                    for n in list(self.running):
                        self.attempts[n].cancel.set()
                self.sb.sh(f"git stash -u >/dev/null 2>&1; git checkout -- . 2>/dev/null; git clean -fdq 2>/dev/null", 60)
                tree = self.sb
        self.log.event("expert_start", tree=tree.workdir, after=round(time.time() - self.t0, 1), brief=brief[:6000])
        self._launch(Attempt("x0", "expert", self.task, tree, self._pack_for(tree), self.env,
                             cfg["expert_steps"], cfg["expert_secs"], brief))

    def _pack_for(self, tree):
        if tree.workdir == self.sb.workdir:
            return self.pack
        pack = dict(self.pack)
        pack["text"] = pack["text"].replace("Repository root: " + self.sb.workdir, "Repository root: " + tree.workdir)
        return pack

    def _brief(self):
        """What the earlier attempts leave for the expert: results, files, commands, diffs."""
        if not self.attempts:
            return "", ""
        lines = ["# Earlier attempts by a weaker model (evidence, not ground truth)"]
        best, base_patch = None, ""
        for name, failed, total, patch in self.graded:
            if best is None or failed < best[1]:
                best = (name, failed, total, patch)
        for name, a in self.attempts.items():
            g = [(f, t) for n, f, t, _ in self.graded if n == name]
            status = f"graded: {g[-1][0]} of {g[-1][1]} hidden tests failed" if g else (
                "still working, nothing submitted yet" if name in self.running else "ended without a graded patch")
            s = a.summary()
            lines.append(f"- Attempt {name}: {status}. Files it worked on: {', '.join(s['files']) or 'none'}."
                         + (f" Commands that ran cleanly: {' ; '.join(s['test_cmds'])}" if s["test_cmds"] else ""))
        if best is not None:
            name, failed, total, patch = best
            near = 0 < failed <= total // 2
            if near:
                base_patch = patch
                lines.append(f"Attempt {name}'s patch is a near miss ({failed} of {total} failing) and is already applied "
                             "in your tree: find what it misses or gets wrong and repair it.")
            else:
                lines.append(f"Attempt {name}'s patch failed {failed} of {total}. Your tree is clean. Its diff is below "
                             "for reference; take from it only what you have checked.")
            lines.append("```diff\n" + patch[:12000] + ("\n... (truncated)" if len(patch) > 12000 else "") + "\n```")
        return "\n".join(lines), base_patch

    # -- events ------------------------------------------------------------------
    def _handle(self, ev):
        kind = ev[0]
        if kind == "outcome":
            _, name, out = ev
            self.running.discard(name)
            if out.patch and out.patch not in self.graded_patches and out.status != "cancelled":
                self.ready.append((name, out))
            self.log.event("outcome", attempt=name, status=out.status, patch_bytes=len(out.patch), detail=out.detail)
        elif kind == "graded":
            _, name, failed, total, patch, out = ev
            self.grading_now = False
            self.graded.append((name, failed, total, patch))
            if failed == 0 and total > 0:
                self.passed = True
                return
            a = self.attempts[name]
            if name in self.running:                    # a snapshot failed while its author is still at work
                a.inbox.put((patch, prompts.oracle_reading(failed, total, None, out.kept)))
                return
            soft_over = time.time() - self.t0 > self.cfg["task_soft_s"]
            prev = [f for n, f, t, _ in self.graded[:-1] if n == name]
            reading = prompts.oracle_reading(failed, total, prev[-1] if prev else None, out.kept)
            limit = self.cfg["standard_followups"] if a.tier == "standard" else self.cfg["expert_followups"]
            if self.followups.get(name, 0) < limit and not soft_over and self.agent.gov.may_spend(0.03) \
                    and a.last_status in ("submitted", "steps"):
                self.followups[name] = self.followups.get(name, 0) + 1
                steps = self.cfg["standard_steps"] if a.tier == "standard" else self.cfg["expert_steps"]
                secs = self.cfg["standard_secs"] if a.tier == "standard" else self.cfg["expert_secs"]
                self._launch(a, resume=(reading, max(8, steps // 2), secs / 2))
            elif a.tier == "standard" and self.cfg["expert"] and not self.expert_started and not soft_over:
                self._start_expert()

    def _speculate(self):
        """Grade a snapshot of an attempt's tree while it sits in a long tool call (a build, a test
        run). The tree does not change during such a call, so the snapshot is the agent's current
        draft: if it passes, the task ends minutes earlier; if it fails, the agent is told."""
        after = self.cfg["speculate_after_s"]
        if after <= 0 or self.agent.grading.free <= 0:
            return
        now = time.time()
        for name in list(self.running):
            a = self.attempts[name]
            started = a.tool_started
            if started is None or now - started < after or a.snap_checked == started or a.snapshots >= self.cfg["speculate_max"]:
                continue
            a.snap_checked = started
            try:
                patch, kept, _ = gate.build_patch(a.sb, self.pack["base"])
            except Exception:
                continue
            if not patch.strip() or patch in self.graded_patches or not gate.parses(a.sb, kept):
                continue
            a.snapshots += 1
            self.log.event("snapshot", attempt=name, patch_bytes=len(patch), files=[p for _, p in kept],
                           after=round(now - self.t0, 1), tool_running_s=round(now - started, 1))
            self.ready.append((name, Outcome("snapshot", patch, kept)))
            return

    def _grade_next(self):
        name, out = self.ready.pop(0)
        if out.patch in self.graded_patches:
            return
        self.graded_patches.add(out.patch)
        self.grading_now = True
        self.n_gradings += 1

        def work():
            failed, total = 1, 0
            try:
                failed, total = self._evaluate(out.patch)
            except Exception as e:
                self.log.event("grading_error", error=f"{type(e).__name__}: {e}")
                if type(e).__name__ == "DispatcherShutdown":
                    self.agent.shutdown.set()
            self.events.put(("graded", name, failed, total, out.patch, out))

        threading.Thread(target=work, name=f"t{self.k}-grade", daemon=True).start()

    def _evaluate(self, patch: str):
        t_q = time.time()
        with self.agent.grading:
            t_g = time.time()
            self.d.submit_patch(self.k, patch)
            ev = self.d.evaluate(self.k)
        failed, total = int(ev["tests_failed"]), int(ev["tests_total"])
        self.log.event("graded", failed=failed, total=total, attempt_no=ev.get("attempt"), patch_bytes=len(patch),
                       queued_s=round(t_g - t_q, 1), grading_s=round(time.time() - t_g, 1))
        if not (failed == 0 and total > 0):
            self.d.continue_task(self.k)
        return failed, total

    def _last_chance(self, hard):
        """Deadline or nothing left: grade the best ungraded patch once, if any."""
        while self.grading_now:                         # let a grading in flight finish
            try:
                self._handle(self.events.get(timeout=5))
            except queue.Empty:
                pass
            if self.passed:
                return
        deadline = time.time() + 20
        while self.running and time.time() < deadline:  # cancelled attempts hand back their current patch
            try:
                ev = self.events.get(timeout=2)
            except queue.Empty:
                continue
            if ev[0] == "outcome":
                self.running.discard(ev[1])
        candidates = [(n, o.patch) for n, o in self.ready if o.patch not in self.graded_patches]
        for name, a in self.attempts.items():
            patch = a.last_patch or a.current_patch()[0]
            if patch and patch not in self.graded_patches:
                candidates.append((name, patch))
        if not candidates or self.agent.shutdown.is_set():
            return
        candidates.sort(key=lambda c: 0 if self.attempts[c[0]].tier == "expert" else 1)
        name, patch = candidates[0]
        self.graded_patches.add(patch)
        self.n_gradings += 1
        try:
            failed, total = self._evaluate(patch)
            self.graded.append((name, failed, total, patch))
            self.passed = failed == 0 and total > 0
        except Exception as e:
            self.log.event("grading_error", error=f"{type(e).__name__}: {e}")
            if type(e).__name__ == "DispatcherShutdown":
                raise
