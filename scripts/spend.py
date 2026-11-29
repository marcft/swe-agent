#!/usr/bin/env python3
"""Real dollars spent so far on the stand-in API, against DEV_BUDGET_USD.

Sums every request the relay forwarded (.cache/usage/relay_usage.jsonl, the API's own usage
objects, at the provider's real prices including the cache-write premium) and the direct recon
calls logged in notes/recon_api.jsonl. Writes experiments/spend.json.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from score_run import REAL, norm, tokens   # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUDGET = 170.0


def price(model, u):
    m = norm(model)
    if m not in REAL:
        return 0.0
    ui, cw, cr, out = tokens(u)
    ri, rw, rr, ro = REAL[m]
    return (ui * ri + cw * rw + cr * rr + out * ro) / 1e6


def main():
    relay = 0.0
    n = 0
    p = os.path.join(REPO, ".cache", "usage", "relay_usage.jsonl")
    for line in open(p) if os.path.exists(p) else []:
        r = json.loads(line)
        relay += price(r.get("model"), r.get("usage") or {})
        n += 1
    recon = 0.0
    p = os.path.join(REPO, "notes", "recon_api.jsonl")
    for line in open(p) if os.path.exists(p) else []:
        r = json.loads(line)
        m = r.get("model")

        def walk(x):
            nonlocal recon
            if isinstance(x, dict):
                if "output_tokens" in x or "prompt_tokens" in x:
                    recon += price(m, x)
                for v in x.values():
                    walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)
        walk({k: v for k, v in r.items() if k != "model"})
    recon = recon * 1.5 + 0.30        # probes that logged no usage (speed, concurrency): padded, upper bound
    total = relay + recon
    out = {"relay_usd": round(relay, 2), "relay_requests": n, "recon_direct_usd_upper": round(recon, 2),
           "total_usd": round(total, 2), "budget_usd": BUDGET, "used_frac": round(total / BUDGET, 3)}
    json.dump(out, open(os.path.join(REPO, "experiments", "spend.json"), "w"), indent=1)
    print(json.dumps(out))


if __name__ == "__main__":
    main()
