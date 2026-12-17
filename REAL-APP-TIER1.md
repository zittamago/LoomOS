# Real-app Tier 1 benchmark (dynabook, Fedora GNOME)

Origin: Gemini review 2026-12-16 — freeze mock-32 as regression gate
(v2 27/32, do not chase 32/32), validate on real apps. Tier 1 =
deterministic, reproducible GNOME standard apps; Tier 2 = Qt/Electron/
LibreOffice noise; Tier 3 = holdout, never tuned on.

## Design
- 14 tasks: Settings x6, Text Editor x3, Files x3, Calculator x2
  (`eval/tier1_tasks.py`).
- Deterministic reset before each task: `gsettings set` to the
  opposite value, or test-dir `~/aios-tier1` file fixtures.
- Scoring on backend state only: `gsettings get`, file contents.
  Calculator is the exception (display label via AT-SPI; clipboard
  scoring is future work).
- Runner skeleton `eval/run_tier1.py`: reset -> launch -> AT-SPI dump
  (raw + pruned) -> model loop TODO -> collect state -> score -> tag.
  Dry-run verifies plumbing only; never claim success from dry-run.
- Japanese labels assumed (dynabook locale); target_label per task is
  the L1/L2 probe.

## L1-L4 failure attribution
- L1 observation: target absent in raw AT-SPI tree (toolkit wall)
- L2 pruning: present raw, dropped by pruning (recall problem)
- L3 decision: present + selectable, model chose otherwise
- L4 execution: correct action, not reflected (input/async race)

## Pass bar (Gemini suggestion)
- L2 pruning recall >= 98%, Tier 1 success >= 75% before cross-app DAG.
- Known risks: GtkFileChooser modal as separate window/tree, focus
  stealing (Settings did not take focus over btop on 2026-12-16),
  async redraw races, sel label/value inversion in Settings.

## Blockers fixed 2026-12-16 (pre-dry-run)
- `$HOME` literal in launch argv (exec'd without shell) -> TESTDIR
  is expanduser-absolute, reset commands shell-quoted.
- Window selection by app/title matcher (`convert(app=,
  window_title=)`, per-task patterns in tier1_tasks) instead of
  focus_only when the launched app does not take focus; dump
  attempts AT-SPI `grab_focus` first, matcher relaxes both->either
  criterion, focus fallback reported via stats.window_matched.
- Editor txt node missing: atspi_dump never collected
  EDITABLE/MULTI_LINE states, so an empty unnamed text area looked
  like static prose and was pruned.  Dump now collects them;
  pruning keeps editable/multi-line areas and empty entries (for
  label-for adoption), still drops static empty text.
- Calc probe labels were operands ("17"/"144", never node labels);
  now operator buttons ("+"/"÷", ja 割り算 etc. as alternatives).

## Round-2 fixes (2026-12-16)
- Clock probe label: ja GNOME option is `24時制`, not `24時間`
  (kept as alternative with 24-hour/24h).
- Settings deep links verified against gnome-control-center(1):
  Appearance panel id is `background` (no `appearance` id),
  date/time+clock format moved from `datetime` to `system`;
  `power`/`display`/`universal-access` unchanged.  Tasks launch
  the current id first, fall back to the legacy id, then plain
  overview; runner re-invokes (single-instance navigation) while
  the target label is absent from the raw tree and records
  launch_used/launch_attempts.
- Files rows: `table cell`/`list item` map to btn (file names
  were grp and dead-grp pruning deleted them); labelled items
  kept (child-label adoption included), unlabelled dropped,
  kept items capped at MAX_ITEMS=60 per snapshot with stats
  counters; combo-box option items exempt from the cap.
- Editor txt value: dump no longer requires
  get_character_count()>0 before get_text (Text-iface fallback,
  password never read, 1000-char read cap); atspi caps shown
  content at 240 chars with ellipsis, serialize quotes it so
  newlines stay on one line.

## Next wiring steps
1. Dry-run all 14 on dynabook: reset/launch/dump/score plumbing,
   target_in_raw / target_in_pruned rates.
2. AT-SPI action injection (do_action / set_text) + contained 3B
   operator loop (CPU, 19.5 tok/s decode measured).
3. Calculator display collection; file-chooser task as Tier 1.5.

## Round 3 dry-run + first real-model E2E (2026-12-16 night, dynabook)
- Transfer: current tree via 7820 hop to ~/aios-tier1-src3, tar SHA-256
  322d7c26... verified both ends. No lock taken.
- Dry-run 14: target exact-in-raw 5/14, substring-in-pruned 9/14.
  Exact-raw misses are mostly mnemonic suffixes (ダーク(R), 24時制(2),
  draft.txt. ファイル) -- probe should be substring, L1 tags overstate.
  Real misses: light theme (only デフォルト/ダーク), screen-blank
  (省電力 sub-tab), text-scaling (見る subpage), editor find/replace
  (置換 in menu), files create-folder (in menu). Kept nodes/tokens:
  settings 35-79 / ~199-473, editor 12 / ~95, files 36 / ~245,
  calc 37 / ~213. grab_focus=False on every task.
- Bug found+fixed: atspi_dump read_text_value used obj.get_text(0,end)
  which always TypeErrors in GI (Accessible.get_text is the deprecated
  interface getter); correct is Atspi.Text.get_text(obj,0,end).
  Every txt value read "" until this fix. 246 tests pass.
- Actuator probe (scripted): calc digit/+ /= do_action click all True,
  raw tree shows labels 17+25 and 42 (pruned as prose; display txt
  value now readable via Text fix). Editor set_text_contents True,
  buffer count 10, dirty dot; no Save button in header, Ctrl+S synth
  (generate_keyboard_event True x3) did NOT save; main-menu toggle
  do_action -> 保存(S) menu item do_action -> file 'hello aios\n'.
  Candidate matching must prefer n_actions>0 (wrapper button 0 vs
  toggle 1).
- Real-model E2E (llama-server Qwen2.5-3B Q4_K_M, -ngl 0 -t 8, contained
  gates, temp 0): calc FAILED both attempts identically -- premature
  done rejected, then act = x3, loop breaker (4 decodes, ~8.6s model).
  Editor attempt1 failed on wrapper-button actuator; attempt2 (fixes)
  set t1 "hello aios" correctly but never opened main menu/save,
  looped on 開く/wait, file unsaved (14 decodes, 22.9s model).
  Both are L3 decision failures, not actuator. Decode ~17-19 tok/s.
- gsettings restored to pre-run values and verified; llama-server stopped.
- Missing/next: substring raw probe; subpage navigation tasks
  (screen-blank/text-scaling); menu-hidden affordances (save/find-replace/
  new-folder) need menu-open subgoals or rule layer; calc digit-sequence
  is multi-barrier (one act/decode) -- set-expression or key-sequence
  primitive would help; editor save needs chk-menu + act-保存(S) pattern
  in prompt/rules.

## Round 4 wiring (2026-12-16 night, in-tree, not yet dynabook-verified)
- Substring raw probe in attribution + launch loop: ダーク(R),
  24時制(2), "draft.txt. ファイル" count as present (round-3 exact
  probe understated target_in_raw 5/14 vs substring 9/14).
- Rule layer menu patterns: editor-save (dirty txt = history `set`
  value still current, single-buffer editor window only -> chk
  メインメニュー, then act 保存(S), done after save in history);
  menu-open subgoal for 置換 / 新しいフォルダー・新規フォルダー /
  save-only 保存 when target absent but a menu toggle is present
  (once only, history-guarded); calc-expression walks the digit/
  operator/equals button sequence deterministically via history
  (stale display cleared first).
- `aios/live.py` LiveCompositor scaffold: provider raw tree ->
  atspi.convert snapshot; act/chk -> do_action (chk idempotent),
  set -> set_text_contents, sel -> option do_action/set_text,
  win focus -> grab_focus, win close/key unwired (raise).
  Candidate resolution re-matches (window, kind, label) and
  prefers n_actions>0 (wrapper-vs-toggle probe); ambiguous
  identical actionable labels refuse. Calc set-expression:
  `set <display> "17+25"` expands to button acts (+equals,
  clear-stale first), readonly display allowed. Snapshot re-reads
  provider, rev stable while tree unchanged, async changes bump
  rev, fingerprint rebase for stale plans. AtspiProvider is the
  GI scaffold (obj + n_actions/actions retained); atspi_dump now
  also records n_actions/actions.
- `eval/run_tier1.py --model`: contained v3 gates + rule layer
  over LiveCompositor, llama-server /completion callable
  (grammar + cache_prompt, temp 0), backend verify per step
  (gsettings/files/calc display), L1-L4 tag (done-claim proxy for
  acted_ok), --trajectory JSONL. postcondition_commit_gate stays
  off live (no predicted simulation against a real desktop).
  Next: dynabook run --model on editor-write-hello + calc tasks
  first; GI provider is unverified until then.

## Round 5 fixes (2026-12-16 night, in-tree, dynabook re-verify next)
- Save-confirm dialog: `save-confirm-dialog` rule presses exact 保存 in a 保存しますか modal when the task says save or history proves a dirty `set` (explicit don't-save/discard declines); no visible 保存 yet -> one `win focus` on the dialog. convert() keeps target-app dialog/alert windows even when the title matcher fails (modal title is the question, not the file name); live win-focus resolves dialog candidates by role when labels mismatch and falls back to focusing a dialog control when the frame refuses grab_focus. Strong-commit gate exempts this rule and editor-save (dialog/dirty proof is the unlock evidence).
- Inter-task cleanup: run_tier1 closes every known Tier1 app left by the previous task before launch and after scoring (TERM, then KILL if a save-confirm modal keeps it alive), records `inter_task_cleanup`, and verifies post-launch that raw windows carry only the target app (+its dialogs; terminal/shell ignored) as `only_target_app`, cleaning non-target apps and re-verifying when contaminated. Dialogs no longer count as duplicate app windows.
- n_actions=0: Node carries `n_actions` from AT-SPI; explicit-0 btn/lnk/chk stay in the snapshot marked `noact` but leave the GBNF grammar, rule candidates, commit-gate ids, and validate() refuses act/chk on them. txt/sel/scr are unaffected (EditableText/Value interfaces).
- editor-save dirty detection: trailing-newline / truncated / empty readback vs history `set`, renumbered txt id, extra find-bar txt + sidebar chk + sel in the editor window, readonly flag on a self-set buffer, and an intervening 開く act no longer counts as "already saved". Multi-field forms without menu/filename evidence are still rejected.

## Round 6 fixes (2026-12-16 night, in-tree, dynabook re-verify next)
- Key injection wired: `AtspiKeySender` over AT-SPI
  `generate_keyboard_event` (keysym table, chord = modifier
  press / key pressrelease / modifier release, modifier cleanup
  on failure); `AtspiProvider.send_key` auto-wires into
  LiveCompositor, explicit `key_sender` overrides,
  `key_sender=False` force-disables. Canonical chords
  (`ctrl+s`, `shift+Tab`, `ctrl+shift+z`, ...) parse/validate;
  grammar offers only safe keys (no ctrl+w/q) and excludes
  `key` entirely when the compositor has no sender
  (`key_supported=False`, agent gate + grammar), so the model
  cannot burn decodes on an unwired verb. Ctrl+S delivery on
  Wayland remains focus-dependent (round-3 probe) -- semantic
  act on 保存(S) stays primary.
- 保存(S) candidate matching: `commit.core_label` strips
  mnemonic/shortcut decoration (保存(S) / 保存（S） / _保存(_S) /
  保存(S) Ctrl+S all reduce to 保存; 保存しない / 保存のコピー do
  not, and 保存しない is now never-gated, not strong family 保存).
  Live `_label_match` uses core equality + separator-boundary
  prefix (old raw prefix matched lookalikes at the save tier ->
  ambiguous refusal); resolve accepts pressable kind mismatch
  (check/radio menu item), child-label adoption for unnamed
  menu items, and radio/tear-off menu item roles map to btn.
  Editor/save-confirm rules press the first exact-verb target
  (header 保存 + menu 保存(S) duplicates) via act or chk-on.
- タブを閉じる duplicates resolve to the selected/active/
  focused page tab's button (ancestor tab state tracked in
  flatten_candidates; SELECTED/EXPANDED/PRESSED collected by
  provider + dump; selected tab/sidebar row reads as focus in
  the line format). No active tab -> still ambiguous refusal.
- Settings subpage navigation rules: 外観 (appearance),
  省電力>電源 (screen blank), 見る>アクセシビリティ (text
  scaling), ディスプレイ (night light), 日付と時刻>システム
  (clock) -- press nav once (history-guarded, Settings context
  required), then visible-target rules act ダーク(R)/ライト,
  夜間モード chk, 大きなテキスト chk, screen-blank sel
  (minutes literal), 24時制(2). Bare "light" no longer routes
  to appearance (night light). Files new-folder sequence:
  menu toggle -> 新しいフォルダー(N) item -> name dialog
  set+作成 batch (key Enter fallback when no create button;
  agent gate declines that hit if key unwired).
- 333 tests pass; preflight extended with round-6 checks.

## src13 fixes (2026-12-17, in-tree, dynabook re-verify next)
- Dialog candidate resolution: a dialog nested in the frame
  tree made the candidate window the dialog title while the
  snapshot window was the frame title, and flatten_candidates
  did not reproduce convert()'s label adoption (sibling
  label-for フォルダー名 + unnamed entry; button text in a
  nested box) -- save-dialog 保存(S) and the folder-name txt
  were in the snapshot with no live candidate. Candidates now
  carry the full window chain + in_dialog, adopt labels the
  same way convert() does (value-guarded, sel echo cleared),
  dialog controls outrank identical frame labels, focused
  controls outrank twins, and a window-title mismatch alone
  retries without the window filter (ambiguity still refuses).
- Editor draft/session cleanup: run_tier1 kills the editor
  and clears only draft*/session* files under
  ~/.local/share/gnome-text-editor and
  ~/.config/gnome-text-editor (XDG-aware, symlinks never
  followed, settings kept) before fixture reset/launch and
  after each task; cleanup now runs before fixture reset.
- Files rename/trash rules (probe-first): only when the task
  names the file and its row is visible in Files context
  (Nautilus type suffix or sidebar/menu markers; an editor
  tab does not qualify). Rename: dialog set+名前を変更 >
  visible menu item > F2 on the selected row > act to select
  once. Trash is destructive: explicit file + trash/delete
  verb required, negation declines; confirm dialog > visible
  ゴミ箱へ移動 menu item > Delete on the selected row > act to
  select once; run_tier1 enables allow_destructive only for
  files-trash-file. F2 is a rule-only key (not in grammar).
  Probe points for dynabook: act-to-select semantics on a
  Nautilus row (select vs open -- rule declines if it opens,
  no F2/Delete into the opened app), rename dialog shape.
