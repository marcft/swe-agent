#!/usr/bin/env bash
# Start the Docker daemon if it is not already running (Claude Code cloud sessions ship the
# daemon stopped). Safe to run repeatedly. Needs root, which cloud sessions have.
set -euo pipefail

if docker info >/dev/null 2>&1; then
  echo "docker: already running"
  exit 0
fi

LOG="${DOCKERD_LOG:-/tmp/dockerd.log}"
nohup dockerd >"$LOG" 2>&1 &
for _ in $(seq 1 30); do
  if docker info >/dev/null 2>&1; then
    echo "docker: started (log: $LOG)"
    exit 0
  fi
  sleep 1
done
echo "docker: daemon did not come up in 30 s; see $LOG" >&2
exit 1
