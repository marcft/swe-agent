# swe-agent

A cost- and latency-optimised coding-agent harness for SWE-bench Pro style tasks, built for the
CS2680 Assignment 3 "harness competition". The harness fixes real repository issues through a
black-box model API and is judged on three numbers at once: tasks solved, dollars per solved
task, and wall-clock seconds per solved task.

**Status: built and measured.** The harness is in `assignment3/starter_code/src/`. `REPORT.md`
has the results, `experiments/ROUNDS.md` the experiment log, `NOTES.md` the running state.

## The idea

A ladder with the hidden tests as the judge. Each task first gets one attempt by the cheap
model, bounded by time. Its patch is graded; if it passes, the task is done for a fraction of a
cent. Only if it fails does the expert model start, from a clean tree, with a real budget and up
to two repair rounds that are told what the failing counts most likely mean. The starting design
in `docs/DESIGN.md` (parallel cheap candidates, expert on a timer, hand-over of near-miss diffs)
was built first, measured, and replaced where the measurements disagreed; `experiments/ROUNDS.md`
records each step.

## Layout

| Path | What it holds |
| --- | --- |
| `PROMPT.md` | The brief for the agent that builds and tunes the harness |
| `docs/DESIGN.md` | Design document: assignment rules, targets, evidence, design, iteration plan, risks |
| `CLAUDE.md` | Working rules for agents in this repository |
| `NOTES.md` | Running state: verified facts, decisions, next steps |
| `REPORT.md` | Results: metrics, baselines, per-task table, what was kept and reverted |
| `experiments/` | `ROUNDS.md` (hypotheses and decisions), `results.tsv` (every scored run), `split.json` |
| `notes/` | `RECON.md` and the raw recon records |
| `scripts/` | Setup (starter fetch, Docker, API relay), local evaluation (`dev_run.py`, `score_run.py`), tools |
| `assignment3/starter_code/src/` | The harness (the course runner around it is fetched, not committed) |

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
