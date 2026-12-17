# Public design: generic core + cloud-optimized packs

Direction (user, 2026-12-16): this will be published. Keep the core
general; per-app and per-user optimization comes from connecting a
cloud AI, not from hard-coding app specifics into the runtime.

Current evidence base: escalation-contained-v2 27/32 on the strict
mock suite (terminal/dialog/navigation/account/scroll 19/19, form
5/9 the weak spot); real GNOME Settings prunes to 39 nodes / ~230
tokens; on Iris Xe, 3B Q4_K_M decode is faster on CPU (19.5 tok/s)
than Vulkan (12.5 tok/s), prefill ~241 tok/s both.

## 1. Generic local core (offline, 16GB)

Everything that must work with no network and no account:

- Contained runtime: escape containment (wait/win-close/fail gating),
  commit gate + family exactly-once, impossibility precheck,
  adaptive done/fail gates, batch dedupe, loop breakers.
- Observation: AT-SPI (and web/CDP) semantic tree, structural
  pruning, secret masking, short stable ids, diff snapshots.
- Execution: 3B operator CPU-resident (~2.3GB), 7B escalation
  on-demand with idle unload; GBNF line DSL; deterministic
  postcondition verification, never trusting model `done`.
- Verifier contract: every subtask (GUI/CLI/Python) returns
  `(ok, artifact_ref_or_diff, failure_reason)`.
- Non-GUI primitives: window activation, clipboard, task directory,
  OS APIs (gsettings/nmcli/D-Bus) preferred over clicking.

The core knows no app names. If a fix only helps one app, it does
not belong here; it belongs in a pack (below). Mock 32 is frozen as
a regression gate, not a target to overfit.

## 2. Cloud AI as teacher / optimizer

The cloud model never drives the desktop directly. It reads
(redacted) trajectory logs and produces **knowledge packs** that the
local runtime executes deterministically:

- Per-app pruning rules (which subtrees are chrome, label/value
  inversions, nested-control folding for that toolkit/app).
- Literal-satisfaction gates and subgoal templates for known forms
  (the current form 5/9 weakness is the first target).
- Affordance maps: which verbs each node role actually accepts in
  that app (learned, since generic affordance grammar did not help).
- Failure fixes: new containment rules distilled from classified
  failures (dummy mutation, fail-as-escape, toggle oscillation...).
- Per-user packs: frequent tasks, preferred apps, personal
  templates — generated from that user's logs only.

Delivery: signed, versioned packs from a registry; the client
verifies signature + schema, runs the regression gate (section 4),
then activates. Rollback to previous pack version is one step.

## 3. Privacy

- Default: local-only mode fully functional; cloud is opt-in.
- What may leave the device, only with opt-in: redacted semantic
  trees (labels/roles, no field values), action histories, failure
  tags, app name/version. Secret-masked nodes stay masked; password
  values, document contents, and screenshots never leave.
- Redaction happens locally before upload; user can inspect the
  exact payload. Per-app and per-user packs are separate: shared
  app packs contain no user data.
- Cloud credentials are the user's own API key / account; the core
  works with any provider behind a small adapter interface.

## 4. Pack format, validation, activation

A pack is data, not code:

```yaml
pack: gnome-settings
version: 1.4.0
min_core: 0.3.0
app_match: {name: gnome-control-center, versions: ">=45"}
pruning: [...]          # subtree/label rules
gates: [...]            # literal gates, commit families
templates: [...]        # subgoal templates with typed checks
affordances: [...]      # role -> allowed verbs
signature: <sig>
```

- Schema-validated on load; unknown fields rejected.
- Sandbox: packs cannot execute code, only declare rules the core
  interprets. No network, no filesystem access from a pack.
- Activation gate: mock-32 regression (must not drop below baseline
  ±1) plus Tier-1 real-app tasks for the target app; failure
  attribution L1–L4 (observation / pruning / judgment / execution)
  recorded per run.
- Rollback: previous version kept locally; automatic rollback if
  post-activation failure rate regresses.

## 5. Distillation loop

1. Local runs log structured trajectories (pruned tree, candidates,
   action, state diff, failure tag, verifier result).
2. Cloud teacher reviews failures, proposes pack rules and
   corrected trajectories; only verifier-passed trajectories count.
3. When DSL/pruning format is frozen and semantic mis-selection
   dominates failures, verified trajectories (500–2,000+ steps)
   train a merged LoRA for the 3B operator, shipped as a signed
   model update, gated by the same regression suite.
4. Packs fix structure fast; distillation fixes judgment slowly.
   Neither replaces deterministic verification.

## 6. Licensing / open-source boundaries

- Core runtime, DSL, pruning, gates, eval suite: open source
  (permissive license), so anyone can run fully offline.
- Pack format and validator: open; community packs welcome,
  signed by their authors, registry is a convenience not a gate.
- Cloud optimizer service: optional, may be commercial; protocol
  (log upload schema, pack delivery) documented so third parties
  can run their own.
- Plugin API: observation sources (AT-SPI, CDP, future toolkits),
  primitives (CLI/API bypasses), and verifier implementations are
  plugins against stable interfaces; packs stay declarative.

## Order of work

1. Freeze mock-32 regression; build Tier-1 real-app benchmark.
2. Trajectory log schema + local redaction.
3. Pack schema/validator/sandbox + one hand-written pack
   (GNOME Settings) proving the path end to end.
4. Cloud optimizer generating that pack from logs; compare.
5. Distillation only after format freeze (section 5 triggers).

## Setup-only cloud (user, 2026-12-16)
Final form: cloud AI used only at initial setup. Setup wizard inventories installed apps, probes AT-SPI trees, generates per-app knowledge packs + literal gates + subgoal templates, optionally distills/tunes local model, runs regression gate, then disconnects. Runtime is fully local/offline; cloud re-engagement only on explicit re-setup (new app, major update, user request). Benefits: privacy story simple, no runtime cost/latency, works offline, publishable as local-first.
