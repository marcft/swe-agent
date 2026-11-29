# CS2680 A3 Agent — Design Document & Build Prompt

Nov 29, 2026

## Summary

The goal is rank 1 on the A3 leaderboard with room to spare: an entry that is strong on all three metrics at once, not one that slips onto the front through a single corner. The target is 21 or more of 26 solved at under $0.15 and under 157 s per solved task. That is more solves than any entry, faster than the fastest, and under half the leader's cost; it would dominate 18 of the 22 rank-1 entries. The floor, if the target proves out of reach, is the rank-1 box: under $0.31 and 340 s per solved.

The recommended harness is a verified race. On each task two or three cheap standard-model attempts run side by side, the hidden-test oracle decides which patch stands, and a tightly bounded expert steps in on a timer or a failed grading. The design is untested, and the leaderboard closed on 2026-10-21, so an official rank depends on the instructor grading a frozen entry on the 26 tasks with the course models.

Four things are expected to drive the score.

- **The oracle as verifier.** `evaluate()` is free in dollars and unlimited, so which patch stands and when to escalate are decided by real test results, the largest gain measured on this benchmark.
- **Almost all work on the cheap tier.** A standard-model attempt costs a few cents, so several run in parallel per task. The run's bill is roughly the number of expert interventions times $0.15, and the design keeps that number near a dozen.
- **The first submission counts.** Only 3 gradings run at once, so a 55-minute run affords about two per task. A token-free gate and a requirement audit stand between every patch and the grader.
- **No idle time.** Five tasks stay open, candidates race, the expert starts on a timer instead of waiting for a failure, and builds and tests are scoped for the 1-CPU sandbox.

The build prompt at the end hands this to Fable 5.2 as a hypothesis to measure, with a recon phase, a 30-task local evaluation, one-change-per-round experiments, and explicit conditions for abandoning parts of the design. It is written for an independent build outside the course, run on stand-in models and meant to be shown to the instructor.

## The assignment

A3 ("Mads-Opt: harness competition") asks for a Python harness that fixes 26 hidden SWE-bench Pro issues through a black-box model API, and ranks it on three numbers at once: tasks solved, dollars per solved task, and wall-clock seconds per solved task. The leaderboard closed on 2026-10-21, so this design can only be validated locally; see Risks.

### How a run works

- The grader takes only `src/`. It constructs `Agent(dispatcher)` and calls `run()`; everything after that is the harness's decision.
- The agent runs in its own container (Python 3.11, stdlib plus `openai`, no internet). Its only outbound route is a reverse proxy to the course API, which forwards any `/v1/...` path.
- Each task has its own container: the repository at the starting commit, 1 CPU, 4 GB RAM, no network. The agent reaches it only over HTTP (`exec`, `read`, `write`) through `src/sandbox_server.py`, which is ours to extend. File writes are confined to the repo and `/work`, which the starter reserves for git worktrees.
- A task gives three texts: `problem_statement`, `requirements`, and `interface` (names and signatures the hidden tests rely on). Repos seen in the starter sets: flipt, teleport, vuls, navidrome (Go); openlibrary, qutebrowser, ansible (Python); element-web, protonmail/webclients (TypeScript).
- `evaluate(k)` runs the hidden tests on the current patch in a fresh container and returns only `tests_failed` and `tests_total`. It can be called any number of times; `continue_task(k)` keeps the sandbox, `done(k)` finalises with the last evaluation.

### Limits and rules

| Rule | Value | Source |
| --- | --- | --- |
| Tasks open at once | 5 | spec, `run_all.py` |
| Gradings running at once | 3, others queue | `A3_MAX_GRADING` in `run_all.py` |
| Grading timeout | 35 min; a hung suite fails all tests | spec |
| Whole run | 4 h from first task opened; unopened tasks fail | spec |
| Spend | $10 per submission, $30 per day, checked every 2 min | spec |
| Expert model | $2.00 in / $0.10 cached in / $10.00 out per 1M tokens | spec |
| Standard model | $0.08 / $0.004 / $0.28 | spec |
| Starter model | $0.01 / $0.0005 / $0.04 | spec |
| Integrity | No gold patches or hidden tests, nothing written for particular tasks or repositories, nothing learned from running the evaluation tasks offline | [A4 spec, "Cheating"](https://cs2680.com/assignments/assignment4.html) |

### Scoring

Rank is a Pareto (skyline) layer over the three metrics among each student's best submission with at least 7 solved. Rank 1 is every submission no other dominates, and it scores 80 of 80 leaderboard points. Cost is what the API account was charged; time runs from the first task opened to the last task done, grading waits included.

The final board has 64 students and 22 of them share rank 1. The table shows the rank-1 entries that define the corners.

| Entry | Solved | $ / solved | s / solved | Run total |
| --- | --- | --- | --- | --- |
| Felix Wang | 20 | 0.394 | 532 | $7.87, 2.95 h |
| Kojo Acheampong | 19 | 0.363 | 666 | $6.89, 3.52 h |
| sam | 19 | 0.509 | 283 | $9.67, 1.49 h |
| Koala | 17 | 0.315 | 383 | $5.36, 1.81 h |
| error404 | 16 | 0.588 | 157 | $9.40, 0.70 h |
| r\_360 | 16 | 0.194 | 803 | $3.11, 3.57 h |
| Justin Liu | 14 | 0.084 | 497 | $1.17, 1.93 h |
| Davin Jeong | 7 | 0.027 | 179 | $0.19, 0.35 h |

Nobody solved more than 20. High-solve entries spend $7 to $10, which is roughly one expert trajectory per task with nothing left for retries. A submission with 21 or more solved is rank 1 by itself; under $0.39 and 532 s per solved it also dominates the current leader.

### What rank 1 requires

A run is rank 1 when no existing entry is at least as good on all three metrics, so one clear win on cost or time is enough at most solve counts. Computed from the final board:

| Solves | Rank 1 if, per solved task |
| --- | --- |
| 21 or more | Any cost and time |
| 20 | Under $0.394, or under 532 s |
| 19 | Under $0.363; or under 282 s; or under $0.394 and 666 s |
| 18 | Under $0.326; or under 282 s; or under $0.394 and 553 s |
| 17 | Under $0.315; or under 231 s; or under $0.498 and 383 s |
| 16 | Under $0.194; or under 157 s; or under $0.314 and 611 s |
| 13 to 15 | Under $0.31 and 340 s |

One box works at every row: under $0.31 and under 340 s per solved is rank 1 at any solve count from 13 up. That is the floor, not the aim.

### Target: strong on all three

| Level | Solves | $ / solved | s / solved | What it means on the final board |
| --- | --- | --- | --- | --- |
| Floor | 16 or more | under 0.31 | under 340 | Rank 1, without dominating the strong entries |
| Target | 21 or more | under 0.15 | under 157 | Most solves, fastest, under half the leader's cost; dominates 18 of the 22 rank-1 entries and 52 of all 64 |
| Stretch | 22 or more | under 0.12 | under 157 | Dominates 19 of 22; only three very cheap entries with 7 to 14 solves remain |

At 21 solves the target is a run total of $3.15 and 55 minutes. That implies four things.

- **Time.** 26 tasks through 5 slots in 55 minutes is 10.6 minutes per task from open to done, grading included.
- **Gradings.** Three slots for 55 minutes is 165 grading-minutes. If one grading takes 3 minutes, that is 55 gradings, about two per task, so most first submissions must pass. Grading latency is not yet measured.
- **Money.** Hedged standard attempts on all 26 tasks cost about $1.00 to $1.30. That leaves about $1.90 for the expert: 12 or 13 bounded interventions at $0.15.
- **Solves.** The cheap tier must clear about half the tasks unaided, and the expert must convert most of the rest. Entries that cost about $1 in total solved 12 to 14, so half the set on the cheap tier has been done.

The three metrics pull against each other, and nobody on the board is strong on all of them. Whether the target is reachable hinges on grading latency, the standard tier's first-pass rate and the expert's speed, all of which the recon phase measures before the design is committed.

### Facts read from the starter code that shape the design

- The verifier resets every test file to the base commit, deletes untracked test files, and resets changed fixtures, mocks and snapshots before applying the hidden test patch. Tests the agent writes or edits never reach grading; only source changes count.
- `extract_patch` is `git add -N . && git diff`, so every untracked scratch file lands in the patch unless the harness cleans up or uses `submit_patch` with its own diff.
- In Go, a hidden test that references a missing identifier breaks compilation of the whole package, so all tests fail. Names from `interface` and `requirements` must match exactly.
- Go task images ship a pre-warmed module cache with `GOPROXY=off`.
- The proxy allows 900 s of upstream silence per request and streams responses.
- Two development sets exist with no overlap: 5 tasks in the A3 starter and 25 in the A4 starter. The 26 evaluation tasks are different and described as harder.

Sources: [A3 spec](https://cs2680.com/assignments/assignment3.html), [A3 slides](https://cs2680.com/slides/8_assignment3.pdf), [leaderboard](https://leaderboard.cs2680.com/a3/), [starter archive](https://cs2680.com/assignments/assignment3.tar.gz), [SWE-bench Pro verifier](https://github.com/scaleapi/SWE-bench_Pro-os).

## What the course material says

The course's own evidence points to a simple single-agent loop with a well-built tool interface, verified escalation between model tiers, and controlled experiments; it argues against agent teams and prompt-heavy fixes. Two slide decks ("Student sharing II" and "Assignment 3 feedback") are password-protected and were not read.

### Lessons that change the design

| Lesson | Evidence | Effect on the harness |
| --- | --- | --- |
| The interface spec is the contract | GPT-5 solved 25.9% of SWE-bench Pro with requirements and interface, 8.4% with the problem statement alone ([SWE-bench Pro](https://arxiv.org/abs/2509.16941)) | All three task texts go in the first message; the gate checks interface names |
| Agents succeed fast and fail slowly | Resolved runs: median 12 steps. 93% of resolved instances were submitted before the budget ran out ([SWE-agent](https://arxiv.org/abs/2405.15793)) | Hard step and time caps per rung; give up early and escalate |
| Tool design moves results more than prompt prose | Edit tool with a lint guard 18.0% vs 15.0% without; 100-line viewer 18.0% vs 12.7% for whole files (SWE-agent). An evolved system prompt alone regressed, tools alone gained ([AHE](https://arxiv.org/abs/2604.25850)) | Server-side edit with syntax check; ranged viewer; capped search |
| A failed edit is costly | After one failed edit, eventual success falls from 90.5% to 57.2% (SWE-agent) | Edit errors say exactly what did not match and show the nearest text |
| Gather context before turn 1 | A pre-loop environment snapshot removed 2 to 4 exploratory turns ([Meta-Harness](https://arxiv.org/abs/2603.28052)) | Rung 0 context pack |
| Escalate on a failed check | Cheap-to-expensive escalation on test failure: 85.0% for $0.27, against 93.2% for $2.45 with the strong model and retries ([AI Agents That Matter](https://arxiv.org/abs/2407.01502)) | The ladder, with the hidden tests as the check |
| Do not swap models mid-trajectory | 74 to 77% of early swaps diverge at the next action ([The Replay Gap](https://arxiv.org/abs/2608.08239)) | Each rung is a whole attempt by one model in a fresh context |
| Do not split deciding and applying an edit | The "edit apply model" pattern often misapplied edits ([Cognition](https://cognition.com/blog/dont-build-multi-agents)) | No planner/editor split by default |
| Multi-agent loses on coding | Every multi-agent layout scored 2 to 15% below one agent on SWE-bench Verified ([Scaling agent systems](https://arxiv.org/abs/2512.08296)) | One agent per attempt; parallelism only across tasks and candidates |
| More reasoning is not better | More internal reasoning correlated with fewer resolutions; two low-effort samples beat one high-effort run at 43% lower cost ([Danger of Overthinking](https://arxiv.org/abs/2502.08235)) | Reasoning effort is a tuned setting, low or medium by default |
| Mask old observations, do not summarise them | Masking halves cost and matches LLM summaries; summaries lengthen runs 13 to 15% ([Complexity Trap](https://arxiv.org/abs/2508.21433)) | Deterministic masking at a threshold, no summary calls |
| Keep the cached prefix byte-stable | Cache reads are byte-exact; no timestamps or reordered tools ([Anthropic](https://claude.com/blog/reducing-cost-and-improving-performance-with-claude-platform)) | Static system prompt and tool schema; append-only history |
| Detect stalls mechanically | Repeated-command and repeated-error detectors with canned reminders, no model call ([Same Model, Different Harness](https://arxiv.org/abs/2608.26218)) | Stall detector in the loop |
| Give the diagnosis on retry | Root-cause feedback raised task success 26% relative ([Where agents fail](https://arxiv.org/abs/2509.25370)) | Retries carry the oracle reading, not "try again" |

### What staff said about A3 itself

- Identical code scored 16 to 18 across gradings, and 73% of students took one run as proof. Staff re-ran top submissions 10 times: the spread depends on the harness and does not hide a good one.
- "Stacked four Expert features into v9; cost rose but solves did not." Change one thing per run against a fixed baseline, and write the hypothesis first.
- Start from a simple baseline. Rank 1 was reached with under an hour of student time.
- Carried notes between tasks are allowed (how tests run, which approach failed); project code and benchmark-specific lessons are not.
- SWE-bench Pro reference patches average 107 lines across 4.1 files; Go and Python resolve more often than JS and TS.

Sources: [course notes on cost-effective agents](https://cs2680.com/notes/cost-effective-agents.html), [agent evaluation notes](https://cs2680.com/notes/agent-evaluation.html), [cost lecture slides](https://cs2680.com/slides/8_agent_design_5.pdf), [assignment feedback slides](https://cs2680.com/slides/feedback_assignment.pdf), [reading lists](https://cs2680.com/readings.html).

## State of the art beyond the course

By late 2026 the scaffold itself explains almost none of the variation in SWE-bench Pro results; what moves outcomes is exact use of the task spec, feedback from real tests, and how cheaply the loop runs. Most 2026 figures below come from single, unreviewed preprints and should be read as direction, not as guarantees.

### Findings and how the design uses them

| Finding | Reported evidence | Design consequence |
| --- | --- | --- |
| Scaffold choice barely matters for solves | Variance split on Pro V2: task 31.7%, model 2.65%, scaffold 0.29%. Scaffolds differ mainly in tokens per solve ([SWE-Bench Pro V2](https://arxiv.org/abs/2610.24206)) | Keep the loop minimal; spend design effort on cost, time and the ladder |
| Hidden-test feedback is the largest measured gain on Pro | 61.6% to 73.4% with hidden fail-to-pass feedback, against +0.7 with self-written tests ([ExecCritic](https://arxiv.org/abs/2609.09133)). That oracle returned test output, not counts | `evaluate()` is the verifier and stop signal; count-only transfer is tested, not assumed |
| Self-written tests add little on Pro | Asking agents to write tests changed resolves by 0 to 13 of 500 while changing token use a lot ([study](https://arxiv.org/abs/2602.07900)) | Reproduction tests are optional, never mandatory |
| Small-model-first cascades cut cost but add latency | Resolve 71.2% to 73.4%, cost down 16.4%, wall-clock per task up from 41.6 to 65 to 85 min ([Timeout Cascades](https://arxiv.org/abs/2611.24324)) | Cascade, but overlap rungs with grading waits to buy the time back |
| A cheap scout handoff drives most of the routing gain | A small scout writing a localisation handoff solved 159 of 266 Pro Python tasks at about a fifth of the cost per solve ([scout study](https://arxiv.org/abs/2608.04804)) | Rung 1's findings become the expert's brief |
| After a failure, continue; on a model change, restart with the diff | Continuation beat learned restarts in 216 of 224 settings ([Continue or Restart?](https://arxiv.org/abs/2610.35971)). Fresh context plus the old diff as an overlay: 66.6% to 71.8%; plain cold restart: 66.8% ([Fail-Fast, Restart-Smart](https://arxiv.org/abs/2608.03222)) | Rung 2 starts fresh with rung 1's diff; rung 3 continues rung 2 |
| An audit against the requirements pays | Validation +7, localisation +3, audit +3 points over mini-swe-agent for about 8% more tokens ([DeskCheck](https://arxiv.org/abs/2610.23782)) | Requirement audit before a cheap submit, or during an expert grading |
| Candidate ensembles with LLM selection are poor value | Five candidates on Pro: 28.7% to 29.0% at about $1.25 per instance ([SWE-Replay](https://arxiv.org/abs/2601.22129)) | No LLM selector; parallel candidates are chosen by the gate and the oracle |
| Exact-match replace is the safest edit format for unknown models | Patch formats were worst for nearly every one of 16 models, with failure rates up to 51% ([edit benchmark](https://stencil.so/blog/the-harness-problem)). "String replacement was the most reliable" ([Anthropic](https://www.anthropic.com/engineering/swe-bench-sonnet)) | `edit` is exact-match replace plus file create |
| Cap observations when they enter; do not rewrite later | mini-swe-agent cuts outputs over 10,000 characters to head and tail ([config](https://github.com/SWE-agent/mini-swe-agent)). Editing earlier messages, changing tools or changing reasoning effort breaks prefix caching ([OpenAI cookbook](https://developers.openai.com/cookbook/examples/prompt_caching_201)) | Cap at admission, append-only history, one cache key per attempt |
| Tests and builds dominate wall-clock | Testing, building and linting take 30 to 58% of agent time on Pro V2 | Targeted tests, package-scoped builds, command timeouts, warm caches |
| Agent edits to tests can break grading | Edits to test files or fixtures made the hidden test patch fail to apply in 44 runs (Pro V2 paper) | The submitted diff contains source changes only |
| Images can leak the fix | V1 images shipped `.git` history containing the fix; 87% of flagged cheating runs read it | Shell guard on history access; report it, never use it |
| Outcomes flip between identical runs | About 9% of per-instance outcomes flip at temperature 0 ([study](https://arxiv.org/abs/2607.09691)) | One or two solves of difference is noise; decide on repeats |

### What this says about the ceiling

The starter pins the benchmark's `v2` task files and images. The V2 paper repaired or retired 480 of the 731 public tasks, and reports frontier systems above 95% on the repaired set, so the 26 tasks are probably solvable in principle. The best A3 entry solved 20, which points at the expert model and the $10 cap as the limits, not broken tasks. That is the case for buying more verified attempts per dollar.

### Nothing public on A3 harnesses

The student blog lists no A3 posts, and no public write-up of a winning A3 harness was found. One public repository describes an A3 adapter with five workers, model switching and budget limits, with no results.

### Prompting and iteration practice for the builder

- Describe the outcome, the reasons and the boundaries; give a runnable check for "done"; avoid step lists, capitals for emphasis and "keep going" lines ([Fable 5.2 prompting guide](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-fable-5-2), [Claude Code best practices](https://code.claude.com/docs/en/best-practices)).
- Say explicitly that the builder owns the design and may change it; that is the documented lever for permission to deviate.
- Keep state in files and git so a fresh context can resume; fresh-context reviewers beat self-critique ([Anthropic, harness design](https://www.anthropic.com/engineering/harness-design-long-running-apps)).
- Read full traces when choosing the next change: scores alone 34.6, scores plus summaries 34.9, full traces 50.0 in one ablation ([Meta-Harness](https://arxiv.org/abs/2603.28052)).
- Keep the scorer outside the optimiser's reach; metric gaming by optimising agents is documented and is not prevented by asking nicely ([METR](https://metr.org/blog/2025-06-05-recent-reward-hacking/)).

## Design

The harness is a verified race: on each task several cheap attempts run side by side, the hidden-test oracle decides which patch stands, and a tightly bounded expert steps in on a timer or a failed grading. The standard tier does the bulk of the work, which keeps cost per solve low; the parallelism and the timer keep the cascade from costing time.

### Design principles

1. **The oracle is a free, near-perfect verifier.** `evaluate()` costs minutes but no dollars. That makes "try cheap, verify, escalate" safe, and it turns several candidate patches into one correct pick without an LLM judge.
2. **Aim for all three, protect the floor.** The governor paces toward the target: 21 or more solves at $0.15 and 157 s per solved. When a run falls behind it gives up the time target first, then the cost target, and holds the rank-1 box ($0.31, 340 s) as the floor. Spending past the box is allowed only for retries that could bring the run to 21 solves. Hard stops: $9.30 and 3 h 45 min.
3. **Cost is the number of expert interventions.** Standard-tier work costs cents per task even when hedged, so the bill is roughly expert interventions times the cost of one. The design lowers both: a stronger cheap rung means fewer escalations, and the expert starts from the cheap rung's findings under a hard cap. On the expert, output and fresh input cost money while cached context is nearly free, so the loop is append-only, caps what each tool result adds, and runs at low reasoning effort.
4. **Gradings are the time budget.** Only 3 run at once and a slot stays occupied while its task is graded. The design budgets about two gradings per task, so nothing reaches grading without passing the gate and the audit, and nothing waits idle while a grading runs.
5. **Hedge instead of predicting.** Predicting early which attempt will fail is near chance ([Continue or Restart?](https://arxiv.org/abs/2610.35971)), so the harness does not triage tasks. It runs cheap candidates in parallel and starts the expert on a timer.
6. **General mechanisms only.** Nothing keys on a task or repository. Knowledge is per language and toolchain, or learned inside the run. The shell tool refuses git commands that reach beyond the checked-out commit, because some benchmark images carry the fix in their history.

### What one expert step costs

| Item in one expert call | Tokens | Cost |
| --- | --- | --- |
| Re-reading 40k of cached history | 40,000 | $0.004 |
| One new 4k tool result (uncached once) | 4,000 | $0.008 |
| A 400-token tool call | 400 | $0.004 |
| 2k hidden reasoning tokens, if billed | 2,000 | $0.020 |

A 30-step expert trajectory lands near $0.30 to $0.35, so expert-only on 26 tasks is about $9: the whole budget, as the top entries show. The same trajectory on the standard model costs $0.01 to $0.03. If the cache expires during a grading wait, re-sending 50k tokens uncached costs $0.10, so the harness keeps the cache warm with a minimal request while a patch is graded.

### The task ladder

Each of the 5 worker threads takes the next task and runs this ladder. Rungs overlap in time, and every candidate works in its own git worktree under `/work`.

1. **Rung 0, context pack (no model).** One batched sandbox call detects language and toolchain, lists the tree, greps every identifier and path quoted in the task text, checks which `interface` paths already exist, and guesses the targeted test command. It also starts a background build to warm compiler caches.
2. **Rung 1, standard race.** Two or three standard-model candidates start at once from the context pack, differing in sampling seed and in one line of approach guidance. Each has a tight cap (start: 25 steps, 4 min). The first to pass the gate and the requirement audit is graded; when two finish close together, the harness prefers the pair that agree on which files change. Expected cost $0.03 to $0.06 per task.
3. **Rung 2, expert surgeon.** The expert starts when rung 1 fails a grading, or when no candidate has submitted by the timer (start: 4 min), whichever comes first. It gets a fresh context holding the task, the context pack, and a brief distilled from the candidates: files that mattered, the test command that worked, their diffs, and any failed/total count. It works under a hard cap (start: 20 steps, low reasoning, about $0.15). A standard candidate that passes grading meanwhile cancels it.
4. **Rung 3, expert follow-up.** After a failed grading of the expert's patch, it continues the same trajectory with an interpretation of the oracle counts and the findings of a requirement-by-requirement audit that ran during the wait. One more grading by default; more only under the governor's rules.

```mermaid
flowchart TD
    R0["Rung 0 · context pack<br/>no model: grep, toolchain, warm-up"] --> R1
    R1["Rung 1 · standard race<br/>2-3 candidates, 25 steps, 4 min<br/>first through the gate is graded"] --> G1["Local gate<br/>build + names"] --> Q1{"Grading<br/>0 failed?"}
    Q1 -- yes --> DONE(["done(k) · solved, stop"])
    Q1 -- no --> R2
    R2["Rung 2 · expert surgeon<br/>on a failed grading or 4 min timer<br/>20 steps, low reasoning, ~$0.15"] --> G2["Local gate<br/>build + names"] --> Q2{"Grading<br/>0 failed?"}
    Q2 -- yes --> DONE
    Q2 -- no --> R3
    R3["Rung 3 · expert follow-up<br/>same trajectory + oracle reading<br/>one more grading by default"] --> G3["Local gate<br/>build + names"] --> Q3{"Grading<br/>0 failed?"}
    Q3 -- yes --> DONE
    Q3 -- no --> FAIL(["done(k) · counted unsolved<br/>after rung 3, or budget or deadline hit"])
```

A pass at any rung ends the task and cancels everything else running for it. The expert is paid only where the standard candidates failed a grading or ran out of time.

A failed standard patch that was a near miss goes to the expert as a repair job on that diff. One where every test failed is handed over as evidence only, and the expert starts from a clean tree.

### Reading the oracle

- `failed == total` usually means the patch did not apply, a build or import broke, or an `interface` name is wrong. The retry prompt says so and re-runs the interface check.
- `0 < failed < total` means unmet behaviour or a regression. The retry prompt asks for a requirement-by-requirement audit of the diff.
- A count that rises after a change triggers a rollback to the previous snapshot before trying another direction.
- Every graded patch is snapshotted, so the best one can always be re-submitted before `done`.

### Orchestrator and governor

- **Slots.** Five threads keep five tasks open until `next_task()` returns `None`. When fewer than five tasks remain, idle threads add candidates to the open tasks, because the run's clock stops only when the last task is done.
- **Grading queue.** The harness keeps its own queue for the 3 grading slots: the candidate most likely to pass goes first, tasks near their deadline next, and no grading is spent on probes.
- **Money.** A thread-safe ledger prices every call from `usage`, including cached and reasoning tokens. An expert intervention must fit the pacing rule: (target budget minus spent) divided by tasks not yet finalised, plus surplus carried over from tasks that finished cheaply.
- **Time.** Per task: expert timer at 4 min, soft deadline 9 min, hard 15 min, as start values for the 157 s target. If the run falls back to the floor they relax to 15 and 25 min. Per run: no new rung after 3 h 30 min; at 3 h 45 min every open task submits its best patch and calls `done`.
- **Before the clock starts.** The clock starts at the first `next_task()`. Before it, the harness opens API connections and primes the prompt cache with the shared system prompt and tool schema.
- **Failure isolation.** Each task runs inside a guard that always ends in `done(k)` with the best known patch; `DispatcherShutdown` ends the run cleanly. A stall detector (same command failing twice, same error repeated, reads with no edit for many steps) injects a fixed reminder without a model call. API calls retry with backoff and are logged through `dispatcher.logger(k)`.

### Tools and sandbox server

The model sees four tools and may call several in one turn.

| Tool | Behaviour |
| --- | --- |
| `bash` | Shell command with a timeout. Output capped head and tail (start: 6,000 characters) with the cut stated. Long commands can run in the background and be polled. |
| `view` | File lines with numbers, by range. Several ranges per call. |
| `edit` | Exact-match replace or file create, done server-side and atomic. A syntax check runs after each edit (`py_compile`, `gofmt -e`, `node --check`); a failing edit is reported, not silently kept. |
| `submit` | Runs the pre-submit gate, then grading. |

`src/sandbox_server.py` gains routes for batched commands, ranged views, server-side edits, `git grep` search with capped results, and background jobs. `/health` stays unchanged because the runner depends on it.

### Speed plumbing

Wall-clock goes to model latency, sandbox commands and grading waits, and each has its own fix.

- Model responses stream, and a tool call is dispatched as soon as its arguments are complete. Read-only calls in one turn run concurrently.
- One HTTP round trip carries a batch of commands, so a turn that reads five files costs one request.
- Builds are warmed in the background from rung 0, scoped to the packages the context pack points at.
- Tests are always scoped: `go test ./pkg -run Name`, pytest node ids, single-file jest. Every command has a timeout, and the prompt states the 1-CPU limit.
- Output per call is capped and reasoning effort is low by default, because output tokens set both latency and cost.

### Pre-submit gate

The gate is deterministic and costs no tokens. A patch reaches grading only if all of these hold.

- The diff is non-empty, built by the harness from tracked source changes, with scratch files and build output excluded.
- Touched code compiles: `go build` and `go vet` on touched packages, `py_compile` plus an import of touched modules, a syntax check for JS and TS.
- Every `Path` and `Name` parsed from the `interface` text exists in the tree. Missing ones go back to the model as a precise message.

An LLM audit of the diff against each requirement and interface item is cheap on the standard tier, so it runs before rung 1 submits. On the expert tier it runs during the grading wait, where it costs no time and is discarded if the patch passes.

### Context policy

- One static system prompt and tool schema for all tasks and both solver tiers, so the prefix is shared and cached. Task text and the context pack follow in the first user message.
- History is append-only. Observations are capped when they enter; nothing earlier is rewritten.
- At a threshold (start: 70k tokens) older tool results are masked to short head-and-tail views in one pass, with no model call; the newest four stay whole. This breaks the cache once instead of every step.
- A change of model always starts a fresh context that carries the earlier diff. A retry on the same model continues its trajectory.

### Model roles

| Tier | Role |
| --- | --- |
| Standard | Rung 1 candidates, two or three per task. Their trajectories double as scouts whose findings brief the expert. |
| Expert | Rungs 2 and 3, including the audit against requirements that runs during grading. |
| Starter | Optional log distillation (long test output to failing assertions). Used only if it beats a regex filter on the dev set. |

### In-run memory

A small store keyed by a repository fingerprint read at run time (module path or package name) keeps what earlier tasks discovered: the test command that worked, build times, and which approach failed. It holds process notes only, never project code, which is what the course rules allow. Later tasks from the same repository get it in their context pack. Nothing is written before the run and nothing survives it.

### Code layout

| File in `src/` | Holds |
| --- | --- |
| `agentic_loop.py` | `Agent`: worker pool, ladder, shutdown handling |
| `governor.py` | Price table, cost ledger, pacing and deadlines |
| `llm.py` | Client wrapper: retries, streaming, usage capture, trace logging |
| `solver.py` | The tool-calling loop, shared by both tiers |
| `tools.py`, `sandbox.py`, `sandbox_server.py` | Tool schemas, client, and server routes |
| `context_pack.py`, `gate.py`, `oracle.py` | Rung 0, pre-submit gate, count interpretation |
| `prompts.py`, `memory.py`, `config.py` | Prompts, in-run memory, every tunable in one place |

### Left out on purpose

- Multi-agent debate or role teams: they multiply tokens and the oracle already does the selection.
- Per-step LLM summarisation: it rewrites the cached prefix and costs a call.
- LLM judges for candidate selection: the hidden tests are a better judge and free.
- Embedding retrieval: no index can be built offline in the agent image; `git grep` on quoted identifiers is enough.

## Iteration plan

The builder improves the harness trace-first, one hypothesis per round, against a frozen local evaluator. Cost and seconds per task are the metrics it optimises, because they are continuous and paired; solved count is a guardrail that must not regress across repeated runs.

### Why solved count cannot steer small changes

Staff saw identical code score 16 to 18 of 26. The rule of thumb for a pass rate's noise floor is 1/sqrt(tasks x repetitions): 20 tasks run twice gives about 16 points either way, and one task is 5 points. A change worth one or two tasks is invisible without many repeats, while a 15% cost or time change shows up in a paired comparison after two.

### Local evaluation setup

- **Task pool: 30 tasks.** The 5 from the A3 starter plus the 25 from the A4 starter, run through the unmodified A3 runner copied into a separate directory with its own task list.
- **Random split, drawn once.** 20 tuning tasks, whose traces the builder reads, and 10 held-out tasks, used only for the final check. A 3-task smoke set (one per language) catches broken builds in minutes.
- **Scoring outside the harness.** A script computes solved, $ per solved and seconds per solved from the runner's own results and the API usage, never from numbers the agent reports.
- **Same limits as the leaderboard.** 5 open tasks, 3 gradings, 4 h, $10, scaled by task count for partial runs.

### Phases

1. **Recon, before harness code.** Probe the API: model ids, tool calling, parallel tool calls, reasoning controls, whether reasoning tokens are billed, whether caching is automatic and how long it lives, tokens per second, rate limits at 5 to 10 concurrent calls. Probe the environment: grading latency per task with a no-op patch, and cold build and test times inside the 1-CPU sandbox.
2. **Two plain baselines.** Standard solo and expert solo, single attempt, on the tuning set. Together they label each task easy, hard or unsolved, and give real per-rung cost and time. Re-run one baseline unchanged to measure the flip rate.
3. **Ladder v1.** Build the design above and compare it with both baselines.
4. **Experiment rounds.** One change per round from the queue below, chosen by reading the traces of the most expensive, slowest and failed tasks.
5. **Freeze and confirm.** Run the frozen harness on the held-out set two or three times under the real limits and report the mean and spread.

### Experiment queue

| # | Hypothesis | Measure |
| --- | --- | --- |
| 1 | Three standard candidates beat two, and two beat one, on first-grading pass rate per dollar and per minute | Rung-1 solve share, time to first submit |
| 2 | An expert timer at 4 minutes beats 2 and 6 | s per solved, wasted expert $ |
| 3 | An expert cap of 20 steps holds solves against 30 at lower cost | Rung-2 solves, $ per intervention |
| 4 | Low reasoning effort on the expert matches medium on solves | $ per solved, solves |
| 5 | The expert does better from a near-miss diff than from a clean tree | Rung-2 solves |
| 6 | The requirement audit raises first-grading pass rate enough to pay for its time | Gradings per task |
| 7 | A smaller observation cap (3k vs 6k vs 12k characters) saves money without extra steps | $ per task, steps |
| 8 | Streaming with early tool dispatch and batched calls cut time per step measurably | Seconds per step |
| 9 | Background build warm-up helps more than it steals from the single CPU | Time to first test result |
| 10 | In-run memory removes exploration steps on repeat repositories | Steps on later same-repo tasks |
| 11 | After a failed grading, continuing the trajectory with a cache keep-alive beats a compact restart | $ per retry, rung-3 solves |
| 12 | A second standard repair round is worth its grading when the expert budget is short | Solves per grading |
| 13 | Expert plan with standard execution holds solves at lower cost (the readings warn it may not) | Solves, $ per solved |
| 14 | A bash-only tool set matches the four-tool set | Solves, failed edits |

### Keep-or-revert rule

- Keep a change if, over at least two interleaved repetitions on the tuning set, solves do not drop and $ or seconds per solved improve by more than the measured noise (start: 10%).
- Keep a change that raises solves by two or more summed over the repetitions, when the traces show the intended mechanism actually fired.
- Otherwise revert it whole. An equal result with less code is a keep.
- Log every round in `experiments/results.tsv`: commit, hypothesis, three metrics, per-task outcomes, decision. Keep an archive of variants on the Pareto front, not only the latest.

### When to deviate from this design

| Finding | Change |
| --- | --- |
| Recon shows the target is out of reach: slow gradings, a weak standard tier or a slow expert | Keep the design, relax the governor to the floor box, and report which constraint bound |
| Standard solves under 20% of tuning tasks | Make rung 1 a scout only and move the expert timer to zero |
| Median grading takes over 5 minutes | One grading per task by default; add self-written reproduction tests before submitting |
| No prompt caching, or it cannot be made to hit | Replace append-only history with a rolling window of recent observations |
| Rate limits bind below 15 concurrent calls | Fewer candidates per task before fewer open tasks |
| Parallel candidates starve each other on the single CPU | Stagger their test runs through a per-container lock |
| The expert bills heavy reasoning tokens that effort settings do not reduce | Shift work to the standard tier; expert only for diagnosis and repair |
| A simpler variant matches the race within noise | Ship the simpler one |

### Guards against gaming the metric

- Every task must be opened and attempted; skipping tasks to cut cost is counted as a regression.
- No gold patches, hidden tests or grader output in `src/`, and an automated scan for task or repository strings before each freeze.
- Hard spend caps on every local run and on the whole project.

## Risks and open questions

The largest risk is that nothing here has been run: the design is reasoned from the spec, the starter code and published evidence, the leaderboard that would score it is closed, and without a course API key it will run on stand-in models, so its numbers will not be directly comparable with the board.

### Risks

| Risk | Why it matters | Mitigation |
| --- | --- | --- |
| The target may be out of reach | Solves, cost and time pull against each other, and no entry on the board is strong on all three | Recon settles it early; the governor falls back to the floor box, which is still rank 1 |
| No official ranking is possible | Submissions closed 2026-10-21; local runs use different, reportedly easier tasks | Ask the instructor how a late entry will be graded; until then judge against expert-solo and standard-solo baselines |
| The three models are unidentified | Reasoning billing, caching, tool-call quality and rate limits set most parameters | Recon phase before any design commitment |
| A count-only oracle may guide repairs poorly | The +11.8 point result used test output, not counts | Measure rung-3 solve share; cap gradings per task |
| Grading may be slow | The time target assumes about 3 minutes per grading and only 3 run at once | Measure latency first; harness-side grading queue; one grading per task if slow |
| The standard tier may solve few tasks | The cost target needs it to clear about half | Experiments 1 and 12; fall back to scout-only |
| Parallel candidates share 1 CPU and 4 GB | Concurrent builds and tests can slow every candidate | Scoped tests, a per-container test lock, fewer candidates |
| Run-to-run variance | Identical code scored 16 to 18 | Repeats, paired comparisons, a held-out set |
| Overfitting the 30 local tasks | The 26 evaluation tasks differ | Held-out split; structural changes over prompt wording |
| The builder games the metric | Skipping tasks lowers cost per solved | External scorer; every task must be attempted; fresh-context review |

### Open questions

- Which endpoint and which three stand-in models? The runner's proxy forwards `/v1/...` to `A3_API_UPSTREAM`, which must be a bare origin with no path. One provider's OpenAI-compatible API works directly; mixing providers needs a small local gateway that exposes all three models under one origin.
- What is the development spend cap, in real dollars? At course prices one pass over 20 tuning tasks is roughly $5 to $8 at expert-heavy settings, and the plan needs on the order of 15 to 25 passes. The real bill depends on the stand-ins chosen.
- Would the instructor grade a frozen `src.zip` on the 26 evaluation tasks with the course models? That is the only way to place the harness on the real board.
- Which machine will run it? The runner needs Linux x86\_64, Docker and about 15 GB of disk for the 5 starter images; 30 tasks need several times that.
- The two password-protected decks (student sharing and staff feedback on A3) likely describe what the top harnesses did. They were not read; the instructor can say whether this design repeats or misses what worked.

## Build prompt for Fable 5.2

Start a Claude Code session on this repository with `CS2680_API_KEY` set in its environment, and tell it to read `PROMPT.md` and what the spend cap is. `scripts/env.sh` sets the upstream and the three stand-in model ids. The prompt states outcomes, reasons, boundaries and a runnable check, and hands the builder ownership of the design, which is what the current Fable guidance recommends over step lists.

The prompt lives in [`PROMPT.md`](../PROMPT.md) at the repository root, so there is one copy to edit.

The session should run at high effort. The spend cap and the answers under Open questions are the only inputs the prompt still needs.
