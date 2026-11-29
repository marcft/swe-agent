#!/usr/bin/env python3
"""Plain-HTTP relay to one HTTPS API origin.

Why it exists: in a Claude Code cloud session, HTTPS leaving a nested Docker
container is re-terminated by the session's proxy, so the course runner's
egress proxy (which verifies certificates with the default trust store) cannot
reach an https upstream. The runner accepts a plain-http upstream origin, so
this relay listens on the host, where the session's CA bundle and proxy
settings are available, and forwards /v1/... requests to the real API.

    RELAY_UPSTREAM  origin to forward to      (default https://api.anthropic.com)
    RELAY_BIND      address to listen on      (default 0.0.0.0)
    RELAY_PORT      port to listen on         (default 8787)
    RELAY_CA        extra CA bundle to trust  (default /root/.ccr/ca-bundle.crt)
    RELAY_USAGE_LOG JSONL file that gets one record per forwarded request: time, session id,
                    model, status, seconds and the API's own `usage` object. This is what
                    scripts/score_run.py prices, so cost never depends on what the agent reports.

It adds no credentials: whatever Authorization / x-api-key header the caller
sends is passed through unchanged. Prompts, replies and keys are never logged: only one line
per request (method, path, status, seconds) and the usage record. Only paths under /v1/ are
forwarded.
Development tooling only: it is not part of the harness and must stay out of src/.
Standard library only.
"""

import http.client
import http.server
import json
import os
import threading
import ssl
import sys
import time
import urllib.parse
import zlib
import urllib.request

UPSTREAM = urllib.parse.urlsplit(os.environ.get("RELAY_UPSTREAM", "https://api.anthropic.com"))
BIND = os.environ.get("RELAY_BIND", "0.0.0.0")
PORT = int(os.environ.get("RELAY_PORT", "8787"))
CA = os.environ.get("RELAY_CA", "/root/.ccr/ca-bundle.crt")
USAGE_LOG = os.environ.get("RELAY_USAGE_LOG", "")
TIMEOUT_S = 900
_LOCK = threading.Lock()


class UsageSniffer:
    """Pulls the `model` and `usage` out of a response as it streams past (JSON or SSE)."""

    def __init__(self, sse: bool, encoding: str = ""):
        self.sse, self.buf, self.usage, self.model = sse, b"", {}, None
        # the body is relayed as it comes; only this copy is inflated for reading
        self.inflate = zlib.decompressobj(16 + zlib.MAX_WBITS) if "gzip" in encoding else (
            zlib.decompressobj() if "deflate" in encoding else None)

    def feed(self, chunk: bytes):
        if self.inflate is not None:
            try:
                chunk = self.inflate.decompress(chunk)
            except zlib.error:
                return
        self.buf += chunk
        if not self.sse:
            return
        *lines, self.buf = self.buf.split(b"\n")
        for line in lines:
            if line.startswith(b"data:"):
                self._event(line[5:].strip())

    def _event(self, payload: bytes):
        if not payload or payload == b"[DONE]":
            return
        try:
            ev = json.loads(payload)
        except ValueError:
            return
        msg = ev.get("message") if isinstance(ev.get("message"), dict) else ev
        self.model = msg.get("model") or self.model
        for u in (msg.get("usage"), ev.get("usage")):
            if isinstance(u, dict):
                self.usage.update({k: v for k, v in u.items() if v is not None})

    def finish(self):
        if not self.sse and self.buf:
            try:
                d = json.loads(self.buf)
                self.model, self.usage = d.get("model"), d.get("usage") or {}
            except ValueError:
                pass
        return self.model, self.usage


def _record(rec: dict):
    if USAGE_LOG:
        with _LOCK, open(USAGE_LOG, "a") as f:
            f.write(json.dumps(rec) + "\n")
HOP = {"connection", "keep-alive", "proxy-connection", "proxy-authorization", "proxy-authenticate",
       "te", "trailer", "transfer-encoding", "upgrade", "host", "content-length", "expect"}

if UPSTREAM.scheme != "https" or not UPSTREAM.hostname or UPSTREAM.path not in ("", "/"):
    sys.exit(f"RELAY_UPSTREAM must be an https origin with no path, got {UPSTREAM.geturl()!r}")

SSL_CTX = ssl.create_default_context()
if os.path.exists(CA):
    SSL_CTX.load_verify_locations(CA)


def _log(msg: str):
    print(f"[relay] {time.strftime('%H:%M:%S')} {msg}", file=sys.stderr, flush=True)


def _connect() -> http.client.HTTPSConnection:
    host, port = UPSTREAM.hostname, UPSTREAM.port or 443
    proxy = urllib.request.getproxies().get("https")
    if proxy and not urllib.request.proxy_bypass(host):
        p = urllib.parse.urlsplit(proxy)
        conn = http.client.HTTPSConnection(p.hostname, p.port, timeout=TIMEOUT_S, context=SSL_CTX)
        conn.set_tunnel(host, port)
        return conn
    return http.client.HTTPSConnection(host, port, timeout=TIMEOUT_S, context=SSL_CTX)


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "a3-relay"
    sys_version = ""

    def log_message(self, fmt, *args):   # one line per request is written by _forward
        pass

    def _forward(self):
        t0 = time.time()
        if not self.path.startswith("/v1/"):
            self.send_error(403, "only /v1/ paths are forwarded")
            return
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
        # A client that accepts compression gets gzip (which the usage log can read) and nothing else;
        # a client that asked for none (`identity`, or no header) is left alone.
        headers = {k: ("gzip" if k.lower() == "accept-encoding" and "gzip" in v.lower() else v) for k, v in headers.items()}
        try:
            conn = _connect()
            conn.request(self.command, self.path, body=body, headers=headers)
            resp = conn.getresponse()
        except (OSError, http.client.HTTPException) as e:
            _log(f"{self.command} {self.path.split('?')[0]} upstream failed: {type(e).__name__}: {e}")
            self.send_error(502, "upstream unreachable")
            return
        sniff = UsageSniffer("event-stream" in (resp.getheader("Content-Type") or ""),
                             (resp.getheader("Content-Encoding") or "").lower())
        try:
            self.send_response(resp.status, resp.reason)
            for k, v in resp.getheaders():
                if k.lower() not in HOP:
                    self.send_header(k, v)
            self.send_header("Connection", "close")
            self.end_headers()
            while True:                      # pass bytes through as they arrive (streamed replies work)
                chunk = resp.read1(65536)
                if not chunk:
                    break
                sniff.feed(chunk)
                self.wfile.write(chunk)
                self.wfile.flush()
        except OSError:
            pass                             # the caller went away mid-response
        finally:
            conn.close()
        model, usage = sniff.finish()
        req_model = None
        try:
            req_model = json.loads(body or b"{}").get("model")
        except (ValueError, AttributeError):
            pass
        _record({"t": round(t0, 3), "secs": round(time.time() - t0, 3), "path": self.path.split("?")[0],
                 "session": self.headers.get("X-Session-Id"), "status": resp.status,
                 "model": model or req_model, "request_model": req_model, "usage": usage})
        _log(f"{self.command} {self.path.split('?')[0]} {resp.status} {time.time() - t0:.1f}s")

    do_GET = do_POST = do_DELETE = _forward


if __name__ == "__main__":
    server = http.server.ThreadingHTTPServer((BIND, PORT), Handler)
    server.daemon_threads = True
    _log(f"listening on {BIND}:{PORT}; forwarding /v1/... to {UPSTREAM.geturl()}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
