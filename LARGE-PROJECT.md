# Larger projects with a single local orchestra: capability plan

Question (user, 2026-12-17): what would it take for the local
orchestra alone to carry a *larger* project end to end, and how
much further does it get when Muse acts as the stuck-point
advisor? This document answers from measurements, not aspiration.

Companions: `HYBRID-DESIGN.md` (tiers, advisor guard),
`PUBLIC-DESIGN.md` (setup-only cloud, knowledge packs),
`ORCHESTRA-16GB.md` (residency), `MORNING-REPORT-20261217.md`
(overnight results), `REAL-APP-TIER1.md` (real-app state).

## 1. Where we actually are (measured)

| Surface | Result | Reading |
|---|---|---|
| Mock GUI suite (32 tasks, strict) | 32/32 with rules, ~31s | Saturated; regression gate only |
| Practical eval v2 (7820) | **11/12**, twice, identical summary | compound 4/4, artifact 4/4, coding 3/4; 50 decodes, ~35k tokens, mean 7.0s/task |
| Coding subset | **3/4** (7B instruct + ChatML) | Small single-file bugfix with failing test: pagination off-by-one, mutable default, money rounding pass; csv-quoting is a genuine holdout |
| Real apps, Tier 1 (dynabook) | **7/14** | Settings/calc/editor-replace pass; Files, editor dialogs, subpage navigation still fail. src13 fixes unverified on hardware |
| Advisor oracle (scripted perfect memo) | rescued 1 task class earlier (mutable-default in the 6/12-era run); **0 on csv-quoting** | Memo fixes diagnosis failures, not execution/format failures |

Three facts drive everything below:

1. **Decomposition + verification works; free-form generation
   does not.** Every jump came from runtime structure: checklist
   + commit gate (8/32 -> 25/32), v3 gates (31/32), rule layer
   (32/32 in 1/14 the time), stage gates for compound dead-ends
   (compound 1/4 -> 4/4), ChatML for coding (1/4 -> 3/4).
   Model size was never the lever; Coder-7B weights were
   *worse* than 7B instruct (1/4 vs 3/4 with ChatML, 0/4 raw).
2. **State corruption is the silent killer.** Naive 3B->7B
   escalation scored *below* 7B alone on compound (1/4 vs 3/4)
   because the 3B damaged state before handoff. Clean-slate
   retry (reset + 1-line ban summary, no failure trajectory)
   fixed it. Any large-project design must assume every unit
   can corrupt shared state and make units restartable.
3. **The real-app surface, not the model, is the current
   ceiling.** Tier 1 failures are L1 observation (target not in
   tree / subpage), L4 execution (dialog candidate resolution,
   draft-tab contamination), and only then L3 judgment. A
   bigger model does not fix a node that pruning dropped.

## 2. What "a larger project" decomposes into

A large project is not a longer task; it is many small tasks
plus three things small tasks don't need:

- **Cross-unit consistency** (APIs, schemas, naming, invariants
  that span files/apps and must hold simultaneously).
- **Long-horizon state** (decisions made on day 1 constrain
  day 3; context windows forget, files don't).
- **Verification coverage** (most of the value is knowing a
  unit is *done*, which needs tests/checks that don't exist
  yet for new code).

The orchestra can already do the units. The plan below is
about supplying the three missing pieces deterministically,
so the model's job stays "small, verifiable, restartable".

## 3. The seven requirements

### 3.1 Decomposition quality (the planner problem)

Measured: planner GBNF decomposition is correct on mock forms,
but free planner decomposition earlier scored 3/32 when the
operator was weak, and compound success came from *stage
gates*, not better plans. For large projects:

- Decomposition must emit **typed units**: each unit = goal,
  allowed files/apps, entry state, exit postcondition
  (machine-checkable), rollback method. A unit without a
  postcondition is not schedulable; it goes back for splitting
  or to the advisor/human.
- Cap unit size at what is measured to work: one screen /
  one file / <= ~8 actions / one failing test. Compound 4/4
  was 3 subgoals each; nothing measured supports 10+ subgoal
  chains without intermediate verification.
- Decomposition itself is a Tier-2/3 job: 7B proposes, runtime
  validates (postconditions present, file scopes disjoint or
  ordered, no unit depends on unverified output). For a new
  project, this is the one place `api_architect` mode or
  setup-time cloud earns its tokens: one good decomposition
  amortizes over hundreds of local unit executions.
- Re-planning on failure is clean-slate at unit granularity:
  reset unit state, ban-summary of what failed, retry or
  escalate. Never feed the failure trajectory (measured:
  imitation of failure).

### 3.2 External state (the project blackboard)

The model context is not project memory. Required:

- **Task DAG on disk** (SQLite/JSONL): units, dependencies,
  status, attempt count, ban summaries, artifact refs.
  Resume = reload DAG, re-run only failed/pending units.
  This is the same shape as the trajectory log, promoted to
  source of truth.
- **Decision log**: append-only record of choices (schema,
  library, naming) written by whichever tier decided, read
  (compressed) into every unit prompt that touches the area.
  Prevents unit 12 silently contradicting unit 3.
- **Artifact blackboard**: typed files in a task dir
  (`/run/aios/tasks/<id>/` or project `.aios/`), never
  GUI copy-paste between apps. GUI units read/write files;
  the DAG passes refs, not clipboard contents.
- **Git as state machine**: one commit per verified unit,
  rollback = `git reset` to last green. Already the coding
  loop's contract (max 3 retries, then rollback + advisor
  trigger); extend to GUI/artifact units where possible
  (file snapshots, gsettings before/after).

### 3.3 Repo map / environment map

Measured: pre-compression to <=1500 tokens (repo-map excerpt
+ error core + <=3 failed attempts) is what makes the advisor
cheap; the same excerpting is what lets a 7B work in a repo
it cannot hold in context.

- Tier-0 generated, always fresh: file tree, symbol index
  (ctags/LSP), test list, recent diffs. Deterministic, zero
  model tokens to maintain.
- Per-unit context assembly: only files in scope + their
  direct dependencies + relevant decision-log lines. If the
  assembled context exceeds budget, the unit is too big —
  split it, don't summarize harder (3B summarization drops
  exactly the detail that matters; static extraction is the
  primary compressor, 3B only formats).
- For GUI projects the analogue is the setup pack: per-app
  pruning rules, affordance map, subpage routes. Tier 1's
  L1 failures are missing map entries, and each fix so far
  (folder-menu toggle, shallowest-node nav, native bypass
  allowlist) is literally a map correction.

### 3.4 Test harness (verification coverage)

This is the binding constraint for coding scale-up. Measured
coding success (3/4) required: a failing test that names the
bug, one file in scope, SEARCH/REPLACE with unique anchor,
test files edit-locked, rollback between attempts.

- **No test, no unit.** New-feature units must first produce
  a failing test (or a postcondition script) as their own
  verified unit; implementation unit runs against it. Writing
  the test is itself model work and needs review — this is
  where advisor/human time concentrates.
- Coverage tiers: unit tests (per unit), contract tests
  (cross-unit invariants from the decision log), smoke E2E
  (the practical-eval shape: compound/artifact scenarios),
  regression gate (mock 32 + Tier 1 must not drop).
- Verification must be *independent* of the generator: same
  model writing code and its only test correlates errors.
  Deterministic checks first (types, lint, existing tests),
  7B semantic review second, advisor/human for test design.
- GUI side: backend-state scoring (gsettings, file hash),
  never screenshot judgment. Already the Tier 1 contract;
  extend L1-L4 attribution to every failure so "the project
  is stuck" decomposes into observation/pruning/judgment/
  execution counts.

### 3.5 Advisor memo loop (Muse as Tier 3)

See section 4 for the estimate. Design rules from
`HYBRID-DESIGN.md` stay: <=1500 tokens in, <=400 out,
memo-only (root cause / files / signatures / steps), max
1 call per unit, daily budget, approval gate, trigger only
after 3 failures + rollback or explicit flag.

For large projects add:

- **Memo -> rule distillation**: every advisor memo + its
  trajectory is stored; at re-setup, recurring memo patterns
  become setup-pack rules or Tier-0 templates so the same
  stuck point never costs tokens twice. (csv-quoting's
  correct fix is exactly this: a deterministic csv.writer
  patch template, not a smarter memo.)
- **Decomposition review** as a second advisor use: one memo
  reviewing the DAG before execution is worth more than ten
  memos unblocking units, because decomposition errors
  multiply. This is `api_architect` mode, explicitly flagged,
  still memo-shaped.
- **Test-design review**: advisor checks that a new unit's
  postcondition actually pins the requirement. Cheap,
  high-leverage, and the failure mode (vacuous test) is
  invisible to local verification.

### 3.6 Setup packs (environment optimization)

Setup-time cloud already designs per-app packs; for projects:

- Per-project pack: repo map seed, build/test commands,
  coding conventions, allowed-file scopes, known dead-ends
  (the stage-gate equivalents for this codebase), Tier-0
  templates for recurring patch shapes.
- Packs are declarative, signed, regression-gated
  (`setup_pack.py` / `setup_apply.py` contracts exist).
  A pack that drops the regression score is rejected, so
  cloud-generated optimization cannot silently degrade the
  local core.
- Re-setup triggers: new app, major dependency change,
  advisor-memo accumulation past a threshold.

### 3.7 Model residency: 14B swap and distillation

- **14B swap** (local_only fallback): plan exists
  (`plan_fallback_14b()`: 7B out, 3B stays, ~12.3GB est.).
  Unmeasured. Expected value is modest: 14B is ~2x slower
  decode on shared-RAM iGPU, and every measured win came
  from structure, not size. Use it as the local substitute
  for the advisor memo (diagnosis), not as a bigger coder,
  and only after measuring swap latency + memo quality vs
  7B. Do not co-reside 3 models (measured: GPU thrashing,
  484s/task on the 7820).
- **Distillation**: trajectory logs now exist with failure
  tags; verified trajectories are training data. Triggers
  from earlier review still hold: freeze DSL/pruning first,
  semantic mis-selection >50% of failures, 500-2,000 verified
  steps. Current failures are mostly L1/L4 (observation/
  execution), which distillation cannot fix. Revisit when
  Tier 1 judgment failures dominate.
- **CPU-first residency** stands: 3B CPU-resident (22.15
  tok/s decode at t=8 on dynabook-class iGPU, beating
  Vulkan 12.5), 7B on demand. KV q8_0+FA on CPU is a
  measured regression; don't.

## 4. Advisor-as-Muse: what it can and cannot fix

Evidence base: scripted-oracle memo (perfect diagnosis,
upper bound) rescued mutable-default-class failures in the
earlier run and rescued **nothing** on csv-quoting across
3 attempts, hint variant also 0/1. A real Muse memo is
weaker than the oracle on diagnosis specificity but stronger
in one way the oracle wasn't: it can also *re-decompose*
and *design the test*, if asked in architect mode.

**Advisor memo plausibly fixes (diagnosis-shaped failures):**

- Wrong root cause: local tiers patch symptoms for 3 attempts.
  Memo naming the real cause + file + signature converts a
  stuck unit into a routine one. (mutable-default pattern.)
- Missing decomposition: unit too big / wrong order / hidden
  dependency. One architect memo re-splits the DAG.
- Vacuous or wrong postcondition: test passes but requirement
  unmet. Advisor review catches what local verification
  structurally cannot.
- Unknown API/library behavior: local model hallucinates an
  interface; memo supplies the real signature. (Bounded by
  the 400-token memo: signatures yes, tutorials no.)
- GUI dead-end diagnosis: "this dialog is modal, the save
  item is in the folder menu" — but note this is usually
  cheaper as a setup-pack probe than a runtime memo.

**Advisor memo does not fix (execution-shaped failures):**

- Format precision: csv-quoting failed *with* the perfect
  memo. The 7B knew what to do and couldn't emit it
  reliably in 3 attempts. Fix = Tier-0 template, constrained
  decoding, or more retries with varied decoding — not
  better advice.
- Observation gaps: target node pruned/absent (Tier 1 L1).
  The advisor sees the same compressed excerpt; it cannot
  invent the missing node. Fix = pruning/map/pack work.
- Execution layer: dialog candidate resolution, focus
  refusal, draft contamination (L4). Fix = live.py
  engineering.
- State corruption mid-unit: memo arrives after rollback by
  design; prevention is gates/clean-slate, already local.
- Taste/product judgment: what to build, UX choices,
  acceptable trade-offs. Memo can lay out options; the
  decision stays human. This bounds "single orchestra does
  a larger project" to projects whose requirements are
  already pinned down.

**Quantitative expectation.** In the practical eval shape,
oracle memo moved 5/12-era escalation to 6/12 (+1 task,
diagnosis class). At 11/12 the remaining failure is
execution-class, so advisor marginal value on *this* suite
is ~0. On a larger project the mix shifts: more units means
more diagnosis-class stuck points in absolute terms, and
decomposition/test-design errors appear that small suites
don't have. Reasonable planning estimate: advisor unblocks
roughly **half of stuck units** (the diagnosis half), at
<=2k tokens each, 1 call per stuck unit; the other half
needs templates, map fixes, or human hands. That converts
"project stalls at first hard unit" into "project proceeds
with occasional bounded interruptions" — which is the actual
product claim. It does not convert 7B execution into
frontier-model execution, and any plan assuming so will
fail exactly where csv-quoting failed.

## 5. Scale ladder: what to build, in order

1. **Now (measured-ready):** single-screen GUI tasks, small
   bugfixes with failing tests, artifact generation, compound
   mock flows. Ship shape: rules + 3B + 7B-first compound +
   clean-slate retry.
2. **Next: project blackboard.** DAG + decision log + git
   per-unit commits + resume. Without this, "larger project"
   is just a long fragile session. (Mostly deterministic
   engineering; no model risk.)
3. **Next: Tier 1 completion.** src13 verification on
   dynabook, Files/editor dialog fixes, L1 map completion
   via setup probing. Real-app 7/14 -> 11+/14 is the gate
   for claiming real desktop work.
4. **Then: decomposition validation + architect memo.**
   Typed units, postcondition-required scheduling,
   advisor review of DAG and tests. Measure on a synthetic
   multi-unit project (e.g. 15-25 units, mixed GUI/coding/
   artifact) with the practical-eval harness extended.
5. **Then: memo->template distillation loop.** Recurring
   advisor memos become Tier-0 templates/pack rules;
   measure advisor calls per project trending down.
6. **Later, if data says so:** 14B swap measurement,
   operator distillation, Tier 2 heterogeneous toolkits
   (Qt/Electron/LibreOffice), holdout suite.

Each rung has a measurement gate; do not climb on vibes.
In particular, do not start rung 4's multi-unit project
until rung 2's resume-after-kill is demonstrated, and do
not claim advisor value beyond section 4 until a real
(non-oracle) memo rescues a measured stuck unit.

## 6. Honest limits

- Requirements must be pinned. The orchestra executes
  verifiable units; it does not discover what to build.
- Verification coverage is human/advisor-priced. The cost
  of a large project moves from writing code to writing
  postconditions; budget for that instead of pretending
  it's free.
- Real-app generality is per-app work (packs, maps, native
  bypass allowlists) until AT-SPI quality improves. Setup
  cloud amortizes it; it does not eliminate it.
- Wall-clock: 7B units at ~7s mean on 7820 GPU will be
  slower on iGPU CPU; a 100-unit project is hours, with
  retries. Parallelism is limited by single-flight
  inference on 16GB. Overnight/unattended running with
  morning report is the realistic operating mode — which,
  as of last night, demonstrably works.
