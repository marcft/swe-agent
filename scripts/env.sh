#!/usr/bin/env bash
# Source this before running the course runner:   source scripts/env.sh
#
# It sets the non-secret settings for running on Anthropic models as stand-ins for the course's
# three tiers, and starts the local API relay (scripts/api_relay.py) if it is not running.
# The key itself is never stored in this repository: it must already be in the environment
# as CS2680_API_KEY (in a Claude Code cloud session, set it as an environment variable in the
# environment's settings; do not name it ANTHROPIC_API_KEY, which the session itself may read).

if [[ -z "${CS2680_API_KEY:-}" ]]; then
  echo "env.sh: CS2680_API_KEY is not set. Add it to the environment's settings and start a new session." >&2
  return 1 2>/dev/null || exit 1
fi

# Stand-ins, matched to the course's price points (see docs/DESIGN.md):
#   expert   $2.00 / $0.10 cached / $10.00   -> Claude Sonnet 5 ($2.00 / $10.00; one step below
#                                              Sonnet 5.5 on purpose, so results carry upward)
#   standard $0.08 / $0.004 / $0.28          -> Claude Haiku 5.5  ($0.10 / $0.50)
#   starter  $0.01 / $0.0005 / $0.04         -> no close match; Haiku 5.5 again
# The course's standard tier is probably much weaker than Haiku 5.5. For a pessimistic check,
# run with CS2680_MODEL_STANDARD=claude-haiku-4-5 ($1.00 / $5.00): the weakest Anthropic model
# still served, at about ten times the real cost. Older Haikus are retired.
export CS2680_MODEL_EXPERT="${CS2680_MODEL_EXPERT:-claude-sonnet-5}"
export CS2680_MODEL_STANDARD="${CS2680_MODEL_STANDARD:-claude-haiku-5-5}"
export CS2680_MODEL_STARTER="${CS2680_MODEL_STARTER:-claude-haiku-5-5}"

# One host-only cache (task data, portable pythons, wheels) shared by the submission tree and the
# dev tree, outside both, so images and assets are prepared once.
export A3_CACHE="${A3_CACHE:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/.cache/cs2680_a3}"

# The relay listens on the Docker bridge gateway so nested containers can reach it.
_here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
_gw="$(docker network inspect bridge -f '{{(index .IPAM.Config 0).Gateway}}' 2>/dev/null || true)"
if [[ -z "$_gw" ]]; then
  echo "env.sh: Docker is not running (try scripts/start_docker.sh)." >&2
  return 1 2>/dev/null || exit 1
fi
export RELAY_BIND="$_gw" RELAY_PORT="${RELAY_PORT:-8787}"
export RELAY_USAGE_LOG="${RELAY_USAGE_LOG:-$_here/../.cache/usage/relay_usage.jsonl}"
mkdir -p "$(dirname "$RELAY_USAGE_LOG")"
export A3_API_UPSTREAM="http://$_gw:$RELAY_PORT"

if ! curl -s -o /dev/null -m 3 "http://$_gw:$RELAY_PORT/" 2>/dev/null; then
  nohup python3 "$_here/api_relay.py" >"${RELAY_LOG:-$_here/../.cache/usage/api_relay.log}" 2>&1 &
  sleep 1
fi
echo "env.sh: upstream $A3_API_UPSTREAM -> ${RELAY_UPSTREAM:-https://api.anthropic.com}; expert=$CS2680_MODEL_EXPERT standard=$CS2680_MODEL_STANDARD starter=$CS2680_MODEL_STARTER"
unset _here _gw
