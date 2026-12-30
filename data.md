# Data

The numbers behind the [README](README.md): every graded submission, what each part of the harness is worth, its limits, and how the API behaves. The code in this repository is submission 10; the ranked entry is [submission 9](https://github.com/marcft/swe-agent/tree/f754a6c).

- **Submissions** ran on the competition's machines, on 26 hidden tasks picked from SWE-bench Pro.
- **Local runs** used an Apple Silicon laptop with emulated x86 images and other tasks. Most used the same 15 hard ones. Their solve counts are not leaderboard results, and their times are not reported.
- Totals are derived: tasks solved times cost per solved task.

## Every submission

| # | What it ran | Solved | Cost per solved | Total | Model calls |
| --- | --- | --- | --- | --- | --- |
| 1 | Cheap model for 50 turns, then the expert for 25 | 12 | $0.3834 | $4.60 | 1,767 |
| 2 | Cheap model only, three fresh attempts of 50 turns | 8 | $0.0848 | $0.68 | 2,752 |
| 3 | Two cheap attempts, one expert review, a third cheap attempt | 7 | $0.2055 | $1.44 | 2,928 |
| 4 | One cheap attempt, stopped when a grading brings no progress | 5 | $0.0533 | $0.27 | 1,054 |
| 5 | Cheap model for 150 turns, then the expert for 50 | 13 | $0.3533 | $4.59 | 2,803 |
| 6 | Two cheap conversations sized to fit the cache, then the expert | 15 | $0.4677 | $7.02 | 3,802 |
| 7 | Cheap model only, four attempts in two pairs | 15 | $0.1091 | $1.64 | 4,511 |
| 8 | The same code as 7 | 13 | $0.1157 | $1.50 | 5,279 |
| 9 | Up to eight attempts, and spare time goes to the hard tasks (the ranked entry) | 19 | $0.1115 | $2.12 | 7,112 |
| **10** | **`bash` as the only tool, every attempt from a clean tree (this code)** | **18** | **$0.1323** | **$2.38** | **9,170** |
| 11 | A different working method for each attempt, no cap on attempts | 13 | $0.2162 | $2.81 | 10,256 |
| 12 | Cancelled after 8 of 26 tasks | | | | |
| 13 | As 10, with a shorter prompt and the cache limit back | 12 | $0.2010 | $2.41 | 8,487 |

### Where the solves came from

Model calls spent on each solved task. An attempt has at most 100 turns.

| Model calls | Submission 9 | Submission 10 |
| --- | --- | --- |
| 1 to 100 | 10 | 7 |
| 101 to 200 | 2 | 3 |
| 201 to 400 | 4 | 5 |
| More than 400 | 3 | 3 |

About half of all calls went to tasks that stayed unsolved: 55% in submission 9 and 54% in submission 10. Over the 12 graded submissions, 3 tasks were solved every time and 4 were never solved.

## The front of the ranking

Rank 1 on 8 December 2026. An entry is on the front when no other beats it on both numbers. The entry in bold is submission 9.

| Solved | Cost per solved |
| --- | --- |
| 23 | $0.4153 |
| 20 | $0.3936 |
| **19** | **$0.1115** |
| 16 | $0.1022 |
| 14 | $0.0835 |
| 12 | $0.0678 |
| 11 | $0.0517 |
| 7 | $0.0274 |

## What paid off

| Part | Evidence |
| --- | --- |
| Cheap model only | 15 solved for $7.02 with the expert, 15 for $1.64 without (submissions 6 and 7) |
| More attempts and shared time | 15 and 13 solved with four attempts, 19 with eight (submissions 7, 8 and 9) |
| Grading with the hidden tests | They still failed 223 of 238 times when the model's own last check was clean (local) |
| 100-turn limit | Without it, 887 extra calls solved nothing (local) |
| Keeping conversations inside the cache | Cached input rose from 85.3% to 95.4%, and the cheap model's bill fell from $1.49 to $0.64 (local; other things changed too) |

## What did not, or is not proven

| Part | Evidence |
| --- | --- |
| Context search, `edit` tool, syntax check, reminder to edit | 18 solved without them (submission 10), so they are not in this code |
| Repairing an earlier patch | The first repair solved 9 of 30 tasks, further repairs 0 of 14 (local); submission 10 solved 18 with no repairs |
| A different method for each attempt | 17% of attempts solved, against 21% for plain ones (local); submission 11 solved 13 |
| Showing later attempts the earlier diffs | 1 of 30 later attempts solved (local) |
| Temperature 0.7 | 9 of 15 solved, inside the usual 8 to 12 (local) |
| An expert review handed to the cheap model | 7 solved, against 8 without it, for $0.76 more (submissions 2 and 3) |
| Forcing a tool call on every turn | 40 turns or more without an edit (local) |

## Limits

| Scope | Limit | Value |
| --- | --- | --- |
| Run | Model spend | $9 (the competition allows $10) |
| Run | Time | 3.6 hours (the competition allows 4) |
| Run | Tasks open at once | 5 |
| Run | Request rate | 1.3 a second, shared by all workers |
| Task | Attempts | 8 |
| Task | Time | An equal share of the worker time left, read again before each attempt |
| Attempt | Turns | 100 |
| Attempt | Prompt size | 70,000 tokens |
| Attempt | Turns in a row without a change to an existing patch | 40 |
| Turn | Output | 8,000 tokens |
| Turn | Automatic grading | After 3 turns without a further change |
| Tool | `bash` time | 600 s by default, 900 s at most |
| Tool | `bash` output | 10,000 characters, head and tail kept |

## The API

Prices are in dollars per million tokens.

| Model | Fresh input | Cached input | Output | Average cost of a turn |
| --- | --- | --- | --- | --- |
| Cheap ("standard") | $0.08 | $0.004 | $0.28 | $0.0003 |
| Expert | $2.00 | $0.10 | $10.00 | $0.0076 |

| Behaviour of the cheap model's API | Measured |
| --- | --- |
| Cache size | About 350,000 to 450,000 tokens per key, counted in tokens and not in conversations |
| Cache lifetime when idle | Alive after 180 s, gone after 420 s |
| Rate limit | 104 of 104 calls fine at 1.3 a second; first refusal at 3 a second after 139 calls |

## Not explained

- Submissions 11 and 13 fell to 13 and 12. They ran one to two days after 9 and 10, so the drop may come from the code or from the day. No unchanged version was run again to tell.
- The ranges above come from few runs. A difference of 2 solves between two designs means nothing by itself.
