# Hybrid design: local-first, API as stuck-point advisor

Direction (user, 2026-12-16): base is Pattern B — one 16GB laptop
that completes everything locally — with a switchable hybrid mode:
"normally grind fully locally; only at the one genuinely stuck point,
tap the API for a tiny number of tokens." The API is not a coder; it
is an advisor that diagnoses the stuck point and returns a
~300-token design memo. Implementation: `orchestrator.yaml` +
`aios/orchestrator.py` (policy layer only, no network I/O; the API
callable is injected by the runtime).

## Tiers

| Tier | Resident | Called when | Role / cost |
|---|---|---|---|
| 0 | deterministic tools (rg / LSP / pytest / AT-SPI2) | always | search, type-check, tests, diffs — 0 tokens |
| 1 | 3B, CPU-resident ~1.9GB | always | routing, GUI operation, log summaries, compressing API input |
| 2 | Coder-7B, resident ~4.7GB | implementation / GUI failure | SEARCH/REPLACE patches, test-error fix loop, max 3 retries |
| 3 | external API, switchable + approval | 3 failures + rollback, or explicit flag only | root cause + fix policy, <=300-token memo; implementation returns to Tier 2 |

In `local_only` mode the Tier-3 point instead llama-swaps in
Coder-14B (~8.9GB) temporarily (7B out, 3B stays resident; estimated
~12.3GB total incl. KV/OS allowance, fits 16GB) and completes
locally. `plan_fallback_14b()` returns that swap plan as a stub;
executing llama-swap is the runtime's job.

## Modes (one flag)

- `local_only` — API hard-blocked (`api_guard.enabled` is forced
  off), fully offline. This is the code default and the publishable
  local-first story.
- `hybrid_minimal` — API only on strict triggers below.
- `api_architect` — API may also plan up front (`architect_plan`
  trigger / explicit flag), under the same guard limits and memo
  contract. Intended for development, not the shipped default.

## Four breakwaters (all enforced in `aios/orchestrator.py`)

1. **Local pre-compression is mandatory.** Never send source files
   or raw stack traces. Deterministic compression extracts a
   repo-map excerpt (only lines naming files/symbols in the task or
   error), the error core (3 lines), and <=3 failed attempts;
   an optional local-3B summarizer may shrink further; secrets and
   home paths are redacted; a hard cap (default 1500 input tokens)
   holds even if the summarizer misbehaves.
2. **Output is memo-only.** Max 400 output tokens; root cause /
   files to touch / signatures / steps required; SEARCH/REPLACE,
   diffs, and code blocks over 6 lines / 800 chars are rejected by
   `validate_memo`. Patching and testing immediately return to the
   local Coder-7B.
3. **Strict triggers.** Automatic firing only on
   `rollback_after_max_retries` (same error failed
   `max_local_retries` times and `git reset` ran). Anything else
   needs the human's explicit `--api-plan` flag
   (`explicit_cli_flag`).
4. **Approval gate + hard caps (circuit breaker).** Default max
   1 API call per task and a persisted daily input-token budget
   (default 20,000; JSON state file, resets by date). Before a
   call, estimated tokens + reason are shown for [y/N] approval
   (`require_confirm`; no confirm callback means no call). Budget
   exhaustion flips the effective mode to `local_only`
   automatically. Usage is recorded even for an invalid memo —
   the tokens were spent.

Per-call cost ceiling by construction: <=1500 input + <=400 output
tokens, i.e. under ~2,000 tokens for the rare stuck point, versus
zero for all normal GUI/development work on the resident 3B+7B.

## Relation to setup-only cloud (PUBLIC-DESIGN.md)

Two different cloud touchpoints, deliberately kept separate:

- **Setup-time cloud** (PUBLIC-DESIGN.md, "final form"): one-time,
  at install/re-setup. Inventories apps, probes AT-SPI trees,
  generates per-app knowledge packs + gates + templates, runs the
  regression gate, then disconnects. It optimizes the *environment*
  in advance; runtime afterwards is fully local.
- **Stuck-point advisor** (this document): runtime, opt-in via
  mode flag, per-incident. It diagnoses one failure the local
  tiers could not crack and returns a memo; it does not generate
  packs, drive the desktop, or write code.

They compose without conflict: setup packs make stuck points rarer;
the advisor is the escape hatch for the ones that remain, and its
memos (plus the trajectory that led there) are exactly the input a
later re-setup can distill into a pack rule so the same stuck point
never needs the API again. With mode `local_only` (the default),
the product story is unchanged from setup-only: cloud at setup,
offline forever after. `hybrid_minimal` is an explicit user
opt-in that trades a bounded, approval-gated token spend for
unblocking; `api_architect` is a development convenience.

Privacy follows the same rule in both: only redacted, compressed
material leaves the device (no field values, no secrets, no home
paths), only after the trigger and approval gates pass, and never
in `local_only` mode.
