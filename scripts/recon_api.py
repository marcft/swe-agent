#!/usr/bin/env python3
"""API recon: what the stand-in models do, measured, before any design is committed.

    python3 scripts/recon_api.py [probe ...]      # probes: basic tools effort cache speed conc compat

Talks to the API origin directly from the host (RECON_ORIGIN, default https://api.anthropic.com)
with CS2680_API_KEY. Prints one JSON line per measurement and appends them to
notes/recon_api.jsonl. Standard library only. The key is never printed.
"""
import concurrent.futures as cf
import json
import os
import ssl
import sys
import time
import urllib.error
import urllib.request

ORIGIN = os.environ.get("RECON_ORIGIN", "https://api.anthropic.com")
KEY = os.environ["CS2680_API_KEY"]
MODELS = {
    "expert": os.environ.get("CS2680_MODEL_EXPERT", "claude-sonnet-5"),
    "standard": os.environ.get("CS2680_MODEL_STANDARD", "claude-haiku-5-5"),
    "pessimistic": "claude-haiku-4-5",
}
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "notes", "recon_api.jsonl")
CTX = ssl.create_default_context()
for ca in (os.environ.get("SSL_CERT_FILE"), "/root/.ccr/ca-bundle.crt"):
    if ca and os.path.exists(ca):
        CTX.load_verify_locations(ca)

TOOLS = [{
    "name": "read_file", "description": "Read a file from the repository.",
    "input_schema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
}, {
    "name": "bash", "description": "Run a shell command.",
    "input_schema": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]},
}]
FILLER = "\n".join(f"line {i}: the quick brown fox jumps over the lazy dog near module_{i % 37}.py" for i in range(1500))


def emit(rec):
    rec = {"t": time.strftime("%H:%M:%S"), **rec}
    print(json.dumps(rec), flush=True)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "a") as f:
        f.write(json.dumps(rec) + "\n")


def post(path, body, headers=None, stream=False, timeout=300):
    h = {"content-type": "application/json", "x-api-key": KEY, "anthropic-version": "2023-06-01"}
    h.update(headers or {})
    req = urllib.request.Request(ORIGIN + path, data=json.dumps(body).encode(), headers=h, method="POST")
    t0 = time.time()
    try:
        resp = urllib.request.urlopen(req, timeout=timeout, context=CTX)
    except urllib.error.HTTPError as e:
        return {"status": e.code, "error": e.read().decode(errors="replace")[:400], "secs": time.time() - t0,
                "headers": dict(e.headers)}
    if not stream:
        data = json.load(resp)
        return {"status": resp.status, "data": data, "secs": time.time() - t0, "headers": dict(resp.headers)}
    ttft, events, raw = None, [], 0
    for line in resp:
        raw += len(line)
        if line.startswith(b"data: "):
            payload = line[6:].strip()
            if payload == b"[DONE]":
                continue
            ev = json.loads(payload)
            if ttft is None and ev.get("type") not in ("message_start", "ping"):
                ttft = time.time() - t0
            events.append((time.time() - t0, ev))
    return {"status": resp.status, "events": events, "secs": time.time() - t0, "ttft": ttft,
            "headers": dict(resp.headers)}


def usage_of(r):
    u = (r.get("data") or {}).get("usage") or {}
    return {k: u.get(k) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens",
                                  "output_tokens") if k in u}


def blocks(r):
    return [(b["type"], b.get("name") or len(b.get("text", "") or b.get("thinking", "") or ""))
            for b in (r.get("data") or {}).get("content", [])]


def msg(model, text, **kw):
    body = {"model": model, "max_tokens": kw.pop("max_tokens", 2000), "messages": [{"role": "user", "content": text}]}
    body.update(kw)
    return body


def probe_basic():
    for tier, m in MODELS.items():
        r = post("/v1/messages", msg(m, "Reply with the single word: ok"))
        emit({"probe": "basic", "tier": tier, "model": m, "status": r["status"], "secs": round(r["secs"], 2),
              "served_model": (r.get("data") or {}).get("model"), "usage": usage_of(r), "blocks": blocks(r),
              "err": r.get("error"),
              "ratelimit": {k: v for k, v in r["headers"].items() if "ratelimit" in k.lower() and "reset" not in k.lower()}})
    r = post("/v1/messages", msg(MODELS["expert"], "Reply with the single word: ok"), headers={"anthropic-version": "2026-10-21"})
    emit({"probe": "basic", "variant": "anthropic-version 2026-10-21", "status": r["status"], "err": r.get("error")})


def probe_tools():
    q = ("Read the three files a.py, b.py and c.py (they are independent) so that you can compare them. "
         "Use the tools; request everything you need now.")
    for tier, m in MODELS.items():
        r = post("/v1/messages", msg(m, q, tools=TOOLS))
        n = sum(1 for b in blocks(r) if b[0] == "tool_use")
        emit({"probe": "tools", "tier": tier, "model": m, "status": r["status"], "secs": round(r["secs"], 2),
              "parallel_calls": n, "blocks": blocks(r), "stop": (r.get("data") or {}).get("stop_reason"),
              "usage": usage_of(r), "err": r.get("error")})


def probe_effort():
    q = ("A Go package has func Parse(s string) (int, error) that returns 0 for the input \"-0\" but the tests "
         "expect an error for any input with a leading minus followed only by zeros. Which tool call do you make "
         "first? Make it.")
    variants = [("default", {}), ("low", {"output_config": {"effort": "low"}}),
                ("medium", {"output_config": {"effort": "medium"}}), ("high", {"output_config": {"effort": "high"}}),
                ("disabled", {"thinking": {"type": "disabled"}}),
                ("disabled+low", {"thinking": {"type": "disabled"}, "output_config": {"effort": "low"}}),
                ("adaptive+summarized", {"thinking": {"type": "adaptive", "display": "summarized"}})]
    for tier, m in MODELS.items():
        for name, kw in variants:
            r = post("/v1/messages", msg(m, q, tools=TOOLS, **kw))
            emit({"probe": "effort", "tier": tier, "model": m, "variant": name, "status": r["status"],
                  "secs": round(r["secs"], 2), "usage": usage_of(r), "blocks": blocks(r),
                  "err": (r.get("error") or "")[:200] or None})


def probe_cache():
    """Does caching hit, with which marker, and what is the smallest cacheable prefix?"""
    for tier, m in MODELS.items():
        for label, size in (("~1.2k tok", 60), ("~3k tok", 150), ("~6k tok", 300), ("~30k tok", 1500)):
            salt = f"{time.time()}-{tier}-{size}"
            sys_text = f"Reference notes {salt}.\n" + "\n".join(FILLER.split("\n")[:size])
            for mode in ("auto", "explicit"):
                kw = {"system": [{"type": "text", "text": sys_text + mode}]}
                if mode == "auto":
                    kw["cache_control"] = {"type": "ephemeral"}
                else:
                    kw["system"][0]["cache_control"] = {"type": "ephemeral"}
                us = []
                for _ in range(2):
                    r = post("/v1/messages", msg(m, "Reply: ok", max_tokens=200, **kw))
                    us.append(usage_of(r) if r["status"] == 200 else r.get("error"))
                emit({"probe": "cache", "tier": tier, "model": m, "size": label, "mode": mode, "first": us[0], "second": us[1]})
    # an agent-shaped conversation: does the growing tail hit with automatic caching?
    for tier, m in MODELS.items():
        salt = f"conv-{time.time()}"
        messages = [{"role": "user", "content": f"{salt}\n{FILLER[:20000]}\nUse read_file on a.py."}]
        seq = []
        for step in range(3):
            r = post("/v1/messages", {"model": m, "max_tokens": 1000, "tools": TOOLS, "messages": messages,
                                      "cache_control": {"type": "ephemeral"}})
            if r["status"] != 200:
                seq.append(r.get("error")); break
            seq.append(usage_of(r))
            content = r["data"]["content"]
            messages.append({"role": "assistant", "content": content})
            results = [{"type": "tool_result", "tool_use_id": b["id"], "content": FILLER[:4000] + f" step {step}"}
                       for b in content if b["type"] == "tool_use"]
            if not results:
                break
            results.append({"type": "text", "text": f"Now read file_{step}.py too."})
            messages.append({"role": "user", "content": results})
        emit({"probe": "cache_conversation", "tier": tier, "model": m, "steps": seq})


def probe_speed():
    q = "Write a Python function that parses RFC 3339 timestamps without using any library, then explain it. About 600 words."
    for tier, m in MODELS.items():
        for name, kw in (("default", {}), ("low", {"output_config": {"effort": "low"}})):
            if tier == "pessimistic" and name == "low":
                continue
            r = post("/v1/messages", msg(m, q, max_tokens=3000, stream=True, **kw), stream=True)
            if r["status"] != 200:
                emit({"probe": "speed", "tier": tier, "variant": name, "err": r.get("error")}); continue
            out = [ev for _, ev in r["events"] if ev.get("type") == "message_delta"]
            start = [ev for _, ev in r["events"] if ev.get("type") == "message_start"]
            otok = out[-1]["usage"]["output_tokens"] if out else None
            first_delta = next((t for t, ev in r["events"] if ev.get("type") == "content_block_delta"), None)
            emit({"probe": "speed", "tier": tier, "model": m, "variant": name, "secs": round(r["secs"], 2),
                  "ttft": round(r["ttft"] or 0, 2), "first_delta": round(first_delta or 0, 2), "output_tokens": otok,
                  "tok_per_s": round(otok / max(r["secs"] - (first_delta or 0), 0.01), 1) if otok else None,
                  "tok_per_s_overall": round(otok / r["secs"], 1) if otok else None,
                  "input": (start[0]["message"]["usage"] if start else None)})


def probe_conc():
    q = "List five prime numbers and say one sentence about each."
    for tier, m in MODELS.items():
        if tier == "pessimistic":
            continue
        for n in (5, 10, 16):
            t0 = time.time()
            with cf.ThreadPoolExecutor(n) as ex:
                rs = list(ex.map(lambda _: post("/v1/messages", msg(m, q, max_tokens=400)), range(n)))
            sts = [r["status"] for r in rs]
            h = rs[-1]["headers"]
            emit({"probe": "conc", "tier": tier, "model": m, "n": n, "statuses": {s: sts.count(s) for s in set(sts)},
                  "wall": round(time.time() - t0, 2), "max_secs": round(max(r["secs"] for r in rs), 2),
                  "min_secs": round(min(r["secs"] for r in rs), 2),
                  "limits": {k: v for k, v in h.items() if "ratelimit" in k.lower() and ("limit" in k.lower().split("ratelimit")[1])},
                  "retry_after": h.get("retry-after")})


def probe_compat():
    """The OpenAI-compatible endpoint the course grader would call."""
    oa_tools = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                 "parameters": t["input_schema"]}} for t in TOOLS]
    auth = {"authorization": f"Bearer {KEY}"}
    for tier, m in MODELS.items():
        body = {"model": m, "max_tokens": 1000, "tools": oa_tools,
                "messages": [{"role": "system", "content": FILLER[:30000]},
                             {"role": "user", "content": "Read a.py, b.py and c.py with the tools, all at once."}]}
        us = []
        for _ in range(2):
            r = post("/v1/chat/completions", body, headers=auth)
            d = r.get("data") or {}
            ch = (d.get("choices") or [{}])[0].get("message", {})
            us.append({"status": r["status"], "secs": round(r["secs"], 2), "usage": d.get("usage"),
                       "tool_calls": len(ch.get("tool_calls") or []), "err": r.get("error")})
        emit({"probe": "compat", "tier": tier, "model": m, "calls": us})
        r = post("/v1/chat/completions", dict(body, stream=True, stream_options={"include_usage": True}), headers=auth, stream=True)
        last = r["events"][-1][1] if r.get("events") else None
        emit({"probe": "compat_stream", "tier": tier, "status": r["status"], "n_events": len(r.get("events") or []),
              "final_usage": (last or {}).get("usage"), "err": r.get("error")})
        for name, extra in (("reasoning_effort", {"reasoning_effort": "low"}), ("temperature0", {"temperature": 0}),
                            ("tool_choice_required", {"tool_choice": "required"})):
            r = post("/v1/chat/completions", dict(body, **extra), headers=auth)
            emit({"probe": "compat_param", "tier": tier, "param": name, "status": r["status"],
                  "usage": (r.get("data") or {}).get("usage"), "err": (r.get("error") or "")[:200] or None})


if __name__ == "__main__":
    probes = sys.argv[1:] or ["basic", "tools", "effort", "cache", "speed", "conc", "compat"]
    for p in probes:
        globals()[f"probe_{p}"]()
