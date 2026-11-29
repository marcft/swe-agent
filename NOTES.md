# Notes

Running state for whoever picks this up next. Newest entries first.

## 2026-11-29 (later): harness built, recon done, baselines running

**Where things are.** `assignment3/starter_code/src/` now holds a working harness (see "Code map"
below). Recon is written up in `notes/RECON.md`. The 30-task pool is split in
`experiments/split.json`; every scored run is a row in `experiments/results.tsv`.

**How to run anything.**

```bash
bash scripts/bootstrap.sh && bash scripts/start_docker.sh
python3 scripts/make_dev.py                 # dev/starter_code + dev/tasks/*.json (split is reused)
source scripts/env.sh                       # relay (logs API usage), model ids, A3_CACHE
python3 scripts/images.py use tuning_main   # rotate task images: only ~15 fit on disk
python3 scripts/dev_run.py --set tuning_main --name <run> [-o key=value ...]
python3 scripts/log_result.py --label <label> --hypothesis ... --decision ... runs/<run>
python3 scripts/spend.py                    # real dollars so far vs DEV_BUDGET_USD
python3 scripts/trace.py runs/<run>/madsOpt_logs/<k>/harness.jsonl   # one task's timeline
```

`dev_run.py` runs the unmodified course runner in `dev/starter_code` with the leaderboard limits
scaled by task count (4 h and $10 for 26 tasks), archives outputs to `runs/<run>/` (gitignored:
grader output) and scores them with `scripts/score_run.py` from the runner's result files and the
relay's usage log, never from what the agent reports.

**Decisions so far, and why.**

- Disk: Docker was switched to the classic overlay2 store (`/etc/docker/daemon.json`,
  `containerd-snapshotter: false`) to drop the compressed copy of every layer. Still only ~15
  images fit, so the tuning set is two disk batches: `tuning_main` (15) and `tuning_heavy` (5).
  A new session must redo this switch before pulling.
- The split was drawn once at random (seed 2680): 20 tuning, 10 held-out. The held-out set has
  no TypeScript task; that is how the draw came out and it was not redrawn.
- Transport: native Messages when the endpoint answers (probe before the clock starts), else
  chat completions. All results so far used native Messages.
- Model calls are not streamed (deviation from the starting design): replies are short, the
  measured model time per task is 20-70 s against minutes of build and grading time, and a
  whole-reply request keeps thinking blocks byte-exact for replay. Early tool dispatch is not
  worth its code here; revisit only if model time becomes the bottleneck.
- No masking of old observations yet: observed contexts stay under 30k tokens.
- Pushes go to `claude/exciting-hopper-rbop89`, the branch this cloud session is allowed to
  push to, not to `main` as the brief says. Merge it or tell the next session otherwise.

**Baseline findings (tuning_main, 15 tasks, native transport, this 4-CPU machine).**

- Standard model alone (Haiku 5.5, one attempt, one grading): 15/15 solved, $0.0043 and 95 s per
  solved task at course prices. The stand-in cheap tier is far stronger than the course's is
  likely to be; decisions must be checked with Haiku 4.5 as the standard tier.
- Time is build time. Per task the model needs 10-75 s in total; Go builds on the 1-CPU sandbox
  and the grading (50-250 s under load) take the rest. In the slowest task the edits were
  finished after 24 s and the next 16 minutes went to cold Go builds that timed out.

**Spending plan (real dollars, cap 170).** Measured: one standard-solo pass over 15 tasks with
Haiku 5.5 costs $0.12. Expected: the same with Haiku 4.5 about $1.5; an expert-solo pass $3-6.
Plan: baselines (2 standard, 1 pessimistic standard, 1-2 expert) about $12; up to 15 experiment
rounds on tuning_main at $0.2-3 each, about $25; heavy-batch passes at milestones about $10;
freeze checks with Haiku 4.5 about $10; held-out final (3 runs, expert-solo baseline, pessimistic
check) about $15. Total about $75, leaving a wide margin. `experiments/spend.json` is current.

**Code map (`assignment3/starter_code/src/`).**

| File | Holds |
| --- | --- |
| `agentic_loop.py` | `Agent` (worker pool), `TaskRunner` (the ladder, event loop, grading), `TaskLog` |
| `solver.py` | `Attempt`: one agent's tool-calling loop, resumable with feedback |
| `llm.py` | Model client: retries, pricing, trace; `MessagesChat` and `CompletionsChat` transports |
| `tools.py` | Tool schemas, the shell/view/edit runner, the git-history guard |
| `gate.py` | Source-only patch builder, compile and interface checks |
| `context_pack.py` | Rung 0: repository facts in one sandbox round trip, warm-up command |
| `trees.py` | Extra git worktrees for parallel attempts |
| `prompts.py`, `config.py`, `governor.py` | Prompts, every tunable, cost ledger and limits |
| `sandbox.py`, `sandbox_server.py` | Sandbox client and server (added `/view`, `/edit`, `/batch`) |

**Next.** Finish baselines (repeat, pessimistic standard, expert-solo), then experiment rounds,
first hypothesis: grading the first draft in the background while the agent verifies cuts
seconds per solve by a quarter or more without losing solves (`async_submit`).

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
