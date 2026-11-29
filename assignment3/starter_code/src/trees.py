"""Extra working trees inside one task container, so that several attempts can run side by side.

A tree is a git worktree of the base commit under /work. What git does not track but the project
needs in order to build and test (installed dependencies such as node_modules, virtualenvs, built
assets) is linked in from the main checkout, and for Python the import path entries that point
into the main checkout are redirected to the tree, so tests there run the tree's code.
"""
import shlex

LINK_IGNORED = (
    "git ls-files --others --ignored --exclude-standard --directory 2>/dev/null"
    " | grep -v -E '(__pycache__|\\.pyc$|\\.a3tmp$|\\.egg-info/?$)' | head -400"
    " | while IFS= read -r p; do p=${p%%/}; [ -e \"%(path)s/$p\" ] && continue;"
    " mkdir -p \"%(path)s/$(dirname \"$p\")\" && ln -s \"%(root)s/$p\" \"%(path)s/$p\" && echo \"/$p\" >> \"$EXCL\"; done"
)


def make(sb, pack: dict, name: str):
    """-> (Sandbox bound to the new tree, note) or (None, why)."""
    root, base = sb.workdir.rstrip("/"), pack["base"]
    path = f"/work/{name}"
    script = (f"rm -rf {path}; git worktree prune; git worktree add --detach {path} {base} >/dev/null 2>&1 || exit 1\n"
              f"cd {shlex.quote(root)}\n"
              # a link is not a directory, so a `dir/` ignore rule would not hide it: exclude the links by name
              'EXCL="$(pwd)/$(git rev-parse --git-path info/exclude)"; mkdir -p "$(dirname "$EXCL")"\n'
              + LINK_IGNORED % {"path": path, "root": root} + "\necho TREE_OK")
    try:
        out = sb.exec(script, 120).get("output", "")
    except Exception as e:
        return None, str(e)
    if "TREE_OK" not in out:
        return None, out
    env = {}
    mapped = [path + p[len(root):] for p in pack.get("pypath", []) if p == root or p.startswith(root + "/")]
    if mapped:
        env["PYTHONPATH"] = ":".join(mapped)
    return sb.at(path, env), "ok"
