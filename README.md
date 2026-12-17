# LoomOS v0.1 — local-first GUI agent layer for Fedora/GNOME

A lightweight local model (Qwen2.5 3B Q4_K_M, CPU-resident on a
16GB Intel-iGPU laptop) plus a deterministic runtime operates a
real desktop. Design rule: **what can be decided deterministically
is decided deterministically (0 model decodes); the model is the
fallback, not the protagonist.** Runtime is fully offline.
Cloud AI is used, optionally and only at initial setup, to
generate per-app knowledge packs (declarative data, validated
locally, regression-gated); an optional hybrid mode asks an
external advisor for a ~300-token memo only when truly stuck —
the advisor never writes code.

## How it works

1. **Observation**: AT-SPI2 tree pruned to a line-format semantic
   tree (330–596 tokens on LibreOffice/Firefox/Vivaldi,
   ~230 on GNOME Settings).
2. **Typed actions + GBNF**: per-snapshot grammar for llama.cpp;
   only currently valid ids/options are representable.
3. **Containment**: escape routes (wait/window-close/empty done/
   early commit) are removed from the grammar until progress;
   commit gates, exactly-once, verified `done`, destructive gate.
4. **Rule + native driver layer**: boundary is toolkit/protocol
   family, not app — native-gnome (gsettings/file IO),
   at-spi-gtk, cdp-chromium, webdriver-bidi-firefox,
   uno-libreoffice, file-direct, clipboard-fallback.
   Setup probing (`eval/run_setup_e2e.py`) inventories the
   machine and writes a validated pack + driver map per app.
5. **Routing (practical-v2)**: compound = 7B-first + rules;
   simple = rules+3B first; failure = clean-slate retry
   (state reset, one-line ban summary, no failure trajectory);
   coding = 7B instruct + ChatML ×3 with rollback.

## Measured results (route breakdown, not just scores)

Hardware: dynabook G83/KV (i5-1250P, 16GB, Iris Xe), 3B CPU
decode 22.15 tok/s at t=8 (Vulkan 12.5 — CPU-resident wins);
7820 (Quadro P4000) for mock/practical suites. Qwen2.5 Q4_K_M.

### Mock 32 (regression gate, synthetic — not real-app performance)
| condition | ok | wall |
|---|---|---|
| escalation 3B→7B (no containment) | 8/32 | 587.5s |
| + escape containment | 25/32 | 469.3s |
| contained-v3 | 31/32 | 436.9s |
| contained-v3 + rules | 32/32 | 30.7s |

### Practical 12 (compound 4 / artifact 4 / coding 4)
| condition | ok | decodes | tokens |
|---|---|---|---|
| 3B alone | 5/12 | 64 | 57,332 |
| 7B alone | 6/12 | 69 | 60,462 |
| naive 3B→7B escalation | 5/12 | 96 | 85,526 |
| advisor-oracle (upper bound) | 6/12 | 133 | 117,593 |
| **practical-v2** | **11/12** (4/4, 4/4, 3/4) | 50 | 35,187 |

Stable across two full runs. Sole failure: csv-quoting —
a perfect advisor memo did not rescue it (execution/format
failure, not diagnosis). Coder-7B rejected by measurement
(raw 0/4, ChatML 1/4 vs instruct+ChatML 3/4).

### Real apps (dynabook, backend-scored)
| suite | ok | route |
|---|---|---|
| Tier1 GNOME standard 14 | 14/14 | GUI rules 9, native bypass 5 (gsettings 3, file API 2), LLM decodes 0 |
| Tier2 heterogeneous 7 (LibreOffice/Firefox/Vivaldi) | 6/7 | UNO 3, CDP 1, rules 2; failure = Vivaldi bookmark flake |
| Tier3 holdout 12 (first unseen run) | **0/12** | rules/native covered known shapes only; 3B alone closed none |
| Tier3b holdout 12 (after shape-level fixes) | 11/12 | decodes ≈0 on passes |
| Tier3c holdout 12 (corrected definitions) | 12/12 | decodes 0 except editor (1) |

Read Tier3 honestly: generalisation was **not** established on
first contact; shape-level driver/rule coverage generalises
within known families. This is not proof of autonomous 3B GUI
judgement on arbitrary unseen apps.

## Known limitations

- AT-SPI actuation is toolkit-fragmented: focusable rows with
  `n_actions=0`, `set_text_contents` refusals (LibreOffice,
  Chromium), Wayland synthetic-input restrictions, screensaver
  lock disabling typing. Native/protocol drivers exist because
  of this, and native successes are labelled native, not GUI.
- Free-form web operation, unknown-app first contact, and
  locked-screen/background execution are experimental.
- Coding: small test-backed fixes only; format-precision tasks
  (csv-quoting) and design-level changes are out of scope.
- Unknown fresh apps: ~3-4/8 no-pack, ~5-6/8 with-pack (I-K);
  checklist and file-chooser shapes still open; intent-term
  coverage gaps (notifications/hot-corners/idle-activation).
- Setup-pack cloud generation, signing/distribution, external
  advisor call, and 14B swap are designed/policy-implemented,
  not connected end-to-end. Distillation waits for format freeze.

## Run

```sh
python3 -m unittest discover -s tests   # 715 tests
python3 eval/preflight.py
DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u)/bus \
  python3 eval/run_setup_e2e.py --out ~/aios-setup-packs
```

No third-party Python dependencies for the core. Real-app runs
need Fedora/GNOME, AT-SPI, llama.cpp + Qwen2.5 GGUF, and
`toolkit-accessibility=true` (setup probing reports it).

## v0.1 scope

aios-core (observation/pruning, containment, routing) +
native-gnome/at-spi-gtk/clipboard-fallback drivers +
reproducible bench (mock32, practical12, Tier1, Tier3 holdouts).
CDP/UNO drivers are included but labelled experimental.
Cloud setup packs and hybrid advisor are opt-in, default off;
the core claim is **fully offline, 100% local runtime**.

## Unknown-app curve (Sets A–K, fresh surfaces)

Each set: 8 tasks on surfaces never tuned for, definitions
hash-frozen before first run, backend scoring, no rule additions
before scoring. G reuses F surfaces (shape coverage, not fresh).

| set | no-pack | with setup-pack | note |
|---|---|---|---|
| A | 0/8 | — | menu-hidden, search-select, terminal |
| B | 0/8 | — | menu ranking, welcome dialog |
| C | 1/8 | — | first pass, model-driven |
| D | 1/8 nominal, 0/8 operated | — | 7B rerun identical 0/8 operated |
| E | 2/8 | — | terminal chord + copy-visible |
| F | 0/8 | 3/8 | pack = gsettings native only |
| G (F surfaces) | 5/8 | 8/8 | shape coverage, not fresh |
| H | 2/8 | 2/8 | fresh; pack net 0 (variance) |
| I | 3/8 | 6/8 | dialog shapes 3/3; 1 app missing |
| J | 4/8 | 5/8 | hierarchy anchor + diff-first |
| K | 3/8 | 5/8 | scale closed; checklist/file open |

Fresh I–K aggregate: no-pack 10/24 (41.7%), with-pack 16/24
(66.7%), vs 5/56 (8.9%) across earlier fresh sets. Single-set
peaks reached no-pack 4/8 (J) and with-pack 6/8 (I); the
3-set average is still ~1 task/set below those bars. Passes
are overwhelmingly rule/native at ~0 decodes — this is driver
coverage generalising, not autonomous 3B judgement.

Oracle ceiling (D+H, `ORACLE-CEILING.md`): of 13 operated
failures only 2 were pure policy misjudgement (~15%); the rest
were target-absent or identifiable-but-unpressable. That is
why 7B did not help and why distillation is deferred.

False-success `done`: 0 across unknown sets (backend verify
rejected every premature done).

## Repository structure

```
aios/        core: observation/pruning, serialize (anchor+diff),
             GBNF, containment, rules, live AT-SPI, native drivers,
             setup-pack schema/probe/apply, orchestrator policy
eval/        suites + runners (mock32, practical12, Tier1-3,
             unknown A-K frozen definitions + .sha256, preflight)
tests/       unit/regression tests (715 at packaging)
*.md         design + measurement reports (UNKNOWN-APP.md,
             ORACLE-CEILING.md, REAL-APP-TIER*.md, PUBLIC-DESIGN.md,
             HYBRID-DESIGN.md, LARGE-PROJECT.md)
orchestrator.yaml  hybrid advisor config example (opt-in, off)
gui-mock.html      human-side overlay mock
```

Note: orchestra finishing is being done separately (Antigravity);
`aios/orchestra.py` / practical routing may change on merge-back.
Benchmark definitions are hash-frozen; do not edit a frozen set
to improve its score — add a new set.

## Benchmark reproduction

Offline / any machine (no model, no desktop):

```sh
python3 -m unittest discover -s tests
python3 eval/preflight.py
```

Mock32 + practical12 (needs llama.cpp + Qwen2.5 3B/7B Q4_K_M GGUF;
7B official GGUF is split — keep both shards together):

```sh
# see eval/run_orchestra.py --help and eval/run_practical.py --help
# conditions include escalation-contained-v3-rules and practical-v2
```

Real-app Tier1/2/3 and unknown sets (Fedora/GNOME, logged-in
session, AT-SPI, llama-server serving Qwen2.5-3B Q4_K_M CPU
`-ngl 0 -t 8`, `toolkit-accessibility=true` during runs):

```sh
export DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u)/bus
python3 eval/run_setup_e2e.py --out ~/aios-setup-packs   # probe + packs
python3 eval/run_tier1.py --model    # Tier1 14
python3 eval/run_tier2.py --model    # Tier2 7 (experimental drivers)
# unknown: eval/run_unknown_*.py --model ; with-pack via AIOS_PACKS=<dir>
```

Caveats: runners reset/restore gsettings and test dirs; run on a
spare account/machine. Scores depend on app versions, locale
(measured ja_JP UI, English prompts), and installed apps
(e.g. seahorse missing counted as fail in set I). Report route
breakdown (rule/native/model decodes) with any score.

## License

MIT — see [`LICENSE`](LICENSE). Third-party notes: Qwen2.5 weights and llama.cpp
carry their own licenses — do not redistribute weights in-repo;
link to upstream. Screenshots/logs must be scrubbed of personal
data before inclusion.
