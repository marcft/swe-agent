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
    r = subprocess.run(["bash", "evaluation_scripts/prepare_images.sh", lst], cwd=DEV, env=env)
    print(sh("df", "-h", "/").stdout.splitlines()[-1])
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
