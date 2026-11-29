#!/usr/bin/env python3
"""sandbox_server.py — the agent's only door into a task container.

Yours to change, like the rest of src/. evaluation_scripts/run_all.py mounts this file
(src/sandbox_server.py) read-only into every task container and starts it as the container's main
process:

    python3 sandbox_server.py --root /app --port 8000

run_all.py waits for GET /health to answer JSON with "root" (the repository path) before it
hands the task to your agent; keep that working.

The agent (running in a separate container on the same private docker
network) drives the repository through four JSON-over-HTTP calls; nothing else
in the harness can reach the checkout:

    GET  /health                      -> {"ok": true, "root": "/app"}
    POST /exec   {command, timeout_s, cwd?}
                                      -> {"output", "exit_code", "timed_out"}
         sh -c <command> in cwd (default root), stdout+stderr merged, no stdin,
         whole process group killed at timeout_s (capped at MAX_TIMEOUT_S).
    POST /read   {path, cwd?}         -> {"content"}          | 400 {"error"}
    POST /write  {path, content, cwd?}-> {"existed": bool}    | 400 {"error"}
         Relative paths resolve against cwd (default root). File operations
         are confined to the repository root and to /work (e.g. for git
         worktrees); anything else is refused with a readable message.

Routes added by the harness (the four above are unchanged):

    POST /view   {path, cwd?, start?, end?, max_lines?}
                                      -> {"text", "total_lines", "start", "end"}   numbered lines
    POST /edit   {path, cwd?, old?, new, create?}
                                      -> {"ok", "message", "syntax"}
         Exact-match replace of one occurrence (or file creation), written atomically, followed
         by a syntax check of the result (Python, Go, JavaScript, JSON; TypeScript when the
         repository ships the compiler).
    POST /readb  {path, cwd?}         -> {"b64"}                  the file's bytes, undecoded
    POST /batch  {ops: [{route, ...body}]} -> {"results": [...]}   several calls, one round trip

Every request is served on its own thread, so several threads may use one
sandbox concurrently. Requires only the stdlib.
"""

import argparse
import ast
import base64
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_TIMEOUT_S = 900          # longest timeout_s /exec accepts
DEFAULT_TIMEOUT_S = 300
MAX_OUTPUT_BYTES = 1_000_000  # head+tail kept; the agent truncates further
WORK_ROOT = "/work"           # extra allowed area besides the repository (e.g. git worktrees)

ROOT = "/app"                 # set from --root


class PathError(Exception):
    """Model-visible refusal (bad path, missing file, directory)."""


def _log(msg: str):
    print(f"[sandbox] {msg}", file=sys.stderr, flush=True)


def resolve(path: str, cwd: str) -> str:
    """Resolve a model-supplied path relative to cwd; confine it to ROOT or
    WORK_ROOT."""
    if not path:
        raise PathError("empty path")
    candidate = path if os.path.isabs(path) else os.path.join(cwd or ROOT, path)
    real = os.path.realpath(candidate)
    for allowed in (ROOT, WORK_ROOT):
        root = os.path.realpath(allowed)
        if real == root or real.startswith(root + os.sep):
            return real
    raise PathError(
        f"path {path!r} is outside the repository working directory; "
        "all file operations must stay inside it"
    )


class _BoundedCapture(threading.Thread):
    """Drain a pipe as it is produced, keeping only the first and last
    MAX_OUTPUT_BYTES/2 bytes. A command that prints gigabytes (grep -R over
    the whole filesystem, cat of a huge log) must never grow the server's
    memory — in a --memory-limited container that kills the sandbox."""

    def __init__(self, pipe):
        super().__init__(daemon=True)
        self.pipe = pipe
        self.half = MAX_OUTPUT_BYTES // 2
        self.head = bytearray()
        self.tail = bytearray()
        self.total = 0

    def run(self):
        for chunk in iter(lambda: self.pipe.read(65536), b""):
            self.total += len(chunk)
            if len(self.head) < self.half:
                need = self.half - len(self.head)
                self.head += chunk[:need]
                chunk = chunk[need:]
            if chunk:
                self.tail += chunk
                if len(self.tail) > self.half:
                    del self.tail[: len(self.tail) - self.half]
        self.pipe.close()

    def result(self) -> bytes:
        if self.total <= MAX_OUTPUT_BYTES:
            return bytes(self.head + self.tail)
        return (bytes(self.head) + f"\n\n[... sandbox cut {self.total} bytes of output, "
                f"middle elided ...]\n\n".encode() + bytes(self.tail))


def do_exec(command: str, timeout_s, cwd: str, env: dict = None) -> dict:
    try:
        timeout = int(timeout_s) if timeout_s else DEFAULT_TIMEOUT_S
    except (TypeError, ValueError):
        timeout = DEFAULT_TIMEOUT_S
    timeout = max(1, min(timeout, MAX_TIMEOUT_S))
    cwd = cwd or ROOT
    if not os.path.isdir(cwd):
        raise PathError(f"working directory does not exist: {cwd}")
    proc = subprocess.Popen(
        command,
        shell=True,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        start_new_session=True,   # so a timeout can kill the whole group
        env=dict(os.environ, **{str(k): str(v) for k, v in env.items()}) if env else None,
    )
    capture = _BoundedCapture(proc.stdout)
    capture.start()
    timed_out = False
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait()
    capture.join(timeout=10)      # the pipe closes once every writer is dead
    return {
        "output": capture.result().decode("utf-8", errors="replace"),
        "exit_code": proc.returncode,
        "timed_out": timed_out,
    }


def do_read(path: str, cwd: str) -> dict:
    real = resolve(path, cwd)
    if not os.path.isfile(real):
        raise PathError(f"file not found: {path}")
    try:
        with open(real, "r", errors="replace") as f:
            return {"content": f.read()}
    except OSError as e:
        raise PathError(f"could not read {path}: {e}")


def do_read_bytes(path: str, cwd: str) -> dict:
    real = resolve(path, cwd)
    if not os.path.isfile(real):
        raise PathError(f"file not found: {path}")
    with open(real, "rb") as f:
        return {"b64": base64.b64encode(f.read()).decode()}


def do_write(path: str, content: str, cwd: str) -> dict:
    real = resolve(path, cwd)
    if os.path.isdir(real):
        raise PathError(f"{path} is a directory")
    existed = os.path.isfile(real)
    try:
        os.makedirs(os.path.dirname(real), exist_ok=True)
        with open(real, "w") as f:
            f.write(content)
    except OSError as e:
        raise PathError(f"could not write {path}: {e}")
    return {"existed": existed}


def do_view(path: str, cwd: str, start=None, end=None, max_lines=400) -> dict:
    real = resolve(path, cwd)
    if os.path.isdir(real):
        names = sorted(os.listdir(real))[:300]
        return {"text": "\n".join(n + ("/" if os.path.isdir(os.path.join(real, n)) else "") for n in names),
                "total_lines": len(names), "start": 1, "end": len(names), "is_dir": True}
    if not os.path.isfile(real):
        raise PathError(f"file not found: {path}")
    with open(real, "r", errors="replace") as f:
        lines = f.read().split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    total = len(lines)
    a = max(1, int(start or 1))
    b = min(total, int(end) if end else total)
    b = min(b, a + int(max_lines) - 1)
    width = len(str(max(b, 1)))
    def shown(ln: str) -> str:
        return ln if len(ln) <= 600 else ln[:600] + f" [... line cut, {len(ln)} characters in all]"

    text = "\n".join(f"{i:>{width}}  {shown(lines[i - 1])}" for i in range(a, b + 1))
    return {"text": text, "total_lines": total, "start": a, "end": b}


_TS_CHECK = ("const ts=require('typescript');const fs=require('fs');const f=process.argv[1];"
             "const r=ts.transpileModule(fs.readFileSync(f,'utf8'),{reportDiagnostics:true,fileName:f,"
             "compilerOptions:{jsx:'preserve',target:'esnext'}});"
             "const d=(r.diagnostics||[]).slice(0,5).map(x=>{const p=x.file?x.file.getLineAndCharacterOfPosition(x.start):{line:0};"
             "return 'line '+(p.line+1)+': '+ts.flattenDiagnosticMessageText(x.messageText,' ')});"
             "if(d.length){console.log(d.join('\\n'));process.exit(1)}")


def syntax_check(real: str, cwd: str) -> str:
    """'' when the file parses (or cannot be checked here), else a short error text."""
    ext = os.path.splitext(real)[1].lower()
    try:
        if ext == ".py":
            try:
                with open(real, "rb") as f:              # bytes: the parser honours the file's own encoding line
                    ast.parse(f.read())
            except (SyntaxError, ValueError) as e:
                return f"line {getattr(e, 'lineno', '?')}: {getattr(e, 'msg', e)}"
            return ""
        if ext == ".json":
            try:
                with open(real) as f:
                    json.load(f)
            except ValueError as e:
                return str(e)[:200]
            return ""
        if ext == ".go" and shutil.which("gofmt"):
            cmd = ["gofmt", "-e", "-l", real]
        elif ext in (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs") and shutil.which("node"):
            # the TypeScript parser reads JSX and ES modules; `node --check` rejects both in .js files
            cmd = ["node", "-e", _TS_CHECK, real]
        else:
            return ""
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=25)
        out = (r.stdout + r.stderr).strip()
        if r.returncode != 0 and "Cannot find module 'typescript'" not in out:
            return out.replace(real, os.path.basename(real))[:600]
    except (OSError, subprocess.TimeoutExpired):
        pass
    return ""


def _near_miss(text: str, old: str) -> str:
    """Why `old` did not match: point at the closest place in the file."""
    first = next((ln for ln in old.split("\n") if ln.strip()), "")
    lines = text.split("\n")
    hits = [i for i, ln in enumerate(lines) if first.strip() and first.strip() in ln]
    if not hits:
        return "No line of the file contains the first line of `old`. View the file and copy the text exactly."
    i = hits[0]
    width = len(old.split("\n")) + 1
    ctx = "\n".join(f"{j + 1}  {lines[j]}" for j in range(i, min(len(lines), i + width)))
    return (f"The first line of `old` occurs at line {i + 1}, but the following lines differ "
            f"(whitespace or content). The file has there:\n{ctx}")


def do_edit(path: str, cwd: str, old, new: str, create: bool = False) -> dict:
    real = resolve(path, cwd)
    if os.path.isdir(real):
        raise PathError(f"{path} is a directory")
    exists = os.path.isfile(real)
    if create or old in (None, ""):
        if exists and not create:
            raise PathError(f"{path} exists: give `old` (the exact text to replace). To rewrite the whole file, "
                            "write it with the shell (cat > file <<'EOF' ... EOF).")
        content, where = new, "created" if not exists else "overwritten"
    else:
        if not exists:
            raise PathError(f"file not found: {path} (to create it, omit `old`)")
        with open(real, "r", encoding="utf-8", errors="surrogateescape", newline="") as f:
            text = f.read()
        if "\r\n" in text and "\r\n" not in old and "\n" in old:      # the model writes LF; the file is CRLF
            old, new = old.replace("\n", "\r\n"), new.replace("\r\n", "\n").replace("\n", "\r\n")
        n = text.count(old)
        if n == 0:
            return {"ok": False, "message": "`old` was not found in the file. " + _near_miss(text, old), "syntax": ""}
        if n > 1:
            at = []
            pos = -1
            for _ in range(min(n, 6)):
                pos = text.find(old, pos + 1)
                at.append(text.count("\n", 0, pos) + 1)
            return {"ok": False, "message": f"`old` occurs {n} times (lines {at}); add surrounding lines so it is unique.", "syntax": ""}
        pos = text.find(old)
        line = text.count("\n", 0, pos) + 1
        content, where = text[:pos] + new + text[pos + len(old):], f"replaced at line {line}"
    os.makedirs(os.path.dirname(real), exist_ok=True)
    tmp = real + ".a3tmp"
    with open(tmp, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
        f.write(content)
    if exists:
        shutil.copymode(real, tmp)
    os.replace(tmp, real)
    return {"ok": True, "message": where, "syntax": syntax_check(real, cwd)}


def dispatch(route: str, req: dict) -> dict:
    cwd = req.get("cwd") or ROOT
    if route == "/exec":
        if "command" not in req:
            raise PathError("missing required argument: command")
        return do_exec(req["command"], req.get("timeout_s"), cwd, req.get("env"))
    if route == "/read":
        return do_read(req.get("path", ""), cwd)
    if route == "/readb":
        return do_read_bytes(req.get("path", ""), cwd)
    if route == "/write":
        if "content" not in req:
            raise PathError("missing required argument: content")
        return do_write(req.get("path", ""), req["content"], cwd)
    if route == "/view":
        return do_view(req.get("path", ""), cwd, req.get("start"), req.get("end"), req.get("max_lines") or 400)
    if route == "/edit":
        if "new" not in req:
            raise PathError("missing required argument: new")
        return do_edit(req.get("path", ""), cwd, req.get("old"), req["new"], bool(req.get("create")))
    return None


def do_batch(ops) -> dict:
    results = []
    for op in ops if isinstance(ops, list) else []:
        try:
            r = dispatch(op.get("route", ""), op)
            results.append(r if r is not None else {"error": f"unknown route {op.get('route')}"})
        except PathError as e:
            results.append({"error": str(e)})
        except Exception as e:
            results.append({"error": f"{type(e).__name__}: {e}"})
    return {"results": results}


class Handler(BaseHTTPRequestHandler):
    server_version = "cs2680-sandbox/1"

    def log_message(self, fmt, *args):   # one line per request, to stderr
        _log(fmt % args)

    protocol_version = "HTTP/1.1"        # keep-alive: the agent reuses one connection per thread

    def _send(self, code: int, payload: dict):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            return self._send(200, {"ok": True, "root": ROOT})
        self._send(404, {"error": f"unknown route {self.path}"})

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            req = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(req, dict):
                raise ValueError("body must be a JSON object")
        except (ValueError, json.JSONDecodeError) as e:
            return self._send(400, {"error": f"bad request body: {e}"})
        try:
            if self.path == "/batch":
                return self._send(200, do_batch(req.get("ops")))
            out = dispatch(self.path, req)
            if out is None:
                return self._send(404, {"error": f"unknown route {self.path}"})
            return self._send(200, out)
        except PathError as e:
            return self._send(400, {"error": str(e)})
        except Exception as e:  # never die on one bad request
            _log(f"internal error: {type(e).__name__}: {e}")
            return self._send(500, {"error": f"sandbox internal error: {type(e).__name__}: {e}"})


def main() -> int:
    global ROOT
    ap = argparse.ArgumentParser(description="CS2680 A3 sandbox exec server")
    ap.add_argument("--root", required=True, help="repository checkout (e.g. /app)")
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    ROOT = os.path.realpath(args.root)
    if not os.path.isdir(ROOT):
        _log(f"root does not exist: {ROOT}")
        return 2
    os.makedirs(WORK_ROOT, exist_ok=True)
    srv = ThreadingHTTPServer(("0.0.0.0", args.port), Handler)
    srv.daemon_threads = True
    _log(f"serving root={ROOT} on port {args.port}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
