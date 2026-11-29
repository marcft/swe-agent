"""One attempt at one task: a single agent in a tool-calling loop, shared by both solver tiers.

An Attempt owns one conversation and one tree (the repository checkout or a git worktree). It
runs until the model submits a patch that passes the gate, or a cap is reached, and can then be
resumed with feedback (the reading of a failed grading) on the same trajectory.

    a = Attempt("s0", "standard", task, sb, pack, env, max_steps=25, max_secs=240)
    out = a.run()            # Outcome(status, patch, kept)
    out = a.resume(text)     # after a failed grading: same conversation, more steps
"""
import json
import queue
import threading
import time

from . import gate, prompts
from .llm import Cancelled, LLMError
from .tools import TOOLS, Toolbox


class Outcome:
    def __init__(self, status: str, patch: str = "", kept=None, detail: str = ""):
        self.status, self.patch, self.kept, self.detail = status, patch, kept or [], detail

    def __repr__(self):
        return f"Outcome({self.status}, {len(self.patch)} bytes, {self.detail!r})"


class Env:
    """What every attempt of a task shares: clients, limits, the trace."""

    def __init__(self, cfg, llm, gov, log, task_deadline, main_root):
        self.cfg, self.llm, self.gov, self.log = cfg, llm, gov, log
        self.task_deadline, self.main_root = task_deadline, main_root


class Attempt:
    def __init__(self, name, tier, task, sb, pack, env: Env, max_steps, max_secs, brief=""):
        self.name, self.tier, self.task, self.sb, self.pack, self.env = name, tier, task, sb, pack, env
        self.max_steps, self.max_secs = max_steps, max_secs
        self.cancel = threading.Event()
        self.chat = env.llm.chat(tier, prompts.system_prompt(env.cfg), TOOLS)
        self.chat.cancel = self.cancel
        self.chat.add_user(prompts.first_message(task, pack["text"], brief))
        self.tools = Toolbox(sb, env.cfg, env.main_root)
        self.steps = 0
        self.gate_refusals = 0
        self.pending = None               # (submit call id, results of the other calls in that turn)
        self.files_seen, self.test_cmds = {}, []
        self.started = None
        self.deadline = None
        self.last_patch = ""
        self.inbox = queue.Queue()        # (patch, reading) of snapshots graded while this attempt works
        self.known_failed = {}            # patch text -> reading, for versions already graded
        self.tool_started = None          # when the tool call now running began (None between calls)
        self.snap_checked = None          # the tool call a snapshot was last considered for
        self.snapshots = 0
        self.last_status = ""

    # -- public --------------------------------------------------------------
    def run(self) -> Outcome:
        self.started = time.time()
        self.deadline = min(self.started + self.max_secs, self.env.task_deadline)
        return self._guarded()

    def resume(self, feedback: str, more_steps: int, more_secs: float) -> Outcome:
        if self.pending is not None:
            submit_id, results = self.pending
            self.pending = None
            self.chat.add_results(results + [(submit_id, feedback, True)])
        else:                                            # the graded patch was taken at a cap, not submitted
            self.chat.add_user(feedback)
        self.max_steps = self.steps + more_steps
        self.deadline = min(time.time() + more_secs, self.env.task_deadline)
        self.gate_refusals = 0
        return self._guarded()

    def current_patch(self):
        try:
            patch, kept, _ = gate.build_patch(self.sb, self.pack["base"])
            return patch, kept
        except Exception:
            return "", []

    # -- loop ----------------------------------------------------------------
    def _guarded(self) -> Outcome:
        try:
            out = self._loop()
        except Cancelled:
            out = Outcome("cancelled")
        except LLMError as e:
            out = Outcome("error", detail=str(e)[:300])
        except Exception as e:                           # sandbox gone, unexpected reply shape, ...
            out = Outcome("error", detail=f"{type(e).__name__}: {e}"[:300])
        if out.status != "submitted" and out.status != "cancelled" and not out.patch:
            out.patch, out.kept = self.current_patch()   # whatever exists may still be worth a grading
        self.env.log.event("attempt_end", attempt=self.name, status=out.status, steps=self.steps,
                           patch_bytes=len(out.patch), detail=out.detail,
                           secs=round(time.time() - (self.started or time.time()), 1), tokens=self.chat.tokens)
        return out

    def _loop(self) -> Outcome:
        env, cfg, log = self.env, self.env.cfg, self.env.log
        idle = 0
        repeats = {}
        while True:
            if self.cancel.is_set():
                raise Cancelled()
            if self.steps >= self.max_steps:
                return Outcome("steps")
            if time.time() > self.deadline:
                return Outcome("time")
            if not env.gov.may_spend():
                return Outcome("budget")
            it = log.next_iteration()
            reply = self.chat.call(self.task["task"], log, it)
            self.steps += 1
            log.event("model", attempt=self.name, tier=self.tier, it=it, step=self.steps, secs=round(reply.secs, 2),
                      usage=reply.usage, stop=reply.stop, text=reply.text[:3000],
                      calls=[{"name": c.name, "args": _clip(c.args)} for c in reply.calls])
            if not reply.calls:
                idle += 1
                news = self._drain_inbox()
                if news:
                    self.chat.add_user(news)
                    continue
                if idle > 2:
                    return Outcome("stalled")
                self.chat.add_user(prompts.NUDGE if reply.stop != "max_tokens" else
                                   "Your reply was cut off. Continue with smaller steps: one edit per call.")
                continue
            idle = 0
            results, submit = [], None
            for c in reply.calls:
                log.tool_call(it, c.name, c.args)
                if c.error:
                    text, is_err = c.error, True
                elif c.name == "submit":
                    if submit is None:
                        submit = c
                        continue
                    text, is_err = "duplicate submit call ignored", True
                else:
                    t0 = self.tool_started = time.time()
                    try:
                        text, is_err = self.tools.run(c.name, c.args)
                    finally:
                        self.tool_started = None
                    self._remember(c, is_err)
                    log.event("tool", attempt=self.name, it=it, name=c.name, secs=round(time.time() - t0, 2),
                              error=is_err, result=text[:4000])
                    if c.name == "bash":
                        key = str(c.args.get("command"))
                        repeats[key] = repeats.get(key, 0) + 1
                        if repeats[key] == 3:
                            text += "\n" + prompts.REPEAT
                log.tool_result(it, c.name, text, is_err)
                results.append((c.id, text, is_err))
            if submit is not None:
                patch, kept, skipped = gate.build_patch(self.sb, self.pack["base"])
                if patch and patch in self.known_failed:   # a snapshot of this very tree was already graded
                    text = "This exact version has already been graded. " + self.known_failed[patch]
                    log.tool_result(it, "submit", text, True)
                    results.append((submit.id, text, True))
                else:
                    findings, patch, kept, skipped = gate.check(self.sb, self.task, self.pack["base"])
                    log.event("gate", attempt=self.name, it=it, findings=findings, files=[p for _, p in kept],
                              skipped=[p for p, _ in skipped], patch_bytes=len(patch))
                    refuse = bool(findings) and (not patch or self.gate_refusals < cfg["gate_overrides"])
                    if refuse:
                        self.gate_refusals += 1
                        text = prompts.gate_refusal(findings, skipped)
                        log.tool_result(it, "submit", text, True)
                        results.append((submit.id, text, True))
                        if not patch and self.gate_refusals > 3:
                            self.chat.add_results(results)
                            return Outcome("stalled", detail="empty patch")
                    else:
                        log.tool_result(it, "submit", f"submitted for grading ({len(patch)} bytes)", False)
                        self.pending = (submit.id, results)
                        self.last_patch = patch
                        return Outcome("submitted", patch, kept)
            left = self.max_steps - self.steps
            secs_left = self.deadline - time.time()
            note = ""
            if left in (5, 2, 1):
                note = prompts.steps_note(left)
            elif secs_left < 45 and not getattr(self, "_time_warned", False):
                self._time_warned = True
                note = "Time is almost up. Call submit now with what you have."
            note = (self._drain_inbox() + "\n" + note).strip()
            self.chat.add_results(results, note)

    def _drain_inbox(self) -> str:
        """News from the ladder: results of snapshots of this tree that were graded early."""
        texts = []
        while not self.inbox.empty():
            patch, text = self.inbox.get()
            self.known_failed[patch] = text
            texts.append(prompts.SNAPSHOT_NEWS + text)
        return "\n".join(texts)

    def _remember(self, call, is_err):
        if call.name in ("view", "edit"):
            p = str(call.args.get("path") or "")
            if p:
                self.files_seen[p] = self.files_seen.get(p, 0) + (3 if call.name == "edit" else 1)
        elif call.name == "bash" and not is_err:
            cmd = str(call.args.get("command") or "")
            if any(w in cmd for w in ("go test", "pytest", "jest", "yarn test", "npm test", "go vet", "go build")):
                self.test_cmds.append(cmd[:300])

    def summary(self) -> dict:
        files = sorted(self.files_seen, key=lambda p: -self.files_seen[p])[:12]
        return {"files": files, "test_cmds": self.test_cmds[-3:]}


def _clip(args, n=1500):
    try:
        s = json.dumps(args)
    except (TypeError, ValueError):
        s = str(args)
    return s if len(s) <= n else s[:n] + f"...(+{len(s) - n})"
