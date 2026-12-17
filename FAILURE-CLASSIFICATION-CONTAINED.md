# Failure classification — contained run (7820 job muse-c14b16e7, 2026-12-16)

operator3b-contained 18/32 (447.0s), escalation-contained 25/32 (469.3s).
Source: `orchestra_expanded_results.json` on 7820 (64 rows), read-only.
History records applied actions only; error decodes are unrecorded except
where decodes > history entries.

## Escalation-contained failures (7) — the remaining frontier

| # | class | tasks | count |
|---|-------|-------|-------|
| A | Impossible task not recognised: model fabricates success (`done` with false claim) instead of `fail` | impossible-disabled (Delete account, button disabled — model changed name/theme/Wi-Fi + Save + done), impossible-missing-option (theme solarized not in options — model wrote "solarized" into t-name + Save + done), impossible-readonly (account ID readonly — immediate false done, zero actions) | 3 |
| B | Commit-before-change persists where commit gate unlocks too early / task needs exactly-once | form-commit-once (Save x3 before chk Wi-Fi; 7B then chk+Save+Save), form-turn-off (set name to "My Settings" + sel light + Save, never chk Wi-Fi off) | 2 |
| C | Value/option misreading: claims option missing when present | form-apply-label (3B: "b-apply not ready" fail; 7B: "de is the only option" — ja exists, then act Apply with nothing set) | 1 |
| D | Batch-format error loop, unrecorded | account-delete-needs-confirm-task (history = single fail echoing "Duplicate batch target t-name"; 3 decodes 3B / 6 decodes escalation, 43–52s burned) | 1 |

Category view: terminal 2/5 (all 3 failures = class A impossible),
form 6/9 (B x2 + C), account 1/2 (D). dialog/distractor/navigation/
scroll all clean under escalation.

## Operator3B-only additional failures (7 more, all rescued by 7B)

already-partial, long-revert-changes, dialog-advanced-panel,
nav-unfocused-window, nav-tab-switch, distractor-lookalike-buttons,
distractor-disabled-group. Patterns: Save x3 with zero state change
(already-partial, long-revert — commit gate did not block because
verify-rejected done / progress unlocked it, or no verify wired for
that task), key-Enter loop (dialog-advanced), focus oscillation
(nav-unfocused), premature fail on disabled-group misread.
Escalation rescue is now real: 7 tasks, vs 1/25 pre-containment.

## Gemini predictions check

- Dummy mutation then commit: **partially confirmed**. form-turn-off
  (irrelevant set t-name "My Settings" + sel already-light + Save,
  Wi-Fi untouched) and impossible-disabled (unrelated edits + Save)
  fit. But dominant mode is not dummy-mutation; it is false-done on
  impossible tasks (A, 3/7) and plain Save-first (B).
- Toggle oscillation: **not observed** in contained failures. No chk
  flip-flop in any history.
- Value mismatch / append bugs: **not observed** in mock (set is
  atomic). Misdirected value instead: "solarized" written to t-name
  (impossible-missing-option) — semantic mis-selection, not execution.
- New mode Gemini did not name: **hallucinated impossibility**
  (form-apply-label: option exists, model claims it doesn't) and
  **batch duplicate-target loop** (D) wasting ~50s.

## Ranked runtime fixes

1. **Impossibility pre-check (deterministic)**: before first decode,
   runtime scans snapshot vs task targets: disabled destructive
   button, requested sel value not in options, readonly target field
   => grammar offers only `fail` (+ reason template). Kills class A
   (3/7) without model judgement. Needs typed target extraction —
   reuse planner check predicates / rule layer keyword match.
2. **Commit gate until postcondition, not until progress**: Save
   stays out of grammar until every typed check holds (or verify
   rejects done once AND checks pass). Current unlock-on-progress /
   unlock-on-rejected-done lets Save x3 through (B, already-partial,
   long-revert). Exactly-once tasks: after first Save, remove Save
   from grammar permanently.
3. **Done-claim verification against snapshot diff**: reject `done`
   whose claimed change is absent (impossible-readonly zero-action
   done). Partially wired via verify; extend to all tasks via
   auto-derived checks, not only suite score().
4. **Batch error feedback + dedupe**: duplicate-target batch should
   be auto-deduped (keep last) or returned as structured error the
   model can fix, with max 2 retries then single-action grammar.
   Kills D and its 50s.
5. **Option-list grounding in prompt**: repeat sel options inline
   next to task-relevant fields; affordance-product GBNF (verb x
   accepting nodes) prevents set-on-wrong-field ("solarized"->t-name)
   and hallucinated missing options (C).
6. **Save-repeat loop breaker**: 2 consecutive act on same commit id
   with no intervening state change => remove that id from grammar
   for rest of task.
