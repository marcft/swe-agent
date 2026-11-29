#!/usr/bin/env python3
"""Append one pass to experiments/results.tsv from archived, scored runs.

    python3 scripts/log_result.py --label std_solo_r1 --hypothesis "..." --decision "..." runs/a [runs/b ...]

Several run dirs are one pass over disk batches: solves, dollars and seconds add up.
Per-task outcomes are P (solved) or F, in task-key order, taken from the runner's results.
"""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from score_run import combine, score_dir   # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TSV = os.path.join(REPO, "experiments", "results.tsv")
COLS = ["date", "label", "commit", "set", "transport", "standard_model", "expert_model", "overrides", "hypothesis",
        "solved", "tasks", "usd_per_solved", "s_per_solved", "course_usd", "real_usd", "wall_s", "gradings",
        "expert_share_usd", "per_task", "decision"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--hypothesis", default="")
    ap.add_argument("--decision", default="")
    ap.add_argument("dirs", nargs="+")
    a = ap.parse_args()
    parts = [score_dir(d.rstrip("/")) for d in a.dirs]
    s = combine(parts)
    envs = [json.load(open(os.path.join(d, "env.json"))) for d in a.dirs]
    per_task = " ".join(f"{t['key']}:{'P' if t['solved'] else 'F'}" for p in parts for t in p["tasks"])
    expert = sum(p["by_tier"].get("expert", {}).get("course_usd", 0) for p in parts)
    row = {"date": time.strftime("%Y-%m-%d %H:%M", time.gmtime(envs[0]["started"])), "label": a.label,
           "commit": envs[0]["commit"], "set": "+".join(e["set"] for e in envs),
           "transport": envs[0].get("transport"), "standard_model": envs[0]["models"]["standard"],
           "expert_model": envs[0]["models"]["expert"], "overrides": json.dumps(envs[0]["overrides"], sort_keys=True),
           "hypothesis": a.hypothesis, "solved": s["solved"], "tasks": s["n_tasks"],
           "usd_per_solved": s["usd_per_solved"], "s_per_solved": s["s_per_solved"], "course_usd": s["course_usd"],
           "real_usd": s["real_usd"], "wall_s": s["wall_s"], "gradings": s["gradings"],
           "expert_share_usd": round(expert, 4), "per_task": per_task, "decision": a.decision}
    new = not os.path.exists(TSV)
    with open(TSV, "a") as f:
        if new:
            f.write("\t".join(COLS) + "\n")
        f.write("\t".join(str(row[c]).replace("\t", " ").replace("\n", " ") for c in COLS) + "\n")
    print({k: row[k] for k in ("label", "solved", "tasks", "usd_per_solved", "s_per_solved", "course_usd", "wall_s")})


if __name__ == "__main__":
    main()
