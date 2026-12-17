# Base OS / model decision (proposal, 2026-12-16)

## Base OS: Linux (Fedora + Wayland)
Not a from-scratch kernel. The AI layer needs: a compositor we can
instrument, an accessibility tree (semantic UI), and local LLM runtime.
- Dev target: Fedora Workstation (Wayland) — already dual-booted on the
  Precision 5570. GNOME/Mutter first for AT-SPI availability.
- Semantic tree source: AT-SPI2 (accessibility) per app, normalized into
  our Node tree; compositor events for window/focus/rev.
- Agent chrome (state pill, ghost highlight, command bar): shell
  extension / layer-shell overlay, never steals focus.
- Later option: wlroots-based compositor if Mutter limits overlay or
  input injection; the aios core (model/actions/gbnf/agent) is
  compositor-agnostic, only the backend changes.
- Windows is not the base: UI Automation exists but compositor-level
  overlay/interrupt/undo integration is far more restricted.

## AI model: Qwen2.5-Instruct Q4_K_M via llama.cpp (operator)
Measured (Colab CPU, GBNF on): 0.5B too weak, 1.5B fastest usable,
3B most accurate (8/13 v2). Roles:
- Operator (every GUI step): Qwen2.5-1.5B or 3B Q4_K_M, chosen by
  latency budget; GBNF fallback, batching, append-only KV cache.
- Planner/verifier (16GB "orchestra"): 7-8B class, called rarely.
- 8GB laptop: single operator model only.
Model is swappable behind the Model callable; Qwen chosen for small
sizes, GGUF availability, and measured results, not lock-in.

## Target hardware: Intel integrated graphics (owner, 2026-12-16)
Final target includes Intel iGPU laptops (e.g. Iris Xe class), not just
discrete GPU. Implications:
- llama.cpp Vulkan backend (or SYCL) on iGPU; shared system RAM, so
  model+KV budget competes with the desktop. Operator stays 1.5B-3B Q4.
- Prefill is compute-bound and benefits most from iGPU; decode is
  memory-bandwidth-bound and shared with CPU/display.
- Colab CPU numbers are a pessimistic proxy; iGPU should improve
  prefill notably, decode modestly. Measure on dynabook G83/KV
  (i5-1250P, Iris Xe) when available.
- Avoid CUDA-only assumptions anywhere in the stack.
