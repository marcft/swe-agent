#!/usr/bin/env python3
"""Read a harness trace (madsOpt_logs/<k>/harness.jsonl): a timeline per step, or a summary.

    python3 scripts/trace.py <harness.jsonl> [--full]
"""
import json
import sys


def main():
    path, full = sys.argv[1], "--full" in sys.argv
    evs = [json.loads(l) for l in open(path)]
    t0 = evs[0]["t"]
    model_s = tool_s = 0.0
    cost = 0.0
    for e in evs:
        dt = f"{e['t'] - t0:6.0f}s"
        k = e["kind"]
        if k == "model":
            model_s += e["secs"]; cost += e["usage"].get("cost", 0)
            u = e["usage"]
            calls = "; ".join(f"{c['name']} {c['args'][:150 if not full else 2000]}" for c in e["calls"])
            print(f"{dt} [{e['attempt']} #{e['step']}] model {e['secs']}s in={u['input']} cached={u['cached']} out={u['output']} | {e['text'][:200 if not full else 3000]!r} | {calls}")
        elif k == "tool":
            tool_s += e["secs"]
            print(f"{dt}    tool {e['name']} {e['secs']}s {'ERR ' if e['error'] else ''}{e['result'][:160 if not full else 4000]!r}")
        elif k == "task_start":
            print(f"{dt} task_start lang={e['lang']} pack={e['pack_chars']} chars in {e['pack_secs']}s")
            if full:
                print(e["pack"])
        else:
            rest = {a: b for a, b in e.items() if a not in ("t", "kind", "brief")}
            print(f"{dt} {k} {json.dumps(rest)[:400 if not full else 6000]}")
    print(f"TOTAL model {model_s:.0f}s tools {tool_s:.0f}s cost ${cost:.4f} wall {evs[-1]['t'] - t0:.0f}s")


if __name__ == "__main__":
    main()
