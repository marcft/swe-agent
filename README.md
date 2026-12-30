# swe-agent

**A 343-line coding agent with one tool, `bash`. It solved 18 of 26 SWE-bench Pro tasks for $2.38 in total, using only a cheap model.**

**The longer version it was cut down from is rank 1 on the open ranking of Harvard's CS2680 coding-agent competition**, with 19 solved for $2.12.

![Open ranking: tasks solved against cost per solved task. The circled point is the longer version of this harness, with 19 solved at $0.11 each.](assets/ranking.png)

*Each dot is an entry; higher and further right is better. The circled one is the longer version, at 19 solved and $0.11 each. This version scored 18 at $0.13 and is not drawn, because the ranking shows one entry per account. Ranking as of 8 December 2026.*

Rank 1 is the Pareto front: no other entry solves as many tasks for less. Eight entries are on it. Among all other accounts, the cheapest entry with 18 or more solved pays **2.5 times as much per task** as this version ($0.33 against $0.13).

- **Cheap model only.** The competition also offers an expert model that costs about 25 times more per call. This harness never calls it.
- **Almost nothing in it.** No edit tool, no context search, no sub-agents, no planner, no retrieval.
- **Built from measurements.** 12 graded submissions and more than 20 local runs, failures included: [data.md](data.md).

## The idea

A cheap model does not fail a task for good. It has a chance on each attempt, so give it more attempts.

| Submission | What it ran | Solved | Cost per solved task | Total |
| --- | --- | --- | --- | --- |
| 6 | Cheap model, then the expert on what was left | 15 | $0.4677 | $7.02 |
| 7 | Cheap model only, up to 4 attempts | 15 | $0.1091 | $1.64 |
| 8 | The same code as 7, uploaded again | 13 | $0.1157 | $1.50 |
| 9 | Up to 8 attempts, 501 lines ([code](https://github.com/marcft/swe-agent/tree/f754a6c)) | 19 | $0.1115 | $2.12 |
| **10** | **Up to 8 attempts, `bash` only, 343 lines (this code)** | **18** | **$0.1323** | **$2.38** |

Submissions 7 and 8 ran identical code and solved 19 different tasks between them, but only 9 in both. So the harness retries instead of paying for a stronger model. In submission 10, 8 of the 18 solves came after more than 200 model calls on the task.

## How it works

1. **Start clean.** Each attempt is a new conversation on a clean copy of the repository, with only the task text.
2. **Let the model work** with `bash`. It searches, edits and tests with ordinary commands.
3. **Grade when it stops editing.** The competition lets an agent run the hidden tests and returns only how many fail. The harness does this when the code has not changed for three turns, and tells the model the count.
4. **Start over when stuck,** up to eight times.
5. **Share the time.** Easy tasks finish early, and the time they leave goes to the hard ones.

Five tasks run in parallel, one thread each.

## What was cut

Submission 10 is submission 9 with these parts removed. It solved one task fewer, which is within the 2 solves that identical code has differed by.

| Removed | Local result on 15 hard tasks |
| --- | --- |
| Repairing the closest earlier patch, and the reminder to edit | 12 solved without them, 11 with |
| Context search, syntax check, `submit` tool, background build, refusal of `sleep` | 11 and 9 solved without them, 12 and 8 with |
| `edit` tool | 10 solved without it, 9 with |

## What the measurements decided

| Measured | So the harness |
| --- | --- |
| The expert took about $5.90 of a $7.02 run and solved at most 2 of its 15 tasks (estimate) | never calls it |
| When the model's own last check was clean, the hidden tests still failed 223 of 238 times | grades by itself and reports the count |
| Without a turn limit, 887 calls past turn 100 solved nothing | ends an attempt at 100 turns |
| Cached input costs 5% of fresh input, and the cache holds about 350,000 tokens | only appends to the history, and keeps each of the 5 conversations under 70,000 |
| 3 requests a second were refused after 139 calls; 1.3 ran clean | paces all workers through one client |

## How far to trust the 18

- It is one run. Identical code has differed by 2 solves, and two later variants scored 13 and 12.
- The score is not comparable to published SWE-bench Pro results, because here the agent sees how many hidden tests fail.

## The code

Everything is in `assignment3/starter_code/src/`, and it is the exact code of submission 10.

| File | Holds |
| --- | --- |
| `agentic_loop.py` | Workers, attempts, the loop, the prompts |
| `tools.py` | The `bash` tool and the check for code changes |
| `llm.py` | Pacing, retries, the cost ledger |
| `config.py` | Every limit and price |

## Running it

You need Linux x86_64, Docker, Python 3.10+ and a course API key. The course's runner is not redistributed here; the first script downloads it around `src/`.

```bash
bash scripts/bootstrap.sh
cd assignment3/starter_code
bash evaluation_scripts/prepare_images.sh
export CS2680_API_KEY=...
export CS2680_MODEL_EXPERT=expert CS2680_MODEL_STANDARD=standard CS2680_MODEL_STARTER=starter
python3 evaluation_scripts/run_all.py --limit 0   # preflight, no model spend
python3 evaluation_scripts/run_all.py
```

Nothing in `src/` depends on a particular task, repository, file path or test name.
