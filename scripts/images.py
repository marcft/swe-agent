#!/usr/bin/env python3
"""Keep the task images of one or more task sets on disk, and only those.

    python3 scripts/images.py use tuning_main [smoke ...]   # remove other task images, pull these
    python3 scripts/images.py status

The session disk (~60 GB) holds about 15 task images, so sets are rotated. Only images this
project pulled or built are ever removed: ghcr.io/scaleapi/swe-bench_pro-v2:* and
cs2680-a3-warm:*. Pulling and the pre-warmed Go images are done by the course's own
evaluation_scripts/prepare_images.sh, run on the set's task list.
"""
import json
import os
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEV = os.path.join(REPO, "dev", "starter_code")
OURS = ("ghcr.io/scaleapi/swe-bench_pro-v2:", "cs2680-a3-warm:")


def sh(*cmd, **kw):
    return subprocess.run(cmd, text=True, capture_output=True, **kw)


def present():
    out = sh("docker", "images", "--format", "{{.Repository}}:{{.Tag}}").stdout.split()
    return [i for i in out if i.startswith(OURS)]


def wanted(sets):
    split = json.load(open(os.path.join(REPO, "experiments", "split.json")))
    pool = json.load(open(os.path.join(REPO, "dev", "tasks", "all.json")))
    keys = sorted({k for s in sets for k in split[s]})
    tasks = {k: pool[k] for k in keys}
    imgs = set()
    for t in tasks.values():
        imgs.add(t["docker_image"])
        if t.get("sandbox_image"):
            imgs.add(t["sandbox_image"])
    return tasks, imgs


def prepare_script() -> str:
    """The course's prepare_images.sh, or (in a session whose egress re-terminates TLS) a copy
    whose module-cache warm-up build trusts the session CA. The copy differs in two places only:
    the CA bundle is put into the build context, which the build bind-mounts and never copies
    into a layer, and SSL_CERT_FILE / GIT_SSL_CAINFO point at it for that one RUN. Without this
    the warm-up downloads nothing and the "pre-warmed" image is just the pristine one."""
    ca = "/root/.ccr/ca-bundle.crt"
    src = os.path.join(DEV, "evaluation_scripts", "prepare_images.sh")
    if not os.path.exists(ca):
        return "evaluation_scripts/prepare_images.sh"
    text = open(src).read()
    a = 'cp "$V2/$iid/solution/gold_patch.diff" "$b/gold.diff"'
    b = "export GOFLAGS= GOPROXY=https://proxy.golang.org,direct"
    assert text.count(a) == 1 and text.count(b) == 1, "prepare_images.sh changed: update scripts/images.py"
    text = text.replace(a, a + f'\n  cp {ca} "$b/ca.crt"')
    text = text.replace(b, "export SSL_CERT_FILE=/ctx/ca.crt GIT_SSL_CAINFO=/ctx/ca.crt GOFLAGS= GOPROXY=https://proxy.golang.org,direct")
    out = os.path.join(DEV, "evaluation_scripts", "prepare_images_session_ca.sh")
    open(out, "w").write(text)
    return "evaluation_scripts/prepare_images_session_ca.sh"


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "status":
        print("\n".join(present()) or "(no task images)")
        print(sh("df", "-h", "/").stdout.splitlines()[-1])
        return 0
    sets = sys.argv[2:]
    tasks, imgs = wanted(sets)
    for i in present():
        if i not in imgs:
            print("removing", i[-60:], flush=True)
            sh("docker", "rmi", "-f", i)
    sh("docker", "image", "prune", "-f")
    lst = os.path.join(REPO, "dev", "tasks", "_images_wanted.json")
    json.dump(tasks, open(lst, "w"))
    env = dict(os.environ, A3_CACHE=os.environ.get("A3_CACHE", os.path.join(REPO, ".cache", "cs2680_a3")))
    r = subprocess.run(["bash", prepare_script(), lst], cwd=DEV, env=env)
    print(sh("df", "-h", "/").stdout.splitlines()[-1])
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
