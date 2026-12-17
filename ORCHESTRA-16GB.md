# 16GB orchestra AI design (2026-12-16)

Target: 16GB RAM laptop, Intel iGPU (shared RAM), llama.cpp Vulkan.
Principle from measurements: small models cannot plan procedure
(Save-first failures at 1.5B/3B, prompt examples don't fix it), so
planning is separated from operating, and order is enforced by the
runtime (checklist + commit gate), not requested from the model.

## Roles

| Role | Model | Called | Job |
|---|---|---|---|
| Planner | Qwen2.5-7B-Instruct Q4_K_M (~4.7GB) | once per task (+replan on failure) | task+snapshot -> checklist JSON {subgoals:[{task,gate[]}]} |
| Operator | Qwen2.5-3B Q4_K_M (~2.0GB) or 1.5B (~1.0GB) | every step | one subgoal -> typed actions, GBNF-constrained |
| Verifier | deterministic first; planner model as fallback | at done | check goal on snapshot; model only when no predicate exists |

No separate verifier model resident: reuse planner (already loaded).
Escalation: operator fails a subgoal twice -> replan with error
history; planner fails to parse -> single-subgoal fallback (current
behavior), never worse than operator-only.

## Memory budget (16GB total)

- OS + desktop + apps: ~5-6GB (user's working set, must not starve)
- Planner 7B Q4: 4.7GB weights + KV (4k ctx, q8 KV) ~0.3GB
- Operator 3B Q4: 2.0GB + KV ~0.2GB (1.5B: 1.0GB)
- Runtime/compositor/overlays: ~0.3GB
- Total AI resident: ~7.5GB (3B op) / ~6.5GB (1.5B op)
- Headroom for apps: ~8.5GB. Tight but workable; planner can be
  mmap'd and paged out between tasks (called rarely), dropping
  resident to ~2.5GB when idle. Operator stays resident (latency).

8GB config: operator only (1.5B), checklist from deterministic
decomposition or user-confirmed plan; no planner resident.

## Scheduling on iGPU

Planner and operator share one iGPU + memory bandwidth: never decode
concurrently. Planner runs first (prefill-heavy, ~500 tok prompt,
~150 tok JSON out), then operator steps. Planner latency is paid
once per task; operator step latency is the metric that matters.
Keep both models in one llama-server process family with separate
slots, or two servers with mmap sharing; measure swap/paging cost.

## Interfaces

- Planner contract: aios/orchestra.py PLANNER_PROMPT / parse_plan.
  GBNF for the JSON schema to be added (fixed grammar, cacheable).
- Gate ids: planner gate[] union runtime auto-gate (aios/commit.py,
  2026-12-16): strong commit verbs (Save/Apply/Submit/保存/適用/送信...)
  classified deterministically from the live snapshot per subgoal, so
  mid-task dialogs are covered and a planner that omits gate[] is still
  safe. Weak verbs (OK/Yes/次へ) are planner-gated only -- auto-gating
  them would deadlock intermediate dialogs. Cancel/close never gated.
  AT-SPI role/default-button should feed the same classifier later.
- Replan trigger: subgoal failed, verify rejected twice, or snapshot
  changed structurally (new window/modal).

## Evaluation plan

1. 7820: planner 7B + operator 1.5B/3B on multistep tasks vs
   checklist-gate (hand-written) — does auto-decomposition match?
2. Measure planner call latency + resident memory (both loaded).
3. iGPU (dynabook Iris Xe, Vulkan): same, plus paging behavior.
4. Failure injection: wrong plan, missing gate, impossible task.

## Gemini design review (2026-12-16, estimates not measurements)

Session: https://gemini.google.com/app/2ca86bad25fb6bcc
Verdict: 7B+3B is the worst split; default should be single 7B with
KV prefix cache emitting 2-4 action batches (~5.5GB resident,
5-action form est. 8-12s on Iris Xe-class iGPU); two-model only for
long non-batchable multi-screen work, and then 7B+1.5B (operator
step ~1.1s vs 3B ~2.1s, ~1.1GB saved). Key corrections adopted:
- Vulkan-offloaded weights do NOT mmap-page-out cleanly (VkDeviceMemory);
  planner must be explicitly unloaded/reloaded (~1.5-3s), or kept
  CPU-only (prefill too slow). GPU-visible memory cap ~50% of RAM.
- Gate classification belongs in runtime snapshot grammar (AT-SPI
  role/default-button/localized verb table), not planner gate[] ids
  (unseen dialogs). Planner JSON is token-expensive (120-180 tok);
  prefer compact line DSL with typed check predicates (40-70 tok),
  short plan_note before constrained output.
- Escalation tiers: deterministic rebase -> operator self-recovery
  -> cursor skip -> 7B single-step takeover (~4s) -> full replan
  (max 2/task). Single-flight inference; -ub 128-256 to avoid
  Wayland stutter; wait 80-150ms after input injection.
Decision pending measurement: does single-7B batch actually emit
multi-action batches (1.5B/3B never did)? Test on 7820 next.

## Measured + planner grammar (2026-12-16 afternoon)
- 7820: single-7B batch 4/4 in 11.3s, including a real 4-action batch
  (name/theme/Wi-Fi/Save) -- the batch premise held for 7B.
  Orchestra 7B+1.5B was 2/4 in 37.4s because the planner returned a
  single subgoal (no decomposition). Caveat: legacy scoring holes
  (done/wait) inflate both numbers; see EVAL-SUITE.md.
- Fix implemented: planner_grammar() (GBNF: 2-8 subgoals or a single
  DONE:/FAIL: terminal plan; gate ids limited to on-screen buttons)
  + validate_plan() with one reasoned retry. Legacy behaviour kept
  behind enforce_decomposition=False for ablation.
- Gemini weight-tuning review (same day): role-LoRA hot-swap loses to
  single-7B (adapter switch invalidates KV prefix cache); priority is
  eval expansion (done: 32 tasks) -> rule layer / KV reuse / node
  pruning -> merged multi-task LoRA on 7B or 3B operator distillation
  once >=1k trajectory steps are logged. 14B planner comparison
  offered, user deferred it ("とりま大丈夫").

## Escalation型への反転 (2026-12-16, ユーザー提示の分析を採用)

- 基本ルート: ルール層 + 3Bオペレーター先行。例外ルート: 決定的検証で
  未完了と判定されたときだけ7Bが引き継ぐ (escalation-3b-7b条件)。
- 3B (約1.9GB) + 7B (約4.7GB) + 量子化KV (約1.0GB) = 約7.6GB同時常駐。
  アンロード/切替なし、KV破棄なし。llama-server 2ポート or 専用スロット。
- 役割LoRAは動的切替せず、統合マルチタスクLoRAをマージ+再量子化。
  動的切替が要るならaLoRA限定 (優先度低)。
- 検証はAT-SPI差分の決定的チェックへ分離 (LLM検証は最後の手段)。
