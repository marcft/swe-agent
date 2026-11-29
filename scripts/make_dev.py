#!/usr/bin/env python3
"""Build the local evaluation tree (dev/starter_code) and its task sets.

The course runner is copied unmodified from assignment3/starter_code into dev/starter_code
(gitignored). The 30-task pool is the 5 A3 starter tasks plus the 25 A4 starter tasks. It is
split ONCE, with a fixed seed, into 20 tuning and 10 held-out tasks plus a 3-task smoke set
(one per language, drawn from the tuning set). The split is written to experiments/split.json
and never redrawn: if that file exists it is reused.

    python3 scripts/make_dev.py            # build the tree, write dev/tasks/<set>.json
"""
import json
import os
import random
import shutil

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
A3 = os.path.join(REPO, "assignment3", "starter_code")
A4 = os.path.join(REPO, "vendor", "assignment4", "starter_code")
DEV = os.path.join(REPO, "dev", "starter_code")
SPLIT = os.path.join(REPO, "experiments", "split.json")
SEED = 2680

LANG = {"flipt-io/flipt": "go", "gravitational/teleport": "go", "future-architect/vuls": "go",
        "navidrome/navidrome": "go", "internetarchive/openlibrary": "python",
        "qutebrowser/qutebrowser": "python", "ansible/ansible": "python",
        "element-hq/element-web": "ts", "protonmail/webclients": "ts"}


def main():
    os.makedirs(DEV, exist_ok=True)
    for name in ("dispatcher", "evaluation_scripts", "madsOpt.py"):
        src, dst = os.path.join(A3, name), os.path.join(DEV, name)
        if os.path.isdir(src):
            shutil.copytree(src, dst, dirs_exist_ok=True)
        else:
            shutil.copy(src, dst)
    pool = {}
    for tag, root in (("a3", A3), ("a4", A4)):
        tasks = json.load(open(os.path.join(root, "evaluation_scripts", "agent_task_input.json")))
        for key, entry in tasks.items():
            pool[f"{tag}_{int(key):02d}"] = entry
    assert len(pool) == 30
    if os.path.exists(SPLIT):
        split = json.load(open(SPLIT))
    else:
        keys = sorted(pool)
        rng = random.Random(SEED)
        rng.shuffle(keys)
        heldout, tuning = sorted(keys[:10]), sorted(keys[10:])
        smoke = []
        for lang in ("go", "python", "ts"):
            smoke.append(rng.choice([k for k in tuning if LANG[pool[k]["repo"]] == lang]))
        split = {"seed": SEED, "tuning": tuning, "heldout": heldout, "smoke": sorted(smoke)}
        os.makedirs(os.path.dirname(SPLIT), exist_ok=True)
        json.dump(split, open(SPLIT, "w"), indent=2)
    os.makedirs(os.path.join(REPO, "dev", "tasks"), exist_ok=True)
    sets = dict(split, all=sorted(pool))
    for name in ("tuning", "heldout", "smoke", "all"):
        subset = {k: pool[k] for k in sets[name]}
        json.dump(subset, open(os.path.join(REPO, "dev", "tasks", f"{name}.json"), "w"), indent=1)
        langs = [LANG[pool[k]["repo"]] for k in sets[name]]
        print(f"{name}: {len(subset)} tasks", {l: langs.count(l) for l in ("go", "python", "ts")})
    # the runner reads evaluation_scripts/agent_task_input.json; default it to the full pool
    shutil.copy(os.path.join(REPO, "dev", "tasks", "all.json"),
                os.path.join(DEV, "evaluation_scripts", "agent_task_input.json"))
    name_file = os.path.join(DEV, "dispatcher", "student_name.json")
    json.dump({"first_name": "Local", "last_name": "Dev"}, open(name_file, "w"), indent=2)


if __name__ == "__main__":
    main()
