# Notes

Running state for whoever picks this up next. Newest entries first.

## 2026-11-29: repository prepared, nothing built yet

**State.** Design and brief are written (`docs/DESIGN.md`, `PROMPT.md`). No harness code exists:
`assignment3/starter_code/src/` still holds the course's untouched starter, which fixes nothing.
No model call has been made and no task has been run.

**Verified today, in a Claude Code cloud session (4 CPUs, 15 GB RAM, 60 GB free disk).**

- `scripts/bootstrap.sh` fetches both starter archives. Task lists: 5 (A3 starter) and 25 (A4
  starter), no overlap.
- `scripts/start_docker.sh` brings the daemon up. Nested containers ran with `--cpus 1
  --memory 4g --network none`, an `--internal` network could be created, and the task image
  registry (ghcr.io) answered a manifest request.
- `scripts/api_relay.py`, bound to the Docker bridge gateway, was reached from a nested
  container and forwarded to `api.anthropic.com`, which answered 401 for a dummy key. So the
  path container -> relay -> API works up to authentication.
- HTTPS straight from a nested container fails certificate verification (the session proxy
  re-terminates TLS), which is why the relay exists.

**Stand-in models.** Expert = `claude-sonnet-5` (the course's expert prices; one step below
Sonnet 5.5 on purpose). Standard and starter = `claude-haiku-5-5`, with `claude-haiku-4-5` as
the pessimistic standard-tier check.

**Spend cap.** `DEV_BUDGET_USD` is 170: real dollars for the whole project, set by the owner on
2026-11-29. Report at 80% (136) and stop at the cap.

**Not yet verified.**

- `scripts/env.sh` end to end with a real key, and the runner's own egress check against the
  relay (`run_all.py --limit 0`).
- `prepare_images.sh` on this machine: image sizes and whether 30 task images fit on disk.
- Whether five 1-CPU sandboxes plus three gradings run acceptably on 4 CPUs. Expect time
  numbers from this machine to be pessimistic.
- Everything about the models: tool-call behaviour, speed, rate limits, grading latency.

**Known limits of the stand-in setup.**

- Anthropic's OpenAI-compatible endpoint has no prompt caching and ignores `reasoning_effort`
  and `seed`; a temperature below 1 returns 400 on current models, and forced `tool_choice` on Sonnet 5.5 and newer. The native
  `/v1/messages` path has caching and effort control and is reachable through the same relay.
- The standard-tier stand-in (Haiku 5.5) is probably much stronger than the course's. Haiku 4.5 is
  the weakest Anthropic model still served and is the pessimistic check, at about ten times the
  real cost. Results should be reported for both.
- The course's real models and API are not available here, so results are indicators, not a rank.

**Next.** The recon phase in `PROMPT.md`: probe the three models and measure grading latency
and in-sandbox build times, then write `notes/RECON.md` before committing to the design.
