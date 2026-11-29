# Experiment rounds

One hypothesis per round, written here before the run's result is known. Numbers live in
`experiments/results.tsv`; this file holds the reasoning and the decision.

Baselines (tuning_main, 15 tasks, native transport, 4-CPU cloud session; course prices):

| Run | Solved | $ / solved | s / solved |
| --- | --- | --- | --- |
| Standard alone, Haiku 5.5 (`std_solo_r1`) | 15 | 0.0043 | 95.3 |
| Standard alone, Haiku 5.5, repeat (`std_solo_r2`) | 15 | 0.0043 | 82.5 |
| Standard alone, Haiku 4.5 (`std45_solo_r1`) | 6 | 0.027 | 202.3 |
| Expert alone, Sonnet 5 low effort (`exp_solo_low_r1`) | 11 | 0.145 | 107.4 |

Noise: 0 of 15 outcomes flipped between the two identical Haiku 5.5 runs; wall-clock differed by
14% (1430 s vs 1238 s; the first overlapped a leftover recon container for about two minutes).
Treat time differences under ~15% as noise.

What the baseline traces say: per task the model itself needs 10-75 s (Haiku 5.5), builds and
tests in the 1-CPU sandbox take up to 16 minutes on Go tasks, and one grading takes 5-300 s. The
strong cheap stand-in passes every first submission, so on this pairing the only headroom is
time. With Haiku 4.5 as the cheap tier 9 of 15 first submissions fail, mostly as near misses.

## Round 1: submit first, verify after (`submit_early`)

Hypothesis. If the agent submits its first complete draft before any slow local build or test,
and the gate skips its own build check for that first submission, the grader (which is not
bound to one CPU) becomes the first verifier. On the Haiku 5.5 pairing this should cut seconds
per solve by at least 25% against 82-95 s with no solve lost. One repair round after a failed
grading (`standard_followups=1`) is enabled so that a failed draft is not the end of the
attempt; with Haiku 5.5 it should rarely fire.

Run: `r1_early_a` (then a repeat). Keep if solves stay at 15 and seconds per solve drop by more
than the noise in both repetitions.

Result. `r1_early_a`: 12/15 solved, $0.0048 and 91.1 s per solved. Three solves lost, no time
gained. Traces: told to submit first, the model skipped the existing tests that would have
caught regressions (TypeScript task: 2 of 61 failing twice), then "repaired" by guessing from the
counts in one step; on Go tasks it ran the slow build before submitting anyway. A count-only
verdict is a poor substitute for running the repository's own tests.

Decision: reverted whole (`submit_early` and its prompt removed). No repeat was run: a loss of
three solves in one run against 0 flips in two baseline runs is outside the noise.

## Round 2: grade in the background, keep verifying (`async_submit`)

Hypothesis. The time lost in the baseline is the wait between "edits finished" and "grading
started" (builds, existing tests). If every submission is graded in the background while the
same attempt carries on verifying exactly as it did before, a correct first draft ends the task
as soon as its grading returns, and an incorrect one costs nothing: the agent's own verification
continues and it can submit again. Submitting an unchanged patch a second time waits for the
pending result. Feedback after a failed grading now also tells the agent to run the existing
tests that cover its change. Expect, on the Haiku 5.5 pairing, 15/15 solved and at least 25%
fewer seconds per solve than 82-95 s. The gate's build check is skipped for background
submissions (the grader builds on more CPUs than the sandbox has).

Run: `r2_async_a`, then a repeat.

Result. `r2_async_a`: 15/15 solved, $0.0044 and 80.5 s per solved (baseline 82.5 and 95.3):
no gain. Every task was graded exactly once: even when told to submit straight away, the model
started its build or test run first and submitted afterwards (on Go: `go vet` in the background,
then `sleep 280`). The mechanism depends on the model changing a habit it does not change.

Decision: reverted whole (`async_submit`, its prompt ending and the waiting logic removed).

## Round 3: speculative snapshot grading (`speculate_after_s`)

Hypothesis. The harness does not need the model's cooperation to start a grading early. While
an attempt sits in one long tool call (a build or test run) its tree does not change, so the
tree is the agent's current draft. Once a tool call has run for 15 s the ladder builds the
source-only patch of that tree, screens it for syntax, and grades it in the background if a
grading slot is free (at most two snapshots per attempt). A pass ends the task on the spot; a
fail is passed to the agent as information and, should it later submit that same patch, it gets
the verdict at once instead of a second grading. The agent's prompt and its own verification
are unchanged from the baseline, so solves should not move. Expect 15/15 and at least 25% fewer
seconds per solve than 82-95 s on the Haiku 5.5 pairing.

Run: `r3_spec_a`, then a repeat.

Result. `r3_spec_a`: 13/15 solved, $0.0047 and 95.4 s per solved: no gain, two solves fewer.
The two failures were not caused by the mechanism (one task was submitted untested after 19 s
with no snapshot involved; the other produced the same wrong draft that failed in round 1), so
the Haiku 5.5 pairing does flip after all: 2 of 45 task outcomes so far. But the mechanism did
not pay either. Snapshot gradings ran while the sandboxes kept building, on a machine with four
cores for five sandboxes and three graders: total grading time doubled (about 3,100 s against
1,500 s in the baseline), single gradings took up to 688 s, and finished Python tasks queued
80-190 s for a grading slot.

Decision: reverted whole. Lesson: on a saturated machine a mechanism only saves time if it
removes work; running the grader next to the local build adds work.

## Round 4: grade before the first slow command (`pregrade`)

Hypothesis. Same idea as round 3, arranged so that it removes work. When an attempt is about
to run a build or test command (recognised by the command line: go build/vet/test, jest, tsc,
pytest, make, a long sleep) and its tree holds an ungraded, parseable patch, the harness grades
that patch first and only then runs the command. The sandbox is idle during the grading, so the
grader has the CPU; a draft that passes ends the task before the slow command is ever run, and
a draft that fails costs one grading and hands the agent the counts together with its command's
output. Limited to toolchains whose builds are slow on one CPU (Go, TypeScript, JavaScript),
two pre-gradings per attempt, and switched off inside a run once at least four have been seen
and fewer than 40% passed (so a weak cheap tier does not flood the grading slots). Expect 15/15
(within the flip rate) and at least 25% fewer seconds per solve than 82-95 s.

Run: `r4_pregrade_a`, then a repeat.

Result. `r4_pregrade_a`: 14/15 solved, $0.0052 and 82.7 s per solved, wall 1158 s (baseline
1238-1430 s): inside the noise. Where the draft was right the task ended in a third of the time
(72 s against 240 s on one Go task). Where it was not, each failed pre-grading cost 150-450 s,
because a grader still shares four cores with four other busy sandboxes. The sum of per-task
times fell by only 3-9%.

Decision: reverted whole. Open question, not settled here: on a host with enough cores for the
runner (five sandboxes plus three graders) a grading takes about a minute and the same mechanism
should pay clearly. That needs a larger machine to measure and is listed under "next" in the report.

Summary of rounds 1-4 (wall-clock on the strong cheap tier): nothing beat the plain loop. On
this machine total CPU work is the limit, and the plain loop already does the least of it.

## Round 5: the ladder on the weak cheap tier (`ladder_v1_45`)

From here on the cheap tier is Haiku 4.5 (`CS2680_MODEL_STANDARD=claude-haiku-4-5`), the
realistic proxy for a course standard model that solves about half the tasks. Baselines for
this pairing: standard alone 6/15 ($0.027, 202 s), expert alone 11/15 ($0.145, 107 s).

Hypothesis. The starting design as written (two standard candidates in parallel trees, 25 steps
and 4 minutes each; the expert starts on a failed grading or after 4 minutes, with a brief and
the candidates' diffs, 20 steps; one follow-up after a failed expert grading) solves at least
12 of 15, for less than $0.145 per solved, in no more than about 200 s per solved. That would
beat both single-model baselines on solves and on cost.

Run: `ladder_v1_45_a`; a repeat if the result is close to a baseline.

Result. `ladder_v1_45_a`: 8/15 solved, $0.146 and 254 s per solved, 34 gradings, wall 2032 s.
Worse than the expert alone on this pairing (11/15, $0.145, 107 s). Refuted.

What the traces show (per-attempt timeline of all 15 tasks):

- The 25-step cap ended 24 of 30 standard attempts mid-work. Haiku 4.5 takes many small steps
  (one tool call each, 1-2 s), so 25 steps is 30-60 s of work on Python and TypeScript tasks; the
  half-finished trees were graded and failed. With 50 steps the same model alone solved 6; here
  the standard rung produced 4 passes.
- Pre-applying a "near-miss" diff hurt the expert. On the four tasks where a weak patch failing
  under half the tests was applied to the expert's tree, the expert solved 1; alone, from a clean
  tree, it solves 3 of those 4. It repairs around the weak model's approach instead of doing its
  own (the design's experiment 5, refuted).
- The expert's own caps were too tight: it used 12-45 steps alone, and with 20 steps or 420 s it
  was cut off on 4 tasks, twice on Go tasks where two standard candidates were still building on
  the same single CPU.
- Timer starts put three agents on one CPU for Go builds; one expert managed 11 steps in 556 s.
- Follow-ups after a failed expert grading did convert (two tasks passed on the second or third
  grading), so the repair rung is worth keeping.
- 34 gradings for 15 tasks kept the three slots full: waits of up to 142 s for a slot.

Decision: ladder v1's parameters and the near-miss hand-over are dropped. Rebuilt as v2 below.

## Round 6: ladder v2, built from round 5's evidence (`ladder_v2_45`)

Changes against v1, all motivated above: one standard attempt instead of two; it is bounded by
time (300 s) with a loose step guard (60), not by 25 steps; the expert starts only on evidence
(the standard patch failed its grading, or the attempt ended without one), not on a timer; it
starts from the clean base commit in the main checkout, and its brief lists how the earlier
attempt ended and which files it touched but carries no diff; it gets 40 steps and 600 s and up
to two repair rounds; at most four gradings per task.

Hypothesis. On Haiku 4.5 + Sonnet 5 this solves at least 12 of 15 (the union of what the two
models solve alone is 13) for under $0.11 per solved, cheaper than the expert alone ($0.145),
at no more than about 170 s per solved. On Haiku 5.5 + Sonnet 5 it should match the standard
alone on solves (14-15) at under $0.02 per solved, and be no slower, because the 300 s bound
ends the slow local verification of drafts that already pass.

Runs: `ladder_v2_45_a` (weak pairing), `ladder_v2_55_a` (strong pairing), repeats as needed.

Result. `ladder_v2_45_a` (weak pairing): 15/15 solved, $0.1015 and 129.9 s per solved, 26
gradings. The standard attempt passed its first grading on 7 tasks; the expert solved the other
8, three of them on a repair round (two tasks that neither model solves alone were converted by
the count feedback). `ladder_v2_55_a` (strong pairing, run after the review fixes): 15/15, $0.0185
and 96.2 s per solved; the expert was needed once.

Decision: keep ladder v2. It beats the expert alone on solves (15 vs 11) and cost ($0.10 vs
$0.145) on the weak pairing and costs almost nothing extra on the strong one. A repeat on the
weak pairing with the final code follows (`ladder_v2_45_b`).

Between the two runs a fresh-context review of src/ reported 13 defects; the confirmed ones were
fixed (see the commit "apply fresh-context review fixes"). One more fix came from the traces of
`ladder_v2_55_a`: an attempt's time cap was only checked between tool calls, so a build started
just before the cap overran it by up to 170 s; shell commands are now clamped to the attempt's
remaining time.

Result. `ladder_v2_45_b`: 15/15, $0.0968 and 124.5 s per solved. Two repetitions on the weak
pairing agree (15/15 twice, $0.097-0.102, 125-130 s). Ladder v2 is kept.

## An accident worth a round: the chat-completions transport on the heavy batch

While making the relay's usage log read compressed responses I broke the native probe (the relay
rewrote `Accept-Encoding: identity` to `gzip`), so the first two heavy-batch runs fell back to
chat completions, as the harness is built to do. Found from the usage log (no cached tokens),
fixed, and `dev_run.py` now records the transport each run actually used. The two runs are kept
as `heavy_chat_ladder_v2_55` and `heavy_chat_ladder_v2_45` because they show the harness on the
grader's interface without prompt caching: 5/5 on both pairings, at $0.011 per solved on the
strong pairing but $0.37 on the weak one. One expert intervention cost $0.5-1.0 there (every step
re-sends the whole history at full input price) and the run reached its budget stop.

## Round 7: shorten old observations when the API does not cache (`nocache_keep`)

The brief's own contingency. Hypothesis. If an attempt sees three prompts in a row of at least
6,000 tokens with no cached token, the API is not caching, and append-only history has no
benefit left. From then on tool results older than the newest four are cut to 800 characters
(head and tail). On the chat-completions transport with the weak pairing this should cut dollars
per solved by at least 20% against $0.37 on the heavy batch without losing a solve; on a caching
API it never triggers, so native results are unchanged.

Run: `heavy_chat_ladder_v2_45_mask` against `heavy_chat_ladder_v2_45`.

Result. `heavy_chat_ladder_v2_45_mask`: 5/5, $0.363 per solved against $0.368 without it. The
mechanism triggered and prompts per step fell by about 30%, but in both runs the expert spent up
to the run's budget stop, so dollars per solved did not move. By the criterion stated above
(at least 20% lower) this is not a keep.

Decision: reverted whole. What it leaves open is stated in the report: on an API without prompt
caching one expert intervention costs $0.5-1.0 at course prices, so with a weak cheap tier the
ladder reaches the budget stop; a 30% trim of old observations is not enough to change that.

## Heavy batch and the full tuning set

The five heavy tasks were run once per configuration at the freeze (native transport):

| Run | Tuning set, 20 tasks: solved | $ / solved | s / solved |
| --- | --- | --- | --- |
| Ladder v2, Haiku 5.5 + Sonnet 5 | 20 | 0.0146 | 104.8 |
| Ladder v2, Haiku 4.5 + Sonnet 5 (two main-batch repetitions) | 20, 20 | 0.0863, 0.0828 | 136.3, 132.2 |
| Standard alone, Haiku 5.5 | 20 | 0.0041 | 100.5 |
| Standard alone, Haiku 4.5 | 9 | 0.0234 | 202.5 |
| Expert alone, Sonnet 5 low effort | 16 | 0.1236 | 120.6 |

Freeze. On the tuning set the ladder meets the target on all three numbers with both pairings
(21/26 scales to 16.2/20 solves; under $0.15 and under 157 s per solved), and the last round
brought nothing, so there is no experiment left that could pay toward the target here. Frozen as
tag `freeze-v2`; the held-out set is run next and nothing in src/ changes after the tag.

## Pre-freeze review and the freeze

A second fresh-context review (changes since the first) found nothing blocking in the default
flow and five things worth fixing, all fixed before the tag: parameter negotiation that a
non-Anthropic API could defeat (HTTP 422, "too large" wording, usage missing from the reply),
tool text with undecodable bytes, false refusals by the history guard (it refused `.git` used as
an exclusion, heredoc bodies and quoted patterns that mention git, paths with a component named
git), and two patch-builder edge cases. The guard now passes 65 ordinary commands and refuses 41
history commands in the review's own lists.

Frozen as tag `freeze-v2` at commit 7aeae04. The tag exists in the local repository only: the
session's git proxy accepts pushes to the session branch and nothing else, so the commit hash is
the reference. `git diff 7aeae04 -- assignment3/starter_code/src` must be empty for every
held-out run.

## Final check on the held-out set

Eight runs with the frozen harness and its baselines; numbers in REPORT.md and results.tsv.
Three ladder runs on the strong pairing: 8/10 each, $0.104, $0.095, $0.157 and 111.3, 110.5,
128.2 s per solved, all inside the floor box and above the expert alone (6/10 at low and at high
effort). Pessimistic pairing: 8/10, $0.115, 116.8 s. Standard alone: 8/10 (Haiku 5.5), 5/10
(Haiku 4.5).

Read honestly: on the held-out set the ladder did not solve more than the strong cheap model
alone; it solved the same eight and paid for expert attempts on the two tasks nothing solves.
Its gain is with the weak cheap tier (5 to 8). The second repair round never produced a pass in
any ladder v2 run, tuning or held-out; that is the first thing to change next, and it was not
changed here because it was learned from the held-out set.
