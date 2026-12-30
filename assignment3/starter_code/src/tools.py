"""What the model can do in a task's sandbox: run bash commands."""

from . import config

TOOLS = [
    {"type": "function", "function": {
        "name": "bash",
        "description": "Run a bash command in the repository root (a fresh shell each call; 1 CPU, no network). "
                       "Long output is cut in the middle.",
        "parameters": {"type": "object", "required": ["command"], "properties": {
            "command": {"type": "string"},
            "timeout_s": {"type": "integer", "description": f"Default {config.BASH_SECONDS}, at most 900."}}}}},
]


def clip(text: str, limit: int = config.OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit // 2] + f"\n[... {len(text) - limit} characters cut ...]\n" + text[-limit // 2:]


def bash(sb, args: dict):
    """Returns (text for the model, is_error)."""
    command = args.get("command") or ""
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


def diff_signature(sb) -> str:
    """A hash of the working tree's diff; the empty string when nothing has changed."""
    r = sb.exec("git add -N . >/dev/null 2>&1; git diff --quiet || git diff | sha1sum", timeout_s=120)
    return r["output"].strip()
