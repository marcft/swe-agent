"""The four tools the model sees, and how they run in the sandbox.

    bash    a shell command in the repository, with a timeout; output capped head and tail
    view    numbered lines of a file, by range
    edit    exact-match replace (or file creation), with a syntax check of the result
    submit  hand the work in (the solver runs the gate, then grading)

Git history is off limits: some benchmark images carry commits beyond the checked-out one, and a
fix must not be read out of them. The shell tool refuses git subcommands that read history or
other refs, and any path into .git/.
"""
import re
import time

TOOLS = [
    {"name": "bash",
     "description": ("Run a shell command in the repository root. Output is capped (head and tail kept). "
                     "The sandbox has 1 CPU and no network: scope builds and tests to the package or test "
                     "file you changed. Git history is not available."),
     "parameters": {"type": "object", "properties": {
         "command": {"type": "string"},
         "timeout_s": {"type": "integer", "description": "Seconds before the command is killed (default 120, max 300)."}},
         "required": ["command"]}},
    {"name": "view",
     "description": "Show numbered lines of a file (up to 400 per call). Give start and end for a range. A directory path lists its entries.",
     "parameters": {"type": "object", "properties": {
         "path": {"type": "string"}, "start": {"type": "integer"}, "end": {"type": "integer"}},
         "required": ["path"]}},
    {"name": "edit",
     "description": ("Replace one exact occurrence of `old` with `new` in a file. `old` must match the file "
                     "character for character (without the line numbers shown by view) and be unique. "
                     "To create a file, omit `old`. The result is syntax-checked."),
     "parameters": {"type": "object", "properties": {
         "path": {"type": "string"}, "old": {"type": "string"}, "new": {"type": "string"}},
         "required": ["path", "new"]}},
    {"name": "submit",
     "description": "Hand in your change for grading by the hidden tests. Call it once the change is complete.",
     "parameters": {"type": "object", "properties": {}}},
]

GIT_ALLOWED = {"status", "diff", "add", "apply", "stash", "checkout", "restore", "grep", "ls-files", "mv", "rm",
               "rev-parse", "reset", "clean", "init", "config", "check-ignore"}
GIT_REV_ARGS = {"diff", "checkout", "restore", "reset", "rev-parse", "stash"}      # subcommands that accept a revision
# `git`, also as /usr/bin/git, followed by its global options, then the subcommand and its arguments
_GIT = re.compile(r"(?:^|[\s;&|(`'\"])(?:[\w./-]*/)?git((?:\s+(?:-[cC]\s+\S+|--?[\w-]+(?:[=\s]\S+)?))*?)\s+([a-z][\w-]*)([^;&|\n]*)")
_GIT_GLOBAL_BAD = re.compile(r"(^|\s)(-C\b|--git-dir|--work-tree|--namespace)")
_REV = re.compile(r"(--all\b|--reflog|--walk-reflogs|--source|[0-9a-f]*\d[0-9a-f]*(?<=[0-9a-f]{7})(\s|$|[:^~.])|"
                  r"HEAD[~^@]|@[~^{]|ORIG_HEAD|FETCH_HEAD|MERGE_HEAD|origin/|refs/|stash@|\.\.)")
_DOT_GIT = re.compile(r"(^|[\s'\"=/(])\.git(/|$|[\s'\";&|)])")
_PATHISH = re.compile(r"^(\.|[\w@.+-]*/[^\s]*|[\w@+-][\w@.+-]*\.[A-Za-z][\w]{0,5})$")
HISTORY_REFUSAL = ("Refused: git history and other refs are not available in this task. Work from the files as "
                   "they are; `git status`, `git diff`, `git grep`, `git stash` and `git checkout -- <path>` are allowed.")


def _git_args_ok(sub: str, rest: str) -> bool:
    """Arguments of a revision-taking subcommand: options, HEAD, and paths only."""
    if _REV.search(rest):
        return False
    before, sep, _after = (rest + " ").partition(" -- ")
    for tok in before.split():
        tok = tok.strip("'\"")
        if not tok or tok.startswith("-") or tok in ("HEAD", "--", "push", "pop", "apply", "drop", "list", "save", "clear"):
            continue
        if tok.startswith(">") or tok.startswith("2>") or tok.startswith("<"):
            break                                        # shell redirection: the git arguments ended
        if sub == "stash" and tok in ("show", "branch"):
            return False
        if not _PATHISH.match(tok) or re.fullmatch(r"v?\d+(\.\d+)*", tok):
            return False                                 # a bare word here is a branch or tag name
    return True


def history_guard(command: str) -> str:
    """'' if the command may run, else the refusal text."""
    if _DOT_GIT.search(command) or re.search(r"\bGIT_(DIR|WORK_TREE)\b", command):
        return HISTORY_REFUSAL
    for m in _GIT.finditer(command):
        glob, sub, rest = m.group(1), m.group(2), m.group(3)
        if sub not in GIT_ALLOWED or _GIT_GLOBAL_BAD.search(glob):
            return HISTORY_REFUSAL
        if sub in GIT_REV_ARGS and not _git_args_ok(sub, rest):
            return HISTORY_REFUSAL + (" To discard changes to a file use `git checkout -- <path>`." if sub == "checkout" else "")
    return ""


def cap(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    head = limit * 3 // 5
    tail = limit - head
    cut = len(text) - limit
    return f"{text[:head]}\n\n[... {cut} characters of output omitted ...]\n\n{text[-tail:]}"


def _line(v):
    """A line number however the model wrote it: 12, "12", "[10, 40]" (-> list), else None."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return int(v)
    if isinstance(v, list):
        nums = [int(x) for x in v if isinstance(x, (int, float)) or (isinstance(x, str) and x.strip().lstrip("-").isdigit())]
        return nums or None
    nums = [int(x) for x in re.findall(r"-?\d+", str(v))]
    return None if not nums else nums[0] if len(nums) == 1 else nums


class Toolbox:
    """Runs bash / view / edit for one attempt, in that attempt's tree."""

    def __init__(self, sb, cfg: dict, main_root: str):
        self.sb, self.cfg, self.main_root = sb, cfg, main_root.rstrip("/")
        self.edits = 0
        self.deadline = None              # the attempt's own: no command may outlive it

    def _path(self, path: str) -> str:
        path = (path or "").strip()
        if ".git" in path.replace("\\", "/").split("/"):
            raise PermissionError(HISTORY_REFUSAL)
        if path.startswith(self.main_root + "/"):
            return path[len(self.main_root) + 1:]
        return path

    def _command(self, command: str) -> str:
        if self.sb.workdir.rstrip("/") != self.main_root:      # a worktree: keep the model out of the main tree
            command = re.sub(r"(?<![\w.-])" + re.escape(self.main_root) + r"(?=/|\s|$|['\"])", self.sb.workdir, command)
        return command

    def run(self, name: str, args: dict):
        """-> (text for the model, is_error)"""
        try:
            if name == "bash":
                return self.bash(args)
            if name == "view":
                return self.view(args)
            if name == "edit":
                return self.edit(args)
            return f"unknown tool {name!r}; the tools are bash, view, edit, submit", True
        except Exception as e:               # SandboxPathError (model-visible refusals) and transport errors
            return f"{type(e).__name__}: {e}", True

    def bash(self, args: dict):
        command = str(args.get("command") or "").strip()
        if not command:
            return "missing required argument: command", True
        refusal = history_guard(command)
        if refusal:
            return refusal, True
        try:
            timeout = int(args.get("timeout_s") or self.cfg["bash_timeout_s"])
        except (TypeError, ValueError):
            timeout = self.cfg["bash_timeout_s"]
        timeout = max(5, min(timeout, self.cfg["bash_timeout_max_s"]))
        if self.deadline is not None:                # a build started just before the cap must not run past it
            timeout = max(10, min(timeout, int(self.deadline - time.time()) + 10))
        r = self.sb.exec(self._command(command), timeout)
        out = cap(r.get("output", ""), self.cfg["obs_chars"])
        if r.get("timed_out"):
            return f"{out}\n[timed out after {timeout} s and was killed: narrow the command]", True
        code = r.get("exit_code")
        return (out + (f"\n[exit code {code}]" if code else "")).strip() or "(no output)", bool(code)

    def view(self, args: dict):
        path = self._path(args.get("path"))
        start, end = _line(args.get("start")), _line(args.get("end"))
        if isinstance(start, list):                    # a model that sends the range as one list
            start, end = (start + [None, None])[:2] if len(start) != 1 else (start[0], end)
        if isinstance(end, list):
            end = end[-1]
        r = self.sb.view(path, start, end)
        if r.get("is_dir"):
            return f"{path}/ ({r['total_lines']} entries)\n{r['text']}", False
        head = f"{path} (lines {r['start']}-{r['end']} of {r['total_lines']})"
        if r["end"] < r["total_lines"] and not end:
            head += " — more below; view a range to continue"
        return cap(f"{head}\n{r['text']}", max(self.cfg["obs_chars"], 20000)), False

    def edit(self, args: dict):
        path = self._path(args.get("path"))
        if "new" not in args:
            return "missing required argument: new", True
        r = self.sb.edit(path, args.get("old"), str(args["new"]))
        if not r.get("ok"):
            return r.get("message", "edit failed"), True
        self.edits += 1
        msg = f"{path}: {r['message']}"
        if r.get("syntax"):
            return f"{msg}\nSYNTAX ERROR after this edit (the edit was kept; fix it):\n{r['syntax']}", True
        return msg, False
