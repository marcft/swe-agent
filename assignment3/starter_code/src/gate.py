"""Pre-submit gate: the patch the harness builds, and the checks it must pass. No model tokens.

The patch is built here, not by the dispatcher's `git add -N . && git diff`: it holds source
changes only. The verifier resets every test file, and every modified file under a fixture, mock,
test-data or snapshot directory, to the base commit before it applies the hidden tests, so such
changes cannot help and can make the hidden test patch fail to apply; scratch files and build
products are left out for the same reason.

A patch reaches grading when it is non-empty, the touched code compiles, and every path and
name the task's `interface` text announces exists in the tree.
"""
import re
import shlex

CODE_DIRS = {"tests", "test", "__tests__", "spec", "specs"}
DATA_DIRS = {"testdata", "test_data", "fixtures", "fixture", "mocks", "mock", "__snapshots__"}
DATA_PATH = re.compile(r"(testdata|test_data|fixtures|fixture|mocks|mock|__snapshots__)/")
JUNK_DIRS = {"__pycache__", ".pytest_cache", "node_modules", ".mypy_cache", "coverage", ".tox", ".a3"}
JUNK_FILE = re.compile(r"\.(orig|rej|bak|log|pyc|pyo|a3tmp|test|out|swp|tmp|prof)$|^\.DS_Store$|~$")
SCRATCH_ROOT = re.compile(r"^(repro|reproduce|scratch)[\w.-]*$|^(tmp|temp|debug|demo|try|check|verify|test)[_-]?\d*\.\w{1,4}$"
                          r"|^(tmp|temp|debug|try|check|verify|test)_[\w.-]*$", re.I)
BIG_NEW_FILE = 400_000            # bytes; a new file larger than this is a build product, not a fix


def is_test_code(p: str) -> bool:
    """The verifier's own rule for test code: it resets these files to the base commit and
    deletes untracked ones before the hidden tests go in."""
    segs = p.split("/")
    parents, b = segs[:-1], segs[-1]
    if any(s in DATA_DIRS for s in parents):
        return False
    if any(s in CODE_DIRS for s in parents):
        return True
    return bool(b == "conftest.py" or re.search(r"_test\.(go|py|js|jsx|ts|tsx)$", b) or re.search(r"^test_.*\.py$", b)
                or re.search(r"\.(test|spec)\.(js|jsx|ts|tsx)$", b))


def dropped_by_verifier(status: str, p: str) -> bool:
    """True for a change the verifier undoes: any change to test code, and a modification (not
    an addition) of a file under a fixture, mock, test-data or snapshot directory."""
    return is_test_code(p) or (status != "A" and bool(DATA_PATH.search(p)))


def build_patch(sb, base: str, task_text: str = ""):
    """-> (patch text, kept files [(status, path)], skipped [(path, why)]).
    The patch is produced by git into a file and fetched as bytes, so it is exactly what
    `git apply` expects whatever the files contain; undecodable bytes survive as surrogates."""
    git = "git -c core.quotePath=false"
    out = sb.exec(f"git add -N --ignore-errors -- . >/dev/null 2>&1; {git} diff --name-status --no-renames -z {base} -- 2>/dev/null", 90).get("output", "")
    fields = out.split("\0")
    changed = [(fields[i], fields[i + 1]) for i in range(0, len(fields) - 1, 2) if re.match(r"^[AMDT]$", fields[i])]
    kept, skipped = [], []
    added = [p for st, p in changed if st == "A"]
    sizes = {}
    if added:                         # size and executable magic of new files, one round trip
        probe = "\n".join(f"{{ printf '%s %s %s\\n' {i} \"$(wc -c < {shlex.quote(p)})\" \"$(head -c 4 {shlex.quote(p)} | od -An -tx1 | tr -d ' \\n')\"; }} 2>/dev/null"
                          for i, p in enumerate(added[:200]))
        for ln in sb.exec(probe, 60).get("output", "").splitlines():
            parts = ln.split()
            if len(parts) >= 2 and parts[0].isdigit() and int(parts[0]) < len(added) and parts[1].isdigit():
                sizes[added[int(parts[0])]] = (int(parts[1]), parts[2] if len(parts) > 2 else "")
    for st, path in changed:
        segs = path.split("/")
        size, magic = sizes.get(path, (0, ""))
        if dropped_by_verifier(st, path):
            skipped.append((path, "test or fixture path: the grader resets these"))
        elif any(s in JUNK_DIRS for s in segs[:-1]) or JUNK_FILE.search(segs[-1]):
            skipped.append((path, "build or scratch output"))
        elif st == "A" and (magic == "7f454c46" or size > BIG_NEW_FILE):
            skipped.append((path, "a compiled binary or very large new file"))
        elif st == "A" and len(segs) == 1 and SCRATCH_ROOT.match(segs[0]) and segs[0] not in task_text:
            skipped.append((path, "looks like a scratch file in the repository root"))
        else:
            kept.append((st, path))
    if not kept:
        return "", kept, skipped
    files = " ".join(shlex.quote(p) for _, p in kept)
    tmp = f"/work/.a3-{abs(hash((sb.workdir, files))) % 10**10}.diff"
    # the trailing reset drops the intent-to-add entries again: they would make the agent's own `git stash` fail
    sb.exec(f"mkdir -p /work; {git} diff --binary --no-renames {base} -- {files} > {tmp} 2>/dev/null; "
            "git reset -q >/dev/null 2>&1", 120)
    try:
        patch = sb.read_bytes(tmp).decode("utf-8", errors="surrogateescape")
    finally:
        sb.sh(f"rm -f {tmp}", 20)
    if patch and not patch.endswith("\n"):
        patch += "\n"
    return patch, kept, skipped


def parse_interface(text: str):
    """[(path, name, type)] from the task's interface text (blocks of `Path:` / `Name:` / `Type:` lines)."""
    blocks, cur = [], {}
    for line in (text or "").splitlines():
        m = re.match(r"^[\s\-*>#]*\**\s*(path|file|file path|location|name|type|kind)\s*\**\s*:\s*\**\s*(.+?)\s*$", line, re.I)
        if not m:
            continue
        key = {"file": "path", "file path": "path", "location": "path", "kind": "type"}.get(m.group(1).lower(), m.group(1).lower())
        if key in cur:
            blocks.append(cur)
            cur = {}
        cur[key] = m.group(2).strip().strip("`*\"' ")
    if cur:
        blocks.append(cur)
    out = []
    for b in blocks:
        path = re.split(r"[\s,(]", b.get("path", ""))[0].strip("`")
        if "/" not in path and "." not in path:
            continue
        out.append((path, b.get("name", ""), b.get("type", "").lower()))
    return out


def interface_findings(sb, interface_text: str):
    items = parse_interface(interface_text)[:40]
    if not items:
        return []
    cmds = []
    for i, (path, name, typ) in enumerate(items):
        q = shlex.quote(path)
        ident = re.findall(r"[A-Za-z_]\w*", name.split("(")[0])
        if typ in ("file", "module", "directory", "package") or not ident or ident[-1] in path:
            cmds.append(f"[ -e {q} ] || echo 'MISSING {i} path'")
        else:
            cmds.append(f"if [ ! -e {q} ]; then echo 'MISSING {i} path'; elif [ -f {q} ] && ! grep -qw -- {shlex.quote(ident[-1])} {q}; then echo 'MISSING {i} name'; fi")
    out = sb.exec("\n".join(cmds), 60).get("output", "")
    findings = []
    for m in re.finditer(r"MISSING (\d+) (path|name)", out):
        path, name, _ = items[int(m.group(1))]
        if m.group(2) == "path":
            findings.append(f"interface: the path `{path}` does not exist")
        else:
            findings.append(f"interface: `{name}` is not defined in `{path}`")
    return findings


def compile_findings(sb, kept):
    live = [p for st, p in kept if st != "D"]
    findings = []
    go_dirs = sorted({("./" + p.rsplit("/", 1)[0]) if "/" in p else "." for p in live if p.endswith(".go")})
    if go_dirs:
        # -o to a scratch directory: a bare `go build` of a main package drops its binary into the repository
        r = sb.exec("mkdir -p /tmp/.a3build; go build -o /tmp/.a3build/ " + " ".join(shlex.quote(d) for d in go_dirs[:30])
                    + " 2>&1 | head -40", 240)
        out = r.get("output", "").strip()
        if out and not r.get("timed_out") and "no Go files" not in out and "build constraints exclude" not in out:
            findings.append("go build fails for the packages you changed:\n" + out[:2500])
    py = [p for p in live if p.endswith(".py")]
    if py:
        files = " ".join(shlex.quote(p) for p in py[:60])
        r = sb.exec(f"P=python3; command -v python >/dev/null 2>&1 && P=python; $P -m py_compile {files} 2>&1 | tail -15", 90)
        out = r.get("output", "").strip()
        if out and ("Error" in out or "error" in out):
            findings.append("Python files do not compile:\n" + out[:1500])
    return findings


def _task_text(task: dict) -> str:
    return " ".join(str(task.get(f) or "") for f in ("problem_statement", "requirements", "interface"))


def check(sb, task: dict, base: str):
    """-> (findings, patch, kept, skipped). Empty findings = the patch may be graded."""
    patch, kept, skipped = build_patch(sb, base, _task_text(task))
    if not patch.strip():
        why = "The patch is empty: no source file is changed."
        if skipped:
            why += " Changed files that do not count: " + ", ".join(p for p, _ in skipped[:8])
        return [why], "", kept, skipped
    findings = compile_findings(sb, kept) + interface_findings(sb, task.get("interface", ""))
    return findings, patch, kept, skipped
