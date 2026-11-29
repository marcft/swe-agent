"""Rung 0: facts about the repository, collected in one sandbox round trip, with no model call.

The pack tells the model what it would otherwise spend its first turns finding out: the language
and toolchain, the layout, where the identifiers and paths quoted in the task occur today (and
which do not exist yet), and how tests are run for this kind of project.
"""
import json
import re
import shlex

STOP = {"true", "false", "none", "null", "error", "string", "bool", "int", "this", "self", "return", "nil",
        "type", "name", "path", "input", "output", "description", "function", "method", "class", "struct",
        "file", "test", "tests", "value", "values", "data", "default", "options", "config", "context"}
PATHISH = re.compile(r"^[\w@.\-]+(?:/[\w@.\-\[\]]+)+/?$|^[\w\-]+\.(?:go|py|ts|tsx|js|jsx|json|ya?ml|toml|md|scss|css|html|sql|proto|sh)$")
MARK = "@@A3@@"

SCRIPT = r'''
m() { echo "%(mark)s $1"; }
m base; git rev-parse HEAD 2>/dev/null
m root; ls -1A | head -60
m gomod; head -4 go.mod 2>/dev/null
m pkg; if [ -f package.json ] && command -v node >/dev/null 2>&1; then node -e "const p=require('./package.json');console.log(JSON.stringify({name:p.name,test:(p.scripts||{}).test,workspaces:p.workspaces,jest:!!p.jest}))" 2>/dev/null; fi
m pyname; (grep -m1 -E "^\s*name\s*=" setup.cfg pyproject.toml setup.py 2>/dev/null | head -2)
m tools; (command -v go >/dev/null 2>&1 && go version; (python --version || python3 --version) 2>&1 | head -1; command -v node >/dev/null 2>&1 && node --version; command -v yarn >/dev/null 2>&1 && echo "yarn $(yarn --version 2>/dev/null)") 2>&1 | head -6
m cfg; ls -1 pytest.ini tox.ini setup.cfg pyproject.toml conftest.py jest.config.js jest.config.ts babel.config.js tsconfig.json Makefile yarn.lock package-lock.json pnpm-lock.yaml 2>/dev/null
m tree; git ls-files | awk -F/ 'NF>1{print $1"/"} NF==1{print $1}' | sort | uniq -c | sort -rn | head -30
m ext; git ls-files | grep -v -E '(^|/)(vendor|node_modules|third_party)/' | sed -n 's/.*\.\([A-Za-z0-9]\{1,5\}\)$/\1/p' | sort | uniq -c | sort -rn | head -6
m pypath; (python -c "import sys;print('\n'.join(p for p in sys.path if p))" || python3 -c "import sys;print('\n'.join(p for p in sys.path if p))") 2>/dev/null | head -30
m paths; while IFS= read -r p; do [ -z "$p" ] && continue; if [ -e "$p" ]; then echo "E $p"; else d=$(dirname "$p"); if [ -d "$d" ]; then echo "N $p"; else echo "X $p"; fi; fi; done <<'A3EOF'
%(paths)s
A3EOF
m grep; cat > /tmp/.a3pats <<'A3EOF'
%(idents)s
A3EOF
[ -s /tmp/.a3pats ] && git grep -n -w -I -F -f /tmp/.a3pats -- . ':!vendor' ':!node_modules' ':!*.lock' ':!*.sum' ':!*.min.js' ':!*.map' ':!*.svg' ':!*.snap' 2>/dev/null | cut -c1-220 | awk 'BEGIN{while((getline l < "/tmp/.a3pats")>0) if(l!="") p[n++]=l} {for(i=0;i<n;i++) if(index($0,p[i])){c[i]++; if(c[i]<=%(per)d) print p[i] "\t" $0}} END{for(i=0;i<n;i++) print "#COUNT\t" p[i] "\t" c[i]+0}'
rm -f /tmp/.a3pats
m end
'''


def candidates(task: dict):
    """(paths, identifiers) quoted in the task, most specific first."""
    texts = [task.get("interface") or "", task.get("requirements") or "", task.get("problem_statement") or ""]
    paths, idents = [], []

    def add_ident(tok, strict=True):
        tok = tok.strip().strip("()[]{}<>*&:,;.\"'")
        for piece in re.split(r"[.\s(:#/]+", tok.split("(")[0]):
            if not re.match(r"^[A-Za-z_]\w{3,60}$", piece) or piece.lower() in STOP or piece in idents:
                continue
            codey = "_" in piece.strip("_") or re.search(r"[a-z0-9][A-Z]", piece) or (piece[0].isupper() and len(piece) >= 5)
            if codey or not strict:
                idents.append(piece)

    for text in texts[:1]:
        for m in re.finditer(r"(?im)^[\s\-*]*name\s*:\s*`?([^`\n]+)`?\s*$", text):
            if not PATHISH.match(m.group(1).strip()):
                add_ident(m.group(1), strict=False)
    for text in texts:
        for tok in re.findall(r"`([^`\n]{2,120})`", text):
            tok = tok.strip()
            if PATHISH.match(tok):
                if tok not in paths:
                    paths.append(tok)
            else:
                add_ident(tok)
        for tok in re.findall(r"(?<![\w/.])(?:[\w\-]+/)+[\w\-]+\.[A-Za-z]{1,5}\b", text):
            if tok not in paths:
                paths.append(tok)
    for text in texts[2:]:
        for tok in re.findall(r"\b[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]+)+\b|\b[a-z]+(?:_[a-z0-9]+){1,}\b", text):
            add_ident(tok)
    paths = [p for p in paths if "/" in p or not any(q.endswith("/" + p) for q in paths)]
    return paths[:30], idents[:28]


def _sections(out: str) -> dict:
    sec, cur = {}, None
    for line in out.splitlines():
        if line.startswith(MARK + " "):
            cur = line[len(MARK) + 1:].strip()
            sec[cur] = []
        elif cur is not None:
            sec[cur].append(line)
    return sec


def build(sb, task: dict) -> dict:
    paths, idents = candidates(task)
    script = SCRIPT % {"mark": MARK, "paths": "\n".join(paths), "idents": "\n".join(idents), "per": 4}
    try:
        out = sb.exec(script, 90).get("output", "")
    except Exception as e:
        return {"text": f"(repository facts could not be collected: {e})", "base": "HEAD", "lang": "", "pypath": [],
                "fingerprint": "", "warm": ""}
    s = _sections(out)
    base = (s.get("base") or ["HEAD"])[0].strip() or "HEAD"
    exts = [ln.split()[-1] for ln in s.get("ext", []) if ln.split()]
    cfgs = set(s.get("cfg", []))
    gomod = s.get("gomod", [])
    pkg = {}
    try:
        pkg = json.loads((s.get("pkg") or ["{}"])[0] or "{}")
    except ValueError:
        pass
    lang = "go" if gomod and exts[:1] == ["go"] else ""
    if not lang:
        lang = {"go": "go", "py": "python", "ts": "ts", "tsx": "ts", "js": "js", "jsx": "js"}.get(next(
            (e for e in exts if e in ("go", "py", "ts", "tsx", "js", "jsx")), ""), "")
    L = ["# Repository facts (collected automatically; verify before relying on details)"]
    L.append("Repository root: " + sb.workdir + ". Tools: " + "; ".join(t.strip() for t in s.get("tools", []) if t.strip()))
    if gomod:
        L.append("go.mod: " + " | ".join(g.strip() for g in gomod if g.strip()))
    if pkg:
        L.append(f"package.json: name={pkg.get('name')}, scripts.test={pkg.get('test')!r}"
                 + (f", workspaces={json.dumps(pkg.get('workspaces'))[:200]}" if pkg.get("workspaces") else ""))
    L.append("Top-level entries (tracked files): " + ", ".join(
        f"{ln.split()[1]} ({ln.split()[0]})" for ln in s.get("tree", []) if len(ln.split()) == 2))
    if s.get("paths"):
        L.append("Paths named in the task:")
        for ln in s["paths"]:
            kind, _, p = ln.partition(" ")
            L.append(f"  {p}: " + {"E": "exists", "N": "does NOT exist yet (its directory does)",
                                  "X": "does NOT exist, nor does its directory"}.get(kind, "?"))
    hits, counts = {}, {}
    for ln in s.get("grep", []):
        parts = ln.split("\t", 2 if ln.startswith("#COUNT\t") else 1)     # the hit text itself may contain tabs
        if parts[0] == "#COUNT" and len(parts) == 3:
            counts[parts[1]] = int(parts[2] or 0)
        elif len(parts) >= 2:
            hits.setdefault(parts[0], []).append(parts[1].strip())
    if counts:
        L.append("Where identifiers from the task occur now (path:line: text; total = matching lines in the repository):")
        absent = [i for i in idents if counts.get(i, 0) == 0]
        for i in idents:
            n = counts.get(i, 0)
            if n:
                L.append(f"  {i} (total {n}):")
                L.extend(f"    {h[:200]}" for h in hits.get(i, [])[:4])
        if absent:
            L.append("  Not found anywhere (new names you must introduce exactly as written): " + ", ".join(absent))
    L.append("Running tests here: " + test_hint(lang, cfgs, pkg))
    text = "\n".join(L)
    warm = ""
    if lang == "go":                 # compile what the task most likely touches while the model reads
        dirs = []
        for ln in s.get("paths", []):
            kind, _, p = ln.partition(" ")
            if kind in ("E", "N") and p.endswith(".go") and "/" in p:
                dirs.append(p.rsplit("/", 1)[0])
        freq = {}
        for i in idents:
            for h in hits.get(i, []):
                f = h.split(":", 1)[0]
                if f.endswith(".go") and "/" in f:
                    d = f.rsplit("/", 1)[0]
                    freq[d] = freq.get(d, 0) + 1
        dirs += sorted(freq, key=lambda d: -freq[d])
        seen = []
        for d in dirs:
            if d not in seen:
                seen.append(d)
        if seen:
            warm = "for d in " + " ".join(shlex.quote("./" + d + "/") for d in seen[:5]) + "; do go vet \"$d\"; done"
    fingerprint = (gomod[0].strip() if gomod else "") or str(pkg.get("name") or "") or " ".join(s.get("pyname", []))[:80]
    return {"text": text[:9000], "base": base, "lang": lang, "fingerprint": fingerprint, "warm": warm,
            "pypath": [p.strip() for p in s.get("pypath", []) if p.strip()]}


def test_hint(lang: str, cfgs: set, pkg: dict) -> str:
    if lang == "go":
        return ("`go test ./path/to/pkg/ -run 'TestName' -count=1` for one package (the first build of a package is slow; "
                "never `./...`). `go build ./path/to/pkg/` and `go vet ./path/to/pkg/` check compilation, test files included for vet.")
    if lang == "python":
        return "`python -m pytest path/to/test_file.py -q -x -k name` for one file; `python -m py_compile file.py` checks syntax."
    if lang in ("ts", "js"):
        runner = "yarn" if "yarn.lock" in cfgs else "npx"
        return (f"the package.json test script is {pkg.get('test')!r}; run one file with `{runner} jest path/to/file.test.ts` "
                "(from the package that owns the file in a monorepo). Type-checking the whole project is slow; skip it.")
    return "find the project's test command in its config files; run only the file or package you changed."
