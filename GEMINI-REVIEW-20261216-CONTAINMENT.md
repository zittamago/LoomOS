# Gemini review 2026-12-16 (containment results)
Chat: https://gemini.google.com/app/49d2315e2db3427a
Summary (Muse): bottleneck is action/observation space, not model size.
Priorities: (1) affordance-product GBNF (verb x nodes that accept it) + 1-token IDs, A/B vs current; (2) single7b single-step baseline + clean-slate escalation (no failure trajectory), abolish 7B if within 5pt; (3) query-aware pruning top20-30 + nav skeleton, Recall@30>=98%, <=400 tok; (4) OS native API/CLI bypass (gsettings/nmcli/D-Bus), AT-SPI only where no API; (5) batch only for independent set fields.
Predicted next failures: dummy mutation then commit, value-input execution bugs, toggle oscillation, nav exploration loops, async race from wait limit. Add trajectory tags.
Cross-app: typed-artifact blackboard DAG, planner once, non-GUI first, GUI microtasks <=8 steps, persistent state machine, side-effect levels with user approval for external send, deterministic postconditions.
ROI: rule layer > trajectory log > distillation/LoRA (only after DSL freeze, semantic mis-selection >50% of failures, 500-2000 verified steps).

## Follow-up 2026-12-16 evening (v2 27/32)
Summary: affordance failed hypothesis verb-first trap; short-id vocab collision. Form fix: literal-satisfaction gate + applied-slots line, set readback, inline options. Freeze mock as regression, real-app Tier1-3 benchmark with L1-L4 failure attribution. CPU 3B resident, 7B on-demand unload, no hybrid. Before cross-app: form 8/9+, file-chooser E2E, verifier contract, non-GUI primitives.

## Follow-up 2 (2026-12-17)
Gemini: practical-v2 clean-slate is key pattern; Tier1 14/14 is deterministic automation not autonomous GUI proof; Tier2 gap is actuation API fragmentation, boundary at toolkit/protocol driver layer (CDP, BiDi, file-direct, clipboard paste fallback). Priority: holdout Tier3 freeze first, CDP+clipboard, setup-pack, distillation hold, 14B no. Publish with route breakdown tables, v0.1 core+gnome driver+bench.
