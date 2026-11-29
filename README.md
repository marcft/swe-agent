# swe-agent

A cost- and latency-optimised coding-agent harness for SWE-bench Pro style tasks, built for the
CS2680 Assignment 3 "harness competition". The harness fixes real repository issues through a
black-box model API and is judged on three numbers at once: tasks solved, dollars per solved
task, and wall-clock seconds per solved task.

**Status: design stage.** The design and the build brief are written; no harness code has been
written and nothing has been run. See `NOTES.md` for the current state.

## The idea

A verified race. On each task, two or three cheap-model attempts run side by side; the hidden
tests decide which patch stands; a tightly bounded expert model steps in on a timer or a failed
grading. Cheap attempts absorb the easy tasks, so expert spend goes only where it is needed, and
the parallelism keeps the cascade from costing time. `docs/DESIGN.md` has the full reasoning,
the evidence it rests on, and the conditions under which parts of it should be dropped.

## Layout

| Path | What it holds |
| --- | --- |
| `PROMPT.md` | The brief for the agent that builds and tunes the harness |
| `docs/DESIGN.md` | Design document: assignment rules, targets, evidence, design, iteration plan, risks |
| `CLAUDE.md` | Working rules for agents in this repository |
| `NOTES.md` | Running state: verified facts, decisions, next steps |
| `scripts/` | Setup: fetch the course starter, start Docker, API relay, environment |
| `assignment3/starter_code/src/` | The harness (tracked once written; the course runner around it is fetched, not committed) |

## Getting started

The course's runner is not redistributed here; `scripts/bootstrap.sh` downloads it.

```bash
bash scripts/bootstrap.sh
bash scripts/start_docker.sh
source scripts/env.sh          # needs CS2680_API_KEY in the environment
```

Then follow `CLAUDE.md`. Requirements: Linux x86_64, Docker, Python 3.10+, and about
15 GB of disk for the five starter task images (more for the larger development set).

## Rules this project follows

No gold patches or hidden tests, nothing written for particular tasks or repositories, and
numbers reported only from runs actually made. Built with AI coding agents; session logs are
kept as the record of how.
