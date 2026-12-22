# LoomOS v0.3 — Local-First AI-Native OS & GUI Layer for Fedora/GNOME

LoomOS is a local-first AI-native OS and GUI operation layer built for **16GB shared-RAM Intel iGPU laptops** (Fedora 45 / GNOME / Wayland / AT-SPI2 — **no CUDA required**).

Design principle: **what can be decided deterministically is decided deterministically (0 model decodes); local models run strictly offline (`local_only`) inside a single 16GB-safe `SwapSlot`, and every execution claim is deterministically verified (`false_success = 0`).** Cloud AI is used only optionally at initial setup/tuning time; runtime makes zero external network calls.

---

## Architecture (v0.3)

```text
┌────────────────────────────────────────────────────────────────────┐
│ Upper Agent Harness (Two Choices)                                  │
│  A) DeepSeek Harness Plan B (`dsh-loomos/loomos-overlay.yml`)      │
│     @deepseek-ai/dsh headless, telemetry/cloud/web disabled,       │
│     99.9% KV cache hit, 6 lean OS-root MCP tools                   │
│  B) Unified Python CLI / REPL (`python3 -m aios.loomos`)           │
│     Auto-router (3b-gui ⇄ 9b-fast ⇄ 9b-think), multi-turn memory   │
└───────────────────────────────┬────────────────────────────────────┘
                                │ 127.0.0.1 HTTP (OpenAI SSE) + MCP stdio/HTTP
                                ▼ (strict local_only)
┌────────────────────────────────────────────────────────────────────┐
│ OS-Root Native Rust Daemon (`loomosd/`, 2.9 MB, zero TLS linked)   │
│  • Native AT-SPI2 / D-Bus (`zbus` + `Cache.GetItems`): 27ms / 7MB  │
│  • 16GB Single `SwapSlot` (3b-gui ⇄ 9b-fast/think, 0s toggle)      │
│  • Whitelisted read-only OS diagnostics + 0-token NICOLA detector  │
│  • 2-phase confirmed `FIX_CATALOG` (`confirm_token` + post-verify) │
└───────────────────────────────┬────────────────────────────────────┘
                                │
                                ▼
┌────────────────────────────────────────────────────────────────────┐
│ Separated Headless AI Desktop (`aios/isolated_desktop.py` + C shim)│
│  • Independent `mutter --headless` + D-Bus + AT-SPI2 (`0 px` on    │
│    human display, 0.15–0.39 ms attach, 0.22–0.63 s PNG preview)    │
│  • `os_bridge/libloomos_gtk4_a11y.c` GTK4/Adwaita A11y preload     │
│  • Human real desktop: read-only diag auto, writes require confirm │
└────────────────────────────────────────────────────────────────────┘
```

### Local Model Roles (16GB Shared-RAM Safe, CPU `-ngl 0`)
- **`3b-gui` (GUI operator)**: `Qwen2.5-3B-Instruct Q4_K_M` + `v1-step30` GUI-prior LoRA (`llama-server /completion` + per-snapshot GBNF constrained decoding, `SwapSlot` switch ~`1.96s`, ~`9.7 GiB` RAM available).
- **`9b-fast` / `9b-think` (Architect / Planner / Coder / OS Assistant)**: Single `Qwen3.5-9B Q4_K_M` process (`-ngl 0 -t 8 -np 1 --reasoning auto --reasoning-budget 512`, `ngram-mod` disabled, ~`7.7 tok/s` CPU vs `5.8 tok/s` Vulkan Iris Xe).
  - **Dynamic 0.00s per-request thinking toggle**: Dynabook probe measured `enable_thinking=False` at **`1.68s / 4 tok`** vs `enable_thinking=True` at **`37.31s / 285 tok`** (22× slower). Fast Q&A, OS diagnostics, GBNF JSON planning, and coding attempt 1 use `9b-fast`; deep design and failed coding retries automatically engage bounded `9b-think` without reloading the server. Whenever GBNF `grammar` or structured `tools` are present, `enable_thinking` is forced `False`.

---

## Measured Results (Dynabook G83/KV: i5-1250P, 16GB, Iris Xe, Fedora 45)

Every score is reported with its **route breakdown** (`9b_fast` / `9b_think` / `3b_gui` decodes, `rule`, `native`, `swaps`, wall-clock time) and `false_success = 0`.

### 1. Rust `loomosd` vs Python `PyGObject` Native AT-SPI2 Benchmark (8 live GNOME apps)
| Implementation | Walk latency | Process RSS | Speedup / RAM |
|---|---:|---:|---|
| Python `aios.live` (PyGObject) | `1,213.25 ms` | `43.71 MB` | baseline |
| **Rust `loomosd` (`zbus` + `Cache.GetItems`)** | **`27.28 ms`** | **`6.92 MB`** | **`44.5×` faster, `6.3×` lower RAM** |

### 2. DeepSeek Harness (`dsh`) + Rust `loomosd` Plan B Live E2E
- Prompt: Japanese NICOLA garble symptom (`"こんにちはがきつめめめくさくはうとなっています..."`, read-only diagnose + propose fix without mutating)
- Result: **`DSH_RC=0`**, `false_success = 0`, `local_only = true`, human desktop untouched (`typing_method=0`, `toolkit_a11y=true`, `bouncekeys=false`)
- Route breakdown: `9b_fast=3`, `9b_think=0`, `3b_gui=0`, `swaps=0`, wall `88.1s`, KV cache hit **`99.9%`** (`2017/2018` tok), `loomosd` RSS **`5.46 MB`**, `dsh` peak RSS **`218.5 MB`**, swap used `0 MB`.

### 3. Production Orchestra v2 E2E (9/9 Units, Empty Dir, Zero Intervention)
- Ran `eval/run_orchestra_production_e2e.py` end-to-end (`1,823.0s`, `all_ok=true`, `false_success=0`, `human_desktop_untouched=true`, live PipeWire before/after PNG previews captured):
  - **Phase 0–1 (`Qwen3.5-9B`)**: 1-shot DAG Architect → 5-commit atomic Git repo (`domain/`, `ui/`, 24 tests) → brand-new GTK4+Libadwaita app verified live inside the isolated headless AI desktop.
  - **Phase 2 (Pure `Qwen2.5-3B` LoRA, `rule=0`, `packs=()`, `native=0`)**: operated the brand-new 9B-built GTK4 app (`execute_gui_subgoals`), real Fedora GTK4 `zenity --list --checklist`, `zenity --list --radiolist`, and GNOME Settings (`Accessibility > Typing > Bounce Keys ON`) inside the separated AI desktop.

### 4. Auto-Router & OS-Env Tuning Live Verification (`aios/auto_router.py`, `aios/os_env.py`)
- **Continuous 5-step auto-switch**: `chat_fast` (`11.64s`, cold 9B load) → `chat_think` (`0.00s` swap, `71.06s`) → `coding` (`0.00s` swap, `45.16s`, 1-decode test pass) → `gui_simple` (`SwapSlot 1.96s` → pure `3b-gui` 3 decodes, `zenity` checklist OK) → CLI `--json` smoke OK (`11.79s`).
- **5-turn Japanese IME + multi-turn chat replay**: Turn 1 latency reduced from `73.29s` (generic multi-OS boilerplate) to `14.45s` (Fedora-native, 0 other-OS leakage, `diag_errs=[[]]`, multi-turn context preserved across Turns 4–5).

### 5. Historical v0.1 Regression Baselines (Preserved, Not Overturned)
| Suite | Score | Route breakdown / honest reading |
|---|---|---|
| Mock 32 (synthetic regression gate) | `32/32` (`30.7s`) | `contained-v3 + rules` (without containment: `8/32`, `587.5s`) |
| Practical 12 (compound/artifact/coding) | `11/12` (`50` decodes) | `practical-v2` (3B alone `5/12`, 7B alone `6/12`) |
| Tier 1 GNOME standard 14 | `14/14` | GUI rules `9`, native bypass `5`, LLM decodes `0` |
| Tier 2 LibreOffice / Firefox / Vivaldi 7 | `6/7` | UNO `3`, CDP `1`, rules `2` (Vivaldi bookmark flake) |
| Tier 3 holdout 12 (first unseen / after shape fixes / Tier 3c) | `0/12` → `11/12` → `12/12` | First-contact generalisation was **not** solved by rules alone; see [UNKNOWN-APP.md](UNKNOWN-APP.md) |

---

## Known Limitations (Honest Status)

- **AT-SPI / Portal gaps**: `file-chooser` portal (`AT-SPI` exposes 0 children) remains open.
- **Unseen non-Settings widget families**: Keybinding / list / color / spinbutton shapes (`EG–EN`) scored `0/8` on first contact under v2 nav-only packs; value-contract `schema=3` packs are offline-verified (`15` target packs) and awaiting live replay.
- **Rust native actuation**: `loomosd` natively performs AT-SPI2 observation, OS diagnostics, confirmed fixes, SwapSlot routing, OpenAI SSE, and MCP; `ai_desktop_gui_run` currently delegates GUI actuation to the verified Python 3B operator (`aios.loomos --mode 3b --gui`).
- **Unverified optional paths**: External cloud advisor API call and Unity Editor live compile have not been executed live.

---

## Quickstart & Verification (Fedora 45)

### Tests & Preflight
```bash
# Rust OS-root daemon tests (5/5 OK) & release build
cd loomosd && cargo test && cargo build --release

# Python core & regression test suite (1,846/1,846 OK, skipped=4)
cd .. && python3 -m unittest discover -s tests
python3 eval/preflight.py   # PREFLIGHT OK (32 checks)
```

### Run LoomOS
```bash
# 1) Plan B: DeepSeek Harness + Rust loomosd (local_only, 6 OS-root MCP tools)
./dsh-loomos/loomos-dsh.sh "こんにちはがきつめめめくさくはうとなっています。原因を診断してローマ字へ戻す提案を出して"

# 2) Rust loomosd CLI (native AT-SPI2 snapshot / OS diag / systemd --user unit)
./loomosd/target/release/loomosd snapshot --max-nodes 80
./loomosd/target/release/loomosd diag ime_status --symptom "こんにちはがきつめめめくさくはう"
./loomosd/target/release/loomosd install-systemd

# 3) Unified Python REPL / CLI (auto-switches 3b-gui ⇄ 9b-fast ⇄ 9b-think)
python3 -m aios.loomos
python3 -m aios.loomos --gui --launch "gnome-control-center" "Turn on Bounce Keys"
```

---

## Key Documents
- [UNKNOWN-APP.md](UNKNOWN-APP.md) — Unseen-app evaluation history, failure taxonomy, and current open walls
- [ARCHITECTURE.md](ARCHITECTURE.md) / [PUBLIC-DESIGN.md](PUBLIC-DESIGN.md) / [HYBRID-DESIGN.md](HYBRID-DESIGN.md) — Core system & hybrid advisor design
- [ORCHESTRA-16GB.md](ORCHESTRA-16GB.md) — 16GB shared-RAM SwapSlot & orchestra architecture
- License: MIT ([LICENSE](LICENSE))
