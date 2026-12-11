"""Every tunable in one place. Model ids, the API URL and the key come from the environment."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Tier:
    env: str          # environment variable holding the model id
    price: tuple      # dollars per million tokens: fresh input, cached input, output
    turns: int        # model calls allowed in one attempt
    max_tokens: int   # output cap for one reply


STANDARD = Tier("CS2680_MODEL_STANDARD", (0.08, 0.004, 0.28), turns=100, max_tokens=8000)
# The expert model (2.00, 0.10, 10.00) is not used: it cost about $5.90 of a $7.02 run for 0 to 2 solved tasks.

STAGES = (STANDARD,) * 8  # at most this many attempts per task, until one passes: pairs of a fresh start and a repair
WORKERS = 5               # tasks open at once (the dispatcher allows 5)
REQUESTS_PER_S = 1.3      # pacing shared by all workers; the API throttles above this
RETRIES = 10              # per model call, on 429, 5xx and dropped connections: about 5 minutes of patience
BUDGET_USD = 9.0          # the run's model spend stops here; the course's limit is $10
TASKS = 26                # tasks in a run: a task gets an equal share of the money and of the workers' time that are left
RUN_SECONDS = 3.6 * 3600  # all work ends here (the run limit is 4 h)
CACHE_TOKENS = 350_000    # what the API's prompt cache holds for one key (measured): each worker's prompt stays under an equal share

NUDGE_AFTER = 6           # turns without a changed file before the first reminder
NUDGE_EVERY = 4           # then every this many turns
STUCK_AFTER = 40          # turns in a row without a change to the tree before an attempt ends: the model is out of ideas
GRADE_AFTER = 3           # turns without a further change before the harness grades on its own
OUTPUT_CHARS = 10_000     # a tool result longer than this keeps its head and tail
BASH_SECONDS = 600        # default command timeout; the sandbox allows up to 900
