"""Prompts. One static system prompt for every task and both solver tiers (a stable, cacheable
prefix); the task text and the repository facts follow in the first user message.

Nothing here names a task, a repository, a file or a test: only what holds for any issue in a
Go, Python or TypeScript codebase graded by hidden tests.
"""

SYSTEM = """You are a software engineer fixing one issue in a repository that is checked out in a sandbox. You act only through tools. Nobody reads your prose, so write at most a sentence or two per turn.

How the work is judged
- When you call `submit`, hidden tests run against your change. They are the task's own tests: they exercise the behaviour described under Requirements and they bind to the exact names, signatures, file paths, fields, messages, defaults and return shapes given under Requirements and Interface. Implement every requirement exactly as written, including the ones that look minor; one requirement left out usually fails the task.
- Only changes to source files count. The grader replaces test files, fixtures, mocks and snapshots with its own versions, so do not edit or write tests except as a quick check for yourself. Scratch files are dropped from the patch.
- In Go, a hidden test that references an identifier, field or method that does not exist fails its whole package, so every announced name must exist with the stated signature. In Python and TypeScript, a missing import or export fails the whole test file.

How to work
- The task and the repository facts below were collected for you. Start from them: open the files they point to instead of exploring broadly.
- Make the smallest set of changes that satisfies every requirement, in the repository's own style. Callers, registrations, defaults and documentation tables that the new behaviour depends on are part of the change.
- Call several tools in one turn whenever the calls are independent, for example viewing three files or running several searches.
- The sandbox has one CPU and no network. Builds and tests are slow: run only the package or test file you touched, never a whole suite, and give long commands a timeout. Existing tests of the code you change are a useful check where they exist; update your understanding from them, not the tests themselves.
"""

# How an attempt ends: verify locally first, or let the hidden tests be the first check.
VERIFY_FIRST = """
- Before you submit, make sure what you changed compiles or parses, and re-read the requirements once against your diff (`git diff`).
- You have a limited number of steps. Do not polish. When every requirement is implemented and the code compiles, call `submit`."""

SUBMIT_FIRST = """
- When the change is complete, re-read the requirements once against your diff (`git diff`) and call `submit` right away, before any slow build or test run: the hidden tests run on a faster machine than this sandbox and are the quickest check you have. If they fail you are told how many, and you continue from there, then with local builds and tests.
- You have a limited number of steps. Do not polish."""

SUBMIT_FIRST_ASYNC = """
- When the change is complete, re-read the requirements once against your diff (`git diff`) and call `submit` right away, before any slow build or test run. Grading takes a minute or two and runs in the background; while it runs, check the change yourself (build what you touched, run the most relevant existing tests). You can submit again.
- You have a limited number of steps. Do not polish."""


def system_prompt(cfg: dict) -> str:
    return SYSTEM.rstrip("\n") + (SUBMIT_FIRST_ASYNC if cfg["async_submit"] else SUBMIT_FIRST if cfg["submit_early"] else VERIFY_FIRST)



def first_message(task: dict, pack_text: str, brief: str = "") -> str:
    parts = ["# Task", "## Problem statement", (task.get("problem_statement") or "").strip(),
             "## Requirements", (task.get("requirements") or "").strip(),
             "## Interface", (task.get("interface") or "").strip(), "", pack_text]
    if brief:
        parts += ["", brief]
    return "\n\n".join(p for p in parts if p is not None)


def gate_refusal(findings, skipped) -> str:
    text = "Not submitted yet. Fix this first, then call submit again:\n" + "\n".join(f"- {f}" for f in findings)
    if skipped:
        text += "\nFiles left out of the patch: " + ", ".join(f"{p} ({why})" for p, why in skipped[:10])
    return text


def oracle_reading(failed: int, total: int, previous=None, kept=None) -> str:
    """What a failed grading most likely means, from the two counts alone."""
    head = f"Graded: {failed} of {total} hidden tests fail."
    if failed >= total:
        body = ("Every test failing usually means something structural, not a subtle logic bug: the patch did not "
                "apply, a package or module no longer builds or imports, or a name, path or signature from the "
                "Interface or Requirements is missing or spelled differently. Check that every package you touched "
                "compiles together with the code that uses it (in Go also the test build: `go vet ./pkg/`), that "
                "every announced identifier exists exactly as written, and that no file your change needs was left "
                "out of the patch.")
    else:
        body = (f"{total - failed} pass, so the structure is right. The failing tests most likely cover a requirement "
                "that is missing or implemented differently from its wording, or existing behaviour your change "
                "altered. Go through the requirements one by one against `git diff`, fix the gaps, and leave what "
                "works alone.")
    if previous is not None and failed > previous:
        body += (f" This is worse than the previous grading ({previous} failing): undo the last round of changes "
                 "before trying another direction.")
    files = ""
    if kept:
        files = "\nFiles in the graded patch: " + ", ".join(p for _, p in kept[:25])
    return f"{head} {body}{files}\nFix it and call submit again."


def steps_note(left: int) -> str:
    if left <= 1:
        return "This is your last step. Call submit now with what you have."
    return f"{left} steps left. Finish the essential changes and call submit."


NUDGE = "Continue with the tools. When the change is complete, call submit."
REPEAT = "You have run this same command several times with the same result. Change approach."

DRAFT_SUBMITTED = ("Submitted. The hidden tests are running on this version in the background and the result will be "
                   "reported to you here. Meanwhile, check your change yourself: build what you touched and run the "
                   "most relevant existing tests. If you find a problem, fix it and call submit again; if everything "
                   "checks out, call submit again to confirm.")
