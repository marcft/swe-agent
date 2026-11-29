#!/usr/bin/env python3
"""Development helper: one task's sandbox, started the way the course runner starts it, driven
from the host. Not part of the harness and not used for any reported result.

    python3 scripts/sbx.py recon a4_03 [...]        # timings and facts for notes/RECON.md
    python3 scripts/sbx.py solve a4_03 [-o k=v]     # run the ladder on one task with a fake dispatcher
                                                    # (grades with evaluate_one.sh, like the runner)
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEV = os.path.join(REPO, "dev", "starter_code")
SRC_ROOT = os.path.join(REPO, "assignment3", "starter_code")
CACHE = os.environ.get("A3_CACHE", os.path.join(REPO, ".cache", "cs2680_a3"))
sys.path.insert(0, DEV)                                   # the course's dispatcher package (exceptions, TraceLogger)
sys.path.insert(0, SRC_ROOT)                              # first: `src` must be the tracked harness, not the dev copy
POOL = json.load(open(os.path.join(REPO, "dev", "tasks", "all.json")))


def start(key, port):
    t = POOL[key]
    name = f"devsbx_{key}_{os.getpid()}"
    inner = ('WD=/testbed; [ -d /testbed/.git ] || WD=/app\n'
             'PY=/opt/agentpy/bin/python3; [ -e /lib/ld-musl-x86_64.so.1 ] && PY=/opt/agentpy_musl/bin/python3\n'
             'exec "$PY" -B /sandbox/sandbox_server.py --root "$WD" --port 8000')
    subprocess.run(["docker", "run", "-d", "--name", name, "--network", "bridge", "-p", f"127.0.0.1:{port}:8000",
                    "--cpus", "1", "--memory", "4g", "-e", "GOPROXY=off", "-e", "GOSUMDB=off", "-e", "GOTOOLCHAIN=local",
                    "-v", f"{SRC_ROOT}/src/sandbox_server.py:/sandbox/sandbox_server.py:ro",
                    "-v", f"{CACHE}/assets/portable_python:/opt/agentpy:ro",
                    "-v", f"{CACHE}/assets/portable_python_musl:/opt/agentpy_musl:ro",
                    "--entrypoint", "bash", t.get("sandbox_image") or t["docker_image"], "-c", inner],
                   check=True, capture_output=True)
    import urllib.request
    url = f"http://127.0.0.1:{port}"
    for _ in range(40):
        try:
            root = json.load(urllib.request.urlopen(url + "/health", timeout=3))["root"]
            return name, url, root
        except Exception:
            time.sleep(0.5)
    raise SystemExit(f"sandbox {name} did not come up")


def stop(name):
    subprocess.run(["docker", "rm", "-f", name], capture_output=True)


def grade(key, patch_text):
    """The runner's grading, called directly: evaluate_one.sh on a pristine container."""
    out = tempfile.mkdtemp(prefix=f"grade_{key}_", dir=os.path.join(REPO, ".cache"))
    pf = os.path.join(out, "in.diff")
    open(pf, "w").write(patch_text)
    json.dump(POOL, open(os.path.join(DEV, "evaluation_scripts", "agent_task_input.json"), "w"))
    t0 = time.time()
    env = dict(os.environ, A3_CACHE=CACHE, A3_EVAL_TIMEOUT="2100")
    r = subprocess.run(["bash", os.path.join(DEV, "evaluation_scripts", "evaluate_one.sh"), key, pf, os.path.join(out, "g")],
                       capture_output=True, text=True, env=env)
    secs = time.time() - t0
    text = ""
    vs = os.path.join(out, "g", "verifier_stdout.txt")
    if os.path.exists(vs):
        text = open(vs, errors="replace").read()
    import re
    T = re.findall(r"Required tests: (\d+)", text); M = re.findall(r"Required tests that passed: (\d+)", text)
    total = int(T[-1]) if T else -1
    passed = int(M[-1]) if M else 0
    res = r.stdout.strip().endswith("1")
    return {"resolved": res, "failed": 0 if res else total - passed, "total": total, "secs": round(secs, 1), "dir": out}


class FakeDispatcher:
    """Just enough of the dispatcher for one task, with real grading."""

    def __init__(self, key, task, logdir):
        from evaluation_scripts.trace_logger import TraceLogger
        self.key, self.task, self.served = key, task, False
        self.patch, self.attempt, self.last = "", 0, None
        os.makedirs(logdir, exist_ok=True)
        self._logger = TraceLogger(False)
        self._logger.enabled = True
        self._logger._fh = open(os.path.join(logdir, "run.jsonl"), "w", buffering=1)
        self.lock = threading.Lock()

    def next_task(self):
        with self.lock:
            if self.served:
                return None
            self.served = True
            return self.task

    def submit_patch(self, k, text):
        self.patch = text
        return len(text)

    def evaluate(self, k):
        g = grade(self.key, self.patch)
        self.last = g
        print(f"[fake dispatcher] graded attempt {self.attempt}: {g}", flush=True)
        return {"tests_failed": g["failed"] if g["total"] >= 0 else 1, "tests_total": max(g["total"], 1), "attempt": self.attempt}

    def continue_task(self, k):
        self.attempt += 1
        self.patch = ""

    def done(self, k, reason="done", iterations=None):
        print(f"[fake dispatcher] done: {reason}, iterations {iterations}, last {self.last}", flush=True)
        return {}

    def logger(self, k):
        return self._logger


def cmd_solve(key, overrides):
    port = 18000 + os.getpid() % 1000
    name, url, root = start(key, port)
    try:
        t = POOL[key]
        task = {f: t[f] for f in ("problem_statement", "requirements", "interface")}
        task.update(task=0, sandbox_url=url, workdir=root)
        os.environ["CS2680_BASE_URL"] = os.environ["A3_API_UPSTREAM"] + "/v1"
        os.environ["CS2680_HARNESS_OVERRIDES"] = json.dumps(overrides)
        logdir = os.path.join(REPO, ".cache", "try", f"{key}_{int(time.time())}")
        os.makedirs(logdir, exist_ok=True)
        os.chdir(logdir)
        from src.agentic_loop import Agent
        d = FakeDispatcher(key, task, os.path.join(logdir, "madsOpt_logs", "0"))
        t0 = time.time()
        agent = Agent(d)
        agent.run()
        print(f"solve {key}: {time.time() - t0:.0f} s, ${agent.gov.spent:.4f} course, by tier {agent.gov.by_tier}; trace {logdir}")
    finally:
        stop(name)


def cmd_recon(keys):
    from src.sandbox import Sandbox
    from src import context_pack
    out = open(os.path.join(REPO, "notes", "recon_sandbox.jsonl"), "a")
    for i, key in enumerate(keys):
        t = POOL[key]
        t0 = time.time()
        name, url, root = start(key, 18500 + i)
        rec = {"key": key, "repo": t["repo"], "start_s": round(time.time() - t0, 1), "root": root}
        try:
            sb = Sandbox(url, root)

            def timed(cmd, timeout=900):
                t1 = time.time()
                r = sb.exec(cmd, timeout)
                return round(time.time() - t1, 1), r.get("exit_code"), r.get("output", "")[-300:], r.get("timed_out")

            t1 = time.time()
            pack = context_pack.build(sb, {f: t[f] for f in ("problem_statement", "requirements", "interface")})
            rec["pack_s"], rec["pack_chars"], rec["lang"] = round(time.time() - t1, 1), len(pack["text"]), pack["lang"]
            # history beyond the checked-out commit: counted, never read
            rec["refs"] = timed("git for-each-ref | wc -l", 60)[2].strip()
            rec["commits_not_in_head"] = timed("git rev-list --all --not HEAD --count 2>/dev/null", 120)[2].strip()
            rec["files"] = timed("git ls-files | wc -l", 60)[2].strip()
            rec["du_mb"] = timed("du -sm . | cut -f1", 120)[2].strip()
            if pack["lang"] == "go":
                rec["go_build_all_cold"] = timed("go build ./... 2>&1 | tail -3", 900)[:2]
                rec["go_build_all_warm"] = timed("go build ./... 2>&1 | tail -3", 900)[:2]
                rec["go_vet_one_pkg"] = timed("d=$(git ls-files '*_test.go' | head -1 | xargs dirname); go vet ./$d/ 2>&1 | tail -2", 900)[:2]
                rec["go_test_one_pkg"] = timed("d=$(git ls-files '*_test.go' | head -1 | xargs dirname); go test -count=1 ./$d/ 2>&1 | tail -2", 900)[:3]
            elif pack["lang"] == "python":
                rec["pytest_one_file"] = timed("f=$(git ls-files 'test*/**/test_*.py' '**/test_*.py' | head -1); python -m pytest -q -x $f 2>&1 | tail -2", 600)[:3]
                rec["pytest_collect"] = timed("python -m pytest --collect-only -q 2>&1 | tail -1", 600)[:3]
            else:
                rec["jest_one_file"] = timed("f=$(git ls-files '*.test.ts' '*.test.tsx' '*-test.ts' '*-test.tsx' | head -1); (npx jest $f 2>&1 || yarn jest $f 2>&1) | tail -6", 900)[:3]
                rec["jest_one_file_warm"] = timed("f=$(git ls-files '*.test.ts' '*.test.tsx' '*-test.ts' '*-test.tsx' | head -1); (npx jest $f 2>&1 || yarn jest $f 2>&1) | tail -6", 900)[:2]
        finally:
            stop(name)
        g = grade(key, "diff --git a/A3_NOOP.txt b/A3_NOOP.txt\nnew file mode 100644\n--- /dev/null\n+++ b/A3_NOOP.txt\n@@ -0,0 +1 @@\n+noop\n")
        rec["grading_noop"] = {k: g[k] for k in ("resolved", "failed", "total", "secs")}
        print(json.dumps(rec), flush=True)
        out.write(json.dumps(rec) + "\n"); out.flush()


if __name__ == "__main__":
    if sys.argv[1] == "recon":
        cmd_recon(sys.argv[2:])
    elif sys.argv[1] == "solve":
        over = {}
        args = sys.argv[3:]
        for a in args:
            if "=" in a:
                k, v = a.split("=", 1)
                try:
                    over[k] = json.loads(v)
                except ValueError:
                    over[k] = v
        cmd_solve(sys.argv[2], over)
