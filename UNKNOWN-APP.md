# Unknown-App Evaluation & Generalization Ledger (LoomOS)

This document records LoomOS's **honest, measured generalization history** on unseen Linux desktop applications (Fedora 45 / GNOME / Wayland / AT-SPI2, dynabook G83/KV, 16GB RAM, Intel Iris Xe).

## Evaluation Rules (Never Violated)
- **Primary generalization metric**: **first-contact score on a fresh unseen shape/app set** (frozen SHA-256). Re-measurement gains after shape-level fixes are labeled as **known-family coverage**, never claimed as fresh generalization.
- **`false_success = 0`**: Every pass is verified against backend state (`gsettings`, files, process stdout, or deterministic UI postcondition). Premature `done` is rejected.
- **Route separation**: `native` (gsettings/file/protocol bypass), `rule` (deterministic rule layer), and `model` (`3b-gui` / `9b-fast` / `9b-think` decodes) are always reported separately. Native assistance is never counted as pure GUI/model autonomy.
- **Safety**: Exploration is open-only, destructive labels blocked, isolated session (`dbus-run-session` + isolated `HOME` + network isolated), `local_only` at runtime.

---

## 1. Executive Summary (2026-12-23)

| Era / Benchmark | Scope | Score | Route / Key Finding |
|---|---|---:|---|
| **Tier 3 Holdout (12)** | First unseen run vs post-fix | `0/12` → `11/12` → `12/12` | First contact failed completely under rules alone; shape-level fixes closed known families (`Tier3b/3c`). |
| **Unknown Sets A–AD** | Fresh GNOME/non-Settings apps | `0–6/8` (AD: `1/8`) | Menu-hidden targets, prefs subpages, empty-snapshot apps, and ambiguous twin labels exposed the limits of static rules. |
| **Bool Series (DE–DL)** | Settings / app bool toggles | **`5–6/8`** (stable) | `L0` setup nav graph lifted `DC` `1→5/8`, `DD` `1→4/8` at **0 decodes**; GUI-less bools closed via absence proof (`CY/CZ`). |
| **Value Shapes (DM–EN)** | Enum/combo, slider, string, keybinding/list/color/spin | Enum `7–8/8`, Slider `5/8`, String `0/8` (7/8 GUI-less), `EG–EN` **`0/8`** | **Pack effect was 0 across `DM–EN`** because packs were still DC-frozen bool nav-graph packs lacking value-domain / readback / landing contracts. |
| **Pack `schema=3` Spike** | `DK/DL` parity + 15 value-contract packs | `DK/DL` `6/8` (exact parity) | Offline stage complete (`15` target packs generated, all tests OK); live dynabook replay pending. |
| **Pure-3B + `v1-step30` LoRA + Orchestra v2 (2026-12-22)** | Unseen 9B-built GTK4 app + Zenity checklist/radiolist + Settings (`rule=0, packs=(), native=0`) | **4/4 GUI units OK** (9/9 E2E) | `AdwEntryRow` wrapper fix + C GTK4 A11y shim + 9B GBNF subgoal planner (`SwapSlot` → 3B) closed checklist, radiolist, and multi-field unseen GTK4 form at `false_success=0`. |
| **Rust `loomosd` Native AT-SPI2 (2026-12-22)** | Direct `zbus` + `Cache.GetItems()` on 8 live GNOME apps | **`27.28 ms` / `6.92 MB` RSS** | Replaced Python PyGObject walk (`1,213.25 ms` / `43.71 MB` RSS) with **`44.5×` speedup & `6.3×` lower RAM**. |

---

## 2. Historical Progression by Phase

### Phase 1: First Unseen Contact (`Tier 3` & `Sets A–AD`, 2026-12-16 – 2026-12-18)
- **Tier 3 first run (`0/12`)** proved that Tier 1 (`14/14`) and Tier 2 (`6/7`) measured known-family driver/rule coverage, not autonomous 3B judgement on unseen apps.
- **Sets A–K**: With pack generation, known-shape fresh apps reached ~`3–4/8` no-pack and `5–6/8` with-pack; `only_target_app` window matching and backend verification kept `false_success = 0` throughout.
- **Sets AB–AD (non-Settings fresh apps)**:
  - `AB`: `1/8` no-pack / `1/8` with-pack
  - `AC`: `2/8` no-pack / `2/8` with-pack (arrival to prefs dialogs became deterministic via menu/shortcut, moving the wall *inside* dialogs)
  - `AD`: `1/8` no-pack (`25` dec, `42` rule) / `1/8` with-pack (`28` dec, `38` rule) — exposed 4 concrete walls: ambiguous same-label `chk` twins (`Text Editor`), empty-snapshot app (`Software`), page-ID renumbering burning exploration steps (`Ptyxis`), and arrival re-opening menus (`Sysmon`/`Papers`).

### Phase 2: Bool Stabilization & Value-Shape Cliff (`Sets CY–EN`, 2026-12-19 – 2026-12-20)
- **Bool stabilization (`DE–DL`)**: Stable **`5–6/8`** after pack; GUI-less bools cleanly classified as absent (`CY/CZ`). Setup-time `L0` nav graph lifted `DC` (`1→5/8`) and `DD` (`1→4/8`) with **0 model decodes** (pure GUI flip).
- **New value shapes (`DM–EN`)**:
  - Every new shape started at `0–2/8`; where a GUI row existed, probe + rule families closed enum/combo (`DW 8/8`, `DX 7/8`) and slider (`EA/EB 5/8`).
  - String (`EC–EF`): `0/8` (`7/8` had no GUI row — closed by GUI-less classification).
  - Keybinding / list / color / spinbutton (`EG–EN`): **`0/8`** across the board (arrival + widget identification wall).
- **Root-cause diagnosis (Explore Redesign Synthesis, 2026-12-20)**:
  - **Why pack effect was 0 on `DM–EN`**: Packs were still frozen as DC-era bool nav-graph packs (`route`-only records). Route-only packs cannot store a value control's **control contract** (value domain, readback method, landing verification, or GUI-less absence proof).
  - **Deterministic material locator**: `ja.po` hit `6/6`, upstream repo identification `6/6`, zero GitLab blocking. Direct fetch outperformed generic web search (`Tavily` Hit@1 `0/6`, newline loss).
  - **OS exposure cost**: Full Settings materialization cost `+146 MB` RSS, `55–146 ms` full tree walk, ~`2,946` tokens — proving always-on full exposure is too heavy and **`L0` setup-time materialization → declarative pack** is the right boundary.
  - **Language boundary**: Human UI is Japanese while AI-side semantics are English; `msgid` does not exist in GTK/AT-SPI. `AccessibleId` coverage is `47–86%`, making **`AccessibleId + label` hybrid** the primary join key (`gettext` join alone is `22–33%`, `90%` on Ptyxis).
  - **`schema=3` pack spike**: Accepted with exact `6/8` task & rule-step parity on `DK/DL`; `15` value-contract packs generated offline.

### Phase 3: Pure-3B Hole Closures, Separated AI Desktop & Orchestra v2 (2026-12-21 – 2026-12-22)
To test whether LoomOS could operate **both** real Fedora apps and a **completely unseen app built from scratch in the same run**, we closed several structural holes:
1. **`AdwEntryRow` / `AdwSpinRow` GTK4 AT-SPI hole (`aios/atspi.py` + `os_bridge/libloomos_gtk4_a11y.c`)**:
   - Eliminated fake outer `btn` wrappers on `AdwEntryRow` so `3b-gui` binds directly to the editable `txt` entry.
2. **Checklist & Radiolist actuation**:
   - Closed on live Fedora GTK4 `zenity --list --checklist` and `zenity --list --radiolist` using pure `Qwen2.5-3B + v1-step30 LoRA` (`rule=0`, `packs=()`, `native=0`, `2–3` decodes, verified via `zenity` stdout).
3. **Destructive label hole (`Move to Trash`)**:
   - Closed `"Move to Trash"` / `"Send to Trash"` / `"Move to Rubbish Bin"` across `aios/atspi.py`, `aios/explore.py`, and `aios/web.py` while preserving the read-only `"File History & Trash"` Settings exemption.
4. **Two-stage SwapSlot GUI Orchestra (`aios/orchestra.py`)**:
   - For multi-field unseen forms, `Qwen3.5-9B` (`9b-fast` + GBNF `planner_grammar`) decomposes the live snapshot into atomic subgoals → `SwapSlot` releases 9B and loads `3b-gui` (~`1.96s`) → pure `3b-gui` executes each subgoal with non-terminal progress gating (`s.rev > start_rev`).
   - Verified end-to-end on a brand-new 9B-built GTK4+Libadwaita app (`LoomLedger`) inside the separated headless AI desktop (`0 px` on human display, `false_success=0`, `human_desktop_untouched=true`).

### Phase 4: OS-Root Native Rust Core & DeepSeek Harness Integration (2026-12-22 – 2026-12-23)
- **`loomosd` (`loomosd/src/atspi_native.rs`)**: Replaced slow Python PyGObject tree traversal (`1,213.25 ms`, `43.71 MB` RSS) with pure-Rust `zbus` + `org.a11y.atspi.Cache.GetItems()` (**`27.28 ms`, `6.92 MB` RSS** — **`44.5×` faster, `6.3×` lower RAM**).
- **OS-root diagnostics (`aios/os_env.py` & `loomosd/src/os_root.rs`)**: Added deterministic 0-token NICOLA/JIS-Kana garble detection, whitelisted read-only Fedora/GNOME diagnostics, and 2-phase human-confirmed `FIX_CATALOG` with post-verification (`false_success=0`).
- **DeepSeek Harness Plan B (`dsh-loomos/loomos-overlay.yml`)**: Connected `@deepseek-ai/dsh` headless (strictly `local_only`, telemetry/cloud/web disabled) to `loomosd`'s OpenAI SSE gateway + 6 lean MCP tools (`99.9%` KV cache hit, `loomosd` `5.46 MB` RSS, `dsh` `218.5 MB` peak RSS, `false_success=0`).

---

## 3. Remaining Open Walls (Honest Backlog)

1. **`file-chooser` portal (`AT-SPI` 0 children)**: Portal-backed file dialogs still expose empty accessibility subtrees; requires either portal/native contract or OS-bridge intervention.
2. **Value-contract `schema=3` live dynabook replay**: Offline generation and `DK/DL` parity are complete; live dynabook replay on `EG–EN` (keybinding / list / color / spinbutton) is still required before claiming fresh generalization gains on those shapes.
3. **Native Rust AT-SPI2 actuation**: `loomosd` handles observation natively (`27 ms`); moving `DoAction` / `SetTextContents` / isolated `mutter --headless` supervision from Python into `loomosd` will remove the remaining Python dependency in the hot GUI loop.
4. **Ambiguous twin labels & empty-snapshot apps**: Still require stronger `AccessibleId` + structural path disambiguation and bounded relaunch/wait recovery.
