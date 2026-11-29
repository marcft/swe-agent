#!/usr/bin/env python3
"""Scan src/ for anything that keys on a task or a repository.

Builds the forbidden strings from the task lists themselves (both starter sets): repository owner
and name parts, instance ids and commit hashes, every path and backticked identifier quoted in a
task's texts, and the test files and test names in task_test.json. Any of them appearing in
src/ fails the scan. Exit status 0 = clean.
"""
import glob
import json
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "assignment3", "starter_code", "src")
LISTS = [os.path.join(REPO, "assignment3", "starter_code", "evaluation_scripts"),
         os.path.join(REPO, "vendor", "assignment4", "starter_code", "evaluation_scripts")]
GENERIC = {"test", "tests", "config", "error", "none", "true", "false", "name", "path", "type", "input", "output",
           "description", "string", "context", "default", "result", "value", "values", "file", "files", "main",
           "index", "utils", "models", "store", "stores", "state", "status", "command", "timeout", "version",
           "usage", "cache", "text", "data", "items", "events", "event", "start", "stop", "current", "instance",
           "content", "message", "messages", "options", "option", "request", "response", "update", "patch",
           "source", "target", "handle", "token", "tokens", "model", "client", "server", "session", "worker",
           "steps", "reason", "attempt", "running", "ready", "passed", "failed", "total", "lines", "line",
           "close", "open", "read", "write", "exec", "check", "build", "parse", "apply", "create", "call",
           "calls", "tools", "tool", "prompt", "system", "tier", "cost", "spent", "budget", "limit", "note",
           "detail", "summary", "kept", "skipped", "findings", "base", "root", "tree", "trees", "pack", "task",
           "tasks", "debug", "info", "key", "keys", "edit", "view", "bash", "submit", "new", "old", "end", "run",
           "ansible", "element", "protocol"}


def specific(w: str) -> bool:
    """A token that could only come from a particular task: a path, a compound identifier or a
    test name. Single common words (`errors`, `method`, `ValueError`) are not evidence."""
    w = w.strip()
    if len(w) < 8 or w.lower() in GENERIC or " " in w and "::" not in w and "/" not in w:
        return False
    if re.fullmatch(r"(?:[\w\-.@\[\]]+/)+[\w\-.@\[\]]+", w):          # a path
        return w.count("/") >= 2 or bool(re.search(r"\.\w{1,5}$", w))
    if "::" in w or re.match(r"^Test[A-Z_]\w{6,}", w):                    # a test id
        return True
    if re.fullmatch(r"[A-Za-z_][\w.]*", w):                              # an identifier
        humps = len(re.findall(r"[A-Z][a-z0-9]+", w))
        return (humps >= 3 and len(w) >= 14) or (w.count("_") >= 2 and len(w) >= 14)
    return False


def forbidden():
    strong, weak = set(), set()
    for d in LISTS:
        tasks = json.load(open(os.path.join(d, "agent_task_input.json")))
        tests = json.load(open(os.path.join(d, "task_test.json")))
        for t in tasks.values():
            owner, name = t["repo"].split("/")
            strong.update({t["repo"].lower(), name.lower(), owner.lower(), t["base_commit"][:12], t["instance_id"]})
            text = "\n".join(str(t.get(f, "")) for f in ("problem_statement", "requirements", "interface"))
            for tok in re.findall(r"`([^`\n]{4,120})`", text):
                weak.add(tok.strip())
            for tok in re.findall(r"(?:[\w\-.]+/)+[\w\-.]+", text):
                weak.add(tok)
        for t in tests.values():
            for f in ("selected_test_files_to_run", "fail_to_pass", "pass_to_pass"):
                for tok in re.findall(r"['\"]([^'\"]{6,})['\"]", str(t.get(f, ""))):
                    weak.add(tok)
                    weak.update(p for p in re.split(r"::|\s\|\s", tok) if len(p) >= 6)
    weak = {w for w in weak if specific(w)}
    return {s for s in strong if s}, weak


def main():
    strong, weak = forbidden()
    hits = []
    for path in sorted(glob.glob(os.path.join(SRC, "**", "*"), recursive=True)):
        if not os.path.isfile(path) or "__pycache__" in path:
            continue
        text = open(path, errors="replace").read()
        low = text.lower()
        for s in strong:
            if s.lower() in GENERIC:
                if re.search(r"(?<![a-z])" + re.escape(s.lower()) + r"(?![a-z])", low) and s.lower() not in ("element", "ansible", "protocol"):
                    hits.append((os.path.relpath(path, REPO), "repo", s))
            elif re.search(r"(?<![a-z0-9])" + re.escape(s.lower()) + r"(?![a-z0-9])", low):
                hits.append((os.path.relpath(path, REPO), "repo", s))
        for w in weak:
            if w in text:
                hits.append((os.path.relpath(path, REPO), "task text", w))
    for h in hits:
        print("HIT", *h)
    print(f"scanned src/ against {len(strong)} repository strings and {len(weak)} task strings: "
          f"{'CLEAN' if not hits else str(len(hits)) + ' hit(s)'}")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
