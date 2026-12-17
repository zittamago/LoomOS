# Latency-first GUI design (2026-12-16, owner direction: time > tokens)

## Measured anchor (Colab CPU, Qwen2.5 Q4_K_M + GBNF, v1)
- 0.5B ~3.8s/action, correct 2/10
- 1.5B ~7.4s/action, correct 6/10  <- sweet spot so far
- 3B   ~15s/action, correct 5/10
A 5-step task at 1.5B ≈ 37s. That is not an OS feel. Token count only
matters through prefill time; step count and model size dominate.

## Where time goes in one step
1. Prefill of the prompt (system + snapshot + history). Dominant on CPU
   if the full snapshot is re-sent every step.
2. Decode of the action (~5-15 tokens). Small, but per-token cost scales
   with model size; GBNF masking adds per-token overhead.
3. Grammar generation/compile per snapshot (Python string building is
   cheap; llama.cpp grammar parse may not be at 100+ nodes).
4. Compositor round-trip + snapshot serialization. Negligible vs model.

## Mechanisms, ranked by expected saving / cost
1. **Append-only conversation + KV prefix cache.** Send system prompt and
   full snapshot once; each step append only `action -> diff`. With
   llama.cpp prompt caching, prefill per step drops to the diff size.
   Implemented prototype: `to_diff_lines()` (60-node tree, 1 change:
   1324 -> 76 chars). Caveat found locally: diff-only prompts break a
   stateless model call (it loses the tree); diffs only work inside a
   cached conversation. `run_task(diff_mode=True)` is for that setup,
   with full-snapshot resync every `full_every` steps and on error.
2. **Action batching.** One decode emits several independent actions
   (set name + sel theme + chk wifi), applied atomically under one rev.
   5 steps -> 2 decodes. Needs grammar for action lists + partial-failure
   semantics. Biggest step-count lever.
3. **1.5B operator, escalate rarely.** 3B was slower AND less accurate;
   spend size only on planner/verifier calls, not every click.
4. **Grammar caching** keyed by structural hash of actionable ids/kinds;
   most steps share structure.
5. **Event-driven wait**: compositor pushes "condition met" instead of
   model polling with wait/snapshot cycles.
6. **Speculative decoding** with 0.5B draft for 1.5B operator (llama.cpp
   supports draft models); measure acceptance on action syntax.
7. **GUI-side step reduction**: direct semantic APIs (set value without
   opening dialogs), grouped settings forms with one Save, no modal
   chains. Every dialog removed is ~7s saved at 1.5B.

## Human-facing GUI
- Agent overlay: highlight target node before acting (ring + label),
  action timeline panel (verb, target, rev, elapsed ms), pause/stop
  button always visible, undo for reversible actions.
- Destructive actions: human confirmation sheet, never auto (already
  gated by `allow_destructive=False` + `!` marker).
- Progress: show current step, elapsed time, and "thinking" state;
  latency is visible, so the UI must never look frozen.
- Interrupt: any human input pauses the agent; resume re-snapshots.
- Trust: secret fields masked in both model view and timeline.

## Metrics to add next
p50/p95 step latency, time-to-task-complete, prefill tokens actually
processed (cache hit rate), decode tok/s, grammar compile ms, batch
size distribution. Accuracy alone hides the OS-feel problem.

## Gemini latency design (2026-12-16, task mode)
Session: https://gemini.google.com/app/4bd6ee76c1967737
Key estimates (Gemini, unverified): prefill is 60-77% of step time on
Colab; GBNF masking over Qwen's 152k vocab adds a fixed ~0.8-1.0s floor
on Colab CPU (~250-400ms laptop). Ranked mechanisms: (1) KV prefix
cache + append-only prompt layout 50-70% saving, (2) action batching
50-75%, (3) optimistic unconstrained decode + GBNF fallback 15-25%,
(4) diff snapshots 30-50% after step 1, (5) drop @rev from model output
+ grammar cache, (6) event-driven wait, (7) prefetch, (8) 1.5B operator
+ escalation, (9) speculative decoding NOT worth it (output too short,
0.5B draft accuracy too low) except prompt-lookup.
GUI: ambient state pill, target highlight/ghost preview, streaming
batch log, hard interrupt (mouse move/Esc), transactional undo,
inline destructive confirmation without an extra LLM turn, semantic
cmd API, undo-toast instead of confirm dialogs.
Metrics: time-to-task-complete p50/p95, per-step breakdown
(snapshot/grammar/prefill/decode/apply), KV hit rate, wasted-time %.

## Implemented in v3 loop (2026-12-16, after final report)
- Append-only transcript in `run_task` (default): full snapshot once,
  then `> actions -> ok` + diff per step; keyframe on error / every
  `full_every` steps / diff > 40% of full / transcript compaction.
  `new_chars` vs `prompt_chars` is the prefill proxy until real
  llama.cpp KV-hit metrics exist.
- Batching wired into the loop (was parts-only): demo settings task
  is now 2 decodes (batch of 4 + done), 0 grammar decodes.
- Optimistic decode default: grammar="" first, GBNF batch grammar
  (rev-free, structure-cacheable) only on validation failure, error
  appended to the prompt. Fallback rate is the metric to watch on
  real models: if 1.5B optimistic validity is <~70%, the extra
  decode eats the masking saving.
- GUI mock updated to the Gemini proposals (state pill, numbered
  ghost badges, streaming batch log, inline destructive confirm,
  undo toast, interrupt hint).
- Not yet measured: real KV hit rate, optimistic hit rate per model,
  batch accuracy (does emitting 4 actions at once hurt 1.5B/3B?).
  Eval harness still single-action; add batch/optimistic conditions.
