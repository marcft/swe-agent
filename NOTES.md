# Notes

Running state for whoever picks this up next. Newest entries first.

## 2026-11-29 (night): done; REPORT.md is the result

**Outcome.** Frozen harness (`freeze-v2`, commit 7aeae04) on the held-out set, three runs:
8/10 each, $0.104 / $0.095 / $0.157 and 111 / 110 / 128 s per solved, all inside the floor box;
expert alone 6/10. Same harness with Haiku 4.5 as the cheap tier: 8/10, $0.115, 117 s. Full
tables and caveats in `REPORT.md`; every run in `experiments/results.tsv`.

**Checks passed.** `run_all.py --limit 0` in `assignment3/starter_code` (EGRESS OK, five
preflights ok); `assignment3/starter_code/src.zip` built from the frozen tree (gitignored);
`scripts/scan_src.py` clean; `git diff 7aeae04 -- assignment3/starter_code/src` empty.

**For the owner.**

- Everything is on branch `claude/exciting-hopper-rbop89`. `main` is untouched: the session may
  only push to its own branch. The tag `freeze-v2` could not be pushed either (the session's git
  proxy refused it); the commit hash is the reference.
- Real spend: $51.62 of the $170 cap (`experiments/spend.json`); the 80% mark was never reached.
- `runs/` (traces, grader output, patches of every run) exists only in the session's container.
- Two held-out tasks (a3_00, a4_00) were solved by no configuration. Their grader logs were not
  read. Worth a look by someone who may read them: a task defect and a hard task look the same
  from the counts.
- The first thing to do with more time is in REPORT.md under "What I would try next".

## 2026-11-29 (evening): ladder v2 frozen, held-out check in progress

**State.** Seven experiment rounds are done (`experiments/ROUNDS.md`). The harness is ladder v2:
one time-bounded standard attempt, the expert only after a failed grading, from a clean tree,
with two repair rounds. On the 20 tuning tasks it solves 20/20 with both pairings (Haiku 5.5 or
Haiku 4.5 as the cheap tier, Sonnet 5 as the expert); see the table at the end of ROUNDS.md.
`REPORT.md` is drafted; its `@@...@@` markers are filled from the held-out runs.

**What is running / next, in order.**

1. `python3 scripts/images.py use heldout a3_starter` (held-out images plus the A3 starter five).
2. A second fresh-context review of src/ (changes since commit 5ef15dc); fix what blocks, then
   tag `freeze-v2`. Nothing in src/ changes after the tag.
3. The held-out queue (`heldout_ladder_55_a/b/c`, `heldout_exp_solo_low`, `heldout_exp_solo_high`,
   `heldout_ladder_45_a`, `heldout_std_solo`, `heldout_std45_solo`), each through
   `scripts/dev_run.py --set heldout`. Held-out traces are read only after all runs are in.
4. In `assignment3/starter_code`: fill `dispatcher/student_name.json` with a neutral label, run
   `python3 evaluation_scripts/run_all.py --limit 0`, build `src.zip`, run `scripts/scan_src.py`.
5. Fill REPORT.md from `scripts/report_tables.py`; check every number against `runs/*/score.json`.

**Things a new session must know.**

- Redo the Docker storage switch before pulling images (`/etc/docker/daemon.json` with
  `{"features": {"containerd-snapshotter": false}}`, then restart dockerd). Only ~15 images fit.
- `runs/` (archives with grader output and traces) is gitignored and lives only in the session's
  container. `experiments/results.tsv` and ROUNDS.md are the durable record.
- The relay must be the current `scripts/api_relay.py`: an earlier version rewrote
  `Accept-Encoding` and made the harness fall back to the chat transport. `dev_run.py` records
  the transport each run actually used in `runs/<name>/env.json`; check it.
- Never stop processes with a pattern match while a run is live (a review subagent once nearly
  killed the sandboxes of a running evaluation with `pkill -f sandbox_server.py`).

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

**Findings so far (tuning_main, 15 tasks, native transport, this 4-CPU machine).** Details and
reasoning per round are in `experiments/ROUNDS.md`; numbers in `experiments/results.tsv`.

| Run | Cheap tier | Solved | $ / solved | s / solved |
| --- | --- | --- | --- | --- |
| standard alone (x2) | Haiku 5.5 | 15, 15 | 0.0043 | 95, 83 |
| standard alone | Haiku 4.5 | 6 | 0.027 | 202 |
| expert alone (Sonnet 5, low effort) | - | 11 | 0.145 | 107 |
| rounds 1-4: four ways to start grading earlier | Haiku 5.5 | 12-15 | ~0.005 | 80-95 |
| ladder v1 (the starting design as written) | Haiku 4.5 | 8 | 0.146 | 254 |

- The cheap stand-in (Haiku 5.5) solves nearly everything alone and is stronger than the expert
  stand-in (Sonnet 5 at low effort). The pairing that resembles the course (weak cheap tier,
  stronger expensive tier) is Haiku 4.5 + Sonnet 5; ladder decisions are made there.
- Time is build time: the model needs 10-75 s per task, Go builds on one CPU and gradings take
  the rest, and the host is saturated (5 sandboxes + 3 graders on 4 cores). Four mechanisms that
  start a grading earlier were tried and reverted: none removed enough work to beat the plain loop.
- Ladder v1 lost to the expert alone: step caps too tight for a small-step model, the weak
  model's near-miss diff anchors the expert, timer starts put three agents on one CPU.
- Setup defect found: the course's pre-warmed Go module image is built with downloads from
  proxy.golang.org, which fail inside `docker build` here (TLS interception), so the "warm" image
  of task a4_11 was the pristine one in every run up to ladder v1/v2. `scripts/images.py` now
  builds it with the session CA bind-mounted; it takes effect at the next image rotation.
- Git history in images: 13 of 30 images checked (counts only), each with one ref and no commit outside HEAD's
  ancestry. The shell tool refuses history commands regardless.

**Spending (real dollars, cap 170).** `python3 scripts/spend.py` writes `experiments/spend.json`.
A Haiku 5.5 pass over 15 tasks costs about $0.12, a Haiku 4.5 ladder pass about $4-5, an
expert-alone pass about $2. Plan for what is left: up to 8 more weak-pairing passes ($40), strong
pairing passes and smoke tests ($3), heavy batch at the freeze ($10), held-out final with both
pairings and the expert baseline ($20).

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

**Next.** Round 6 (ladder v2) on both pairings; apply the fresh-context review's findings; smoke
test the chat-completions transport; heavy batch and held-out check at the freeze; REPORT.md.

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
