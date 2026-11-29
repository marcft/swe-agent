"""Harness settings: every tunable in one place.

The course API settings are environment variables, not config: CS2680_API_KEY, CS2680_BASE_URL and
the model ids CS2680_MODEL_EXPERT / CS2680_MODEL_STANDARD / CS2680_MODEL_STARTER.

DEFAULTS is the frozen configuration: it is what runs when the grader takes src/ and nothing else.
For local experiments one run may override keys through CS2680_HARNESS_OVERRIDES (a JSON object;
the runner passes every CS2680_* variable into the agent container). Unknown keys are refused, so
a typo cannot silently run the default.
"""
import json
import os

# course price table, $ per 1M tokens: (input, cached input, output)
PRICES = {"expert": (2.00, 0.10, 10.00), "standard": (0.08, 0.004, 0.28), "starter": (0.01, 0.0005, 0.04)}

DEFAULTS = {
    # --- model client
    "transport": "auto",            # auto | messages (native /v1/messages) | chat (chat completions)
    "effort_standard": "medium",    # reasoning effort per tier ("" = do not send the parameter)
    "effort_expert": "low",
    "max_tokens": 8000,
    "api_timeout_s": 240,
    "api_retries": 6,
    # --- run limits (the leaderboard's; local runs scale them by task count)
    "run_budget_usd": 10.0,
    "run_limit_s": 14400,
    "budget_stop_frac": 0.93,       # no new model work past this share of the budget
    "time_stop_frac": 0.9375,       # every open task submits its best patch and ends (3 h 45 of 4 h)
    "workers": 5,
    "grading_slots": 3,
    # --- ladder
    "standard_candidates": 1,       # rung 1: parallel standard attempts per task (0 = none)
    "standard_steps": 25,
    "standard_secs": 240,
    "standard_followups": 0,        # repair rounds a standard attempt gets after a failed grading
    "expert": True,                 # rung 2 exists
    "expert_timer_s": 240,          # start the expert if nothing was submitted by then
    "expert_steps": 20,
    "expert_secs": 420,
    "expert_followups": 1,          # rung 3: gradings after the expert's first failed one
    "task_soft_s": 540,             # no new rung after this
    "task_hard_s": 900,             # submit the best patch and end the task
    "warmup": False,                # rung 0 starts a low-priority background build of the likely packages
    # --- loop
    "obs_chars": 6000,              # cap per tool observation (head and tail kept)
    "bash_timeout_s": 120,
    "bash_timeout_max_s": 300,
    "gate_overrides": 2,            # after this many gate refusals a non-empty patch goes through
    "submit_early": False,          # the first submit skips the local build check and the prompt asks for it early
    "async_submit": False,          # the first submit is graded in the background while the attempt verifies
    "self_audit": False,            # first submit returns the diff for a requirement-by-requirement check
}


def load() -> dict:
    cfg = dict(DEFAULTS)
    raw = os.environ.get("CS2680_HARNESS_OVERRIDES", "").strip()
    if raw:
        over = json.loads(raw)
        unknown = sorted(set(over) - set(cfg))
        if unknown:
            raise ValueError(f"unknown harness override(s): {unknown}")
        cfg.update(over)
    return cfg


def model_id(tier: str) -> str:
    return os.environ[f"CS2680_MODEL_{tier.upper()}"]
