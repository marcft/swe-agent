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

It adds no credentials: whatever Authorization / x-api-key header the caller
sends is passed through unchanged, and nothing is logged except one line per
request (method, path, status, seconds). Only paths under /v1/ are forwarded.
Development tooling only: it is not part of the harness and must stay out of src/.
Standard library only.
"""

import http.client
import http.server
import os
import ssl
import sys
import time
import urllib.parse
import urllib.request

UPSTREAM = urllib.parse.urlsplit(os.environ.get("RELAY_UPSTREAM", "https://api.anthropic.com"))
BIND = os.environ.get("RELAY_BIND", "0.0.0.0")
PORT = int(os.environ.get("RELAY_PORT", "8787"))
CA = os.environ.get("RELAY_CA", "/root/.ccr/ca-bundle.crt")
TIMEOUT_S = 900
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
        try:
            conn = _connect()
            conn.request(self.command, self.path, body=body, headers=headers)
            resp = conn.getresponse()
        except (OSError, http.client.HTTPException) as e:
            _log(f"{self.command} {self.path.split('?')[0]} upstream failed: {type(e).__name__}: {e}")
            self.send_error(502, "upstream unreachable")
            return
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
                self.wfile.write(chunk)
                self.wfile.flush()
        except OSError:
            pass                             # the caller went away mid-response
        finally:
            conn.close()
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
