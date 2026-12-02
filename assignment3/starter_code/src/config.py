"""Every tunable in one place. Model ids, the API URL and the key come from the environment."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Tier:
    env: str          # environment variable holding the model id
    price: tuple      # dollars per million tokens: fresh input, cached input, output
    turns: int        # model calls allowed in one attempt
    submissions: int  # gradings allowed in one attempt
    max_tokens: int   # output cap for one reply


STANDARD = Tier("CS2680_MODEL_STANDARD", (0.08, 0.004, 0.28), turns=50, submissions=3, max_tokens=8000)
EXPERT = Tier("CS2680_MODEL_EXPERT", (2.00, 0.10, 10.00), turns=25, submissions=2, max_tokens=3000)

WORKERS = 5               # tasks open at once (the dispatcher allows 5)
REQUESTS_PER_S = 1.3      # pacing shared by all workers; the API throttles above this
RETRIES = 6               # per model call, on 429, 5xx and dropped connections
BUDGET_USD = 9.0          # stop calling models here (the run limit is 10)
RUN_SECONDS = 3.6 * 3600  # stop starting work here (the run limit is 4 h)
TASK_SECONDS = 40 * 60    # one task, both tiers together

NUDGE_AFTER = 6           # turns without a changed file before the first reminder
NUDGE_EVERY = 4           # then every this many turns
OUTPUT_CHARS = 10_000     # a tool result longer than this keeps its head and tail
BASH_SECONDS = 600        # default command timeout; the sandbox allows up to 900
