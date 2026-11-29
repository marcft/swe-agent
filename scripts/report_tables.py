#!/usr/bin/env python3
"""Markdown tables for REPORT.md, straight from the scored run archives (runs/*/score.json).

    python3 scripts/report_tables.py summary LABEL=run[+run] ...      # one row per label
    python3 scripts/report_tables.py tasks   LABEL=run[+run] ...      # one row per task, one column per label

A label made of several runs (disk batches) adds solves, dollars and seconds.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from score_run import combine, score_dir   # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POOL = json.load(open(os.path.join(REPO, "dev", "tasks", "all.json")))


def load(spec):
    label, runs = spec.split("=", 1)
    parts = [score_dir(os.path.join(REPO, "runs", r)) for r in runs.split("+")]
    return label, combine(parts)


def main():
    mode, specs = sys.argv[1], [load(s) for s in sys.argv[2:]]
    if mode == "summary":
        print("| Run | Solved | $ / solved | s / solved | Run total $ | Wall s | Gradings | Real $ |")
        print("| --- | --- | --- | --- | --- | --- | --- | --- |")
        for label, s in specs:
            print(f"| {label} | {s['solved']}/{s['n_tasks']} | {s['usd_per_solved']} | {s['s_per_solved']} | "
                  f"{s['course_usd']} | {s['wall_s']:.0f} | {s['gradings']} | {s['real_usd']} |")
    else:
        keys = []
        for _, s in specs:
            for p in s["parts"]:
                for t in p["tasks"]:
                    if t["key"] not in keys:
                        keys.append(t["key"])
        print("| Task | Repository | " + " | ".join(label for label, _ in specs) + " |")
        print("| --- | --- | " + " | ".join("---" for _ in specs) + " |")
        for k in sorted(keys):
            cells = []
            for _, s in specs:
                t = next((t for p in s["parts"] for t in p["tasks"] if t["key"] == k), None)
                cells.append("" if t is None else f"{'pass' if t['solved'] else 'FAIL'} {t['secs']:.0f} s, {t['gradings']} gr")
            print(f"| {k} | {POOL[k]['repo'].split('/')[1]} | " + " | ".join(cells) + " |")


if __name__ == "__main__":
    main()
