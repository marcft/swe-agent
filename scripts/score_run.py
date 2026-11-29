#!/usr/bin/env python3
"""Score one archived run from the runner's own files and the relay's usage log.

    python3 scripts/score_run.py runs/<name> [more run dirs ...]     # several dirs = one combined pass

Nothing here reads what the agent reports about itself:
  solved   pro_eval/eval_results.json           (written by run_all.py after grading)
  seconds  run_logs/task_times.tsv              (first task opened -> last task done, per run dir)
  dollars  usage.jsonl                          (the API's `usage` per request, logged by the relay)
Dollars are priced twice: with the course's price table (what a leaderboard run would be charged
for the same tokens) and with the stand-in provider's real prices (the actual bill).
A combined pass over several run dirs (disk batches) adds solves, dollars and seconds.
"""
import json
import os
import sys

# course table, $ per 1M tokens: (input, cached input, output)
COURSE = {"expert": (2.00, 0.10, 10.00), "standard": (0.08, 0.004, 0.28), "starter": (0.01, 0.0005, 0.04)}
# stand-in real prices: (input, cache write 5m, cache read, output)
REAL = {"claude-sonnet-5": (2.00, 2.50, 0.20, 10.00), "claude-haiku-5-5": (0.10, 0.125, 0.01, 0.50),
        "claude-haiku-4-5": (1.00, 1.25, 0.10, 5.00), "claude-sonnet-5-5": (2.00, 2.50, 0.10, 10.00)}
ORDER = ("expert", "standard", "starter")


def norm(model):
    model = model or ""
    for m in REAL:
        if model.startswith(m) and not model[len(m):len(m) + 2].startswith("-5"):
            return m
    return model


def tokens(u):
    """(uncached input, cache write, cache read, output) from a native or chat-completions usage."""
    if "prompt_tokens" in u:
        cached = ((u.get("prompt_tokens_details") or {}).get("cached_tokens")) or 0
        return (u.get("prompt_tokens", 0) or 0) - cached, 0, cached, u.get("completion_tokens", 0) or 0
    return (u.get("input_tokens", 0) or 0, u.get("cache_creation_input_tokens", 0) or 0,
            u.get("cache_read_input_tokens", 0) or 0, u.get("output_tokens", 0) or 0)


def score_dir(d):
    env = json.load(open(os.path.join(d, "env.json")))
    tier_of = {}
    for tier in reversed(ORDER):            # a model id shared by two tiers is priced at the dearer tier
        tier_of[norm(env["models"][tier])] = tier
    res = json.load(open(os.path.join(d, "pro_eval", "eval_results.json")))
    times = {}
    for line in open(os.path.join(d, "run_logs", "task_times.tsv")):
        k, _iid, t0, t1 = line.split("\t")
        times[int(k)] = (float(t0), float(t1))
    evals = {}
    p = os.path.join(d, "run_logs", "evaluations.tsv")
    for line in open(p) if os.path.exists(p) else []:
        k, _iid, attempt, ok, failed, total, secs = line.rstrip("\n").split("\t")
        evals.setdefault(int(k), []).append({"attempt": int(attempt), "resolved": int(ok), "failed": int(failed),
                                             "total": int(total), "secs": int(secs)})
    keys = list(res)
    wall = (max(t[1] for t in times.values()) - min(t[0] for t in times.values())) if times else 0.0
    course = real = 0.0
    by_tier = {}
    n_req = n_err = 0
    for line in open(os.path.join(d, "usage.jsonl")):
        r = json.loads(line)
        n_req += 1
        if r.get("status") != 200:
            n_err += 1
        m = norm(r.get("model"))
        ui, cw, cr, out = tokens(r.get("usage") or {})
        tier = tier_of.get(m)
        if tier is None:
            if ui or cw or cr or out:
                raise SystemExit(f"usage for a model outside the tier map: {r.get('model')!r}")
            continue
        pi, pc, po = COURSE[tier]
        c = ((ui + cw) * pi + cr * pc + out * po) / 1e6
        ri, rw, rr, ro = REAL[m]
        real += (ui * ri + cw * rw + cr * rr + out * ro) / 1e6
        course += c
        t = by_tier.setdefault(tier, {"requests": 0, "input": 0, "cache_read": 0, "output": 0, "course_usd": 0.0})
        t["requests"] += 1; t["input"] += ui + cw; t["cache_read"] += cr; t["output"] += out; t["course_usd"] += c
    tasks = []
    for k, key in enumerate(keys):
        ev = evals.get(k, [])
        tasks.append({"key": key, "solved": bool(res[key]),
                      "secs": round(times[k][1] - times[k][0], 1) if k in times else None,
                      "opened": k in times, "gradings": len(ev),
                      "counts": [f"{e['failed']}/{e['total']}" for e in ev],
                      "grading_secs": [e["secs"] for e in ev]})
    for t in by_tier.values():
        t["course_usd"] = round(t["course_usd"], 4)
    return {"dir": d, "n_tasks": len(keys), "solved": sum(res.values()), "wall_s": round(wall, 1),
            "course_usd": round(course, 4), "real_usd": round(real, 4), "requests": n_req, "request_errors": n_err,
            "by_tier": by_tier, "tasks": tasks, "transport": env.get("transport"), "models": env["models"],
            "machine": env.get("machine"), "commit": env.get("commit"), "overrides": env.get("overrides")}


def combine(parts):
    solved = sum(p["solved"] for p in parts)
    course = sum(p["course_usd"] for p in parts)
    wall = sum(p["wall_s"] for p in parts)
    out = {"n_tasks": sum(p["n_tasks"] for p in parts), "solved": solved,
           "course_usd": round(course, 4), "real_usd": round(sum(p["real_usd"] for p in parts), 4),
           "wall_s": round(wall, 1),
           "usd_per_solved": round(course / solved, 4) if solved else None,
           "s_per_solved": round(wall / solved, 1) if solved else None,
           "unopened": sum(1 for p in parts for t in p["tasks"] if not t["opened"]),
           "gradings": sum(t["gradings"] for p in parts for t in p["tasks"]),
           "parts": parts}
    return out


if __name__ == "__main__":
    dirs = [a.rstrip("/") for a in sys.argv[1:]]
    s = combine([score_dir(d) for d in dirs])
    if len(dirs) == 1:
        json.dump(s, open(os.path.join(dirs[0], "score.json"), "w"), indent=1)
    print(f"solved {s['solved']}/{s['n_tasks']}  ${s['usd_per_solved']}/solved  {s['s_per_solved']} s/solved  "
          f"(run: ${s['course_usd']} course, ${s['real_usd']} real, {s['wall_s']} s, {s['gradings']} gradings, "
          f"{s['unopened']} unopened)")
    for p in s["parts"]:
        for t in p["tasks"]:
            print(f"  {t['key']}  {'PASS' if t['solved'] else 'fail'}  {t['secs']}s  gradings {t['counts']} {t['grading_secs']}")
