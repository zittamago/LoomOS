# Unknown-app generalization test (2026-12-17)

User request: 「未知のアプリでも使えるかどうかの試験をして」
(test whether it works on apps never tuned for).

## Design / freeze (before first run)

- App selection: dynabook `/usr/share/applications` inventory
  (names only). Backend keys: `gsettings list-keys` schema
  names only. No AT-SPI tree / UI label / screenshot of these
  apps was inspected before freezing; no rule added or changed
  for this test. First run = model (Qwen2.5-3B Q4_K_M, CPU
  `-ngl 0 -t 8`, llama-server) + existing rule layer, exactly
  as Tier1/2/3 left them.
- 8 tasks / 8 never-tuned apps, English prompts, ja_JP UI
  (same condition as earlier tiers), deterministic reset,
  backend scoring only, max 20 steps:
  Clocks add Tokyo world clock (gsettings world-clocks),
  Weather add Osaka location (gsettings locations),
  Papers night mode on (gsettings), Loupe set wallpaper
  (gsettings picture-uri), Characters copy ★ (clipboard /
  recent-characters), Software download-updates off
  (gsettings), Calendar create event (evolution data files),
  Ptyxis run echo command (file).
- Definitions: `eval/unknown_app_tasks.py`, frozen
  SHA-256 `319594b5…` (`eval/unknown_app_tasks.sha256`,
  enforced by `tests/test_unknown_app.py`). Runner wiring
  only: `eval/run_unknown_app.py` (backend state collection,
  gsettings restore, 30s non-empty-snapshot launch wait, no
  kill/relaunch).
- Caveats known before running: Clocks/Weather location
  search may need network geocoding; Calendar scoring reads
  evolution files, which may flush late; Ptyxis probe label
  is weak (window title), scoring is the file. Fixes
  motivated by the result are post-test and need a NEW
  unknown set to re-measure.

## First scored run: 0/8 (2026-12-17 12:15–12:21 JST)

Dynabook, zip `a73e0792…` SHA verified local/7820/dynabook,
definitions hash unchanged, 605 tests + preflight OK,
llama-server 3B `-ngl 0 -t 8`, EXIT:0, gsettings restored
(world-clocks/locations empty, night-mode false, picture-uri
default, download-updates true, toolkit-accessibility
false), llama-server stopped, 7820 lock removed, gemini
folders untouched. Raw logs on dynabook:
`~/aios-unknown-results.jsonl`, `-trajectory.jsonl`,
`-stderr.log`, `-run.log`.

| task | ok | dec | rule | tag | kept |
|---|---|---:|---:|---|---:|
| clocks-add-tokyo | ✗ | 20 | 0 | L4 | 13 |
| weather-add-osaka | ✗ | 9 | 0 | L3 | 10 |
| papers-night-mode | ✗ | 11 | 0 | L1 | 22 |
| loupe-set-wallpaper | ✗ | 4 | 0 | L1 | 20 |
| characters-copy-star | ✗ | 3 | 0 | L4 | 32 |
| software-download-updates-off | ✗ | 15 | 0 | L1 | 60 |
| calendar-create-event | ✗ | 5 | 0 | L4 | 58 |
| ptyxis-run-echo | ✗ | 10 | 0 | L4 | 7 |

Total 77 decodes, rule steps 0/8. Honest reading: on truly
unknown apps the current system does not yet work. This is
the same shape as Tier3 first run (0/12) before
shape-level generalization; Tier1 14/14 / Tier2 6/7 /
Tier3c 12/12 are known-family coverage, not unknown-app
autonomy.

What did work (observation/containment): every window
matched (`only_target_app` 8/8), pruned snapshots were
7–60 nodes with readable ja labels, premature `done` in
6/8 first steps was rejected by backend verify every time
(no false success), fail-escape was contained.

Failure shapes, per task:

- **Menu-hidden targets (Papers, Loupe, Software)**:
  night-mode / wallpaper / preferences live behind
  メインメニュー, which AT-SPI exposes as `btn noact` +
  child `chk`. Neither model nor existing menu-open rule
  opened it. This is the single biggest generalization
  gap: a generic "target absent → open main menu" shape.
- **Search-and-select (Clocks, Weather, Characters)**:
  Clocks got furthest — opened 世界時計を追加 dialog,
  typed 東京 into search fields, but set every txt node
  (t1–t5) with the same text, never selected a suggestion,
  and 追加(A) `do_action` was refused. Weather welcome
  screen search is a `noact` btn + chk toggle the model
  never toggled. Characters category rows are
  focusable-only; `grab_focus` refused, search chk unused.
- **Calendar**: pressed the same button (b46) repeatedly,
  loop breaker stopped it; dialog window focus refused.
- **Ptyxis**: terminal text area is absent from the
  snapshot entirely (kept=7, header buttons only) — real
  L1, tagged L4 only because the probe label was the
  window title. No txt node means no set/paste path;
  typing would need focus + key chords, and candidate
  resolution hit 4-way ambiguity on the tab label.
- **Fixture bug (Loupe)**: the 1×1 PNG fixture failed to
  load in Loupe (「画像を読み込めませんでした」), so that
  task was not a fair test of wallpaper setting. Counted
  as fail in this first run; fixing the fixture is
  post-test work for a new unknown set, not a rerun.

Next generalization candidates (post-test, re-measure on
a NEW unknown set): generic main-menu opening when the
named target is absent, search-field + suggestion-list
shape, focusable-row activation fallback, terminal
surface via clipboard paste + Enter with window-level
focus. None of these were implemented for this run.

## Shape generalisation (post-A) + set B freeze/run start

Implemented, no app-specific hacks:
- Generic menu: `_menu_toggles` accepts any chk labelled
  *メニュー/menu (noact btn + chk shape, e.g. ドキュメント
  メニュー); `_generic_menu_rule` opens it once when the task
  is an actionable change and no pressable label matches the
  task nouns (en->ja lexicon, setup-pack-style data);
  `_menu_item_rule` then presses/chks a visible menu item
  matching those nouns (設定/環境設定 preferred for
  preferences phrasing).
- Search-and-select (`_search_select_rule`): search chk
  toggle -> set query (proper noun/quoted/symbol, place
  lexicon) into the labelled/focused/newest-dialog search
  field only -> press matching candidate -> confirm
  追加/Add only after a candidate press with no candidate
  still visible.
- Focusable-only activation (live `_do_action`): grab_focus
  refused -> RemoteDesktop keyboard walk (Tab x16, ArrowDown
  x24) checking focused/selected labels after each key;
  Enter only when the candidate itself is focused/selected.
  Pointer absolute deliberately not used: Wayland AT-SPI
  extents have no global origin (probe: SCREEN extents
  (0,0,w,h) for every node), so a click could land on
  another window. Probe: Tab/Arrow keys do reach Characters
  and changed its category.
- Terminal observation: VTE surface is a panel named like
  its frame with no text descendant (Ptyxis probe);
  `_mark_terminal_surfaces` (live provider) retags that
  panel role=terminal -> txt in convert; `_terminal_rule`
  pastes the stated command (ctrl+u clear + clipboard
  paste in `_set_text`) + Enter, once, then waits once.
- Tests: tests/test_unknown_shapes.py (16), full suite
  625 OK, preflight OK. Zip f8a75b96... SHA verified
  local/7820/dynabook; dynabook tests+preflight OK.

Set B frozen before running: eval/unknown_b_tasks.py
SHA-256 8c87bf7d... (Maps show-scale, Contacts
sort-surname, Logs ignore-warnings, Snapshot composition
guidelines, Simple Scan post-processing, System Monitor
show-dependencies, Maps search Kyoto, Ptyxis echo-b).
Chosen from .desktop names + gsettings key names only; no
UI inspected. Runner eval/run_unknown_b.py.

Run started 2026-12-17 ~12:30 JST on dynabook (llama 3B
-ngl 0 -t 8). First two results collected before a local
service restart wiped /tmp/bridge.py (bridge token):
maps-show-scale FAIL (generic-menu-open + menu-item fired,
11 decodes, L1), contacts-sort-surname FAIL (initial-setup
dialog, 0 rule steps, 8 decodes, L1). Remaining 6 tasks
were still running on dynabook; results in
~/aios-unknown-b-results.jsonl / -trajectory.jsonl.
Collection, llama-server stop, gsettings restore check and
7820 lock removal still pending token recovery by the main
session. Do not re-run B: collect the existing run.

## Set B result: 0/8 (collected 2026-12-17 12:37 JST, no rerun)

Run finished on dynabook; collected existing
`~/aios-unknown-b-results.jsonl` (8 rows). llama-server
stopped, toolkit-accessibility false, gsettings restored
(show-scale back to its pre-run true, others false), stderr
empty. 57 decodes, rule steps 10 total (vs set A 0).

| task | ok | dec | rule | tag |
|---|---|---:|---:|---|
| maps-show-scale | ✗ | 11 | 2 | L1 |
| contacts-sort-surname | ✗ | 8 | 0 | L1 |
| logs-ignore-warnings | ✗ | 19 | 1 | L1 |
| snapshot-composition-guidelines | ✗ | 9 | 0 | L1 |
| scan-post-processing-on | ✗ | 3 | 0 | L1 |
| sysmon-show-dependencies | ✗ | 5 | 0 | L1 |
| maps-search-kyoto | ✗ | 2 | 4 | L1 |
| ptyxis-run-echo-b | ✗ | 0 | 3 | L4 |

Failure shapes (trajectory labels):
- Menu-item ranking: Maps menu opened, but
  "OpenStreetMap アカウントの設定…" substring-matched 設定 and
  beat exact "Preferences"; account dialog dead-end. Same
  mis-press in maps-search after typing 京都.
- Preferences absent from menu: Logs menu has no
  Preferences item (new window/shortcuts/help/about only);
  Snapshot snapshot had only close (kept=3, no menu).
  GNOME Ctrl+, convention unused.
- App-noun lexicon false-visible: Scan スキャン button and
  Sysmon プロセス tab matched task nouns, so generic menu
  never opened.
- First-run welcome dialog: Contacts ようこそ setup
  (ローカルのアドレス帳 / 完了) blocks the target; no
  onboarding-completion shape.
- Search duplicates: Kyoto suggestions include 4 identical
  京都 buttons; live candidate resolution refused ambiguity
  and burned the error budget. Focused candidate was the
  transliteration Kyōto, not query-matching.
- Terminal paste: wl-copy timed out (forked daemon inherits
  captured pipes, subprocess waits for EOF).

## Shape generalisation (post-B) + set C

Implemented, no app-specific hacks: menu-item ranking
(exact > substring, account/login/about penalised);
generic-label filter for visible-target check (app nouns
スキャン/プロセス/地図… no longer count); preferences
Ctrl+, shortcut rule (rule-only key, after menu exploration
or when no menu observable); welcome-setup completion
(local/default option then 完了/Done); search focused
candidate (transliteration) preference; list-like identical
duplicates (>=3 same kind+label, non-destructive) resolve
in tree order, pairs still refuse; wl-copy output discarded
so daemon pipe inheritance cannot hang paste. Lexicon
extended with generic nouns (looping/cursor/chart/list/
zoom/font/...). 633 tests + preflight OK.

## Set C result: 1/8 (2026-12-17 12:44-12:53 JST)

Frozen `eval/unknown_c_tasks.py` SHA-256 6611c7fd...,
zip a45015d0... SHA verified local/7820/dynabook, 637 tests
+ preflight OK, 3B CPU. First pass crashed at fonts reset
(`printf '' | wl-copy` pipe-inheritance hang in runner
`sh()`); runner-wiring fix only (DEVNULL + timeout as
CompletedProcess, definitions unchanged), remaining 4 tasks
continued, EXIT2:0. llama stopped, gsettings restored
(active-chart rings, looping/show-cursor/screen-reader
false, boxes icon-view), toolkit-accessibility false.

| task | ok | dec | rule | tag |
|---|---|---:|---:|---|
| baobab-treemap-chart | ✗ | 16 | 2 | L1 |
| showtime-looping-on | ✗ | 9 | 4 | L1 |
| yelp-show-cursor | ✗ | 7 | 4 | L2 |
| boxes-list-view | ✓ | 5 | 1 | ok |
| fonts-copy-dejavu | ✗ | 5 | 0 | L1 |
| orca-screen-reader-on | ✗ | 3 | 1 | L1 |
| impress-title-save | ✗ | 11 | 1 | L3 |
| ptyxis-run-echo-c | ✗ | 0 | 3 | L4 |

56 decodes, rule steps 16. Boxes is the first unknown-app
pass, and it was model-driven (view toggle pressed by the
model, already-satisfied rule verified). Honest reading:
A 0/8 -> B 0/8 -> C 1/8; rule coverage grows but unknown
apps are still mostly not usable.

Post-C shapes for next iteration (not yet implemented):
preferences-shortcut history guard missed "key ctrl+, @rev"
format and fired twice; terminal paste refused on
application/x-zerosize clipboard (empty wl-copy from fonts
reset) instead of treating it as empty; fonts search field
set loop with no candidate/copy step; Orca snapshot had no
usable controls (ctrl+, then model key loop); Impress title
set but save-as path not completed.

## Shape generalisation (post-C) + set D result: 1/8

Implemented, no app-specific hacks: history lines strip
`@rev N` as well as `@N` and the preferences-shortcut guard
matches by prefix (ctrl+, fired twice in C); clipboard
`application/x-zerosize` (empty wl-copy) reads as empty
instead of non-text refusal; search-copy step (candidate
pressed / exact label visible after typing -> copy button
or ctrl+c once, then wait); empty-snapshot wait (zero usable
controls after something was tried -> wait 1500 once);
save-as shape (named save path + dialog name field -> set
basename -> Save; content set + no dialog -> ctrl+s once).
Trajectory step events now carry `rule` (rule name or null)
so decodes can be classified; `eval/classify_decodes.py`
splits model decodes into actuator (execution error:
grab_focus/candidate/refused/ambiguous/timeout/clipboard)
vs policy (applied/gate-rejected choice that did not close
the task) vs terminal (done/fail), rule steps apart.
646 tests + preflight OK (dynabook too).

Set D frozen `eval/unknown_d_tasks.py` SHA-256 5e6f094b...,
zip 61d241e5... SHA verified local/7820/dynabook, run
2026-12-17 ~13:03-13:10 JST, 3B CPU `-ngl 0 -t 8`, EXIT:0,
llama stopped, gsettings restored (first-run true,
image-dir-uri '', disable-printing false,
toolkit-accessibility false), 7820 lock removed, gemini
folders untouched, ssh `-n` throughout.

| task | ok | dec | rule | tag |
|---|---|---:|---:|---|
| connections-first-run | ✓ | 0 | 1 | ok (already-satisfied) |
| disks-image-folder | ✗ | 6 | 3 | L2 |
| rygel-sharing-on | ✗ | 3 | 1 | L2 |
| decibels-copy-name | ✗ | 5 | 2 | L4 |
| mediawriter-workstation | ✗ | 5 | 1 | L1 |
| malcontent-web-off (printing) | ✗ | 17 | 2 | L1 |
| tour-finish (copy heading) | ✗ | 9 | 0 | L1 |
| ptyxis-run-echo-d | ✗ | 9 | 2 | L3 |

54 decodes, rule steps 12. Caveat: the sole pass is weak --
Connections flips first-run to false on launch, so
already-satisfied fired with no operation; count D as
1/8 nominal, 0/8 operated. A 0/8 -> B 0/8 -> C 1/8 ->
D 1/8 (nominal): unknown apps are still mostly not usable.

Decode classification (D, trajectory `rule` field):
actuator 16 / policy 37 / terminal 1, rule steps 12.
Per task actuator/policy: decibels 4/1, tour 2/7,
ptyxis 4/5, mediawriter 3/2, disks 0/6, malcontent 3/13
(+1 terminal), rygel 0/3, connections 0/0. Reading: about
70% of decodes are policy (wrong/looping choices on a
readable snapshot), 30% actuator (stale-rev/grab_focus/
clipboard execution). Retrospective C (old trajectory has
no rule field, so rule steps count as policy -- upper
bound): actuator 17 / policy 51 / terminal 4. Same shape:
policy dominates; a bigger/better operator or decomposition
helps more than actuator work alone, but actuator errors
(stale rev after menu toggle, terminal paste) still kill
otherwise-close tasks (decibels, ptyxis-d: terminal rule
fired twice, file never appeared -- zerosize fix was not
sufficient).

Next shapes (post-D, re-measure on set E): stale-rev
rebase for menu-toggle batches, terminal paste failure
diagnosis (probe clipboard types live), preferences
dialogs that are not Ctrl+, (rygel/disks kept=2-8, target
pruned), copy-heading shape without search field.

## Intelligence-gap test: set D with 7B operator (2026-12-17 13:10-13:16 JST)

Question: policy failures were ~70% of D decodes -- is that
a model-size gap?  Same D definitions, same code (staged
aios-unknown-d-src), same dynabook, only the operator
changed: Qwen2.5-7B-Instruct Q4_K_M (split GGUF transferred
7820 -> dynabook over LAN, SHA-256 verified both shards),
llama-server `-ngl 0 -t 8 -c 8192`, CPU decode ~6-10 tok/s
(3B: ~22).  16GB RAM held 7B + GNOME fine.

Result: **1/8 nominal, 0/8 operated -- identical to 3B.**
59 decodes (3B: 54), rule steps 16 (3B: 12), wall 6.5min,
model time ~170s total.  Decode classification: actuator
25 / policy 34 / terminal 0 (3B: 16/37/1).  7B reached the
Disks preferences dialog and set/sel the folder (3B never
did) but then looped act b1; Malcontent took fewer decodes
(9 vs 17); Decibels got worse (15 dec, menu loop, stale
chk c4); MediaWriter window never registered (kept=0).
Reading: policy failure on unknown apps is NOT a simple
intelligence gap -- a 7B operator makes more ambitious
batches and hits actuator/stale-rev errors more, without
closing any task.  Missing shapes + actuator semantics
dominate; decomposition/advisor or shape coverage is the
lever, not operator size within 16GB CPU.

## Shape generalisation (post-D) + set E result: 2/8

Implemented, no app-specific hacks:
- Terminal paste chord: probe on Ptyxis proved ctrl+v
  inserts nothing (literal-next), ctrl+shift+v pastes.
  WlClipboardPaste gains paste_chord/select_all overrides;
  terminal set uses ctrl+shift+v without ctrl+a.
  ctrl+shift+c/v added to KEYS (live/rule only).
- Targetless rev rebind: wait/key/done/fail planned at a
  stale rev rebind to the current snapshot in validate()
  (no fingerprint to protect); targeted actions still
  mismatch.  D burned decodes on `wait @9 vs snapshot @10`.
- Copy-visible-label native driver: `clipboard-set:<b64>`
  native spec (rule-only, wl-copy executor).  Rule fires
  only when a needle (quoted/proper/hyphen token or welcome
  heading) is in a visible label; copied text is that
  label's full text, never invented from the task.
  Labelled native, not GUI success.
- Label-after-control adoption in atspi._prune_siblings +
  live candidate mirror (switch rows with text after the
  control; Rygel shape).
- 659 tests + preflight OK (dynabook too).

Set E frozen `eval/unknown_e_tasks.py` SHA-256 77756c04...
(IBus Preferences x2, Color Profile Viewer, Tecla,
LibreOffice StartCenter, Disk Image Writer, Emoji Choice,
Ptyxis-e; remaining unknown GUI surface on this machine
is thin), zip de2b72dc... SHA verified local/7820/dynabook,
run 2026-12-17 13:23-13:27 JST, 3B CPU `-ngl 0 -t 8`,
EXIT:0, llama stopped, gsettings restored (show-im-name
false, show-icon-on-systray true, toolkit-accessibility
false), 7820 lock removed, gemini folders untouched,
ssh `-n` throughout.

| task | ok | dec | rule | tag |
|---|---|---:|---:|---|
| ibus-show-im-name-on | ✗ | 10 | 0 | L3 |
| ibus-systray-icon-off | ✗ | 7 | 2 | L3 |
| colorprofile-copy-name | ✗ | 5 | 1 | L1 (kept=0, app never registered) |
| tecla-copy-layout | ✗ | 3 | 0 | L3 (kept=4) |
| startcenter-copy-writer | ✗ | 6 | 1 | L1 |
| diskimage-copy-name | ✓ | 0 | 2 | ok (native clipboard-set) |
| emoji-copy-star | ✗ | 1 | 4 | L1 (menu-item loop) |
| ptyxis-run-echo-e | ✓ | 0 | 2 | ok (terminal chord fix) |

32 decodes, rule steps 12.  Classification: actuator 9 /
policy 23 / terminal 0.  A 0/8 -> B 0/8 -> C 1/8 ->
D 1/8 nominal -> E 2/8.  Both E passes are rule/native
decode-0; unknown apps are still mostly not usable, but
the terminal shape is now closed and copy-visible works
when the label is actually in the tree.

Post-D fix check on D subset (regression, NOT an unknown
score): decibels-copy-name PASS rule-only (clipboard-set
tone-d.wav), ptyxis-run-echo-d PASS rule-only, tour-finish
still fail (heading not in tree), rygel-sharing-on still
fail (label-after adoption did not surface the switch).

## Shape generalisation (post-E) + set F + setup-pack value

Implemented, no app-specific hacks:
- Toggle-noun rule: turn on/off a single visible switch whose
  label matches specific task nouns (IBus shape); lexicon
  app-surface nouns (writer->文書, layout, profile, tray,
  input method, emoji, certificate, color, users, wellbeing);
  copy-visible needles expand through the lexicon; menu-item
  loop guard covers chk form too.
- Setup-pack consumption (was design-only): `match_rule(packs=)`,
  agent `packs=` param, runner `AIOS_PACKS=<dir>` loads and
  validates packs; pack NativeSettings join the generic
  settings-toggle registry after built-ins, longest matching
  intent term wins. Allowlist family expanded to break-reminder
  booleans + shell always-show-log-out (pack cannot widen it;
  validate_pack still bounds).
- Probe: `eval/probe_unknown_f.py` walks gsettings on the
  machine, emits declarative pack (19 native settings probed
  on dynabook) with intent terms derived from key names +
  schema context ("fade screen for movement", "notify for eye").

Set F frozen `eval/unknown_f_tasks.py` SHA-256 72f23b25...
(Wellbeing eyesight/movement, System log-out, Zenity entry,
gcm-picker, gcr-viewer, btop, Users; names/key-names only).
First pass 0/8 both conditions was a runner-wiring bug:
wellbeing/system/users windows classify as "settings", and
inter-task cleanup killed the target gnome-control-center
window as contamination (snapshot empty). Fixed generally
(same-process app keys are target aliases in cleanup +
only-target check; definitions unchanged), probe intent
context terms added, then both conditions rerun.

## Set F result: no-pack 0/8, with-pack 3/8 (2026-12-17)

Dynabook, zip 0e789fe0... SHA verified local/7820/dynabook,
definitions hash unchanged, 664 tests + preflight OK, 3B CPU
`-ngl 0 -t 8`, EXIT:0/EXIT2:0, llama stopped, gsettings
restored to pre-run values, 7820 lock removed, gemini folders
untouched, ssh `-n` throughout.

| task | no-pack dec/rule | with-pack dec/rule |
|---|---|---|
| wellbeing-eyesight-notify-on | ✗ 18/1 L4 | ✓ 0/2 native |
| wellbeing-movement-fade-screen-off | ✗ 6/2 L3 | ✓ 0/2 native |
| system-always-show-log-out-on | ✗ 14/4 L1 | ✓ 0/2 native |
| zenity-entry-unknown-f | ✗ 9/0 L3 | ✗ 9/0 L3 |
| gcmpicker-copy-color | ✗ 16/1 L3 | ✗ 16/1 L3 |
| gcrviewer-copy-cert | ✗ 15/0 L3 | ✗ 15/0 L3 |
| btop-copy-cpu | ✗ 3/1 L1 | ✗ 3/1 L1 |
| users-copy-username | ✗ 6/2 L3 | ✗ 6/2 L3 |

Pack value measured: +3/8, exactly the gsettings-backed
tasks, decode 0 via native driver; zero effect on the other
five (identical decodes -- pack has no mapping for them, as
designed). This is the setup-only thesis in miniature:
probe-generated declarative data converts unknown Settings
surfaces from model flailing (38 decodes, 0/3) to deterministic
native steps, without any per-app code. It does not make
unknown non-settings apps usable: A 0/8 -> B 0/8 -> C 1/8 ->
D 1/8 nominal -> E 2/8 -> F 0/8 no-pack / 3/8 with-pack.
Next shapes: dialog entry form (Zenity txt+OK not closed by
model), copy-from-picker/viewer surfaces, terminal-monitor
observation (btop text absent from tree).

## Shape generalisation (post-F) + set G result: no-pack 5/8, with-pack 8/8

Implemented, no app-specific hacks:
- Dialog-entry rule: quoted literal + stated press-button +
  exactly one editable non-terminal txt + exact-label button
  -> set+act once (Zenity shape; declines labelled web-form
  fields and Submit/送信, which cdp/form-submit own; runs
  before confirm-dialog so OK is not pressed empty).
- Picker/viewer copy: copy-visible needles now include the
  named token ("copy the name akua", "copy X to the
  clipboard") and the noun in "copy the color/certificate
  name" via the lexicon; candidate text may come from a txt
  VALUE (hex colour, cert CN), not only its label.
- Terminal-monitor copy: copy named token + synthesised
  terminal surface present -> clipboard-set native spec.
  Weaker grounding than copy-visible (monitor presence, not
  a text readback; monitor text is not in the AT-SPI tree),
  labelled native, not GUI success.

Set G frozen `eval/unknown_g_tasks.py` SHA-256 a640d195...
(same surfaces as F, new literals/keys: wellbeing
play-sound/countdown/lock-screen, zenity unknown-g,
gcm-picker, gcr-viewer unknown-g-cert, btop mem, users
akua -- measures post-F shapes, NOT a fresh unknown score),
zip dd7aba6b... SHA verified local/7820/dynabook,
definitions hash unchanged on dynabook, 675 tests +
preflight OK, 3B CPU `-ngl 0 -t 8`, EXIT:0/EXIT2:0,
llama stopped, gsettings restored to pre-run values
(play-sound true, countdown false, lock-screen false),
7820 lock removed, gemini folders untouched, ssh `-n`
throughout.

| task | no-pack dec/rule | with-pack dec/rule |
|---|---|---|
| wellbeing-eyesight-play-sound-on | ✗ 5/0 L4 | ✓ 0/2 native |
| wellbeing-movement-countdown-off | ✗ 6/2 L3 | ✓ 0/2 native |
| wellbeing-eyesight-lock-screen-on | ✗ 5/0 L4 | ✓ 0/2 native |
| zenity-entry-unknown-g | ✓ 1/1 dialog-entry | ✓ 1/1 |
| gcmpicker-copy-color-g | ✓ 0/2 copy-visible | ✓ 0/2 |
| gcrviewer-copy-cert-g | ✓ 0/2 copy-visible | ✓ 0/2 |
| btop-copy-mem | ✓ 0/3 terminal-monitor-copy | ✓ 0/3 |
| users-copy-username-g | ✓ 0/2 copy-visible | ✓ 0/2 |

Reading: post-F shapes closed all five non-settings F
failures in both conditions (F: 0/5 on those surfaces;
G: 5/5, 1 decode total). Pack value again exactly +3/8,
the gsettings-backed tasks, decode 0 via native driver;
zero effect on the other five. Series: A 0/8 -> B 0/8 ->
C 1/8 -> D 1/8 nominal -> E 2/8 -> F 0/8 / 3/8 pack ->
G 5/8 / 8/8 pack (G surfaces are F surfaces with new
literals, so G is shape-coverage evidence, not unknown-app
autonomy; passes are rule/native, decode ~0). Next honest
test is a fresh unknown set H on surfaces never tuned, or
compound multi-step unknown tasks.

## Set H (brand-new surfaces): no-pack 2/8, with-pack 2/8

Frozen `eval/unknown_h_tasks.py` SHA-256 2422d1bd...
(Settings sound/search/privacy/multitasking/about panels,
Zenity list/question, GNOME Extensions -- none tuned in
A-G/Tier1-3; chosen from .desktop + gsettings key names
only, no UI inspection, no rule additions), zip 4f5bc504...
SHA verified local/7820/dynabook, 679 tests + preflight OK,
3B CPU `-ngl 0 -t 8`, EXIT:0/EXIT2:0, llama stopped,
7820 lock removed, gemini folders untouched, ssh `-n`.
gsettings restored (edge-tiling left true by a late toggle
after scoring, manually reset false).

| task | no-pack dec/rule | with-pack dec/rule |
|---|---|---|
| sound-input-feedback-on | ✗ 8/3 L4 | ✓ 0/2 native |
| search-external-off | ✓ 3/1 model act | ✗ 5/2 L3 |
| privacy-screen-lock-off | ✗ 3/3 L4 | ✗ 7/3 L4 |
| multitasking-edge-tiling-on | ✗ 8/3 L4 | ✗ 10/3 L4 |
| zenity-list-beta | ✗ 9/1 L3 | ✗ 9/1 L3 |
| zenity-question-yes | ✗ 8/0 L3 | ✗ 8/0 L3 |
| extensions-copy-name | ✗ 5/1 L1 | ✗ 5/1 L1 |
| about-copy-fedora | ✓ 1/2 copy-visible | ✓ 1/2 |

Reading: first truly fresh set since E. No-pack 2/8
(search model-driven, about copy-visible rule). Pack
again converted its one allowlisted gsettings task to
decode-0 native (+1), but search flipped pass->fail on
model variance, net pack value 0/8 on this set. Fresh
unknown surfaces are still mostly not usable: Settings
subpage rows grab_focus-refused (privacy/multitasking),
Zenity list/question shapes not closed by model or rules,
Extensions snapshot empty-ish. Series: A 0/8 -> B 0/8 ->
C 1/8 -> D 1/8 nominal -> E 2/8 -> F 0/8 / 3/8 pack ->
G 5/8 / 8/8 pack (F surfaces) -> H 2/8 / 2/8 pack
(fresh surfaces). Next shapes: dialog list-select and
question-confirm rules, Settings subpage-row activation.

## Set I (post-H shapes, fresh surfaces): no-pack 3/8, with-pack 6/8

Post-H implemented, no app-specific hacks: dialog
list-select rule (choose X in the list -> act item, then
act named OK; batch contract allows one trailing act),
question-confirm rule (press Yes/No/OK + dialog wording,
en/ja synonyms, sole-button info dialogs included),
settings subpage family allowlist expansion (screensaver
lock-enabled/idle-activation, mutter edge-tiling/
dynamic-workspaces, search-providers disable-external,
keyboard repeat -- bool only, pack-probeable, intent
mapping stays pack data). 686 tests + preflight OK.

Frozen `eval/unknown_i_tasks.py` SHA-256 9d370f29...
(keyboard repeat, mouse left-handed, notifications
lock-screen, multitasking dynamic-workspaces, zenity
list gamma / question No / info OK, seahorse copy),
zip 42bc6cf1... SHA verified local/7820/dynabook,
definitions hash unchanged on dynabook, 3B CPU
`-ngl 0 -t 8`, ssh `-n`, llama stopped, gsettings
restored to pre-run, toolkit-accessibility false,
7820 lock removed, gemini folders untouched.

| task | no-pack dec/rule | with-pack dec/rule |
|---|---|---|
| keyboard-repeat-off | ✗ 14/3 L4 | ✓ 0/2 native |
| mouse-left-handed-on | ✗ 0/4 L4 | ✓ 0/2 native |
| notifications-lock-screen-off | ✗ 5/2 L3 | ✗ 5/2 L3 |
| multitasking-dynamic-workspaces-off | ✗ 5/3 L4 | ✓ 0/2 native |
| zenity-list-gamma | ✓ 1/2 list-select | ✓ 1/2 |
| zenity-question-no | ✓ 1/2 question-confirm | ✓ 1/2 |
| zenity-info-ok | ✓ 1/2 question-confirm | ✓ 1/2 |
| seahorse-copy-passwords | ✗ app not installed | ✗ app not installed |

Caveats: seahorse is not installed on dynabook
(FileNotFoundError at launch, EXIT:1 both conditions;
counted fail, 7 tasks scored + 1 missing-app).
Notifications failed both: show-in-lock-screen is in
the built-in registry with intent "notifications on the
lock screen", task phrasing "show in lock screen for
notifications" matched neither built-in nor pack (probe
excludes built-in keys) -- intent-term coverage gap.
Reading: post-H dialog shapes closed 3/3 in both
conditions (H: 0/2 on list/question); pack value +3/8
again exactly the probed gsettings subpage tasks,
decode 0 native. Series: A 0/8 -> B 0/8 -> C 1/8 ->
D 1/8 nominal -> E 2/8 -> F 0/8 / 3/8 pack ->
G 5/8 / 8/8 pack (F surfaces) -> H 2/8 / 2/8 pack
(fresh) -> I 3/8 / 6/8 pack (fresh, 1 missing app).

## Hierarchy anchor + diff-first + set J (fresh): no-pack 4/8, with-pack 5/8

Implemented per ORACLE-CEILING.md design (presentation only,
same nodes/ids/grammar): actionable lines carry a compact
`@pane>group` hierarchy anchor (nearest labelled win/grp
ancestors, max 2 levels, 12 chars/level, whitespace folded)
when the label is duplicated, empty, or nested under a
labelled group; omitted when the only labelled ancestor is
the focused window and the label is unique, and the window
title is not repeated when a group already identifies the
pane (first cut cost +18% tokens on the AT-SPI fixture,
refined cut stays inside the 160-token budget).  Diff
presentation is diff-first: `!changed:` header, added (`+`)
before changed (`~`) lines with anchors, removed ids on one
`-` line, `!focus:` line always; stateless prompts and
append-only keyframes lead with that header before `!full:`
tree (`diff_first` run_task flag, default on, off restores
the old presentation for A/B).  System prompt explains the
anchor/changed/focus lines.  11 new tests
(tests/test_anchor_diff_first.py), preflight
anchor+diff-first check, 702 tests + preflight OK locally
and on dynabook.

Set I note: I ran before this change landed (3/8 no-pack,
6/8 with-pack, section above), so I is the pre-anchor fresh
baseline; J is the first fresh set with anchor+diff-first.
No A/B on identical surfaces was run -- J vs I is not a
controlled presentation comparison.

Frozen `eval/unknown_j_tasks.py` SHA-256 5f8f8a5b...
(clock-show-seconds, hot-corners, touchpad
disable-while-typing, event-sounds, visual-bell, zenity
checklist/scale/calendar -- none tuned in A-I/Tier1-3;
chosen from .desktop + gsettings key names only, frozen
before the I results were read), zip f48a18a6... SHA
verified local/7820/dynabook, definitions hash unchanged
on dynabook, 3B CPU `-ngl 0 -t 8`, EXIT:0/EXIT2:0, llama
stopped, gsettings restored to pre-run values,
toolkit-accessibility false, 7820 lock removed, gemini
folders untouched, ssh `-n` throughout.

| task | no-pack dec/rule | with-pack dec/rule |
|---|---|---|
| datetime-clock-seconds-on | ✓ 0/2 native | ✓ 0/2 native |
| multitasking-hot-corners-off | ✗ 6/3 L4 grab_focus | ✗ 6/3 L4 |
| touchpad-disable-while-typing-off | ✓ 0/2 native | ✓ 0/2 native |
| sound-event-sounds-off | ✓ 0/2 native | ✓ 0/2 native |
| accessibility-visual-bell-on | ✗ 10/5 L3 | ✓ 0/2 native |
| zenity-checklist-beta | ✗ 11/0 L3 | ✗ 11/0 L3 |
| zenity-scale-70 | ✗ 8/1 L3 | ✗ 8/1 L3 |
| zenity-calendar-ok | ✓ 1/1 question-confirm | ✓ 1/1 |

Reading: fresh-set score continues up (H 2/8 -> I 3/8 ->
J 4/8 no-pack; pack 2/8 -> 6/8 -> 5/8, J pack value +1
exactly the probed visual-bell key).  Three J settings
tasks already pass no-pack via built-in native registry.
The two new Zenity shapes (checklist, scale) failed L3 in
both conditions with identical decodes -- anchor/diff-first
did not close them; the model fail-loops instead of
operating the chk/scr controls, so the next shapes are
dialog checklist-select and scale-set rules, not more
presentation.  Hot-corners is an intent-coverage gap like
I notifications (allowlisted key, no intent term matched,
GUI row grab_focus-refused).  Series: A 0/8 -> B 0/8 ->
C 1/8 -> D 1/8 nominal -> E 2/8 -> F 0/8 / 3/8 pack ->
G 5/8 / 8/8 pack (F surfaces) -> H 2/8 / 2/8 pack ->
I 3/8 / 6/8 pack -> J 4/8 / 5/8 pack (fresh,
anchor+diff-first).

## Set K (post-J checklist/scale shapes, fresh): no-pack 3/8, with-pack 5/8

Implemented post-J shapes, no app-specific hacks:
dialog-checklist rule ("Check X in the list and press OK" ->
chk-on exact-label item + trailing confirm act in one batch;
already-checked confirms only; ambiguous item declines) and
dialog-scale rule ("Set the scale to N and press OK" -> sole
scr node absolute scr =<n> + trailing confirm; out-of-range
declines).  5 new tests in tests/test_unknown_shapes.py,
711 tests + preflight OK locally and on dynabook.

Frozen `eval/unknown_k_tasks.py` SHA-256 ab4de98d...
(checklist delta, scale 35 -- J shapes, new literals;
wellbeing eyesight notify-upcoming / movement notify-overdue,
screensaver idle-activation, zenity color-selection / forms /
file-selection -- fresh surfaces never tuned in A-J/Tier1-3;
chosen from .desktop + gsettings key names only), runner
`eval/run_unknown_k.py`.  Run 2026-12-17 afternoon JST on
dynabook, zip c4227135... SHA verified local/7820/dynabook,
definitions hash unchanged on dynabook, 3B CPU `-ngl 0 -t 8`,
EXIT:0/EXIT2:0, probe_unknown_f pack for with-pack, llama
stopped, toolkit-accessibility false, gsettings restored to
pre-run values, 7820 lock removed, gemini folders untouched,
ssh `-n` throughout.  Raw logs on dynabook:
`~/aios-unknown-k-results.jsonl`, `-pack-results.jsonl`,
trajectory/stderr/run logs.

| task | no-pack dec/rule | with-pack dec/rule |
|---|---|---|
| zenity-checklist-delta | ✗ 11/0 L3 | ✗ 11/0 L3 |
| zenity-scale-35 | ✓ 1/1 dialog-scale | ✓ 1/1 |
| wellbeing-eyesight-notify-upcoming-on | ✗ 5/0 L4 | ✓ 0/2 native |
| wellbeing-movement-notify-overdue-on | ✗ 5/0 L4 | ✓ 0/2 native |
| privacy-idle-activation-off | ✗ 0/3 L4 | ✗ 0/3 L4 |
| zenity-color-ok | ✓ 2/1 | ✓ 2/1 |
| zenity-forms-entry | ✓ 1/2 dialog-entry | ✓ 1/2 |
| zenity-file-ok | ✗ 9/0 L1 | ✗ 9/0 L1 |

Reading: dialog-scale closed the J scale shape (1 decode);
dialog-checklist did NOT fire in either condition (11 decodes,
model fail-loop -- checklist item is not an exact-label chk
node in the real Zenity tree, shape still open).  Fresh
zenity color/forms passed both conditions; file-selection
snapshot was empty (kept=0, L1).  Pack value +2/8 exactly
the probed wellbeing gsettings tasks, decode 0 native;
privacy idle-activation failed both (settings-subpage
grab_focus refused, no pack/native intent matched -- same
intent-coverage family as I notifications / J hot-corners).
Series: A 0/8 -> B 0/8 -> C 1/8 -> D 1/8 nominal ->
E 2/8 -> F 0/8 / 3/8 pack -> G 5/8 / 8/8 pack (F surfaces)
-> H 2/8 / 2/8 pack -> I 3/8 / 6/8 pack ->
J 4/8 / 5/8 pack -> K 3/8 / 5/8 pack (fresh).
Next shapes: checklist item observation (table-cell chk),
file-chooser snapshot registration, screensaver intent terms.

## Set L (post-K shapes, fresh): no-pack 4/8, with-pack 4/8

Post-K implemented, no app-specific hacks: checklist
observation (CHECKABLE table-cell -> chk via shared
`kind_for`, checklist row merge in convert + candidate
adoption mirror), file-chooser registration (portal dialog
apps always descend past the provider app filter; convert
keeps portal dialog windows), screensaver intent terms
(idle-activation / lock-enabled in built-in native registry).
715 tests + preflight OK locally and on dynabook.

Frozen `eval/unknown_l_tasks.py` SHA-256 2ee752b3...
(checklist epsilon, file-pick-l, idle-activation on --
post-K shapes, new literals; password / warning / error /
text-info / file-save dialogs -- fresh surfaces), runner
`eval/run_unknown_l.py`.  Run 2026-12-17 afternoon JST on
dynabook, zip b05f66e5... SHA verified local/7820/dynabook,
definitions hash unchanged on dynabook, 3B CPU `-ngl 0 -t 8`,
EXIT:0/EXIT2:0, probe_unknown_f pack for with-pack, llama
stopped, toolkit-accessibility false, gsettings restored
(idle-activation true = pre-run), 7820 lock removed, gemini
folders untouched, ssh `-n` throughout.  Raw logs on
dynabook: `~/aios-unknown-l-results.jsonl`,
`-pack-results.jsonl`, trajectory/stderr/run logs.

| task | no-pack dec/rule | with-pack dec/rule |
|---|---|---|
| zenity-checklist-epsilon | ✗ 11/0 L3 | ✗ 11/0 L3 |
| zenity-file-pick-l | ✗ 9/0 L1 | ✗ 9/0 L1 |
| privacy-idle-activation-on | ✓ 0/2 native | ✓ 0/2 native |
| zenity-password-entry | ✗ 3/0 L3 | ✗ 3/0 L3 |
| zenity-warning-ok | ✓ 1/2 question-confirm | ✓ 1/2 |
| zenity-error-ok | ✓ 1/2 question-confirm | ✓ 1/2 |
| zenity-text-info-ok | ✓ 1/1 question-confirm | ✓ 1/1 |
| zenity-file-save-l | ✗ 9/0 L1 | ✗ 9/0 L1 |

Reading: screensaver intent closed (native, decode 0, both
conditions; pack value 0 on this set).  Checklist still
open: real Zenity tree exposes no toggle cell at all --
item is btn "epsilon" inside grp "epsilon", and the rule's
act+act batch was illegal, so it declined.  Post-L fix
(two-step btn checklist, list-select shape) implemented +
716 tests, unverified on hardware; retest on set M, L not
rerun.  File-chooser still L1: snapshot empty; live probe
shows xdg-desktop-portal-gtk registered with 0 AT-SPI
children while the dialog is open, so the chooser itself
does not register (portal accessibility, not filtering).
Password dialog observed (sole secret txt + OK) but no
rule fires on secret fields.  Series: A 0/8 -> B 0/8 ->
C 1/8 -> D 1/8 nominal -> E 2/8 -> F 0/8 / 3/8 pack ->
G 5/8 / 8/8 pack (F surfaces) -> H 2/8 / 2/8 pack ->
I 3/8 / 6/8 pack -> J 4/8 / 5/8 pack -> K 3/8 / 5/8 pack
-> L 4/8 / 4/8 pack (fresh).  Next shapes: btn checklist
retest, portal file-chooser registration (portal restart /
GTK_A11Y), password-entry rule.

## Set M (post-L shapes, fresh): no-pack 3/8, with-pack 2/8

Post-L implemented, no app-specific hacks: checklist btn
item two-step, password-entry rule (task names password
field + quoted literal + sole secret txt + named confirm;
literal never in hit reason), portal probe
`eval/probe_portal.py`.  723 tests + preflight OK locally
and on dynabook.

Frozen `eval/unknown_m_tasks.py` SHA-256 0e828a6d...
(checklist zeta, password unknown-m, file-pick-m -- post-L
shapes, new literals; touchpad tap-and-drag, power
idle-dim, interface locate-pointer, zenity progress
cancel, directory selection -- fresh surfaces), runner
`eval/run_unknown_m.py`.  Run 2026-12-17 afternoon JST on
dynabook, zip 2e4738ab... SHA verified local/7820/dynabook,
definitions hash unchanged on dynabook, 3B CPU
`-ngl 0 -t 8`, EXIT:0/EXIT2:0, probe_unknown_f pack for
with-pack, llama stopped, toolkit-accessibility false,
gsettings restored to pre-run values, 7820 lock removed,
gemini folders untouched, ssh `-n` throughout, orchestra
files untouched.  Raw logs on dynabook:
`~/aios-unknown-m-results.jsonl`, `-pack-results.jsonl`,
trajectory/stderr/run logs, `~/aios-unknown-m-probe.log`.
(One aborted attempt before scoring: llama-server failed
to start on a model-path glob typo, 2 tasks recorded
model-unavailable, runner killed EXIT:143 and the set
rerun from scratch with health check -- not counted.)

Portal probe (`--restart-portal`, before scoring): all
four variants (default / GTK_A11Y=1 / GTK_USE_PORTAL=0 /
portal-restart with toolkit-accessibility=true) show
xdg-desktop-portal-gtk registered with 0 AT-SPI children
and no windows; the chooser itself never registers, and
no zenity app appears either.  Portal file-chooser
observation is blocked at the portal/toolkit layer, not
by filtering or env flags.

| task | no-pack dec/rule | with-pack dec/rule |
|---|---|---|
| zenity-checklist-zeta | ✗ 7/2 L3 | ✗ 7/2 L3 |
| zenity-password-unknown-m | ✓ 1/1 password-entry | ✓ 1/1 |
| zenity-file-pick-m | ✗ 9/0 L1 | ✗ 9/0 L1 |
| touchpad-tap-and-drag-on | ✗ 0/4 L4 | ✗ 0/4 L4 |
| power-idle-dim-on | ✗ 11/4 L4 | ✗ 13/4 L4 |
| zenity-progress-cancel | ✓ 8/1 | ✗ 4/0 L3 |
| zenity-directory-pick-m | ✗ 9/0 L1 | ✗ 9/0 L1 |
| interface-locate-pointer-on | ✓ 0/2 native | ✓ 0/2 native |

Reading: password-entry closed the L password shape (both
conditions, 1 decode).  Checklist btn two-step fired
(dialog-checklist x2, act item + act OK) but the backend
file never contained zeta -- the btn act does not toggle
the row (or toggles then OK confirms empty selection);
shape still open, next probe is what the btn act actually
does to row state (selection vs toggle, space key).
File/directory pick L1 both, consistent with portal probe.
Touchpad/power settings L4 both (menu-item loop /
search-field set loop; neither key is in the pack
allowlist, so pack value 0 here; locate-pointer already
built-in native).  Progress-cancel flipped pass->fail on
model variance (no-pack pass is weak: act + waits let the
30s sleep finish and write done; pack act then fail-loop),
net pack -1/8 on this set.  Series: A 0/8 -> B 0/8 ->
C 1/8 -> D 1/8 nominal -> E 2/8 -> F 0/8 / 3/8 pack ->
G 5/8 / 8/8 pack (F surfaces) -> H 2/8 / 2/8 pack ->
I 3/8 / 6/8 pack -> J 4/8 / 5/8 pack -> K 3/8 / 5/8 pack
-> L 4/8 / 4/8 pack -> M 3/8 / 2/8 pack (fresh).
Next shapes: checklist row-state probe (space/selection),
portal chooser native bypass (file-direct / GtkFileChooser
non-portal launch), touchpad/power allowlist+intent or
settings-row activation.
