#!/usr/bin/env bash
# Fetch the course's starter (runner, dispatcher, sandbox, task list) around the harness in
# assignment3/starter_code/src/. The starter is the course's code and is not redistributed here.
# Safe to run again: files that already exist in src/ are never overwritten.
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ -f assignment3/starter_code/evaluation_scripts/run_all.py ]]; then
  echo "starter already present"
  exit 0
fi
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
curl -fsSL --retry 3 -o "$tmp/a3.tar.gz" "${COURSE_BASE_URL:-https://cs2680.com/assignments}/assignment3.tar.gz"
tar -xzf "$tmp/a3.tar.gz" -C "$tmp"
for f in assignment3/starter_code/src/*.py; do rm -f "$tmp/$f"; done   # keep the harness's own files
mkdir -p assignment3
cp -a "$tmp/assignment3/." assignment3/
echo "starter fetched. Next: bash assignment3/starter_code/evaluation_scripts/prepare_images.sh"
