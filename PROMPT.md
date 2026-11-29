# Build prompt

This is the brief for the agent that builds and tunes the harness. In a new Claude Code session opened on this repository, say: "Read PROMPT.md and follow it. DEV_BUDGET_USD is <amount>." `docs/DESIGN.md` holds the reasoning behind it and `CLAUDE.md` the repository's working rules.

---

I'm building a harness for Harvard CS2680 Assignment 3 ("Mads-Opt: harness competition"). I'm not enrolled and the leaderboard is closed; the result is something I will show the course instructor. It has to be credible on the course's own terms: the same runner, the same rules, honest numbers. I want you to build the harness and then keep improving it by experiment. You own its design. The starting design below is my best current hypothesis, reasoned from the spec and published evidence but never run. Where your measurements disagree with it, follow the measurements, change the design, and record why.

I'm not watching in real time. Work through ordinary obstacles (errors, timeouts, flaky containers) yourself. Pause for me only for the approvals listed under Boundaries.

<context>
What the harness is
- A Python package in assignment3/starter_code/src/ (scripts/bootstrap.sh fetches the course's starter around it; only src/ is tracked in git). The grader takes only src/, builds Agent(dispatcher) from src/agentic_loop.py and calls run(). It runs in a container with Python 3.11, the standard library and the openai package. Its only network route is the course API at CS2680_BASE_URL.
- It fixes SWE-bench Pro issues in Go, Python and TypeScript repositories. Each task supplies problem_statement, requirements and interface, and lives in its own container (1 CPU, 4 GB) reached only through src/sandbox.py and src/sandbox_server.py. Both are ours to extend; GET /health must keep working.
- dispatcher.evaluate(k) runs the hidden tests on the current patch and returns only tests_failed and tests_total. It may be called repeatedly. Limits: 5 tasks open, 3 gradings at once, 4 hours and $10 per run.
- Models: CS2680_MODEL_EXPERT ($2.00 input / $0.10 cached input / $10.00 output per 1M tokens), CS2680_MODEL_STANDARD ($0.08 / $0.004 / $0.28), CS2680_MODEL_STARTER ($0.01 / $0.0005 / $0.04). The course's actual models are unknown and I have no course API key, so the run uses stand-ins: A3_API_UPSTREAM points the runner's proxy at an OpenAI-compatible origin (an origin only, no path; it forwards /v1/...), CS2680_API_KEY is the key for it, and the three variables hold the stand-in model ids. Price every call with the course table above so results can be set beside the leaderboard, and report the real bill separately.
- Ground truth is the code: assignment3/project_description.md, dispatcher/dispatcher.py, evaluation_scripts/run_all.py and evaluate_one.sh. Read them before designing.
- docs/DESIGN.md, if present, holds the reasoning, evidence and numbers behind the starting design: the rank-1 threshold table, the experiment queue, the deviation table and sources. Use it as reference, not as a specification.

How it is scored
- Three numbers per run: tasks solved, dollars per solved task, wall-clock seconds per solved task (first task opened to last task done, grading waits included). Ranking is Pareto dominance over all three.
- The instructor's bar is rank 1, which means no existing entry is at least as good on all three. I want to clear it with room to spare, strong on all three at once. Target: 21 or more solves at under $0.15 and under 157 s per solved. That is more solves than any entry (the best solved 20 at $0.39 and 532 s), faster than the fastest (157 s) and under half the leader's cost; it would dominate 18 of the 22 rank-1 entries. Floor: under $0.31 and 340 s per solved with at least 16 solves, which is rank 1 at any solve count from 13 up.
- Priority: aim at the target, at course prices. When a run falls behind, give up the time target first, then the cost target, and never leave the floor box; spending past the box is justified only by retries that could reach 21 solves. Always stay inside $10 and 4 h. At 21 solves the target is a run total of $3.15 and 55 minutes: about 10.6 minutes per task from open to done, about two gradings per task if a grading takes 3 minutes, and about a dozen expert interventions at $0.15. Nobody on the board is strong on all three, so treat the target as a hypothesis the recon numbers can refute. A run that skips or under-attempts tasks to look cheap is a failure.

Facts that shape the design
- The verifier resets all test files, fixtures, mocks and snapshots and deletes untracked test files before applying the hidden tests. Only source changes count, and edits to tests can break grading.
- extract_patch is `git add -N . && git diff`, so scratch files end up in the patch unless you build the diff yourself and use submit_patch.
- Hidden tests bind to the names in interface and requirements. In Go one missing identifier fails the whole package.
- Staff saw identical code score 16 to 18 of 26, so one run proves little.
</context>

<starting_design>
A verified race: on each task several cheap attempts run side by side in worktrees under /work, the hidden tests decide which patch stands, and a tightly bounded expert steps in on a timer or a failed grading. The run's bill is roughly the number of expert interventions times the cost of one, and its duration is set by how many gradings each task needs, so the design attacks both.
- Rung 0, no model: a context pack built in one batched sandbox call (language and toolchain, tree, grep hits for identifiers and paths quoted in the task, which interface paths exist, a likely targeted test command), plus a background cache warm-up.
- Rung 1: two or three standard-model candidates start at once, differing in seed and in one line of approach guidance, each under a tight cap (start: 25 steps, 4 minutes). The first to pass a cheap audit of its diff against each requirement and the local gate is graded; when two finish together, prefer the pair that agree on which files change.
- Rung 2: the expert as a surgeon. It starts when rung 1 fails a grading or when no candidate has submitted by a timer (start: 4 minutes), whichever is first, in a fresh context with the task, the context pack, a brief distilled from the candidates, and their diffs as optional starting points, under a hard cap (start: 20 steps, low reasoning, about $0.15). A standard pass cancels it.
- Rung 3: the expert continues its own trajectory, given a reading of the counts (all failing suggests an apply, build, import or naming error; some failing suggests an unmet requirement or a regression; a rising count means roll back) and audit findings gathered during the grading wait. One more grading by default.
- Loop: one agent, tools bash, ranged view, exact-match edit with a syntax check, and submit; parallel tool calls; observations capped head-and-tail when they enter; append-only history behind a byte-stable shared prefix; one-pass deterministic masking of old observations at a threshold; no LLM summaries; mechanical stall detection; streamed responses with tool calls dispatched as soon as their arguments are complete; scoped builds and tests with timeouts.
- Local gate, no tokens: a source-only diff built by the harness, touched code compiles, every Path and Name in interface exists.
- Orchestrator: five worker threads kept full; a cost ledger from usage including cached and reasoning tokens; a harness-side queue for the 3 grading slots (likeliest pass first, no probes); pacing toward the target with fallback to the floor box, hard stops at $9.30 and 3 h 45 min; per-task deadlines (start: soft 9 minutes, hard 15); idle workers hedging the last open tasks; connection and cache warm-up before the first next_task(); every task ends in done(k) with its best patch even after an exception; every model and tool call logged through dispatcher.logger(k).
- In-run memory: process notes per repository fingerprint (how tests run, what failed). Nothing written in advance, nothing kept between runs.
</starting_design>

<environment_notes>
Checked on 2026-11-29 in a Claude Code cloud session; re-check anything that matters before relying on it.
- Docker is installed but the daemon is not running: scripts/start_docker.sh starts it. Nested containers, the runner's --cpus and --memory limits, --internal networks and pulls from ghcr.io all worked.
- That machine had 4 CPUs, 15 GB RAM and 60 GB free disk. The runner wants five 1-CPU sandboxes plus three gradings, so time measured there is pessimistic. Report it as an upper bound and say which machine produced it.
- The container is temporary. Commit and push often; task images must be pulled again in a new session.
- HTTPS from nested containers is intercepted by the session's proxy, so certificate checks fail inside them and the runner's egress proxy cannot reach an https upstream directly. The runner accepts a plain-http upstream origin, so scripts/api_relay.py listens on the Docker bridge gateway and forwards /v1/... to the real API with the host's CA bundle; `source scripts/env.sh` starts it and sets A3_API_UPSTREAM and the three model ids. This path was tested from a nested container up to the API's authentication check, not yet with a real key. The relay is development tooling and stays out of src/.
- GitHub: only repository-scoped REST calls work from the session. GraphQL and creating repositories are blocked.
- If the stand-ins are Anthropic models: expert = claude-sonnet-5-5 ($2.00 / $0.10 cache read / $10.00 per 1M tokens, the same as the course's expert tier), standard = claude-haiku-5-5 ($0.10 / $0.50), starter = claude-haiku-5-5. The OpenAI-compatible endpoint (https://api.anthropic.com/v1/) supports tools, parallel tool calls and streaming, but has no prompt caching and ignores reasoning_effort and seed; forced tool_choice and a temperature below 1 return 400 on Sonnet 5.5. Candidates therefore differ through normal sampling and prompt variation, not seeds.
- The course's standard tier is probably much weaker than Haiku 5.5, so Haiku 5.5 will flatter any design that leans on the cheap tier. Tune on Haiku 5.5 because it is cheap, and at each freeze run the tuning set once with CS2680_MODEL_STANDARD=claude-haiku-4-5 as a pessimistic check: it is the weakest Anthropic model still served (older Haikus are retired), costs about ten times as much in real dollars, has a 200K context and takes no effort setting. Report both results, and do not keep a design choice that pays only with the stronger cheap tier.
- The native /v1/messages path is reachable through the runner's proxy as well and has caching and effort control. The agent image has no anthropic package, so a native mode would use standard-library HTTP. Whether the course's own API accepts that path is unknown, so chat completions stays the mode that must work on the grader; a native mode is optional, and every result must say which mode produced it.
</environment_notes>

<how_to_work>
Recon before design. Measure and write to notes/RECON.md: per model, the real id, tool-calling and parallel-call behaviour, reasoning controls and whether reasoning tokens are billed, whether prompt caching is automatic and how long it lives (check usage for cached tokens), tokens per second, and rate limits at 5 to 10 concurrent calls; per task, grading latency (a no-op patch is enough) and cold build and targeted-test times inside the sandbox. These numbers decide most parameters, so let them overrule the starting design.

Local evaluation. Copy the starter into a separate dev directory and give it a 30-task list: the 5 A3 starter tasks plus the 25 in the A4 starter archive (https://cs2680.com/assignments/assignment4.tar.gz). Split once at random into 20 tuning and 10 held-out tasks, plus a 3-task smoke set. Write a scorer outside src/ that computes the three metrics from the runner's results and API usage, not from anything the agent reports. Do not read held-out traces until the final check.

Baselines, then the ladder. Run standard-solo and expert-solo single-attempt baselines on the tuning set, and re-run one unchanged to learn the flip rate. Then build the ladder and compare.

Experiments. One hypothesis per round, written down before the run and chosen by reading full traces of the costliest, slowest and failed tasks. Interleave baseline and candidate runs. Keep a change if, over at least two repetitions, solves do not drop and cost or time per solve improves beyond the measured noise, or if solves rise by two or more and the traces show the mechanism fired. Otherwise revert it whole. An equal result with less code is a keep. Candidates worth testing: expert reasoning effort; speculation during grading; rung-1 step cap or dropping rung 1; one, two or three standard candidates; the expert timer (2, 4, 6 minutes) and step cap; a second standard repair round; near-miss diffs handed to the expert; observation cap size; expert plan with standard execution; in-run memory; a no-op grading at task start to learn the baseline count; continue versus compact restart after a failed grading; bash-only tools.

Deviate when the evidence says so. For example: if recon shows the target is out of reach (slow gradings, a weak standard tier or a slow expert), hold the floor box and tell me which constraint bound; if parallel candidates starve each other on the single CPU, stagger their test runs; if the standard model solves under a fifth of tuning tasks, make rung 1 a scout or drop it; if gradings are slow, use fewer of them and verify more locally; if caching cannot be made to hit, replace append-only history with a rolling window; if a simpler variant matches the ladder within noise, ship the simpler one.

State. Keep NOTES.md (decisions, current best, what is next), experiments/results.tsv (commit, hypothesis, three metrics, per-task outcomes, decision), a commit per round and a tag per frozen variant, so a fresh session can resume from files alone. Keep the Claude Code session logs; they are part of what I will show.

Checking. Before each freeze, have a fresh-context subagent review src/ for bugs and rule violations. Subagents are worth their cost for independent trace analysis and review, not for repeating your own work. Before reporting a number, check it against a result file from this session.
</how_to_work>

<boundaries>
- General mechanisms only. Nothing in src/ or its prompts may key on a task, repository name, file path or test name; knowledge at the level of a language or toolchain is fine. No gold patches, hidden tests or grader output in src/. You may read grader logs for tuning tasks after a run to classify failure types, and only to improve general mechanisms. These are the course's rules, and the result is only worth showing if it follows them.
- Task images may contain git history beyond the checked-out commit. The harness must not read it; refuse such commands in the shell tool and note what you find in NOTES.md so I can report it.
- Leave dispatcher/, madsOpt.py and evaluation_scripts/ unmodified in the submission tree. Never hard-code the API URL or commit the key.
- Spend: cap each local run at $0.40 per task at course prices, and the whole project at DEV_BUDGET_USD of real spend, the amount I give you when I start the session (ask if I did not). Tell me when 80% is used and stop at the cap.
- Ask me before: spending past a cap, contacting anyone, or deleting Docker images or data you did not create. Installing local dev dependencies, running Docker and running local evaluations inside the caps need no approval.
- If CS2680_API_KEY, A3_API_UPSTREAM or any of the three model ids is not set, read the code, write the plan to NOTES.md, and stop to tell me.
- REPORT.md is what the instructor will read. Keep it factual, name the stand-in models and how they map to the three tiers, and never present local numbers as leaderboard results.
</boundaries>

<done>
- With src/ frozen, three full runs on the held-out set under the real limits (scaled by task count) all finish inside budget and time, each lands inside the floor box at course prices (under $0.31 and 340 s per solved), and their mean solve count is at least the expert-solo baseline's on the same tasks. That is the minimum. Keep iterating toward the target while experiments still pay, and freeze when three consecutive rounds bring no gain beyond noise or the budget is spent. REPORT.md states how close the frozen harness came to the target on each of the three metrics and which constraint bound. These are local indicators on different tasks and models, not a rank.
- `python3 evaluation_scripts/run_all.py --limit 0` passes in the submission tree, src.zip is built, and an automated scan finds no task or repository strings in src/.
- REPORT.md gives, key numbers first, the final metrics with their range, both baselines, a per-task table, what was kept, what was reverted and why, and what you would try next. Write it for a reader who has not seen this session.
</done>
