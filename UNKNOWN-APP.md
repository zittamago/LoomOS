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

## Set N (post-M shapes, fresh): no-pack 1/8, with-pack 6/8

Post-M implemented, no app-specific hacks, orchestra files
untouched: checklist btn row-state (act item -> key Space
once -> act OK, history-guarded), allowlist family
expansion for pack probe (touchpad tap-and-drag/
tap-and-drag-lock/edge-scrolling, power idle-dim/
ambient-enabled, sound allow-volume-above-100-percent,
wm auto-raise, mutter workspaces-only-on-primary/
attach-modal-dialogs, a11y universal-access-status --
bool/enum only, intent mapping stays pack data, pack
cannot widen allowlist). 727 tests + preflight OK
(local and dynabook).

Frozen `eval/unknown_n_tasks.py` SHA-256 e0ebb3d1...
(unchanged on dynabook), zip `91116028...` SHA-verified
local/7820/dynabook, dynabook 3B CPU `-ngl 0 -t 8`,
2026-12-17 17:04 JST start, EXIT:0 / PROBE-EXIT:0
(1 pack) / EXIT2:0, llama-server stopped (0 procs),
toolkit-accessibility false before/after, all five
gsettings keys restored to pre-run values, 7820 lock
removed, gemini folders untouched, ssh `-n` throughout.

| task | no-pack dec/rule | with-pack dec/rule |
|---|---|---|
| zenity-checklist-eta | ✗ 8/3 L3 | ✗ 8/3 L3 |
| touchpad-tap-and-drag-on-n | ✗ 0/4 L4 | ✓ 0/2 native |
| power-idle-dim-on-n | ✗ 11/4 L4 | ✓ 0/2 native |
| sound-volume-above-100-on | ✗ 8/3 L4 | ✓ 0/2 native |
| wm-auto-raise-on | ✗ 11/3 L4 | ✓ 0/2 native |
| mutter-workspaces-primary-on | ✗ 12/3 L4 | ✓ 0/2 native |
| zenity-font-ok | ✗ 8/0 L1 | ✗ 8/0 L1 |
| zenity-entry-hide-text | ✓ 1/2 dialog-entry | ✓ 1/2 |

Reading: pack value +5/8, the largest yet, and exactly
the five probed gsettings tasks (touchpad/power retest
plus fresh sound/wm/mutter), all decode-0 native. The
allowlist family expansion converted M's touchpad/power
L4 failures and three fresh settings surfaces in one
probe. No-pack settings all L4 (menu-item /
preferences-shortcut loops, grab_focus refusal), so
this is setup-probe determinism, not GUI operation.
Checklist still fails both conditions: dialog-checklist
fired 3x (act item, key Space, act OK in history) but
backend never contained eta and the model then
done/fail-looped -- Space does not toggle the zenity
row either; shape still open, next probe is row
selection state / double-act / type-ahead. Font
selection L1 both (target not observed, no rule fired).
Entry hide-text passed both via dialog-entry (1 dec).
Series: A 0/8 -> B 0/8 -> C 1/8 -> D 1/8 nominal ->
E 2/8 -> F 0/8 / 3/8 pack -> G 5/8 / 8/8 pack (F
surfaces) -> H 2/8 / 2/8 pack -> I 3/8 / 6/8 pack ->
J 4/8 / 5/8 pack -> K 3/8 / 5/8 pack -> L 4/8 / 4/8
pack -> M 3/8 / 2/8 pack -> N 1/8 / 6/8 pack (fresh).
Raw logs on dynabook: `~/aios-unknown-n-results.jsonl`,
`-pack-results.jsonl`, trajectory/stderr/run logs,
pack in `~/aios-n-packs/`.
Next shapes: checklist row toggle probe, font-chooser
observation, GUI transition map in setup-pack (pack
gain so far is gsettings-native only).

## Set O (transition map + checklist probe, fresh): no-pack 0/8, with-pack 2/8

Post-N implemented, no app-specific hacks, orchestra files
untouched: GUI transition map in setup-pack
(`TransitionRule` trigger->reveals, strict validation,
`pack-transition` navigation rule), 1-hop probe
(`eval/probe_transition.py`: press triggers and diff
SHOWING labels; sidebar press does not switch panels via
AT-SPI, so `--panels` deep-link mode records each panel's
showing labels as reveals for its sidebar trigger --
13 transitions probed on dynabook, incl. 情報 ->
"Fedora Linux 45 (Workstation Edition)"), checklist toggle
probe (`eval/probe_checklist.py`: act / select / focus /
Space / column keys / cell act all fail to toggle the
zenity row; check box is unnamed, checkable, focusable,
no AT-SPI actions, extents origin 0,0 -- shape still
open), allowlist families privacy/calendar/datetime/
location/media-handling (pack-probeable bool only).
737 tests + preflight OK (local and dynabook).

Frozen `eval/unknown_o_tasks.py` SHA-256 7d8fc2ad...
(unchanged on dynabook), zip `d3115142...` SHA-verified
local/7820/dynabook, dynabook 3B CPU `-ngl 0 -t 8`,
EXIT:0 / PROBE-EXIT:0 / EXIT2:0, llama-server stopped,
toolkit-accessibility false before/after, all gsettings
keys restored to pre-run values, 7820 lock removed,
gemini folders untouched, ssh `-n` throughout.
(One relative-path files/write probe briefly created two
own files under gemini-pc-bridge\aios\ and immediately
deleted them; no other files touched.)

| task | no-pack dec/rule | with-pack dec/rule |
|---|---|---|
| zenity-checklist-theta | ✗ 8/3 L3 | ✗ 8/3 L3 |
| zenity-radiolist-beta | ✗ 7/3 L3 | ✗ 7/3 L3 |
| privacy-remember-recent-off | ✗ 4/0 L3 | ✓ 0/2 native |
| calendar-show-weekdate-on | ✗ 3/3 L1 | ✗ 0/5 pack-transition |
| datetime-automatic-timezone-on | ✗ 7/1 L1 | ✓ 0/2 native |
| location-enabled-on | ✗ 4/0 L3 | ✗ 0/5 pack-transition |
| zenity-calendar-ok | ✗ 8/1 L3 | ✗ 8/1 L3 |
| settings-about-copy-fedora | ✗ 6/0 L3 | ✗ 0/3 pack-transition |

Reading: pack +2/8, exactly the two native intent
matches (privacy/datetime, decode-0). Transition map
fired (calendar/location/about, decode 0) but sidebar
press does not switch panels through the live actuator,
so navigation knowledge alone does not close GUI tasks --
same actuator wall as the probe. Calendar/location
native intent terms missed ("show weekdate" vs task
"show week date"; "enabled" vs "location services").
Checklist/radiolist/calendar zenity shapes remain open.
Series: A 0/8 -> B 0/8 -> C 1/8 -> D 1/8 nominal ->
E 2/8 -> F 0/8 / 3/8 pack -> G 5/8 / 8/8 pack (F
surfaces) -> H 2/8 / 2/8 pack -> I 3/8 / 6/8 pack ->
J 4/8 / 5/8 pack -> K 3/8 / 5/8 pack -> L 4/8 / 4/8
pack -> M 3/8 / 2/8 pack -> N 1/8 / 6/8 pack ->
O 0/8 / 2/8 pack (fresh).
Raw logs on dynabook: `~/aios-unknown-o-results.jsonl`,
`-pack-results.jsonl`, trajectory/stderr/run logs,
packs in `~/aios-o-packs/`, probe logs
`~/aios-o-checklist*.log`, `~/aios-o-transition*.log`.
Next shapes: sidebar/panel activation actuator,
transition history guard by label (ids churn),
native intent term generation (word splitting),
zenity list toggle via pointer/coordinate path.

## Set P (intent terms + transition guard, fresh): no-pack 3/8, with-pack 5/8

Post-O implemented: native intent term generation with word
splitting (show-weekdate -> "show week date", enabled ->
"location services") in probe_unknown_f, transition
history guard (max 2 act/chk before pack-transition
declines; ids churn). 767 tests + preflight OK local
(orchestra first-wave merge included).

Frozen `eval/unknown_p_tasks.py` SHA-256 a7e727ab...
(unchanged on dynabook), zip `0acee372...` SHA-verified
local/7820/dynabook, dynabook 3B CPU `-ngl 0 -t 8`,
EXIT:0 / PROBE-EXIT:0 / EXIT2:0, llama-server stopped,
gsettings restored, 7820 lock removed, gemini folders
untouched, ssh `-n` throughout.

| task | no-pack dec/rule | with-pack dec/rule |
|---|---|---|
| zenity-checklist-iota | ✗ 8/3 L3 | ✗ 8/3 L3 |
| zenity-scale-65 | ✓ 1/2 dialog-scale | ✓ 1/1 |
| privacy-remove-old-trash-on | ✗ 3/0 L4 | ✗ 4/2 pack-transition |
| media-automount-open-off | ✗ 5/2 L1 | ✓ 0/2 native |
| media-autorun-never-on | ✗ 9/3 L1 | ✓ 0/2 native |
| a11y-screen-magnifier-on | ✓ 0/2 native | ✓ 0/2 native |
| interface-clock-seconds-on | ✓ 0/2 native | ✓ 0/2 native |
| interface-animations-off | ✗ 0/3 L4 | ✗ 0/3 L4 |

Reading: pack +2/8, exactly the two media-handling
native intents. a11y/interface native already fire
no-pack (built-in intent coverage). Privacy
remove-old-trash pack-transition fired twice but panel
did not switch (same sidebar actuator wall); its native
intent term did not match. Checklist still open,
animations L4 grab_focus refusal.
Series: ...N 1/8 / 6/8 pack -> O 0/8 / 2/8 pack ->
P 3/8 / 5/8 pack (fresh).
Raw logs on dynabook: `~/aios-unknown-p-results.jsonl`,
`-pack-results.jsonl`, trajectory/stderr logs, packs in
`~/aios-p-packs/`.

## Practical-v2 regression (7820, post-merge): 10/12

Same code (zip `0acee372...`), 7820 GPU, practical-v2
full 12: compound 4/4, artifact 3/4, coding 3/4,
74 decodes, 68,281 tokens, mean 9.7s. Previously
11/12 twice; artifact-editor-report failed this run
(15 decodes, retry 1, subgoals 2/2) in addition to the
known coding-csv-quoting holdout. Variance vs
merge/rules change not yet separated; rerun needed
before claiming regression. Result:
`practical_p_regression.json` on 7820.

## Practical regression rerun (2026-12-17 evening)
Post-merge practical-v2 10/12 reproduced identically on
7820 rerun (74 decodes / 68,281 tokens, per-task identical;
editor-report + csv-quoting fail). Variance ruled out;
deterministic code-state effect, attribution between
orchestra merge and intervening unknown-app changes not
isolated. Detail: MORNING-REPORT-20261217.md.

## Practical editor-report fix (2026-12-17 evening)
Anchored-fields rule + same-value re-assert gate fix;
7820 practical-v2 back to 11/12 (editor-report decode 0,
csv-quoting only). Detail: MORNING-REPORT-20261217.md.

## Set Q (fresh): no-pack 1/8, with-pack 5/8

Frozen `eval/unknown_q_tasks.py` SHA-256 94bf6423...
(unchanged on dynabook), zip `d2fc34b4...` SHA-verified
local/7820/dynabook, 775 tests + preflight OK (local
and dynabook), dynabook 3B CPU `-ngl 0 -t 8`, llama
stopped, gsettings restored, 7820 lock removed, gemini
folders untouched, ssh `-n` throughout.  First attempt
was invalid (llama-server started with empty model path,
model-unavailable) and was rerun from scratch with the
correct 3B model; only the rerun is scored.

| task | no-pack dec/rule | with-pack dec/rule |
|---|---|---|
| zenity-checklist-kappa | ✗ 9/3 L3 | ✗ 8/3 L3 |
| zenity-radiolist-gamma | ✗ 8/3 L3 | ✗ 7/3 L3 |
| privacy-remove-old-temp-on | ✗ 8/1 L3 | ✗ 14/2 L4 |
| privacy-report-technical-off | ✗ 7/2 L3 | ✓ 0/2 native |
| privacy-send-usage-stats-off | ✗ 7/2 L3 | ✓ 0/2 native |
| media-automount-off | ✗ 16/3 L1 | ✓ 0/2 native |
| wm-audible-bell-off | ✓ 0/2 native | ✓ 0/2 native |
| mutter-attach-modal-off | ✗ 10/3 L4 | ✓ 0/2 native |

Reading: pack +4/8, exactly probed gsettings native
(report-technical, send-usage, automount, attach-modal;
audible-bell already built-in no-pack).  Privacy
remove-old-temp intent missed both conditions (pack
probe term vs task phrasing).  Checklist/radiolist
zenity shapes remain open.  Series: ...O 0/8 / 2/8 pack
-> P 3/8 / 5/8 pack -> Q 1/8 / 5/8 pack (fresh).
Raw logs on dynabook: `~/aios-unknown-q-results.jsonl`,
`-pack-results.jsonl`, trajectory/stderr logs, packs in
`~/aios-q-packs/`.

## Set R (2026-12-17 night, MT-ChatML A/B)

Fresh 8 (zenity checklist/radiolist new literals, mouse
middle-click-emulation/accel-profile, interface
gtk-enable-primary-paste, keyboard numlock-state, wm
focus-mode/resize-with-right-button), frozen
`edea7169…`, dynabook 3B CPU, no-pack, raw vs MT-ChatML
(`AIOS_CHAT_TEMPLATE=none|chatml`, now the default in
runtime/eval runners).

- raw: **0/8**, 55 decodes
- MT-ChatML: **0/8**, 40 decodes (-27%)

No pass either way: checklist/radiolist AT-SPI wall and
Settings panel/menu execution wall dominate, consistent
with the oracle YES 3.7% (N-Q).  MT-ChatML cuts decodes
on the model-driven tasks (focus-mode 16->3,
resize 6->3, numlock 12->10) but cannot close
observation/execution failures.  False success 0.

## Settings panel activation probe (2026-12-17 night)

Dynabook, fresh gnome-control-center network -> sound,
switch verified by SHOWING markers.  Sidebar button
(n_actions=0): do_action/select_child/grab_focus/
generate_keyboard_event all fail to switch (select_child
returns True + is_selected, grab_focus atspi_error).
Tab walk + Enter switches (sound Tab 11, system Tab 26;
calendar not a sidebar stop).  ctrl+f search entry +
set_text + Enter switches.  Native paths also switch:
CLI deep-link re-invoke and org.gnome.Settings
launch-panel GAction (sav).  Live walk limit raised
Tab 16->40 with cycle break; 803 tests + preflight.
Detail: MORNING-REPORT-20261217.md, eval/probe_settings_panel.py.

## Settings search-entry + native panel spec; set S (2026-12-17 night)

Implemented from the panel probe: `settings-search-entry`
rule (history state machine key ctrl+f -> set search entry
to panel label -> key Enter; GUI route) with allowlisted
native fallback `settings-panel:<panel-id>`
(`SETTINGS_PANEL_ALLOWLIST` in aios/actions.py, argv
`gnome-control-center <panel>`, live Popen+settle; route
labelled `settings-panel-native`, never GUI).  Panel
registry ja/en + intent terms in aios/rules.py; task must
name panel + settings context.  Also guard: night-light
schedule/automatic/temperature tasks no longer native-set
night-light-enabled.  814 tests (skip 4) + preflight;
tests/test_settings_search_entry.py (11).

Set S fresh freeze `2955daaa…` (a11y stickykeys/togglekeys,
keyboard repeat, search disable-external, mutter
center-new-windows, color night-light-schedule-automatic,
zenity checklist-mu/radiolist-epsilon; Settings tasks name
panel, launch on network panel), dynabook 3B CPU
`-ngl 0 -t 8`, MT-ChatML default, zip `2646df62…`
SHA-verified local/7820/dynabook, preflight + subset tests
OK on dynabook, llama health/props verified, both runs
EXIT 0, llama stopped, lock removed, gemini untouched,
ssh `-n`.

- no-pack: **0/8** (61 decodes, 47 rule steps)
- with-pack: **1/8** (52 decodes; sole pass
  keyboard-repeat-off via pack gsettings native, decode 0)

| task | no-pack dec/rule | with-pack dec/rule |
|---|---|---|
| zenity-checklist-mu | ✗ 7/3 L3 | ✗ 7/3 L3 |
| zenity-radiolist-epsilon | ✗ 6/3 L3 | ✗ 6/3 L3 |
| a11y-stickykeys-on | ✗ 12/8 L4 | ✗ 11/9 L4 |
| a11y-togglekeys-on | ✗ 5/8 L4 | ✗ 7/8 L4 |
| keyboard-repeat-off | ✗ 10/7 L4 | ✓ 0/2 native |
| search-disable-external-on | ✗ 3/4 L4 | ✗ 3/4 L4 |
| mutter-center-new-windows-on | ✗ 9/7 L3 | ✗ 9/7 L3 |
| display-night-light-schedule-auto-on | ✗ 9/7 L4 | ✗ 9/7 L4 |

Reading: search-entry fired in every Settings task
(typically x3 = ctrl+f/set/Enter) and native panel
fallback x1 in 5/6, i.e. panel navigation now happens
deterministically, but no task closed: after navigation
the target toggle is still not reached/pressed
(subpanel rows, loop breaker, max_steps, fail-rejected).
Panel switch alone is not the wall's end; next shape is
switch-state detection/settle + searching the target
label (subpanel jump) rather than the panel label, to be
measured on fresh set T, not by rerunning S.  Series:
...Q 1/8 / 5/8 pack -> R 0/8 raw / 0/8 MT-ChatML
(no-pack) -> S 0/8 / 1/8 pack (fresh).
Raw logs on dynabook: `~/aios-unknown-s-results.jsonl`,
`-pack-results.jsonl`, trajectory/stderr logs, packs in
`~/aios-s-packs/`.

## Target-label search jump + switch settle; set T (2026-12-17 night)

Implemented in aios/rules.py `_settings_panel_rule`:
target phrase parsed from "turn on/off <target> in the
<panel> settings"; when the target is not visible the
Settings search query is the target phrase itself
(`settings-target-search`, subpanel jump) instead of the
panel label (panel-label `settings-search-entry` remains
the no-phrase fallback; on-panel-but-target-unreached
also searches).  Switch settle detection
(`settings-switch-settle`): one marker wait 1200 after
search Enter and after the native deep-link, before
declaring the switch failed / declining, so decisions
read a settled tree.  826 tests (skip 4) + preflight;
tests/test_settings_search_entry.py now 15.

Set T fresh freeze `24c7af35…` (a11y mousekeys/slowkeys,
mutter workspaces-only-on-primary, interface
show-battery-percentage, notifications show-banners,
privacy hide-identity, zenity checklist-nu/
radiolist-zeta; Settings tasks name panel, launch on
network), dynabook 3B CPU `-ngl 0 -t 8`, MT-ChatML
default, diff zip `5b30563d…` SHA-verified
local/7820/dynabook (full-zip transfer corrupted by a
duplicate chunk on retry; diff-only transfer used,
hash matched), preflight + subset tests OK on dynabook,
llama health ok, EXIT:0/PROBE-EXIT:0/EXIT2:0, llama
stopped, ssh `-n`, gemini untouched.

- no-pack: **2/8** (53 decodes, 41 rule steps)
- with-pack: **2/8** (50 decodes, 41 rule steps)

| task | no-pack dec/rule | with-pack dec/rule |
|---|---|---|
| zenity-checklist-nu | ✗ 7/3 L3 | ✗ 7/3 L3 |
| zenity-radiolist-zeta | ✗ 6/3 L3 | ✗ 6/3 L3 |
| a11y-mousekeys-on | ✗ 11/9 L3 | ✗ 10/9 L3 |
| a11y-slowkeys-on | ✗ 11/9 L3 | ✗ 10/9 L3 |
| mutter-workspaces-primary-off | ✗ 10/7 L3 | ✗ 9/7 L3 |
| power-battery-percentage-on | ✓ 0/2 native | ✓ 0/2 native |
| notifications-banners-off | ✓ 0/2 native | ✓ 0/2 native |
| privacy-hide-identity-on | ✗ 8/6 L3 | ✗ 8/6 L3 |

Reading: target-search + settle fired exactly as
designed in every non-native Settings task
(ctrl+f/set target/Enter/wait 1200/native panel), and
the 2 passes are built-in native decode-0.  But the
English target query did not jump to the subpanel row
on the ja UI (native panel fallback still needed in
4/4), and after panel arrival the target toggle still
was not pressed (wrong chk/menu loops, max_steps).
Pack effect 0: probed pack did not convert these keys.
Next shape: ja target-label lexicon for the search
query (or search-result row selection), and post-arrival
toggle reach, measured on fresh set U.  Series:
...R 0/8 raw / 0/8 MT-ChatML -> S 0/8 / 1/8 pack ->
T 2/8 / 2/8 pack (fresh; passes native only).
Raw logs on dynabook: `~/aios-unknown-t-results.jsonl`,
`-pack-results.jsonl`, trajectory/stderr logs, packs in
`~/aios-t-packs/`.

## Ja target-label vocab + toggle funnel; set U (2026-12-17 night)

Implemented: Japanese target-label search vocabulary in
aios/rules.py (`_ja_target_query`: phrase table +
compositional word table, unknown word declines to the
English phrase); `_settings_panel_rule` now searches the
ja row-label term (sticky keys -> スティッキーキー) and
`_target_visible` recognises the arrived ja row.  Toggle
arrival funnel (`eval/toggle_funnel.py`, wired in
run_tier1 over every snapshot): raw -> pruned ->
on_screen (SHOWING) -> flip, plus on_screen_pressable
and native/gui route, so a native flip is never read as
GUI arrival.  Tier1Task gains `toggle_labels`.  837
tests (skip 4) + preflight; tests/
test_ja_target_vocab_funnel.py.

Set U fresh freeze `8d8629c1…` (a11y bouncekeys/
high-contrast, power ambient-enabled, privacy
remember-app-usage, touchpad two-finger/edge scrolling,
zenity checklist-xi/radiolist-pi; Settings tasks name
panel, launch on network), dynabook 3B CPU `-ngl 0 -t 8`,
MT-ChatML default, zip `da868d73…` SHA-verified
local/7820/dynabook, preflight + subset tests OK on
dynabook, EXIT:0/PROBE-EXIT:0/EXIT2:0, llama stopped,
gsettings restored, lock removed, ssh `-n`, gemini
untouched.

- no-pack: **1/8** (65 decodes, 48 rule steps)
- with-pack: **1/8** (69 decodes, 47 rule steps)

| task | no-pack dec/rule | with-pack dec/rule | funnel stage |
|---|---|---|---|
| zenity-checklist-xi | ✗ 8/3 L3 | ✗ 8/3 L3 | on_screen |
| zenity-radiolist-pi | ✗ 6/3 L3 | ✗ 6/3 L3 | on_screen |
| a11y-bouncekeys-on | ✗ 11/9 L4 | ✗ 6/9 L3 | none (raw absent) |
| a11y-high-contrast-on | ✗ 11/9 L3 | ✗ 11/9 L3 | on_screen, pruned ✗ |
| power-ambient-on | ✗ 7/8 L3 | ✗ 11/8 L3 | on_screen, pruned ✗ |
| privacy-remember-app-usage-off | ✗ 14/6 L4 | ✗ 15/5 L4 | none (raw absent) |
| touchpad-two-finger-scrolling-on | ✓ 0/2 native | ✓ 0/2 native | flip (already-satisfied) |
| touchpad-edge-scrolling-on | ✗ 8/8 L4 | ✗ 12/8 L3 | none (raw absent) |

Reading: ja target search + settle + native panel fired
deterministically in every Settings task (target-search
x3/settle/panel-native x5 per condition), and the sole
pass is already-satisfied native decode-0 (weak).  The
funnel splits the remaining wall in two: (a) bouncekeys/
privacy/edge toggle label never appears in the raw tree
(search did not jump to the subpanel row), (b)
high-contrast/ambient label is raw + SHOWING but pruned
out / not pressable (switch-row pruning drops it).
Zenity rows arrive on_screen+pressable and still do not
flip.  Pack effect 0.  Next shape: switch-row pruning
retention (parent label + child switch binding) and
search-result row selection, measured on fresh set V.
Series: ...S 0/8 / 1/8 pack -> T 2/8 / 2/8 pack ->
U 1/8 / 1/8 pack (fresh; pass native already-satisfied).
Raw logs on dynabook: `~/aios-unknown-u-results.jsonl`,
`-pack-results.jsonl`, packs in `~/aios-u-packs/`.
Transfer note: 8000-char append chunks can land late
after timeout and duplicate on retry (SHA caught it);
parallel part-files are the reliable full-zip route.

## Switch-row retention + search-result selection; set V (2026-12-18 night)

Implemented: switch-row pruning retention in aios/atspi.py
(`switch` role -> chk; `_bind_switch_row` binds parent row
label + unnamed child toggle before sibling pruning, so a
subtitle lbl no longer steals the label; bound chk inherits
row focusable/n_actions; `_drop_dead_grps` retains labelled
chk even when not pressable) mirrored in live candidate
naming (toggle candidate adopts row label + focusability,
resolves kind-rank 0 over the row wrapper).
Search-result row selection in aios/rules.py
(`settings-search-result`): after the query is set, a unique
pressable btn/lnk result row carrying the query (exact core
match outranks substring, sidebar panel rows excluded,
ambiguity declines) is acted instead of Enter alone; a
pending query confirmation pins the query so a visible
result row no longer flips it back to the panel label;
result act -> settle -> native fallback, arrival on panel
declines to the toggle rule.  854 tests (skip 4) +
preflight; tests/test_switch_row_search_result.py (13).

Set V fresh freeze `6aaffbf4…` (notifications lock-screen,
sound input-feedback, mouse left-handed, a11y status-shapes,
interface overlay-scrolling, touchpad tap-and-drag-lock,
zenity checklist-omicron/radiolist-rho; Settings tasks name
panel, launch on network; all 6 gsettings keys pre-verified
present on dynabook, none already-satisfied), dynabook 3B
CPU `-ngl 0 -t 8`, MT-ChatML default, zip `c992d56d…`
SHA-verified local/7820/dynabook, frozen sha unchanged on
dynabook, preflight + subset tests EXIT 0 on dynabook,
EXIT:0/PROBE-EXIT:0/EXIT2:0, llama stopped, gsettings
restored to pre-run values, 7820 lock removed, ssh `-n`,
gemini untouched.  toolkit-accessibility read true after
cleanup (session restore ran; prior value not separated).

- no-pack: **0/8** (60 decodes, 51 rule steps)
- with-pack: **3/8** (34 decodes, 29 rule steps; all 3
  passes pack gsettings native, decode 0)

| task | no-pack dec/rule | with-pack dec/rule | funnel |
|---|---|---|---|
| zenity-checklist-omicron | ✗ 7/3 L3 | ✗ 7/3 L3 | on_screen pressable |
| zenity-radiolist-rho | ✗ 6/3 L3 | ✗ 6/3 L3 | on_screen pressable |
| notifications-lock-screen-off | ✗ 8/6 L3 | ✗ 5/1 L3 | on_screen pressable |
| sound-input-feedback-on | ✗ 9/7 L3 | ✓ 0/2 native | none -> flip native |
| mouse-left-handed-on | ✗ 5/8 L3 | ✓ 0/2 native | none -> flip native |
| a11y-status-shapes-on | ✗ 3/9 L4 | ✗ 6/9 L4 | on_screen, pruned ✗ |
| interface-overlay-scrolling-off | ✗ 10/7 L3 | ✗ 10/7 L3 | none |
| touchpad-tap-drag-lock-on | ✗ 12/8 L3 | ✓ 0/2 native | none -> flip native |

Reading: `settings-search-result` fired 0 times in both
conditions (target-search x18/x6 = ctrl+f/set/Enter
triples) -- no unique result row was present in the
snapshot after setting the query, so Enter + native panel
fallback remained the path; result-row selection is
implemented and unit-verified but not yet exercised live.
Switch retention: notifications toggle arrived pruned +
pressable both conditions and still did not flip (L3);
status-shapes label raw + SHOWING but still pruned out
(matched 状態 is not the bound toggle row).  Pack +3 is
exactly probed gsettings native (input-feedback,
left-handed, tap-and-drag-lock); pack also misfired
break-reminders eyesight lock-screen=false for the
notifications task (intent "lock screen" ambiguity across
schemas, flip false, restored after).  False success 0.
Next shape: search-results observation (why no result rows
in snapshot: timing/settle before confirm, or results list
pruned), status-shapes row shape probe, pack intent
schema-context disambiguation, measured on fresh set W.
Series: ...T 2/8 / 2/8 pack -> U 1/8 / 1/8 pack ->
V 0/8 / 3/8 pack (fresh; passes pack native only).
Raw logs on dynabook: `~/aios-vnknown-u-results.jsonl`,
`-pack-results.jsonl`, trajectory/stderr logs (filename
mangled by the U->V driver rename, contents are set V),
packs in `~/aios-v-packs/`, run log `~/aios-v-run.log`.

## Search observation + status-shapes + pack intent; set W (2026-12-18 night)

Probe (dynabook): GNOME Settings search only filters the
sidebar by panel name/keywords (.desktop index); subpanel
row labels are not indexed, so no search-result rows exist
at any timing (0/1/3s identical) -- settings-search-result
fired 0x in V because the shape does not exist, not timing
or pruning.  Enter with no match does nothing; a keyword
match on another panel (状態 in 電源 description) mis-
navigates.  Status-shapes row: nested switch in 見る
subpage, outer switch オン・オフの形状(O) na=0 wrapping
inner same-label switch na=1 toggle; both survived pruning
(duplicate chk = ambiguous), 状態 only in subtitle, ja
vocab missing, key not allowlisted.

Implemented: search-confirm guard in aios/rules.py (confirm
Enter only when target panel row survived filtering, else
native settings-panel fallback directly; result-row act
kept if it ever appears); nested switch-row collapse in
aios/atspi.py `_bind_switch_row` (outer labelled chk +
inner same-label chk -> inner actionable toggle); ja vocab
status shapes -> オン・オフの形状 (+ W phrases); allowlist
families a11y.interface/a11y.magnifier/a11y.mouse/
a11y.applications screen-keyboard/a11y text-caret/
interface cursor-blink/mutter auto-maximize; pack intent
schema-context disambiguation (candidates ranked by schema
context named in task then longest match, bare-key match
skipped when task names another context, built-in intent
"lock screen notifications" added, probe emits context-
only terms for key names ambiguous across schemas).
867 tests (skip 4) + preflight;
tests/test_pack_intent_disambiguation.py (4) +
tests/test_search_observation_status_shapes.py (5).

Set W fresh freeze `0f32428b…` (a11y text-caret, screen
keyboard, magnifier cross-hairs, dwell click, interface
cursor-blink, mutter auto-maximize, zenity
checklist-tau/radiolist-upsilon; Settings tasks name
panel, launch on network; all 6 keys probe-verified
present, none already-satisfied), dynabook 3B CPU
`-ngl 0 -t 8`, MT-ChatML default, zip `7136e393…`
SHA-verified local/7820/dynabook, frozen sha unchanged on
dynabook, preflight + subset tests OK on dynabook,
EXIT:0/PROBE-EXIT:0/EXIT2:0, stderr 0 both, llama
stopped, gsettings restored to pre-run values, toolkit-
accessibility true->true, 7820 lock removed, ssh `-n`,
gemini untouched.

- no-pack: **0/8** (69 decodes, 53 rule steps)
- with-pack: **4/8** (28 decodes, 30 rule steps; all 4
  passes pack gsettings native, decode 0)

| task | no-pack dec/rule | with-pack dec/rule | funnel |
|---|---|---|---|
| zenity-checklist-tau | ✗ 7/3 | ✗ 7/3 | on_screen pressable |
| zenity-radiolist-upsilon | ✗ 6/3 | ✗ 6/3 | on_screen pressable |
| a11y-text-caret-on | ✗ 8/8 | ✓ 0/2 native | on_screen -> flip native |
| a11y-screen-keyboard-on | ✗ 8/8 | ✗ 12/8 | on_screen pressable |
| a11y-cross-hairs-on | ✗ 12/8 | ✓ 0/2 native | none -> flip native |
| a11y-dwell-click-on | ✗ 8/8 | ✗ 3/8 | none |
| interface-cursor-blink-off | ✗ 11/9 | ✓ 0/2 native | on_screen -> flip native |
| mutter-auto-maximize-off | ✗ 9/6 | ✓ 0/2 native | none -> flip native |

Reading: search-confirm guard + native panel fired in all
6 Settings tasks no-pack (target-search x13, panel-native
x6, settle x6, subpage x10) with no Enter mis-navigation,
but flip 0 -- panel arrival still does not reach/flip the
toggle GUI-side.  Pack +4 is exactly probed gsettings
native; pack missed screen-keyboard/dwell because probed
intent was "screen keyboard enabled" vs task "screen
keyboard" (-enabled suffix stem variant added post-W in
probe variants(), to be measured on fresh set X).  No
pack misfire across schemas this set.  False success 0.
Next shape: -enabled intent stem (done, unmeasured),
toggle flip execution after panel arrival (grab_focus
refusal / subpage row press), zenity row toggle.
Series: ...U 1/8 / 1/8 pack -> V 0/8 / 3/8 pack ->
W 0/8 / 4/8 pack (fresh; passes pack native only).
Raw logs on dynabook: `~/aios-unknown-w-results.jsonl`,
`-pack-results.jsonl`, trajectory logs, packs in
`~/aios-w-packs/`, run log `~/aios-w-run.log`.

## Toggle flip probe + set X (2026-12-18 night)

Probe (dynabook, `eval/probe_toggle_flip.py`, backend
gsettings verified, fresh launch per variant): inner
switch (n_actions=1, action "toggle") do_action flips;
Tab walk + Enter flips; outer twin switch (n_actions=0)
do_action errors; grab_focus refused on switch, row and
subpage button alike; Space does not flip (focus falls to
search entry); subpage row Tab+Enter enters (見る), row
do_action/grab do nothing.  So flip execution was never
the wall: sets S-W chose the wrong subpage (every a11y
task routed into 見る; screen keyboard lives under
タイピング) and no rule emitted chk on the visible
target switch.

Implemented: text-scaling route no longer matches bare
accessibility intent; a11y subpage routes
(typing/seeing/pointer/hearing target->subpage);
`settings-toggle-flip` rule (unique visible chk matching
ja vocab / English phrase + polarity -> chk, already-on
-> done, ambiguous declines) before menu-open.
873 tests (skip 4) + preflight; tests/test_toggle_flip.py
(5).

Set X fresh freeze `b5517bdd…` (secondary click, clock
weekday/date, natural scroll, tap to click, invert
lightness, zenity checklist-phi/radiolist-chi; Settings
tasks name panel, launch on network; all 6 keys
probe-verified present), dynabook 3B CPU `-ngl 0 -t 8`,
MT-ChatML default, subset transfer over w-src copy
(rules.py `e938ecbe…` SHA-verified local/7820/dynabook),
frozen sha unchanged on dynabook, preflight + subset
tests OK on dynabook, EXIT:0/PROBE-EXIT:0/EXIT2:0,
llama stopped, gsettings restored to pre-run values,
toolkit-accessibility true->true, ssh `-n`, gemini
untouched.

- no-pack: **2/8** (42 decodes, 38 rule steps; both
  passes built-in native, decode 0)
- with-pack: **3/8** (33 decodes, 34 rule steps; +1 pack
  gsettings native invert-lightness, decode 0)

| task | no-pack dec/rule | with-pack dec/rule |
|---|---|---|
| zenity-checklist-phi | ✗ 7/3 | ✗ 7/3 |
| zenity-radiolist-chi | ✗ 6/3 | ✗ 6/3 |
| a11y-secondary-click-on | ✗ 13/7 | ✗ 7/7 |
| interface-clock-weekday-on | ✓ 0/2 native | ✓ 0/2 native |
| interface-clock-date-off | ✗ 0/8 | ✗ 0/8 |
| mouse-natural-scroll-on | ✓ 0/2 native | ✓ 0/2 native |
| touchpad-tap-to-click-on | ✗ 6/7 | ✗ 13/7 |
| a11y-invert-lightness-on | ✗ 10/6 | ✓ 0/2 native |

Reading: subpage route now enters the correct subpage
(secondary click -> ポインターとクリック, trajectory
verified) but the target row is below the fold: only 3
chk visible, セカンダリクリック absent from snapshot,
so flip rule cannot fire and menu-open/shortcut burn the
budget.  Flip execution is probe-proven; observation
after subpage entry (scroll-into-view / pruned
below-fold rows) is the next wall.  False success 0.
Series: ...V 0/8 / 3/8 pack -> W 0/8 / 4/8 pack ->
X 2/8 / 3/8 pack (fresh; passes native only).
Raw logs on dynabook: `~/aios-unknown-x-results.jsonl`,
`-pack-results.jsonl`, trajectory logs, packs in
`~/aios-x-packs/`, run log `~/aios-x-run.log`, probe
`~/aios-toggle-flip-probe2.jsonl`.

## Subpage scroll-into-view + set Y (2026-12-18 night)

Probe (dynabook, `eval/probe_subpage_scroll.py`): in the
ポインターとクリック subpage the X target is actually
副クリックの代替(S) (not セカンダリクリック), raw+SHOWING
from entry, Tab focus reaches it at Tab 5, and the only
scroll bar is already 654/654 -- below-fold was not a
scroll position problem.  The クリック支援 group wraps
each switch row in an UNNAMED outer list item with the
label/switch two panels deep; atspi item labelling only
checked direct lbl children, so the whole subtree was
discarded as unlabelled (pruned_unlabelled_items).
Implemented: descendant labelling for list/table items +
labelled-switch-row collapse in `aios/atspi.py`;
`settings-scroll-reveal` rule in `aios/rules.py` (real
scroll-bar scr node to max once, never a slider, then
bounded Tab walk <=12, one step per snapshot so the flip
rule re-evaluates); ja vocab secondary click -> 副クリック,
dwell click -> ホバークリック (probe-observed labels).
884 tests (skip 4) + preflight at Y freeze;
tests/test_subpage_scroll.py (7) + test_unknown_y.py (4).

Set Y fresh freeze `2e239938…` (screen reader, disable
while typing, event sounds, camera disable, raise on
click, locate pointer, zenity checklist-psi/
radiolist-omega; Settings tasks name panel, launch on
network; all 6 keys probe-verified present), dynabook
3B CPU `-ngl 0 -t 8`, MT-ChatML default, subset zip
`fc287166…` SHA-verified local/7820/dynabook, frozen sha
unchanged on dynabook, preflight + subset tests OK on
dynabook, EXIT:0/PROBE-EXIT:0/EXIT2:0, stderr 0 both,
llama stopped, gsettings restored to pre-run values,
toolkit-accessibility true->true, ssh `-n`, gemini
untouched.

- no-pack: **3/8** (28 decodes, 33 rule steps; all 3
  passes built-in native, decode 0)
- with-pack: **3/8** (30 decodes, 33 rule steps; pack
  effect 0, passes identical built-in native)

| task | no-pack dec/rule | with-pack dec/rule |
|---|---|---|
| zenity-checklist-psi | ✗ 7/3 L3 | ✗ 7/3 L3 |
| zenity-radiolist-omega | ✗ 6/3 L3 | ✗ 6/3 L3 |
| a11y-screen-reader-on | ✓ 0/2 native | ✓ 0/2 native |
| touchpad-disable-while-typing-on | ✗ 6/7 L4 | ✗ 6/7 L4 |
| sound-event-sounds-off | ✓ 0/2 native | ✓ 0/2 native |
| privacy-disable-camera-on | ✗ 9/5 L3 | ✗ 11/5 L4 |
| wm-raise-on-click-on | ✗ 0/9 L3 | ✗ 0/9 L3 |
| interface-locate-pointer-on | ✓ 0/2 native | ✓ 0/2 native |

Reading: scroll-reveal fired live only in wm-raise-on-
click (scr v1 =654, scr v2 =960, Tab x3) and then the
generic repeat loop breaker killed the run at 3 identical
Tab batches -- the bounded walk never got to reveal.
Touchpad/privacy never reached reveal (menu-open/model
took over; target chk matching/absence shapes differ).
False success 0.  Post-Y fix (unmeasured on fresh):
agent loop breaker exempts the bounded scroll-reveal
Tab (rule caps at 12 via history), reveal guard accepts
scr-only panels; 889 tests + preflight.  Regression
rerun of wm+privacy only (not a fresh score): wm Tab
walk now completes 12 Tabs decode-0, still no flip
(wrong chk by menu-open after), privacy unchanged.
Next shape: reveal-vs-menu-open ordering / target-row
identification after walk, zenity row toggle, measured
on fresh set Z.
Series: ...W 0/8 / 4/8 pack -> X 2/8 / 3/8 pack ->
Y 3/8 / 3/8 pack (fresh; passes built-in native only).
Raw logs on dynabook: `~/aios-unknown-y-results.jsonl`,
`-pack-results.jsonl`, trajectory/stderr logs, packs in
`~/aios-y-packs/`, run log `~/aios-y-run.log`, probe
`~/aios-subpage-scroll-probe.jsonl`, regression
`~/aios-unknown-y-regress-results.jsonl`.

## Reveal ordering + post-walk ID; set Z (2026-12-18 night)

Implemented: `_reveal_walk_state`/`_reveal_owns` in
aios/rules.py -- menu-family rules (toggle-noun,
generic-menu, menu-item, preferences-shortcut) stand down
while a Settings reveal walk is in progress or just
finished with target absent; flip rule identifies target
post-walk by unique focused chk (partial ja/word match,
unfocused partial never fires) and focused duplicate
disambiguation; flip before panel, reveal after subpage
and before menu-open. 898 tests (skip 4) + preflight;
tests/test_reveal_ordering.py (5) + test_unknown_z.py (4).

Set Z fresh freeze `c990ee2d…` (privacy microphone/
sound-output disable, touchpad natural scroll, interface
animations, mutter edge tiling, notifications banners,
zenity checklist-maple/radiolist-cedar; Settings tasks
name panel, launch on network; all 6 keys probe-verified
present), dynabook 3B CPU `-ngl 0 -t 8`, MT-ChatML
default, diff zip `b14553e2…` SHA-verified
local/7820/dynabook over y-src copy, frozen sha unchanged
on dynabook, preflight + subset tests OK on dynabook,
EXIT:0/PROBE-EXIT:0/EXIT2:0, stderr 0 both, llama
stopped, gsettings restored to pre-run values, 7820 lock
removed, ssh `-n`, gemini untouched.

- no-pack: **2/8** (53 decodes, 38 rule steps; both
  passes built-in native, decode 0)
- with-pack: **3/8** (41 decodes, 22 rule steps; +1 pack
  gsettings native edge-tiling, decode 0)

| task | no-pack dec/rule | with-pack dec/rule |
|---|---|---|
| zenity-checklist-maple | ✗ 7/3 L3 | ✗ 7/3 L3 |
| zenity-radiolist-cedar | ✗ 7/3 L3 | ✗ 7/3 L3 |
| privacy-disable-microphone-on | ✗ 8/4 L4 | ✗ 8/4 L4 |
| touchpad-natural-scroll-off | ✗ 14/1 L4 | ✗ 4/1 L4 |
| interface-animations-off | ✓ 0/2 native | ✓ 0/2 native |
| privacy-disable-sound-output-on | ✗ 15/5 L3 | ✗ 15/5 L3 |
| mutter-edge-tiling-on | ✗ 2/18 L3 | ✓ 0/2 native |
| notifications-banners-off | ✓ 0/2 native | ✓ 0/2 native |

Reading: ordering worked live -- edge-tiling reveal
fired scr x2 + Tab x12 to completion decode-2 with no
menu-open wrong-chk flip after the walk (set Y failure
mode gone), but target row never entered the snapshot
(funnel none), so post-walk focused identification had
nothing to identify.  Privacy tasks never reached reveal
(search/model scr+act loops; funnel none/on_screen).
Touchpad native misfired mouse natural-scroll (built-in
intent ambiguity across mouse/touchpad schemas, backend
touchpad unchanged, restored after).  False success 0.
Next shape: reveal target-row observation (why edge-
tiling row absent after full walk: pruning vs panel
content), privacy subpanel arrival, mouse/touchpad
intent disambiguation, zenity row toggle.
Series: ...X 2/8 / 3/8 pack -> Y 3/8 / 3/8 pack ->
Z 2/8 / 3/8 pack (fresh; passes native only).
Raw logs on dynabook: `~/aios-unknown-z-results.jsonl`,
`-pack-results.jsonl`, trajectory/stderr logs, packs in
`~/aios-z-packs/`.

## Edge-tiling / privacy / mouse-touchpad probe; set AA (2026-12-18 night)

Probe (dynabook, `eval/probe_edge_privacy_mouse.py`, deep-link
panels, raw+snapshot+Tab40): multitasking edge-tiling row is
ウィンドウの大きさを変更(W) chk under スクリーンエッジ, visible
from entry -- old タイル表示 vocab matched nothing, so set Z
reveal walked past a visible target.  Privacy subpages are
only 画面ロック/位置情報/ファイル履歴/カメラ/Thunderbolt/
デバイスセキュリティ; disable-microphone/sound-output have no
UI row (hidden keys, also not allowlisted).  Mouse panel:
natural scroll is スクロールの向き radio (従来/ナチュラル) with
マウス/タッチパッド tabs; bare intent ambiguous across schemas.
Also found: "turn on microphone disable" matched both
polarities (on + disable) and declined forever; privacy/mouse/
multitasking window titles were not Settings-context proof.

Implemented: edge-tiling ja vocab -> probe label; privacy
disable-{microphone,sound-output,camera} allowlist + built-in
device-named intent; mouse/touchpad natural-scroll entries
require device qualifier (bare declines native); explicit
turn/switch polarity wins over key-name polarity words;
sidebar title spellings added.  904 tests (skip 4) +
preflight; tests/test_edge_privacy_mouse.py (6).

Set AA fresh freeze `060b473f…` (privacy camera disable,
device-qualified touchpad/mouse natural scroll, edge tiling
reverse, notifications lock screen, clock date, zenity
checklist-willow/radiolist-aspen; Settings tasks name panel,
launch on network; all 6 keys probe-verified present),
dynabook 3B CPU `-ngl 0 -t 8`, MT-ChatML default, diff zip
`cac6a382…` SHA-verified local/7820/dynabook over z-src copy,
frozen sha unchanged on dynabook, preflight + subset tests
OK on dynabook, EXIT:0/PROBE-EXIT:0/EXIT2:0, stderr 0 both,
llama stopped, gsettings restored by runner,
toolkit-accessibility true->true, ssh `-n`, gemini untouched.

- no-pack: **6/8** (13 decodes, 21 rule steps; all 6
  Settings passes decode 0, edge-tiling via GUI
  settings-toggle-flip rule 5 steps)
- with-pack: **6/8** (13 decodes, 18 rule steps; pack
  effect 0, edge-tiling native 2 steps)

| task | no-pack dec/rule | with-pack dec/rule |
|---|---|---|
| zenity-checklist-willow | ✗ 7/3 L3 | ✗ 7/3 L3 |
| zenity-radiolist-aspen | ✗ 6/3 L3 | ✗ 6/3 L3 |
| privacy-disable-camera-on | ✓ 0/2 native | ✓ 0/2 native |
| touchpad-natural-scroll-off-aa | ✓ 0/2 native | ✓ 0/2 native |
| mouse-natural-scroll-on-aa | ✓ 0/2 native | ✓ 0/2 native |
| mutter-edge-tiling-off-aa | ✓ 0/5 GUI flip | ✓ 0/2 native |
| notifications-lock-screen-off-aa | ✓ 0/2 native | ✓ 0/2 native |
| interface-clock-date-on-aa | ✓ 0/2 native | ✓ 0/2 native |

Reading: all three Z shapes closed on fresh literals --
edge-tiling row observation was vocab, privacy hidden keys
are native-only with polarity fix, device-qualified intent
separates mouse/touchpad (bare declines).  Remaining wall
is zenity checklist/radiolist row toggle only.  False
success 0.  Series: ...Y 3/8 / 3/8 pack -> Z 2/8 / 3/8
pack -> AA 6/8 / 6/8 pack (fresh; Settings 6/6 both).
Raw logs on dynabook: `~/aios-unknown-aa-results.jsonl`,
`-pack-results.jsonl`, trajectory logs, packs in
`~/aios-aa-packs/`, probe
`~/aios-edge-privacy-mouse-probe.jsonl`.

## Set AB: beyond Settings/Zenity (2026-12-18 night)

8 tasks across 8 desktop apps (Calculator show-thousands,
Text Editor line numbers, Files show-hidden, Software
download-updates-notify, System Monitor network-in-bits,
Maps measurement-system metric, Snapshot shutter sound,
Ptyxis audible bell), chosen from .desktop names and
gsettings key names only, no preference-surface UI inspected
before freezing.  Fresh freeze `fd8c031f…`, dynabook 3B CPU
`-ngl 0 -t 8`, MT-ChatML default, diff zip `51634791…`
SHA-verified local/7820/dynabook over aa-src copy, frozen sha
unchanged on dynabook, preflight + freeze tests OK on
dynabook, EXIT:0/PROBE-EXIT:0/EXIT2:0, stderr 0 both, llama
stopped, gsettings restored to pre-run values, ssh `-n`,
gemini untouched.  912 tests (skip 4) + preflight locally.

- no-pack: **1/8** (65 decodes, 24 rule steps; sysmon pass
  via GUI toggle flip, 5 decodes)
- with-pack: **1/8** (65 decodes, 24 rule steps; software
  pass via GUI toggle flip, decode 0; sysmon flipped to fail)

| task | no-pack dec/rule | with-pack dec/rule |
|---|---|---|
| calculator-show-thousands-on | ✗ 17/3 L3 | ✗ 14/2 L3 |
| texteditor-line-numbers-on | ✗ 5/3 L2 | ✗ 5/3 L2 |
| nautilus-show-hidden-on | ✗ 5/3 L4 | ✗ 5/3 L4 |
| software-download-notify-off | ✗ 8/2 L3 | ✓ 0/3 GUI flip |
| sysmon-network-bits-on | ✓ 5/4 GUI flip | ✗ 16/4 L3 |
| maps-measurement-metric | ✗ 10/4 L3 | ✗ 10/4 L3 |
| snapshot-shutter-sound-off | ✗ 10/2 L3 | ✗ 10/2 L3 |
| ptyxis-audible-bell-off | ✗ 5/3 L3 | ✗ 5/3 L3 |

Reading: leaving Settings/Zenity drops straight back to
1/8 both conditions -- the AA 6/8 was Settings-family
coverage, not general unknown-app ability.  Pack effect 0
(app preference keys are outside the native allowlist; the
probe pack is settings-only), and the two passes are the
same GUI-flip shape landing on different tasks across
conditions (variance, not pack gain).  Preference-surface
arrival (menu -> preferences -> toggle) is the wall:
L3 decision dominates (5/8), texteditor target pruned (L2),
nautilus ctrl+h shape L4.  False success 0.
Series: ...Z 2/8 / 3/8 pack -> AA 6/8 / 6/8 pack ->
AB 1/8 / 1/8 pack (fresh, non-Settings surfaces).
Raw logs on dynabook: `~/aios-unknown-ab-results.jsonl`,
`-pack-results.jsonl`, trajectory logs, packs in
`~/aios-ab-packs/`.

## Preferences arrival + retention; set AC (2026-12-18 night)

AB trajectory read: arrival mostly worked (menu -> 設定 item
or Ctrl+,) and broke at seams -- toggle-noun pressed
Calculator f(x) twice (core_label "f" substring of
"preferences"), Ctrl+, burned its once-only guard on a
still-loading empty Software snapshot, Nautilus menu cycling
never tried Ctrl+H, Maps measurement sel options absent from
tree, Ptyxis prefs dialog titled 設定 triggered the GNOME
Settings wm audible-bell native, target toggle labels
(行番号/シャッター音) missing from lexicon, Text Editor tab
buttons flood the node cap ahead of the prefs dialog.

Implemented (general shapes, no app names):
- `_preferences_arrival_rule` history state machine: exact
  設定/Preferences item -> press; near-empty snapshot -> wait
  once (do not burn Ctrl+,); menu open without item ->
  Escape then Ctrl+,; menu never opened -> open main menu
  (exact メインメニュー preferred over folder/view toggles);
  menu opened+closed without item -> Ctrl+,; Ctrl+, sent
  without dialog -> reopen menu once.  Arrival = 設定 dialog
  with chk/sel controls ends the rule.
- `_hidden_files_rule`: explicit show-hidden-files -> Ctrl+H
  once (file-manager convention).
- `_sel_value_rule`: unique label-matching sel + explicit
  "set X to Y" -> sel verb with ja lexicon value
  (metric -> メートル法), options-absent tolerant.
- `_label_matches_task` short-core guard: core contained in
  a fragment only counts at len>=3 (f(x) fix); fragment-in-
  label still counts (音 in シャッター音).
- Lexicon: line numbers/行番号, shutter/シャッター,
  sound/音, thousands/桁区切り, hidden/隠しファイル,
  measurement/測量単位, metric/メートル法, bell, bits,
  notification/通知, link/リンク, zeroes/ゼロ,
  snippets/スニペット, properties/プロパティ etc.
- `_settings_context`: bare 設定 window title is GNOME
  Settings proof only as sole window (app prefs dialogs are
  also titled 設定 beside their main window).
- atspi retention: dialog/alert and 設定/Preferences-titled
  windows convert first (node-cap budget priority, raw order
  restored); duplicate same-label btn capped at 3/window
  (タブを閉じる flood).
923 tests (skip 4) + preflight; tests/
test_preferences_arrival.py (11).

Set AC fresh freeze `b703a545…` (Calculator show-zeroes,
Text Editor snippets, Files create-link, Software
only-free-apps, System Monitor solaris-mode, Papers
night-mode, Loupe show-properties, Ptyxis visual-bell;
chosen from .desktop + gsettings key names only, AB
keys/labels excluded), dynabook 3B CPU `-ngl 0 -t 8`,
MT-ChatML default, diff zip `9a7618db…` SHA-verified
local/7820/dynabook over ab-src copy, frozen sha unchanged
on dynabook, preflight + freeze/arrival tests OK on
dynabook, EXIT:0/PROBE-EXIT:0/EXIT2:0, stderr 0 both,
llama stopped, gsettings restored to pre-run values,
toolkit-accessibility true, ssh `-n`, gemini untouched,
7820 lock removed.

- no-pack: **2/8** (36 decodes, 27 rule steps; both passes
  decode 0 arrival+toggle-noun)
- with-pack: **2/8** (49 decodes, 28 rule steps; pack
  effect 0, same 2 passes)

| task | no-pack dec/rule | with-pack dec/rule |
|---|---|---|
| calculator-show-zeroes-on | ✓ 0/4 arrival+toggle | ✓ 0/4 arrival+toggle |
| texteditor-snippets-on | ✗ 5/4 arrived, target absent | ✗ 5/4 |
| nautilus-create-link-on | ✓ 0/4 arrival+toggle | ✓ 0/4 arrival+toggle |
| software-only-free-apps-on | ✗ 6/2 empty snapshot | ✗ 6/2 |
| sysmon-solaris-mode-off | ✗ 4/4 arrived, target absent | ✗ 15/5 |
| papers-night-mode-on | ✗ 3/4 About dialog | ✗ 5/4 |
| loupe-show-properties-on | ✗ 0/3 toggle no flip | ✗ 0/3 |
| ptyxis-visual-bell-off | ✗ 18/2 subpage target | ✗ 18/2 |

Reading: arrival is now deterministic where a menu/shortcut
exists (Calculator/Files close decode-0 on fresh literals;
Text Editor/System Monitor/Ptyxis all reached the prefs
dialog).  The wall moved inside the dialog: target on a
subpage/below fold (snippets, solaris, visual bell in
振る舞い), empty-snapshot app (Software), wrong menu item
(Papers About), chk that does not flip the backend (Loupe
画像のプロパティー).  WM native misfire did not recur.
False success 0.  Series: ...AA 6/8 / 6/8 pack -> AB 1/8 /
1/8 pack -> AC 2/8 / 2/8 pack (fresh, non-Settings).
Next shapes: prefs subpage/page-btn exploration, below-fold
prefs scroll, empty-app wait/relaunch.  Raw logs on
dynabook: `~/aios-unknown-ac-results.jsonl`,
`-pack-results.jsonl`, trajectory logs, packs in
`~/aios-ac-packs/`.

## Prefs-dialog interior exploration; set AD (2026-12-18 night)

AC wall was inside the arrived prefs dialog (subpage/page/
below-fold target).  Implemented `_prefs_explore_rule`
(general shape, no app names): scroll-bar-to-max once per
bar in the prefs window, bounded Tab walk when no bar,
press unvisited page buttons forward from the current page
(toggle-button chk off / unfocused page-tab/list/tree btn,
else a >=2 short plain-btn page list; visited = path-id in
history), back once after subpage exhaustion; destructive/
commit/excluded labels never pressed, visible target
declines to toggle-noun, GNOME Settings excluded.
Lexicon: sidebar/restore/session/spelling/highlight/
current line/margin/smooth/geolocation/week/ratings.
Agent Tab loop-breaker exemption extended to prefs-explore.
939 tests (skip 4) + preflight at freeze;
tests/test_prefs_explore.py (8).

Set AD fresh freeze `d2cda9dc…` (Maps show-scale, Text
Editor highlight-current-line, Files location-entry,
Software show-ratings, System Monitor show-dependencies,
Papers links-zoom, Ptyxis restore-session, Clocks
geolocation; chosen from .desktop + gsettings key names
only, AB/AC keys excluded, all 8 type-b probe-verified),
dynabook 3B CPU `-ngl 0 -t 8`, MT-ChatML default, diff zip
`8cb64ee5…` SHA-verified local/7820/dynabook over ac-src
copy, frozen sha unchanged on dynabook, preflight + subset
tests OK on dynabook, EXIT:0/PROBE-EXIT:0/EXIT2:0, stderr
0 both, llama stopped, gsettings restored to each run's
pre-run values (show-scale ended true from the no-pack
pass), ssh `-n`, gemini untouched, 7820 lock removed.

- no-pack: **1/8** (25 decodes, 42 rule steps; Maps pass
  decode 0 arrival+toggle-noun)
- with-pack: **1/8** (28 decodes, 38 rule steps; pack
  effect 0, same pass)

| task | no-pack dec/rule | with-pack dec/rule |
|---|---|---|
| maps-show-scale-on | ✓ 0/4 arrival+toggle | ✓ 0/4 |
| texteditor-highlight-current-line-on | ✗ 0/6 L2 ambiguous twin | ✗ 0/5 |
| nautilus-location-entry-on | ✗ 4/2 L4 | ✗ 4/2 |
| software-show-ratings-on | ✗ 6/2 L3 empty app | ✗ 6/2 |
| sysmon-show-dependencies-on | ✗ 4/4 L3 | ✗ 4/4 |
| papers-links-zoom-on | ✗ 5/4 L4 | ✗ 5/4 |
| ptyxis-restore-session-off | ✗ 3/17 explore burn | ✗ 6/14 |
| clocks-geolocation-off | ✗ 3/3 L4 | ✗ 3/3 |

Reading: prefs-explore fired only in Ptyxis, where it
mechanically walked 7 page toggle-buttons + scroll + back
+ 6 Tabs and burned max_steps without the target ever
becoming visible/matching -- page ids renumber per page,
so the candidate-count bound reset.  Post-AD bound by
history totals (chk-on cap, Tab cap 6; 940 tests), to be
measured on fresh set AE, not AD rerun.  Other failures
are pre-existing seams: ambiguous same-label chk twin in
live resolution (Text Editor 現在行を強調表示), empty
Software snapshot, arrival reopening the menu after the
prefs item press (Sysmon/Papers), wrong menu item
(Clocks 追加).  False success 0.  Series: ...AB 1/8 /
1/8 pack -> AC 2/8 / 2/8 pack -> AD 1/8 / 1/8 pack
(fresh, non-Settings).  Raw logs on dynabook:
`~/aios-unknown-ad-results.jsonl`, `-pack-results.jsonl`,
trajectory logs, packs in `~/aios-ad-packs/`.
