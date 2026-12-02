# swe-agent

A small coding-agent harness for SWE-bench Pro style tasks, written for the CS2680 Assignment 3
harness competition. It fixes real repository issues through a black-box model API with a cheap
"standard" model and a 25x more expensive "expert" model, and is judged on three numbers at once:
tasks solved, dollars per solved task and wall-clock seconds per solved task.

**Status: implemented, checked once, not yet benchmarked.** One run of the course's five starter
tasks on a laptop solved 3 of 5 for $0.69 in model calls. That is a smoke test, not a result: five
tasks, one run, and x86 task images emulated on ARM, so there are no usable times. The numbers
below are measurements of the API and of model behaviour from small development trials, which is
what the design is built on.

## Design

One loop, cheap model first, hidden tests decide, expert only on failure.

1. **Context before turn one, without a model call.** The harness greps the repository for the
   names quoted in the task and includes the files the task's interface names.
2. **The standard model works the task** with three tools: `bash`, `edit` (exact text
   replacement) and `submit`. History is append-only and never compacted.
3. **`submit` runs the hidden tests** and returns only how many fail. A pass ends the task; a fail
   count goes back to the model, which keeps working.
4. **The expert model gets one attempt** if the standard model runs out of turns or submissions.
   It starts in a fresh context: on top of the earlier patch when that was a near miss, on a clean
   tree otherwise. It runs the same loop with tighter limits.
5. **Four guards, no model calls.** A reminder when no file has changed after six turns; a
   recovery message when a reply is cut off at the output limit or has no tool call; build
   handling (compile in the background at task start, long command timeouts, no sleep-polling);
   and request pacing with retries.
6. **A ledger** records fresh, cached and output tokens and dollars for every model call.

Five tasks run in parallel, one worker thread each.

| File in `assignment3/starter_code/src/` | Holds |
| --- | --- |
| `agentic_loop.py` | Workers, the per-task flow, the loop, the prompts |
| `tools.py` | `bash`, `edit`, the context gatherer |
| `llm.py` | Pacing, retries, cost ledger |
| `config.py` | Every tunable |
| `sandbox.py`, `sandbox_server.py` | The course's sandbox client and server, fetched by `scripts/bootstrap.sh`, unchanged |

## Why it looks like this

Each mechanism answers something measured in development trials against the course API (three of
the five starter tasks, 21 short runs, a laptop). They are observations, not benchmark results.

| Observation | Consequence |
| --- | --- |
| A turn costs about $0.0003 on the standard model and $0.0076 on the expert | Standard first; the expert only where it failed |
| Prompt caching is automatic and cached input is billed at 5%; most runs sat at 96 to 98% cached input with append-only history | No compaction, no history rewriting |
| On a Python task a 40-turn run spent 254 s waiting for the model and 6 s running commands | Turns are the time budget, so remove turns |
| Both models issued one tool call per turn in 40 of 40 turns of a plain bash loop, and the standard model's first edit came at turn 30 | Gather context up front; remind the model to edit |
| With gathered context and an edit tool the same model passed 4, 6 and 7 of 8 hidden tests, against 0 of 8 | Those two are the only additions to bash |
| Forcing a tool call on every turn left both models exploring for 40+ turns with no edit | The models reason in their visible text; leave it alone |
| The expert wrote 32,000 characters of analysis in one reply and edited nothing; told its reply was cut off, it solved a Go task in 17 turns | Cut-off recovery and a low output cap |
| On a Go task the standard model lost over 1,000 s to cold builds, its own `timeout 30` wrappers and `sleep 60` polling (emulated x86, so pessimistic) | Background compile, long timeouts, refuse sleep |
| 1.3 requests per second ran clean; 3 per second hit HTTP 429 after 139 calls | One paced client for all workers; no racing candidates |

Things deliberately left out because nothing measured called for them: parallel candidate
patches, sub-agents, planners, LLM summarisation, retrieval, cross-task memory and a third model
tier.

## Running it

The course's runner is not redistributed here; `scripts/bootstrap.sh` downloads it around `src/`.
It needs Linux x86_64, Docker, Python 3.10+ and a course API key.

```bash
bash scripts/bootstrap.sh
cd assignment3/starter_code
bash evaluation_scripts/prepare_images.sh
export CS2680_API_KEY=...
export CS2680_MODEL_EXPERT=expert CS2680_MODEL_STANDARD=standard CS2680_MODEL_STARTER=starter
python3 evaluation_scripts/run_all.py --limit 0   # preflight, no model spend
python3 evaluation_scripts/run_all.py
```

## Rules this project follows

General mechanisms only: nothing in `src/` keys on a task, repository, file path or test name. No
gold patches or hidden tests. Numbers are reported only from runs actually made, with the machine
they came from.
