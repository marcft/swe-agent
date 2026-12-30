"""Every tunable in one place. Model ids, the API URL and the key come from the environment."""

MODEL = "CS2680_MODEL_STANDARD"   # environment variable holding the model id: the cheap model; the expert is not used,
                                  # it cost about $5.90 of a $7.02 run for 0 to 2 solved tasks
PRICE = (0.08, 0.004, 0.28)       # dollars per million tokens: fresh input, cached input, output
ATTEMPTS = 8              # at most, per task, until one passes: each a fresh start on a clean tree
TURNS = 100               # model calls allowed in one attempt
MAX_TOKENS = 8000         # output cap for one reply
WORKERS = 5               # tasks open at once (the dispatcher allows 5)
REQUESTS_PER_S = 1.3      # pacing shared by all workers; the API throttles above this
RETRIES = 10              # per model call, on 429, 5xx and dropped connections: about 5 minutes of patience
BUDGET_USD = 9.0          # the run's model spend stops here; the course's limit is $10
TASKS = 26                # tasks in a run: a task gets an equal share of the workers' time that is left
RUN_SECONDS = 3.6 * 3600  # all work ends here (the run limit is 4 h)
CACHE_TOKENS = 350_000    # what the API's prompt cache holds for one key (measured): each worker's prompt stays under an equal share

STUCK_AFTER = 40          # turns in a row without a change to an existing patch before an attempt ends: the model is out of ideas
GRADE_AFTER = 3           # turns without a further change before the harness grades on its own
OUTPUT_CHARS = 10_000     # a tool result longer than this keeps its head and tail
BASH_SECONDS = 600        # default command timeout; the sandbox allows up to 900
