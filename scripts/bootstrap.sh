#!/usr/bin/env bash
# Fetch the course's starter archives. They are the course's code, so this repository does not
# redistribute them: only our own harness (assignment3/starter_code/src/) is tracked in git.
#
#   assignment3/                 the A3 starter, extracted in place (runner, dispatcher, task list)
#   vendor/assignment4/          the A4 starter, kept only for its 25-task list (a second dev set)
#
# Safe to run repeatedly: an existing assignment3/starter_code/src/ is never overwritten.
set -euo pipefail
cd "$(dirname "$0")/.."

BASE="${COURSE_BASE_URL:-https://cs2680.com/assignments}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

fetch() { curl -fsSL --retry 3 -m 120 -o "$2" "$1"; }

if [[ ! -f assignment3/starter_code/evaluation_scripts/run_all.py ]]; then
  echo "== fetching the A3 starter"
  fetch "$BASE/assignment3.tar.gz" "$TMP/a3.tar.gz"
  mkdir -p "$TMP/a3" && tar -xzf "$TMP/a3.tar.gz" -C "$TMP/a3"
  mkdir -p assignment3
  if [[ -d assignment3/starter_code/src ]]; then
    # keep our harness; take everything else from the archive
    rm -rf "$TMP/a3/assignment3/starter_code/src"
  fi
  cp -a "$TMP/a3/assignment3/." assignment3/
else
  echo "== A3 starter already present"
fi

if [[ ! -f vendor/assignment4/starter_code/evaluation_scripts/agent_task_input.json ]]; then
  echo "== fetching the A4 starter (for its 25-task list)"
  fetch "$BASE/assignment4.tar.gz" "$TMP/a4.tar.gz"
  mkdir -p vendor && tar -xzf "$TMP/a4.tar.gz" -C vendor
else
  echo "== A4 starter already present"
fi

python3 - <<'PY'
import json
a3 = json.load(open("assignment3/starter_code/evaluation_scripts/agent_task_input.json"))
a4 = json.load(open("vendor/assignment4/starter_code/evaluation_scripts/agent_task_input.json"))
ids3 = {t["instance_id"] for t in a3.values()}
ids4 = {t["instance_id"] for t in a4.values()}
print(f"== task lists: A3 starter {len(ids3)}, A4 starter {len(ids4)}, overlap {len(ids3 & ids4)}")
PY
echo "== done. Next: scripts/start_docker.sh, then assignment3/starter_code/evaluation_scripts/prepare_images.sh"
