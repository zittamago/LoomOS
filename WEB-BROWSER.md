# Web backend: browser as a semantic-tree supplier (2026-12-16)

User: 「webもブラウザを作れば行ける?」 — yes, and the cheap way is
not a new engine. Chromium already computes an accessibility tree;
the AI layer sits on top of it exactly as it sits on AT-SPI for the
desktop. One operator, one grammar, one gate; two tree suppliers.

## Implemented now (`aios/web.py`, tests/test_web.py, 77 tests total)

- HTML -> the same `Snapshot` (win = page, form/nav/dialog = grp,
  a = lnk, button/submit = btn, text inputs/textarea = txt,
  select = sel with options, checkbox/radio = chk, headings = lbl).
- Label resolution: aria-label > `<label for>` > placeholder/title.
- Pruning (the real web problem — pages dwarf desktop windows):
  script/style/template/svg, `hidden`, `aria-hidden`, inline
  `display:none`, `type=hidden` dropped; generic prose dropped
  (token cost, no verb); `max_nodes` cap with `truncated` reported,
  never silent.
- Password inputs are `secret` (masked + hashed fingerprint);
  Delete/削除-style buttons are `destructive`.
- `<canvas>` becomes a labelled blind spot (`[canvas: no semantic
  tree]`) so the model fails/escalates instead of hallucinating.
- `action_to_command`: typed Action -> deterministic backend command
  dict via the id->element ref map. The model never emits selectors
  or coordinates; the runtime owns the mapping, as the compositor
  owns node ids on the desktop.
- Verified reuse: `commit.auto_gate_ids` gates the web Save button
  unchanged; Cancel is never gated; the settings form serializes to
  the same line format as the desktop mock (~102 est. tokens).

## Production path (not yet built)

1. **Source**: CDP `Accessibility.getFullAXTree` instead of HTML
   parsing — roles/labels/states precomputed, shadow DOM and
   same-origin iframes traversed by Chromium. Cross-origin iframes
   stay labelled groups (blind spots) unless the browser is ours.
2. **Executor**: CDP Input/DOM dispatch by backendNodeId; wait for
   DOM quiet (mutation observer / network idle) before re-snapshot,
   mirroring the 80-150ms settle rule for Wayland.
3. **Snapshot scoping**: viewport + task-relevant region first,
   expand on demand (`scr`); virtualized lists re-snapshot after
   scroll. Diff snapshots apply unchanged (append-only prompt).
4. **Hard boundaries, by design**: CAPTCHA / bot walls / login
   challenges are `fail` + hand back to the human, never solved by
   the operator. Purchases and destructive web actions keep the
   inline confirmation gate. Secrets stay masked; credential entry
   is the vault's job, not the model's.
5. **Memory**: the browser is the heavy part, not the model. On the
   16GB orchestra config, Chromium + 7B is the budget question;
   a stripped Chromium (no extensions, single tab, GPU raster on
   iGPU) or reusing the user's already-open browser via CDP avoids
   paying for a second browser.

## Why this matters for the OS

Desktop (AT-SPI) and web (CDP AX tree) converging on one Snapshot
means checklist + commit gate + subgoal verification + GBNF all
transfer. The measured bottleneck (procedural planning) is shared,
so every 7820 result improves both surfaces at once.
