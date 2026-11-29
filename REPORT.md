# Report: a harness for CS2680 Assignment 3, built and measured outside the course

## Key numbers

The frozen harness (tag `freeze-v2`, commit 7aeae04) on the 10 held-out tasks, which were never
used for tuning. Course runner, course limits scaled to 10 tasks ($3.85 and 5,538 s per run),
course prices, native Messages transport, one 4-CPU machine.

| | Solved | $ / solved | s / solved | Run total |
| --- | --- | --- | --- | --- |
| **Ladder, Haiku 5.5 + Sonnet 5, run 1** | **8/10** | **0.104** | **111.3** | $0.83, 891 s |
| **run 2** | **8/10** | **0.095** | **110.5** | $0.76, 884 s |
| **run 3** | **8/10** | **0.157** | **128.2** | $1.26, 1,025 s |
| **mean of the three** | **8.0** | **0.119** | **116.7** | |
| Ladder, Haiku 4.5 + Sonnet 5 (pessimistic cheap tier), one run | 8/10 | 0.115 | 116.8 | $0.92, 934 s |
| Baseline: expert alone, low effort | 6/10 | 0.188 | 128.6 | $1.13 |
| Baseline: expert alone, high effort | 6/10 | 0.474 | 171.2 | $2.84 |
| Baseline: standard alone, Haiku 5.5 | 8/10 | 0.007 | 105.3 | $0.05 |
| Baseline: standard alone, Haiku 4.5 | 5/10 | 0.024 | 138.9 | $0.12 |

Against the brief's criteria:

- **Minimum met.** All three runs finished inside budget and time, all three are inside the floor
  box (under $0.31 and under 340 s per solved, solves above 16/26 = 61.5%), and their mean solve
  count (8) is above the expert-alone baseline on the same tasks (6, at either effort).
- **Target, by metric.** Solves: 80% on the held-out set against the target's 81% (21 of 26); on
  the 20 tuning tasks the same harness solved 20. Cost: mean $0.119 against $0.15; two of three
  runs under, one at $0.157. Time: 110-128 s against 157 s, on a machine that is short of cores.
- **What bound.** Solves were bound by two tasks that nothing solved: over 8 runs, six
  configurations and 37 gradings, one failed 1 of its 2 hidden tests every time and the other
  failed 2 to 4 of 8 in all gradings but one. Cost was bound by those same two tasks: 54%, 80% and
  96% of the three ladder runs' dollars (73% overall) went into expert attempts and repair rounds
  on them. Time was bound by builds on the 1-CPU sandboxes and by gradings that share four cores
  with them.
- **What the ladder did not do.** With Haiku 5.5 as the cheap tier, the cheap model alone solved
  the same 8 held-out tasks for $0.007 per solved. On this pairing the expert rung added cost and
  no solve. The ladder earns its keep when the cheap tier is weak: with Haiku 4.5 it lifts 5 solves
  to 8 on the held-out set and 9 to 20 on the tuning set, at $0.08-0.12 per solved, which is below
  the expert alone on both sets.

Real spend on the stand-in provider for the whole project: $51.62 of the $170 cap
(`experiments/spend.json`).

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

## Results in full

All figures below are computed by `scripts/score_run.py` from the runner's result files and the
relay's usage log, and can be regenerated with `scripts/report_tables.py`. "gr" is the number of
gradings a task used.

### Tuning set (20 tasks, used for all design decisions)

| Run | Solved | $ / solved | s / solved | Run total $ | Gradings |
| --- | --- | --- | --- | --- | --- |
| Ladder v2, Haiku 5.5 + Sonnet 5 | 20/20 | 0.0146 | 104.8 | 0.29 | 21 |
| Ladder v2, Haiku 4.5 + Sonnet 5 (main batch run a) | 20/20 | 0.0863 | 136.3 | 1.73 | 33 |
| Ladder v2, Haiku 4.5 + Sonnet 5 (main batch run b) | 20/20 | 0.0828 | 132.2 | 1.66 | 31 |
| Standard alone, Haiku 5.5 | 20/20 | 0.0041 | 100.5 | 0.08 | 20 |
| Standard alone, Haiku 4.5 | 9/20 | 0.0234 | 202.5 | 0.21 | 20 |
| Expert alone, Sonnet 5 low effort | 16/20 | 0.1236 | 120.6 | 1.98 | 20 |
| Ladder v1 (starting design), Haiku 4.5 + Sonnet 5, main batch only | 8/15 | 0.1461 | 253.9 | 1.17 | 34 |

The 20-task rows add the 15-task main batch and the 5-task heavy batch (see Limits). The heavy
batch was run once per configuration, so both weak-pairing rows share one heavy-batch run. An
unchanged repeat of the standard-alone run on the main batch gave 15/15 both times and 95.3 s
against 82.5 s per solved: treat time differences under about 15% as noise.

Per task (L = ladder v2, S = standard alone, X = expert alone; 55 / 45 = Haiku 5.5 / 4.5):

| Task | Repository | L55 | L45 run a | L45 run b | S55 | S45 | X |
| --- | --- | --- | --- | --- | --- | --- | --- |
| a3_04 | element-web | pass 293 s, 1 gr | pass 555 s, 2 gr | pass 683 s, 2 gr | pass 178 s, 1 gr | FAIL 170 s, 1 gr | pass 352 s, 1 gr |
| a4_02 | flipt | pass 434 s, 1 gr | pass 434 s, 1 gr | | pass 773 s, 1 gr | pass 464 s, 1 gr | pass 624 s, 1 gr |
| a4_03 | flipt | pass 1029 s, 2 gr | pass 442 s, 1 gr | pass 394 s, 1 gr | pass 610 s, 1 gr | FAIL 350 s, 1 gr | pass 810 s, 1 gr |
| a4_04 | teleport | pass 380 s, 1 gr | pass 432 s, 1 gr | pass 360 s, 1 gr | pass 340 s, 1 gr | pass 229 s, 1 gr | pass 166 s, 1 gr |
| a4_05 | teleport | pass 471 s, 1 gr | pass 614 s, 3 gr | pass 835 s, 3 gr | pass 240 s, 1 gr | FAIL 299 s, 1 gr | FAIL 253 s, 1 gr |
| a4_06 | teleport | pass 386 s, 1 gr | pass 416 s, 1 gr | pass 656 s, 2 gr | pass 454 s, 1 gr | pass 476 s, 1 gr | FAIL 247 s, 1 gr |
| a4_07 | teleport | pass 100 s, 1 gr | pass 269 s, 1 gr | | pass 98 s, 1 gr | pass 278 s, 1 gr | pass 114 s, 1 gr |
| a4_08 | vuls | pass 899 s, 1 gr | pass 1445 s, 2 gr | pass 1411 s, 2 gr | pass 1002 s, 1 gr | FAIL 925 s, 1 gr | FAIL 1005 s, 1 gr |
| a4_09 | vuls | pass 645 s, 1 gr | pass 923 s, 3 gr | pass 666 s, 2 gr | pass 761 s, 1 gr | FAIL 414 s, 1 gr | pass 453 s, 1 gr |
| a4_10 | vuls | pass 889 s, 1 gr | pass 730 s, 1 gr | pass 576 s, 1 gr | pass 888 s, 1 gr | pass 900 s, 1 gr | pass 827 s, 1 gr |
| a4_11 | vuls | pass 663 s, 1 gr | pass 743 s, 2 gr | pass 631 s, 2 gr | pass 420 s, 1 gr | FAIL 418 s, 1 gr | pass 425 s, 1 gr |
| a4_13 | openlibrary | pass 116 s, 1 gr | pass 69 s, 1 gr | pass 55 s, 1 gr | pass 22 s, 1 gr | pass 88 s, 1 gr | pass 35 s, 1 gr |
| a4_14 | qutebrowser | pass 129 s, 1 gr | pass 213 s, 1 gr | pass 228 s, 1 gr | pass 51 s, 1 gr | pass 158 s, 1 gr | pass 73 s, 1 gr |
| a4_17 | webclients | pass 645 s, 1 gr | pass 739 s, 1 gr | | pass 590 s, 1 gr | pass 603 s, 1 gr | pass 741 s, 1 gr |
| a4_18 | webclients | pass 406 s, 1 gr | pass 768 s, 2 gr | | pass 386 s, 1 gr | FAIL 420 s, 1 gr | pass 468 s, 1 gr |
| a4_19 | webclients | pass 251 s, 1 gr | pass 585 s, 2 gr | | pass 266 s, 1 gr | FAIL 233 s, 1 gr | pass 131 s, 1 gr |
| a4_20 | ansible | pass 113 s, 1 gr | pass 313 s, 1 gr | pass 209 s, 1 gr | pass 104 s, 1 gr | pass 151 s, 1 gr | FAIL 95 s, 1 gr |
| a4_21 | ansible | pass 161 s, 1 gr | pass 439 s, 3 gr | pass 368 s, 2 gr | pass 190 s, 1 gr | FAIL 165 s, 1 gr | pass 191 s, 1 gr |
| a4_22 | element-web | pass 90 s, 1 gr | pass 536 s, 2 gr | pass 360 s, 1 gr | pass 174 s, 1 gr | FAIL 362 s, 1 gr | pass 260 s, 1 gr |
| a4_23 | element-web | pass 243 s, 1 gr | pass 643 s, 2 gr | pass 586 s, 2 gr | pass 206 s, 1 gr | FAIL 386 s, 1 gr | pass 282 s, 1 gr |

### Held-out set (10 tasks, run only with the frozen harness)

| Task | Repository | Ladder 5.5, run 1 | run 2 | run 3 | Ladder 4.5 | Standard 5.5 alone | Standard 4.5 alone | Expert low | Expert high |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| a3_00 | openlibrary | FAIL 257 s, 4 gr | FAIL 242 s, 4 gr | FAIL 294 s, 4 gr | FAIL 441 s, 4 gr | FAIL 109 s, 1 gr | FAIL 163 s, 1 gr | FAIL 100 s, 1 gr | FAIL 323 s, 1 gr |
| a3_01 | flipt | pass 781 s, 2 gr | pass 517 s, 1 gr | pass 1022 s, 3 gr | pass 902 s, 2 gr | pass 740 s, 1 gr | FAIL 458 s, 1 gr | pass 728 s, 1 gr | FAIL 557 s, 1 gr |
| a3_02 | vuls | pass 629 s, 1 gr | pass 648 s, 1 gr | pass 648 s, 1 gr | pass 880 s, 1 gr | pass 836 s, 1 gr | FAIL 650 s, 1 gr | FAIL 765 s, 1 gr | FAIL 1020 s, 1 gr |
| a3_03 | teleport | pass 123 s, 1 gr | pass 114 s, 1 gr | pass 121 s, 1 gr | pass 253 s, 1 gr | pass 133 s, 1 gr | pass 267 s, 1 gr | pass 387 s, 1 gr | pass 429 s, 1 gr |
| a4_00 | flipt | FAIL 879 s, 4 gr | FAIL 870 s, 4 gr | FAIL 748 s, 3 gr | FAIL 637 s, 2 gr | FAIL 280 s, 1 gr | FAIL 227 s, 1 gr | FAIL 414 s, 1 gr | FAIL 415 s, 1 gr |
| a4_01 | flipt | pass 322 s, 1 gr | pass 472 s, 1 gr | pass 698 s, 2 gr | pass 378 s, 1 gr | pass 486 s, 1 gr | FAIL 454 s, 1 gr | pass 529 s, 1 gr | pass 458 s, 1 gr |
| a4_12 | openlibrary | pass 40 s, 1 gr | pass 31 s, 1 gr | pass 30 s, 1 gr | pass 231 s, 1 gr | pass 35 s, 1 gr | pass 206 s, 1 gr | pass 32 s, 1 gr | pass 72 s, 1 gr |
| a4_15 | qutebrowser | pass 242 s, 1 gr | pass 65 s, 1 gr | pass 63 s, 1 gr | pass 208 s, 1 gr | pass 55 s, 1 gr | pass 181 s, 1 gr | pass 47 s, 1 gr | pass 164 s, 1 gr |
| a4_16 | qutebrowser | pass 96 s, 1 gr | pass 52 s, 1 gr | pass 54 s, 1 gr | pass 234 s, 1 gr | pass 42 s, 1 gr | pass 168 s, 1 gr | FAIL 45 s, 1 gr | pass 102 s, 1 gr |
| a4_24 | navidrome | pass 86 s, 1 gr | pass 220 s, 1 gr | pass 207 s, 1 gr | pass 256 s, 1 gr | pass 85 s, 1 gr | pass 230 s, 1 gr | pass 78 s, 1 gr | pass 189 s, 1 gr |

The held-out set has six Go and four Python tasks and no TypeScript task: the split was drawn
once at random (seed 2680) and not redrawn. Five of the eight held-out runs were started after a
documentation-only commit (2909bb9); `git diff 7aeae04 -- assignment3/starter_code/src` is empty
for all of them.

### The chat-completions transport

The course's grader would call chat completions, so that path was run too. The stand-in
provider's chat-completions endpoint has no prompt caching, which the course's API (it prices
cached input) presumably has.

| Run | Solved | $ / solved | s / solved |
| --- | --- | --- | --- |
| Smoke set (3 tasks), standard alone, chat completions | 3/3 | 0.0242 | 118.0 |
| The same three tasks, native transport (first smoke run) | 3/3 | 0.0042 | 124.0 |
| Heavy batch (5 tasks), ladder v2, Haiku 5.5 + Sonnet 5, chat completions | 5/5 | 0.0114 | 139.3 |
| Heavy batch, ladder v2, Haiku 4.5 + Sonnet 5, chat completions | 5/5 | 0.3675 | 202.3 |
| The same, native transport | 5/5 | 0.0409 | 155.4 |

Without caching every step re-sends the whole history at the full input price. That is harmless
on the cheap tier and expensive on the expert: one expert intervention cost $0.5-1.0 instead of
about $0.08, and the weak-pairing run stopped at its budget limit. If the course API did not
cache, the ladder with a weak cheap tier would leave the floor box on cost.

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
  into `.git`. Thirteen of the 30 images were checked by counting refs and commits: each holds one
  ref and no commit outside the checked-out commit's ancestry, so there was nothing to find, but
  the guard does not rely on that.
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
| Baselines | Standard alone; expert alone | 15/15 (Haiku 5.5), 6/15 (Haiku 4.5), 11/15 (expert) | |
| 1 | Submit the first draft before any local build or test | 12/15 (3 lost), no time gained: the model skipped the existing tests that catch regressions | Reverted |
| 2 | Grade every submission in the background while the agent keeps verifying | 15/15, no time gained: the model never submitted before its own verification was done | Reverted |
| 3 | Grade a snapshot of the tree while a long command runs | 13/15, no time gained: gradings ran next to the builds on a saturated host and took twice as long in total | Reverted |
| 4 | Grade the tree before the first slow command runs | 14/15, within noise: passes ended tasks in a third of the time, failed pre-gradings cost 150-450 s each | Reverted |
| 5 | The starting design as written, weak cheap tier: two parallel candidates of 25 steps, expert on a timer, near-miss diff applied to the expert's tree, 20 expert steps | 8/15, worse than the expert alone (11/15) | Refuted |
| 6 | Ladder v2: one time-bounded standard attempt, expert only after a failed grading, clean tree, no diff, 40 steps, two repair rounds | 15/15 on both pairings, twice on the weak one | Kept |
| 7 | Shorten old observations when the API does not cache | On the chat transport, heavy batch: 5/5, $0.363 against $0.368 per solved; prompts 30% smaller, but both runs spent up to the budget stop | Reverted |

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

## What I would try next

1. **Stop repairing when the counts do not move.** On the two unsolved held-out tasks the expert
   was sent back twice with the same count each time. In every ladder v2 run, tuning and held-out,
   no task passed on its fourth grading: the second repair round never converted. A rule "no
   second repair round unless the failing count fell after the first" would have removed one of
   the three expert phases on each hopeless task without touching a solve seen in any run. It was
   found on the held-out set, so it was not applied to the frozen harness.
2. **Do not start the expert when the cheap tier is strong.** A run can learn its cheap tier's
   first-grading pass rate from its first few tasks; when it is high, a failed grading is more
   likely a hard task than a weak attempt, and a cheap repair round by the standard model would be
   the better second step.
3. **Measure on a machine with enough cores** (five sandboxes plus three graders). Rounds 3 and 4
   lost to CPU contention, not to their idea: where the draft was right, grading it before the
   first slow build ended the task in a third of the time.
4. **An API without caching.** Trimming old observations cut prompts by 30%, not enough. A hard
   step limit for the expert in that mode, or a compact restart from the diff, would be next.
5. **The real test**: the 26 leaderboard tasks with the course's three models. Everything above
   is evidence about the mechanism, not about a rank.
