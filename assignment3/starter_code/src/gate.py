"""Pre-submit gate: the patch the harness builds, and the checks it must pass. No model tokens.

The patch is built here, not by the dispatcher's `git add -N . && git diff`: it holds source
changes only. The verifier resets every test file and every fixture/mock/snapshot path to the
base commit before it applies the hidden tests, so such changes cannot help and can make the
hidden test patch fail to apply; scratch files are left out for the same reason.

A patch reaches grading when it is non-empty, the touched code compiles, and every path and
name the task's `interface` text announces exists in the tree.
"""
import re
import shlex

CODE_DIRS = {"tests", "test", "__tests__", "spec", "specs"}
DATA_DIRS = {"testdata", "test_data", "fixtures", "fixture", "mocks", "mock", "__snapshots__"}
JUNK_DIRS = {"__pycache__", ".pytest_cache", "node_modules", ".mypy_cache", "coverage", ".tox", ".a3"}
JUNK_FILE = re.compile(r"\.(orig|rej|bak|log|pyc|pyo|a3tmp|test|out|swp|tmp|prof)$|^\.DS_Store$|~$")
SCRATCH_ROOT = re.compile(r"^(repro|reproduce|scratch|tmp|temp|debug|demo|try|check|verify|test)[\w.-]*$", re.I)


def is_test_path(p: str) -> bool:
    """Paths the verifier resets or deletes (its own rule, plus its data directories)."""
    segs = p.split("/")
    parents, b = segs[:-1], segs[-1]
    if any(s in DATA_DIRS or s in CODE_DIRS for s in parents):
        return True
    return bool(b == "conftest.py" or re.search(r"_test\.(go|py|js|jsx|ts|tsx)$", b) or re.search(r"^test_.*\.py$", b)
                or re.search(r"\.(test|spec)\.(js|jsx|ts|tsx)$", b))


def build_patch(sb, base: str):
    """-> (patch text, kept files [(status, path)], skipped [(path, why)])"""
    out = sb.exec(f"git add -N -- . >/dev/null 2>&1; git diff --name-status --no-renames {base} --", 60).get("output", "")
    kept, skipped = [], []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) < 2 or not re.match(r"^[AMDT]$", parts[0]):
            continue
        st, path = parts[0], parts[1]
        segs = path.split("/")
        if is_test_path(path):
            skipped.append((path, "test or fixture path: the grader resets these"))
        elif any(s in JUNK_DIRS for s in segs[:-1]) or JUNK_FILE.search(segs[-1]):
            skipped.append((path, "build or scratch output"))
        elif st == "A" and len(segs) == 1 and SCRATCH_ROOT.match(segs[0]):
            skipped.append((path, "looks like a scratch file in the repository root"))
        else:
            kept.append((st, path))
    if not kept:
        return "", kept, skipped
    files = " ".join(shlex.quote(p) for _, p in kept)
    r = sb.exec(f"git diff --binary --no-renames {base} -- {files}", 120)
    patch = r.get("output", "")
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
        r = sb.exec("go build " + " ".join(shlex.quote(d) for d in go_dirs[:30]) + " 2>&1 | head -40", 240)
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


def parses(sb, kept) -> bool:
    """Cheap screen before a snapshot is graded: the touched Go and Python files parse."""
    live = [p for st, p in kept if st != "D"]
    go = " ".join(shlex.quote(p) for p in live if p.endswith(".go"))
    py = " ".join(shlex.quote(p) for p in live if p.endswith(".py"))
    cmds = []
    if go:
        cmds.append(f"gofmt -e -l {go} >/dev/null 2>&1 || echo BAD")
    if py:
        cmds.append(f"P=python3; command -v python >/dev/null 2>&1 && P=python; $P - {py} <<'A3EOF' || echo BAD\n"
                    "import ast, sys\nfor f in sys.argv[1:]:\n    ast.parse(open(f, errors='replace').read())\nA3EOF")
    if not cmds:
        return True
    try:
        return "BAD" not in sb.exec("\n".join(cmds), 30).get("output", "")
    except Exception:
        return False


def check(sb, task: dict, base: str, compile: bool = True):
    """-> (findings, patch, kept, skipped). Empty findings = the patch may be graded."""
    patch, kept, skipped = build_patch(sb, base)
    if not patch.strip():
        why = "The patch is empty: no source file is changed."
        if skipped:
            why += " Changed files that do not count: " + ", ".join(p for p, _ in skipped[:8])
        return [why], "", kept, skipped
    findings = (compile_findings(sb, kept) if compile else []) + interface_findings(sb, task.get("interface", ""))
    return findings, patch, kept, skipped
