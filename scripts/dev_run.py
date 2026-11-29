#!/usr/bin/env python3
"""Run the unmodified course runner on one task set in the dev tree, then archive and score it.

    source scripts/env.sh
    python3 scripts/dev_run.py --set smoke --name smoke_v1 [-o key=value ...] [--limit N]

  --set      a set from experiments/split.json (smoke, tuning_main, tuning_heavy, heldout, ...)
  -o k=v     harness overrides for this run only, passed to the agent as CS2680_HARNESS_OVERRIDES
             (JSON object; see src/config.py). The frozen harness is run with none.
  Limits are the leaderboard's, scaled by task count: 4 h and $10 for 26 tasks.

Archive: runs/<name>/ (gitignored: it holds grader output) with score.json; the three metrics and
per-task outcomes are appended to experiments/results.tsv by scripts/log_result.py.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEV = os.path.join(REPO, "dev", "starter_code")
SRC = os.path.join(REPO, "assignment3", "starter_code", "src")
OUTPUTS = ("run_all_results.md", "pro_eval", "madsOpt_logs", "run_logs", "predictions.json")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("-o", action="append", default=[])
    ap.add_argument("--limit", type=int, default=-1)
    a = ap.parse_args()
    for v in ("CS2680_API_KEY", "A3_API_UPSTREAM", "RELAY_USAGE_LOG", "CS2680_MODEL_EXPERT"):
        if not os.environ.get(v):
            sys.exit(f"{v} is not set: source scripts/env.sh first")
    out = os.path.join(REPO, "runs", a.name)
    if os.path.exists(out):
        sys.exit(f"{out} exists")
    split = json.load(open(os.path.join(REPO, "experiments", "split.json")))
    pool = json.load(open(os.path.join(REPO, "dev", "tasks", "all.json")))
    keys = split[a.set] if a.limit < 0 else split[a.set][:a.limit]
    json.dump({k: pool[k] for k in keys}, open(os.path.join(DEV, "evaluation_scripts", "agent_task_input.json"), "w"))
    shutil.rmtree(os.path.join(DEV, "src"), ignore_errors=True)
    shutil.copytree(SRC, os.path.join(DEV, "src"), ignore=shutil.ignore_patterns("__pycache__"))
    for p in os.listdir(DEV):                       # leftovers of an interrupted run
        if p in OUTPUTS or p.startswith("model_patch_"):
            q = os.path.join(DEV, p)
            shutil.rmtree(q) if os.path.isdir(q) else os.remove(q)
    overrides = {}
    for kv in a.o:
        k, v = kv.split("=", 1)
        try:
            overrides[k] = json.loads(v)
        except ValueError:
            overrides[k] = v
    n = len(keys)
    env = dict(os.environ)
    env["A3_RUN_LIMIT_S"] = str(int(4 * 3600 * n / 26))
    limits = {"run_budget_usd": round(10.0 * n / 26, 3), "run_limit_s": int(4 * 3600 * n / 26)}
    env["CS2680_HARNESS_OVERRIDES"] = json.dumps({**limits, **overrides})
    commit = subprocess.run(["git", "-C", REPO, "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "-C", REPO, "status", "--porcelain", "assignment3"], capture_output=True, text=True).stdout.strip())
    offset = os.path.getsize(os.environ["RELAY_USAGE_LOG"]) if os.path.exists(os.environ["RELAY_USAGE_LOG"]) else 0
    t0 = time.time()
    rc = subprocess.run([sys.executable, "evaluation_scripts/run_all.py"], cwd=DEV, env=env).returncode
    os.makedirs(out)
    for p in os.listdir(DEV):
        if p in OUTPUTS or p.startswith("model_patch_"):
            shutil.move(os.path.join(DEV, p), os.path.join(out, p))
    trace = os.path.join(DEV, ".tasks", "trace", "madsOpt_logs")     # present if the agent was cut off
    if os.path.isdir(trace) and not os.path.isdir(os.path.join(out, "madsOpt_logs", "0")):
        shutil.copytree(trace, os.path.join(out, "madsOpt_logs"), dirs_exist_ok=True)
    session = open(os.path.join(out, "run_logs", "session_id")).read().strip()
    with open(os.environ["RELAY_USAGE_LOG"]) as f, open(os.path.join(out, "usage.jsonl"), "w") as g:
        f.seek(offset)
        for line in f:
            if json.loads(line).get("session") == session:
                g.write(line)
    transport = overrides.get("transport", "auto")
    try:                                              # what the harness actually used, from its own start-up line
        import re
        m = re.search(r"\[harness\] \S+ transport=(\w+)", open(os.path.join(out, "run_logs", "agent.log")).read())
        transport = m.group(1) if m else transport
    except OSError:
        pass
    json.dump({"name": a.name, "set": a.set, "keys": keys, "overrides": overrides, "limits": limits,
               "commit": commit + ("+dirty" if dirty else ""), "rc": rc, "started": t0, "ended": time.time(),
               "transport": transport,
               "models": {t: os.environ.get(f"CS2680_MODEL_{t.upper()}") for t in ("expert", "standard", "starter")},
               "machine": f"{os.cpu_count()} CPUs, Claude Code cloud session"},
              open(os.path.join(out, "env.json"), "w"), indent=1)
    if os.path.exists(os.path.join(out, "pro_eval", "eval_results.json")):
        subprocess.run([sys.executable, os.path.join(REPO, "scripts", "score_run.py"), out])
    return rc


if __name__ == "__main__":
    sys.exit(main())
