# Working in this repository

This repository holds a coding-agent harness for the CS2680 Assignment 3 "harness competition":
a Python package that fixes SWE-bench Pro issues through a model API and is scored on tasks
solved, dollars per solved task and seconds per solved task.

- `PROMPT.md` is the task brief. Read it first and follow it.
- `docs/DESIGN.md` is the reasoning, evidence and numbers behind the starting design. It is
  reference, not a specification: measurements overrule it.
- `NOTES.md` is the running state: what has been verified, what is decided, what is next. Update
  it as you work so a fresh session can resume from files alone.

## What is tracked

Only our own work is committed: `assignment3/starter_code/src/` (the harness), `scripts/`,
`docs/`, notes and experiment logs. The course's runner (`dispatcher/`, `evaluation_scripts/`,
`madsOpt.py`) is fetched by `scripts/bootstrap.sh` and is ignored by git. Do not commit it, do
not modify it in the submission tree, and do not commit grader output, gold patches, hidden
tests, task images or keys.

## Setup, in order

```bash
bash scripts/bootstrap.sh          # fetch the A3 starter and the A4 task list
bash scripts/start_docker.sh       # cloud sessions ship the Docker daemon stopped
source scripts/env.sh              # relay + stand-in model ids; needs CS2680_API_KEY
cd assignment3/starter_code
bash evaluation_scripts/prepare_images.sh
python3 evaluation_scripts/run_all.py --limit 0    # preflight: no model spend
```

`run_all.py` asks for a first and last name on its first run and sends them to the model API in
a session-id header. Fill `dispatcher/student_name.json` with a neutral label instead of a real
name before running without a terminal.

## Rules

- General mechanisms only: nothing in `src/` or its prompts may key on a task, repository name,
  file path or test name. Language- and toolchain-level knowledge is fine.
- The API key is read from the `CS2680_API_KEY` environment variable. Never print it, write it
  to a file or commit it. If it is missing, stop and say so.
- This repository is public. Do not name or tag the course's instructor or staff in any file,
  commit message, issue or pull request, and do not add collaborators.
- Report numbers only from result files produced in the current work, and never present local
  results as leaderboard results.
