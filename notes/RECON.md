# Recon

Measured on 2026-11-29 in a Claude Code cloud session (4 CPUs, 15 GB RAM, ~60 GB disk), before
the design was committed. Raw records: `notes/recon_api.jsonl` (model API) and
`notes/recon_sandbox.jsonl` (task containers). Probes: `scripts/recon_api.py`, `scripts/sbx.py recon`.
Times from this machine are upper bounds: the runner wants five 1-CPU sandboxes plus three
gradings and the machine has four cores.

## Model API (stand-ins)

| | expert | standard | pessimistic standard |
| --- | --- | --- | --- |
| Model id requested | `claude-sonnet-5` | `claude-haiku-5-5` | `claude-haiku-4-5` |
| Model id served | `claude-sonnet-5` | `claude-haiku-5-5` | `claude-haiku-4-5-20251001` |
| Tool calling, native and chat-completions | yes | yes | yes |
| Parallel tool calls in one turn (3 independent reads asked) | 3 | 3 | 3 |
| Output speed, streamed | ~115 tok/s | ~270 tok/s | ~125 tok/s |
| Time to first byte | 0.45 s | 0.35 s | 0.32 s |
| Reasoning by default | adaptive; a 600-word writing task spent ~2,900 output tokens before the first visible token | adaptive, on; ~2,000 tokens before the first visible token | none |
| `effort` (native `output_config`) | honoured: `low` wrote the same task with no reasoning | accepted; still reasons at `low` | 400 "does not support the effort parameter" |
| Reasoning tokens billed | yes, inside `output_tokens` (`output_tokens_details.thinking_tokens`) | yes | n/a |
| Smallest cacheable prefix seen | <= 1.7k tokens | <= 1.7k tokens | between 3.2k and 6.3k tokens |
| Rate limits (response headers) | 10,000 req/min, 10M input tok/min | 13,000 req/min | 10,000 req/min |
| 16 concurrent calls | all 200, no slowdown | all 200 | not probed |

Prompt caching (native `/v1/messages`):

- Top-level automatic `cache_control` and an explicit marker on the system block both hit on the
  second identical request, on all three models.
- In an agent-shaped conversation (tool call, tool result, repeat) with automatic caching, each
  step reads the whole previous prefix from cache and writes only the new tail. The default
  lifetime is 5 minutes, refreshed by every read.
- Pricing rule used for course prices: cache writes are billed as ordinary input (the course
  table has no write premium), cache reads as cached input.

OpenAI-compatible endpoint (`/v1/chat/completions`), the interface the course grader calls:

- Tools, parallel tool calls and streaming with final usage all work.
- `usage` has no cached-token field and nothing is cached: two identical 12k-token requests both
  billed 12k prompt tokens. `reasoning_effort` is accepted and has no visible effect.
- `temperature` returns 400 on the two current models. `tool_choice: "required"` worked on all
  three.

Consequences for the design:

- Both transports are needed, as the brief said: native Messages for measurements that should
  reflect a caching API, chat completions as what the grader calls. `src/llm.py` probes the
  native path once before the run clock starts and falls back to chat completions.
- Rate limits do not bind at any concurrency the harness can reach (5 tasks x 3 candidates).
- Reasoning effort is a real cost and latency lever on both current models and is set per tier.

## Task containers

Collected by `scripts/sbx.py recon` in a sandbox started exactly as the runner starts it
(1 CPU, 4 GB, no network), plus the grading times the runner itself recorded
(`run_logs/evaluations.tsv`) over every archived run of this project:

| Repository | Gradings | Fastest s | Median s | Slowest s |
| --- | --- | --- | --- | --- |
| ansible | 34 | 42 | 77 | 144 |
| element-web | 52 | 37 | 65 | 166 |
| flipt | 66 | 24 | 99 | 319 |
| navidrome | 8 | 7 | 16 | 19 |
| openlibrary | 40 | 3 | 8 | 13 |
| qutebrowser | 28 | 9 | 15 | 21 |
| teleport | 61 | 17 | 51 | 131 |
| vuls | 69 | 0 (an empty patch, answered without a container) | 184 | 686 |
| webclients | 30 | 54 | 322 | 429 |

Gradings run outside the 1-CPU limit but share this machine's four cores with five sandboxes, so
the slow end of each range is contention, not the test suite.

Findings:

- Go images ship no warm build cache. On flipt a cold `go build ./...` took 425 s on the one
  CPU and 12 s warm; a cold `go vet` of one package took ~109 s. Disabling optimisation
  (`-gcflags=all=-N`) did not help (107 s vs 109 s).
- In the first end-to-end task (flipt, standard model alone) the model used 43 s, the tools 262 s
  (almost all of it Go compilation) and the grading 64 s. Wall-clock on Go tasks is a build
  problem, not a model problem.
- Grading latency for a no-op patch: 60 s (flipt). It runs outside the 1-CPU limit.
- Git history: 13 of the 30 images were checked (the 10 held-out tasks, a3_04, a4_03, a4_04), by
  counting only: each has one ref, no stash, and no commit outside `HEAD`'s ancestry
  (`git rev-list --all --not HEAD --count` = 0). The shell tool refuses history commands anyway.

## Disk

The 30 task images are ~43 GB compressed and ~113 GB unpacked; the session has ~60 GB. With
Docker's classic overlay2 store (no second, compressed copy) about 15 images fit. The tuning set
is therefore kept on disk in two batches, `tuning_main` (15 tasks) and `tuning_heavy` (5 tasks:
the three protonmail/webclients images and the largest teleport and flipt images), chosen by
image size only. A full tuning pass is one run per batch, and its wall-clock is the sum of the
two runs, which overstates a single 20-task run slightly (two tails instead of one).
