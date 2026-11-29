#!/usr/bin/env python3
"""Per-task ladder timeline of an archived run: which attempt ended how, each grading, cost per attempt.

    python3 scripts/ladder.py runs/<name>
"""
import json
import os
import sys


def main():
    d = sys.argv[1].rstrip("/")
    keys = json.load(open(os.path.join(d, "env.json")))["keys"]
    tot = {}
    for k, key in enumerate(keys):
        p = os.path.join(d, "madsOpt_logs", str(k), "harness.jsonl")
        if not os.path.exists(p):
            print(key, "(no trace)")
            continue
        evs = [json.loads(l) for l in open(p)]
        t0 = evs[0]["t"]
        out, cost = [], {}
        for e in evs:
            t = round(e["t"] - t0)
            kind = e["kind"]
            if kind == "attempt_end":
                out.append(f"{t}:{e['attempt']} {e['status']} {e['steps']}st")
            elif kind == "graded":
                out.append(f"{t}:graded {e['failed']}/{e['total']} ({e['grading_s']:.0f}s,q{e['queued_s']:.0f})")
            elif kind == "expert_start":
                out.append(f"{t}:EXPERT@{e['tree']}")
            elif kind in ("task_error", "grading_error", "done_refused"):
                out.append(f"{t}:{kind} {str(e)[:80]}")
            elif kind == "model":
                cost[e["attempt"]] = cost.get(e["attempt"], 0) + e["usage"].get("cost", 0)
        te = [e for e in evs if e["kind"] == "task_end"]
        for a, c in cost.items():
            tot[a[0]] = tot.get(a[0], 0) + c
        passed = te[0]["passed"] if te else None
        print(f"{key} {'PASS' if passed else 'fail'} ${sum(cost.values()):.3f} "
              f"{ {a: round(c, 3) for a, c in cost.items()} }\n    " + " | ".join(out))
    print("cost by rung (agent-reported, diagnostics only):", {a: round(c, 3) for a, c in tot.items()})


if __name__ == "__main__":
    main()
