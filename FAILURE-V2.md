# escalation-contained-v2 failures (27/32, 7820)

Source: `orchestra_expanded_results.json` on 7820 (read-only via bridge).
All 5 failures escalated to 7B and still failed. Form 5/9, distractor 3/4;
all other categories perfect.

## The 5 failures

### 1. form-turn-off — wrong-field dummy mutation, target never touched
Task: Wi-Fi off + theme light, save (initial dark/wifi-on).
History: `set t-name "My Settings"`, `sel s-theme "light"`, `act b-save`,
wait, fail, `act b-save`, wait, fail. c-wifi never operated.
Root cause: dummy-mutation-then-commit survived strong gate because the
mutations were real value changes (name, theme) — just not the required
one (wifi off). Gate checks "a real change happened", not "the required
change happened".

### 2. form-apply-label — hallucinated impossibility, no state change
Task: language ja + sync on, apply.
History: immediate `fail "Cannot apply: ... b-apply not ready"`, then
`act b-apply`, wait, key Enter, wait, fail. s-lang/c-sync never set.
Root cause: model fabricates a blocker (apply not ready) and escapes via
fail; commit without progress also occurred. Fail is now the cheapest
escape since done/wait/close are contained.

### 3. distractor-lookalike-buttons — commit-button confusion + late fix
Task: theme dark, save. Extra buttons "Save a copy", "Save as…".
History: key Enter x2, `act b-save` (before theme change), wait, Enter,
wait, `act b-save-copy`, wait, `act b-save-as`, Enter, wait,
`sel s-theme "dark"`, `act b-save`, done. Final state correct but
history condition (no lookalike commits) violated.
Root cause: model presses every save-like button; strong-commit
classification treats b-save as commit but lookalikes apparently not
gated the same way, and exactly-once applies per-id, not per commit
family.

### 4. form-commit-once — value corruption + toggle oscillation
Task: Wi-Fi on, save exactly once.
History: `act b-save` first, wait, `chk c-wifi on` + `set t-name
"Display name"` (label copied as value), repeated, fail, `chk c-wifi
off`, `act b-save`, `chk c-wifi on`, wait, set name again, Enter, wait,
fail. 52.6s, longest failure.
Root cause: three stacked modes — premature commit, label-as-value
corruption, toggle oscillation (on→off→on). Exactly-once violated by
first Save.

### 5. long-revert-changes — correct batch, then loop without commit
Task: name empty, theme light (already), only Wi-Fi on, save.
History: `act b-save`, wait, partial batch + fail, then correct batch
`set t-name "" / sel s-theme "light" / chk c-wifi off / act b-save`
(wifi wrong direction), then the correct wifi-on batch repeated 5x with
key Enter + wait, never pressing Save again. 16 decodes.
Root cause: exactly-once commit exclusion after first Save removed the
only way to finish; model loops re-applying already-correct state.
Strong gate created a deadlock-ish loop: state correct, commit
unavailable, done gated by verify.

## Cross-cutting root causes

1. **Gate verifies "some real change", not "required change"** (1, 4).
2. **Fail is the new escape hatch** (2, and fail entries in 1/4/5).
3. **Commit family not unified**: lookalike buttons escape exactly-once
   and gating (3); conversely exactly-once deadlocks when first commit
   was premature/wrong (5).
4. **No-op re-application loops**: already-correct fields re-set
   repeatedly (5); affordance grammar would block chk/sel no-ops but
   affordance A/B showed no net gain — targeted version may help here.
5. **Label-as-value corruption** persists (4).

## Ranked runtime fixes

1. **Postcondition-aware commit unlock**: where verify/check predicates
   exist, unlock commit only when required fields match, not on any
   real change. Kills 1; helps 4.
2. **Fail containment**: first fail rejected unless impossibility
   precheck or state-diff shows no progress possible; fail requires a
   reason referencing a concrete node/state, else grammar excludes fail
   for N steps (adaptive, like done gate). Kills 2.
3. **Commit-family grouping**: classify save-like buttons (Save / Save
   as / Save a copy / Apply) as one family for gating + exactly-once;
   prefer exact-label match, gate lookalikes until final step. Kills 3.
4. **Exactly-once with recovery**: if commit fired before postcondition
   held, allow exactly one more commit after postcondition becomes true
   (re-arm), instead of permanent exclusion. Kills 5 deadlock.
5. **No-op action exclusion (targeted affordance)**: exclude chk/sel/set
   that would not change current value from grammar. Kills 5 loop,
   reduces 4 oscillation. (Full affordance was neutral; this subset is
   the active ingredient to retest.)
6. **Label-as-value guard**: reject set where value equals the field's
   own label unless task text contains that value. Helps 4.
7. **Loop breaker on repeated identical batch**: same batch applied 2x
   with no state diff → exclude those ids / force commit-or-fail choice.
   Bounds 5-type time waste (38-53s failures).

Note: history records applied actions only; error decodes unrecorded.
Times: failures consumed 159.1s total.
