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
