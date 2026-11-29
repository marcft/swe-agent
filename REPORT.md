# Report: a harness for CS2680 Assignment 3, built and measured outside the course

@@KEY_NUMBERS@@

## What this is, and what it is not

- A harness for Assignment 3 ("Mads-Opt: harness competition"), built after the leaderboard
  closed by someone not enrolled in the course, to be shown to the instructor.
- It was run with the course's own runner, unmodified (`dispatcher/`, `madsOpt.py`,
  `evaluation_scripts/` as fetched from the course site), under the course's limits scaled by task
  count: 5 tasks open, 3 gradings at once, 4 h and $10 for 26 tasks.
- The models are stand-ins, because there is no course API key:

  | Course tier | Stand-in | Why |
  | --- | --- | --- |
  | Expert ($2.00 / $0.10 cached / $10.00 per 1M tokens) | Claude Sonnet 5, low reasoning effort | Same list price as the course's expert tier; one model generation below the current Sonnet on purpose |
  | Standard ($0.08 / $0.004 / $0.28) | Claude Haiku 5.5 | Closest price point |
  | Standard, pessimistic | Claude Haiku 4.5 | The weakest model still served; solves about 40% of the tuning tasks alone, which is closer to what the leaderboard suggests for the course's cheap tier |
  | Starter | not used | |

- The tasks are the 30 public starter tasks (5 from the A3 starter, 25 from the A4 starter), not
  the 26 leaderboard tasks, which are different and described as harder.
- Every dollar figure is priced with the course's price table from the token usage the API itself
  returned (logged by a relay outside the agent), so it is what a course account would have been
  charged for the same tokens. Cache writes are priced as ordinary input. The real bill on the
  stand-in provider is given separately.
- So the numbers below are local indicators on different tasks and different models. They are not
  a leaderboard result and say nothing certain about a rank.

@@RESULTS@@

## How the harness works

One Python package (`assignment3/starter_code/src/`, standard library plus the `openai` package).
Five worker threads keep five tasks open. Each task climbs a ladder, and the hidden tests decide
at every rung:

1. **Context pack, no model call.** One sandbox round trip collects the language and toolchain,
   the layout, which paths named in the task exist, and where each identifier quoted in the task
   occurs today (or that it occurs nowhere and must be created exactly as written).
2. **One attempt by the standard model, bounded by time (300 s).** A single agent with four
   tools: `bash`, `view` (numbered line ranges), `edit` (exact-match replace with a syntax check)
   and `submit`. When it submits, or its time is up, the harness builds the patch itself and
   grades it.
3. **The expert, only on evidence.** If that patch fails, the expert starts in a fresh context
   on a clean checkout, with the task, the context pack, and a short note on how the earlier
   attempt ended and which files it touched, but not its diff. It has 40 steps and 600 s.
4. **Repair rounds.** If the expert's patch fails, it continues its own trajectory, told what the
   two counts most likely mean (all tests failing points at something structural: the patch did
   not apply, a package does not build, a name from the interface is missing; some failing points
   at an unmet requirement or a regression, and at running the existing tests of the changed
   code). At most two repair rounds and four gradings per task.

A pass at any rung ends the task. Everything else is plumbing around that:

- **The patch is built by the harness**, not by the dispatcher's `git add -N . && git diff`. It
  contains source changes only: the verifier resets test files and modified fixture, mock and
  snapshot paths before applying the hidden tests, so such changes cannot help and can break the
  grading. Scratch files and build products are left out. The diff is fetched as bytes.
- **A gate before every grading**, without model tokens: the patch is not empty, the touched Go
  packages build and the touched Python files compile, and every path and name the task's
  `interface` text announces exists.
- **Git history is off limits.** The shell tool refuses history commands, other refs and paths
  into `.git`. The three images that were checked hold one ref and no commit outside the checked-
  out commit's ancestry, so there was nothing to find, but the guard does not rely on that.
- **Two transports behind one client.** Native Messages when the endpoint answers a probe made
  before the run clock starts, otherwise chat completions through the `openai` package, which is
  what the course's API speaks. Optional request parameters the API refuses are dropped and the
  call retried. Outages are retried until the attempt's own deadline instead of failing the task.
- **History is append-only** behind a fixed system prompt, so a caching API re-reads it at the
  cached price. If an attempt sees three large prompts in a row with no cached token, it
  concludes the API does not cache and shortens old tool results from then on.
- **Limits.** A cost ledger prices every call from the returned usage; no new model work starts
  past 93% of the run budget; shell commands cannot outlive their attempt; every task ends in
  `done(k)` whatever happened.

## What was tried, kept and reverted

Each round had one hypothesis, written down before its result (`experiments/ROUNDS.md`); every
scored run is a row in `experiments/results.tsv`.

| Round | Change | Result on the 15-task tuning batch | Decision |
| --- | --- | --- | --- |
| Baselines | Standard alone; expert alone | See the table above | |
| 1 | Submit the first draft before any local build or test | 12/15 (3 lost), no time gained: the model skipped the existing tests that catch regressions | Reverted |
| 2 | Grade every submission in the background while the agent keeps verifying | 15/15, no time gained: the model never submitted before its own verification was done | Reverted |
| 3 | Grade a snapshot of the tree while a long command runs | 13/15, no time gained: gradings ran next to the builds on a saturated host and took twice as long in total | Reverted |
| 4 | Grade the tree before the first slow command runs | 14/15, within noise: passes ended tasks in a third of the time, failed pre-gradings cost 150-450 s each | Reverted |
| 5 | The starting design as written, weak cheap tier: two parallel candidates of 25 steps, expert on a timer, near-miss diff applied to the expert's tree, 20 expert steps | 8/15, worse than the expert alone (11/15) | Refuted |
| 6 | Ladder v2: one time-bounded standard attempt, expert only after a failed grading, clean tree, no diff, 40 steps, two repair rounds | 15/15 on both pairings, twice on the weak one | Kept |
| 7 | Shorten old observations when the API does not cache | @@ROUND7@@ | @@ROUND7_DECISION@@ |

What rounds 1 to 4 taught: on this machine the time per task is build and grading time, not
model time (the model needs 10-75 s per task), and the host is saturated, so only a change that
removes work can save time. The plain loop already does the least work.

What round 5 taught, from the per-attempt timelines of all 15 tasks:

- A step cap is the wrong budget for a cheap model that takes many small steps. Twenty-four of
  thirty standard attempts were cut off mid-work at 25 steps, after 30-60 s.
- Handing the expert a weak model's near-miss diff anchors it. On the four tasks where that diff
  was applied to its tree, the expert solved one; from a clean tree it solves three of those four.
- A timer that starts the expert next to two candidates puts three agents on one CPU.
- Repair rounds told only the two counts do convert: in the two ladder v2 runs on the weak
  pairing, 3 tasks and 1 task passed on an expert repair round.

A fresh-context review of `src/` before the freeze reported 13 defects; the confirmed ones were
fixed before the final runs (retries that gave up after a minute of outage, truncated tool calls
that would have been executed, patches fetched through a capped text channel, exclusions wider
than the verifier's, bypasses of the history guard, work done after the last submit not graded
at the deadline).

## Deviations from the starting design

| Starting design | What was built | Why |
| --- | --- | --- |
| Two or three parallel standard candidates in worktrees | One standard attempt (worktrees exist in `trees.py` and are used when the main checkout is busy) | Round 5; candidates share one CPU, and the cheap attempt is not the bottleneck |
| Rung-1 cap of 25 steps and 4 minutes | 300 s, with 60 steps as a loose guard | Round 5: steps are not comparable across models |
| Expert on a failed grading or a 4-minute timer | On a failed grading only (the timer is a config key, off) | Round 5; a timer would also start the expert on most tasks a strong cheap tier solves by itself |
| Expert gets candidates' diffs, near misses pre-applied | Clean tree, no diff, a note on files and outcome | Round 5 |
| Expert capped at 20 steps, one follow-up | 40 steps, two repair rounds | Round 5: alone it needs 12-45 steps; repair rounds convert |
| Streamed responses, tool calls dispatched as they complete | Whole responses | Model time is 10-75 s of a task that takes minutes; not worth the code |
| Masking of old observations at a token threshold | Only when the API is seen not to cache | Contexts stay under 35k tokens and cached input is nearly free |
| Background build warm-up, grading before or during verification | Warm-up implemented but off and untested; four grading-order variants reverted | Rounds 1-4 |
| Requirement audit by a model before submitting | Not built: the prompt asks the agent to re-read the requirements against its diff | First submissions of the strong cheap tier already pass; the weak tier's are repaired by the expert |
| Harness-side grading queue ordered by likelihood of passing | First come, first served, at most three at once | No evidence yet that order matters more than count |
| Pacing governor with target and floor budgets | Hard stops only (93% of budget, 3 h 45 min) | Spend stayed at a tenth to a quarter of the budget |
| In-run memory per repository, idle workers hedging the last tasks | Not built | No round pointed at them |

## Limits of these numbers

- **Machine.** All timings come from one Claude Code cloud session with 4 CPUs and 15 GB, where
  the runner wants five 1-CPU sandboxes plus three gradings. Gradings took 5-450 s depending on
  what else was running. Times are upper bounds for a machine with enough cores.
- **Tasks.** The starter tasks are easier than the leaderboard's are said to be: the strong cheap
  stand-in solves nearly all of them alone.
- **Models.** Haiku 5.5 as the cheap tier flatters any design; it is stronger on these tasks than
  the expert stand-in at low effort. The Haiku 4.5 pairing is the one that resembles a weak cheap
  tier with a stronger expensive one, and the ladder was designed there.
- **Sample.** 15 + 5 tuning tasks and 10 held-out tasks. Two identical runs of the strong cheap
  tier alone agreed on all 15 outcomes, but later runs showed single flips; a difference of one
  solve means nothing.
- **Disk.** The 30 task images do not fit on the session's disk at once, so the tuning set was
  run as two batches (15 and 5 tasks, split by image size) and the held-out set as a third. A
  "20-task" figure adds the two batches' solves, dollars and seconds.
- **Caching.** Reported runs used the native Messages transport, where prompt caching works and
  cached input is priced at the course's cached rate. The provider's chat-completions endpoint
  does not cache; see the chat-transport rows for what that costs.
- **One accident.** While checking the starter files, the first 1,500 characters of the course's
  `task_test.json` (test names of one starter task) were printed once. Nothing from it was used,
  and the agent container never sees that file (the runner masks it).

@@NEXT@@
