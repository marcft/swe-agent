"""What the model can do in a task's sandbox (bash, edit, submit), and the context gathered before turn one."""

import re

from . import config
from .sandbox import SandboxPathError

TOOLS = [
    {"type": "function", "function": {
        "name": "bash",
        "description": "Run a bash command in the repository root (a fresh shell each call; 1 CPU, no network). "
                       "Long output is cut in the middle.",
        "parameters": {"type": "object", "required": ["command"], "properties": {
            "command": {"type": "string"},
            "timeout_s": {"type": "integer", "description": f"Default {config.BASH_SECONDS}, at most 900."}}}}},
    {"type": "function", "function": {
        "name": "edit",
        "description": "Replace one exact occurrence of old_text with new_text in a file. old_text must match the "
                       "file exactly, indentation included, and occur once: include enough surrounding lines to "
                       "make it unique. An empty old_text creates a new file.",
        "parameters": {"type": "object", "required": ["path", "old_text", "new_text"], "properties": {
            "path": {"type": "string"}, "old_text": {"type": "string"}, "new_text": {"type": "string"}}}}},
    {"type": "function", "function": {
        "name": "submit",
        "description": "Grade the repository as it is now with the hidden tests. Returns how many of them fail.",
        "parameters": {"type": "object", "properties": {}}}},
]


def clip(text: str, limit: int = config.OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit // 2] + f"\n[... {len(text) - limit} characters cut ...]\n" + text[-limit // 2:]


def bash(sb, args: dict):
    """Returns (text for the model, is_error)."""
    command = args.get("command") or ""
    if re.search(r"\bsleep\s+\d{2,}", command):
        return ("Refused: do not sleep or poll. A command runs until it finishes, so run the build or test "
                "directly and wait for its result."), True
    try:
        seconds = max(1, min(int(args.get("timeout_s") or config.BASH_SECONDS), 900))
    except (TypeError, ValueError):
        seconds = config.BASH_SECONDS
    r = sb.exec(command, timeout_s=seconds)
    text = clip(r["output"]) or "(no output)"
    if r["timed_out"]:
        text += f"\n[killed after {seconds} s; pass a larger timeout_s or run something narrower]"
    elif r["exit_code"]:
        text += f"\n[exit code {r['exit_code']}]"
    return text, bool(r["timed_out"] or r["exit_code"])


SYNTAX_CHECK = {   # by file extension; prints something only when the file does not parse
    "py": "command -v python3 >/dev/null && python3 -c 'import ast,sys; ast.parse(open(sys.argv[1]).read())' "
          '"{0}" 2>&1 | tail -3',
    "go": 'command -v gofmt >/dev/null && gofmt -l -e "{0}" 2>&1 >/dev/null | tail -5',
}


def edit(sb, args: dict):
    """Exact-match replace, or file creation. Returns (text for the model, is_error)."""
    path, old, new = args.get("path") or "", args.get("old_text") or "", args.get("new_text") or ""
    try:
        if old:
            text = sb.read_text(path)
            count = text.count(old)
            if count != 1:
                first = old.strip().splitlines()[0].strip() if old.strip() else ""
                near = [f"{n}: {line}" for n, line in enumerate(text.splitlines(), 1) if first and first in line][:5]
                hint = ("Lines containing its first line:\n" + "\n".join(near)) if near else \
                    "Its first line is not in the file; read that part of the file again and copy it exactly."
                return (f"old_text occurs {count} times in {path}; nothing was changed. " +
                        (hint if count == 0 else "Add surrounding lines to make it unique.")), True
            sb.write_text(path, text.replace(old, new, 1))
        else:
            try:
                exists = bool(sb.read_text(path).strip())
            except SandboxPathError:
                exists = False
            if exists:
                return f"{path} already exists; pass old_text to change it. Nothing was changed.", True
            sb.write_text(path, new)
    except SandboxPathError as e:
        return f"{e}; nothing was changed.", True
    check = SYNTAX_CHECK.get(path.rsplit(".", 1)[-1])
    if check:
        r = sb.exec(check.format(path), timeout_s=60)
        if r["output"].strip():
            return f"Edited {path}, but it no longer parses:\n{clip(r['output'], 1500)}", True
    return f"Edited {path}.", False


def diff_signature(sb) -> str:
    """A hash of the working tree's diff; the empty string when nothing has changed."""
    r = sb.exec("git add -N . >/dev/null 2>&1; git diff --quiet || git diff | sha1sum", timeout_s=120)
    return r["output"].strip()


def warm_up(sb):
    """Start compiling in the background so the model's first build or test is not a cold one."""
    sb.exec("[ -f go.mod ] && (nohup nice go build ./... >/dev/null 2>&1 &); true", timeout_s=30)


NOT_CODE = (".md", ".txt", ".json", ".xml", ".yaml", ".yml", ".lock", ".sum", ".svg", ".snap")


def context(sb, task: dict) -> str:
    """Search results and file contents for the names in the task, gathered without a model call."""
    spec = "\n".join(task[k] for k in ("problem_statement", "requirements", "interface"))
    paths = list(dict.fromkeys(re.findall(r"[\w./-]+/[\w.-]+\.\w{1,5}", spec)))
    names = []
    for quoted in re.findall(r"`([^`\n]{2,80})`", spec) + [task["interface"]]:
        for word in re.findall(r"[A-Za-z_][A-Za-z0-9_]{3,}", quoted):
            looks_like_code = "_" in word or re.search(r"[a-z][A-Z]", word) or quoted.strip() == word
            if looks_like_code and word not in names:
                names.append(word)
    script = ["echo '## files per directory (top 25)'",
              "git ls-files | sed 's|/[^/]*$||' | sort | uniq -c | sort -rn | head -25",
              "echo; echo '## where the names from the task occur'"]
    for name in names[:40]:
        script.append(f"echo '# {name}'; git grep -n -w -F -- '{name}' -- . ':!*test*' | cut -c1-180 | head -6; "
                      f"git grep -l -w -F -- '{name}' -- '*test*' | head -3 | sed 's/^/  tested in /'")
    found = sb.exec("\n".join(script), timeout_s=120)["output"]

    hits = {}
    for line in found.splitlines():
        m = re.match(r"([\w./@-]+\.\w+):\d+:", line)
        if m and not m.group(1).endswith(NOT_CODE):
            hits[m.group(1)] = hits.get(m.group(1), 0) + 1
    files = paths + [f for f in sorted(hits, key=hits.get, reverse=True) if hits[f] >= 2 and f not in paths]
    show = []
    for f in files[:4]:
        show.append(
            f'echo; if [ ! -f "{f}" ]; then echo "## {f} does not exist yet"; else n=$(wc -l < "{f}"); '
            f'echo "## {f} ($n lines)"; if [ "$n" -le 350 ]; then cat "{f}"; else echo "(outline only)"; '
            f'grep -n -E "^(class |def |    def |func |type |export |async def )" "{f}" | cut -c1-140 | head -80; fi; fi')
    contents = sb.exec("\n".join(show), timeout_s=120)["output"] if show else ""
    return clip(found, 7000) + "\n" + clip(contents, 32000)
