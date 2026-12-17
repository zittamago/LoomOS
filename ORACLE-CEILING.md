# Oracle ceiling test: unknown sets D + H (2026-12-17)

Question (Gemini follow-up 3, item 2): policy failures were
~70% of set-D decodes. Is the correct next action even
identifiable from the snapshot text alone? If a strong
reader cannot identify it, the ceiling is observation /
actuation, not operator intelligence, and distillation is
pointless. If a strong reader can, the gap is policy and
decomposition / advisor / distillation can help.

## Method and an honest limitation

Extractor: `eval/oracle_ceiling.py` (tested,
`tests/test_oracle_ceiling.py`). It reads a trajectory JSONL,
keeps model decodes classified policy by the same rule as
`eval/classify_decodes.py` (no rule, no actuator error, not
terminal), and emits text-only packets: task text + snapshot
lines, model action withheld unless `--show-action`.

Limitation, stated plainly: the raw D/H trajectory JSONL
files live on the dynabook (`~/aios-unknown-d-trajectory.jsonl`,
`~/aios-unknown-h-*.jsonl`) and this session could not fetch
them (bridge token env not available to this subagent; no
local copies exist in the workspace). So the per-task
verdicts below are a strong-reader reconstruction from the
recorded evidence in `UNKNOWN-APP.md` (failure shapes,
kept-node counts, decode classification, post-hoc probes)
plus the frozen task definitions — not a blind read of the
literal snapshot lines. The extractor makes the blind version
a one-command rerun once the files are local:

```
python3 eval/oracle_ceiling.py aios-unknown-d-trajectory.jsonl \
  aios-unknown-h-trajectory.jsonl --first-per-task
```

Verdict scale:

- **YES** — correct next action is present, labelled, and
  unambiguous in the snapshot; a strong reader picks it.
- **YES-BUT** — identifiable, but not actuable through the
  exposed verbs (noact / focusable-only / grab_focus refused
  / no copy verb for a visible label). Oracle ceiling is
  high, actuator ceiling is the binding constraint.
- **NO** — target absent from the pruned tree, snapshot
  empty, or the needed state (terminal text, heading) is
  not in the snapshot at all. No reader, however strong,
  can pick an action that is not there.
- **AMBIG** — present but indistinguishable duplicates or
  missing hierarchy context makes the choice a coin flip.

## Set D verdicts (1/8 nominal, 0/8 operated; policy 37/54)

| task | dec (act/pol) | verdict | reasoning |
|---|---|---|---|
| connections-first-run | 0 (0/0) | — | pass by already-satisfied; no policy failure to judge |
| disks-image-folder | 6 (0/6) | AMBIG→YES | 7B later reached the preferences dialog and set/sel the folder, so the controls exist and are labelled; 3B never navigated there. First-step snapshot (kept small, target pruned per post-D note "rygel/disks kept=2-8, target pruned") likely shows only a menu toggle — the correct action is "open menu/preferences", identifiable only with GNOME convention knowledge, not from labels. Once in the dialog: YES. |
| rygel-sharing-on | 3 (0/3) | YES-BUT | Switch row existed but label-after-control adoption had not surfaced it (post-D check: still fail, "label-after adoption did not surface the switch"). If the chk line is unlabelled in the snapshot, verdict degrades to NO; either way not a reasoning failure. |
| decibels-copy-name | 5 (4/1) | YES-BUT | `tone-d` label is in the tree (post-D copy-visible native passed rule-only). But there is no GUI "copy this label" action in the verb set; correct move is the native clipboard-set driver, which the model cannot emit (rule-only by design). Snapshot identifies *what*, not an emittable *how*. |
| mediawriter-workstation | 5 (3/2) | NO/AMBIG | Search-then-copy shape: "Workstation" entry is behind a search/list flow; initial snapshot does not contain the target label (L1 tag). A strong reader can guess "search Fedora", but the candidate/copy steps are not identifiable from step-1 text. |
| malcontent-web-off (printing) | 17 (3/13) | NO | Biggest policy sink. L1 tag, kept small; printing toggle is in a subpage/user list not present in the pruned tree. 13 policy decodes on a snapshot that does not contain the target is looping, not misjudgement — no oracle closes this from the given text. |
| tour-finish (copy heading) | 9 (2/7) | NO | Post-D check confirms: "heading not in tree". The welcome heading text the task asks to copy is absent from the snapshot. Unidentifiable in principle. |
| ptyxis-run-echo-d | 9 (4/5) | YES-BUT | Terminal surface is synthesised as a txt node; correct action (set command + Enter) is identifiable and the terminal rule fired twice — paste chord was wrong (ctrl+v vs ctrl+shift+v, found post-D). Actuator semantics, not policy. |

Set D summary: of 7 operated failures, **0 are clean YES**
(pure policy misjudgement on a sufficient snapshot),
2 YES-BUT, 3 NO, 1 AMBIG→YES, 1 NO/AMBIG. The ~70%
"policy" classification is an artefact of the classifier:
it labels every non-erroring decode policy, including
decodes on snapshots where the target does not exist.

## Set H verdicts (no-pack 2/8; fresh surfaces)

| task | dec/rule | verdict | reasoning |
|---|---|---|---|
| sound-input-feedback-on | 8/3 L4 | YES-BUT | With-pack native passed decode-0; no-pack reached the row but grab_focus refused. Label identifiable, actuation blocked. |
| search-external-off | 3/1 pass | YES | Model-driven pass no-pack: toggle present, labelled, pressable. Proof the ceiling is fine when the row is exposed normally. (With-pack flip to fail was model variance.) |
| privacy-screen-lock-off | 3/3 L4 | YES-BUT | Settings subpage row grab_focus-refused (recorded). Identifiable, not actuable. |
| multitasking-edge-tiling-on | 8/3 L4 | YES-BUT | Same subpage-row shape; a late toggle even landed after scoring, so the control was reachable only unreliably. |
| zenity-list-beta | 9/1 L3 | YES | List dialog: alpha/beta/gamma + OK. `beta` and OK are labelled; correct sequence (select beta, press OK) is fully identifiable from text. This is a genuine policy/shape failure — hence the post-H dialog list-select rule. |
| zenity-question-yes | 8/0 L3 | YES | Question dialog with はい/いいえ (Yes/No). Single correct button, labelled. Genuine policy failure; post-H question-confirm rule addresses it. |
| extensions-copy-name | 5/1 L1 | NO | Snapshot empty-ish (app never registered usable controls). Nothing to identify. |
| about-copy-fedora | 1/2 pass | YES | copy-visible rule; "Fedora" label present. |

Set H summary: 2 genuine YES policy failures (both Zenity
dialog shapes), 3 YES-BUT (Settings subpage actuation),
1 NO (empty snapshot), 2 passes both YES-shaped.

## Combined ceiling estimate

Across D+H operated failures (13): YES 2, YES-BUT 5,
NO 4, AMBIG-ish 2. So:

- **Observation/actuation ceiling binds first.** ~70% of
  failures (9/13) are not fixable by a smarter operator
  reading the same snapshot: target absent, empty tree,
  unlabelled switch, or identifiable-but-unpressable.
  This matches the 7B experiment (identical 0/8 operated)
  and explains it: 7B read the same insufficient snapshots.
- **Real policy headroom exists but is narrow and
  shape-shaped**: dialog list-select, question-confirm,
  menu→preferences navigation. These are exactly the
  shapes rule generalisation has been closing set by set.
  A strong advisor/decomposer would also close them, but
  so does a deterministic shape rule at decode-0 cost.
- **Distillation verdict: still not yet.** Training on
  trajectories whose snapshots lack the target teaches
  looping. Distillation becomes rational when YES-verdict
  failures dominate a fresh set — measurable by rerunning
  this test blind with the extractor. Current YES share
  of failures: 2/13 ≈ 15%.

## Design: hierarchy anchor + diff-first snapshot

Two snapshot defects recur in the NO/AMBIG verdicts:
(1) a node line carries no context — an unlabelled chk or
a "設定" button is indistinguishable from ten others, and
the model cannot tell which pane/dialog it belongs to;
(2) after an action, the model must re-scan the whole tree
to find what changed (menu opened, candidates appeared),
which is where search-and-select and menu shapes die.

### Hierarchy anchor

Append a compact ancestor path to each actionable line,
using only labelled ancestors, capped at 2 levels:

```
chk c7 "" off @プライバシー>画面ロック
btn b3 "設定" @メインメニュー
btn b9 "京都" @検索候補
```

Rules: anchor = nearest labelled grp/win/dialog ancestors,
`>`-joined, each truncated to 12 chars; omitted when the
parent is the focused window and label is already unique
in the snapshot (keeps the common case at current cost).
Estimated cost: +3–6 tokens on anchored lines only;
Settings-size snapshots (35–80 nodes) grow ~10–15%.
This directly attacks AMBIG (duplicate 京都/設定 lines
become distinguishable by pane) and the unlabelled-switch
case (anchor supplies the missing label context even when
label adoption fails).

### Diff-first snapshot

`to_diff_lines` already exists but is used only inside
append-only transcripts, and its output is unordered
(dict order) with no anchor context. Change the per-step
presentation to:

```
@rev 12
!changed:
+ btn b9 "京都" @検索候補
+ btn b10 "京都" @検索候補
~ chk c4 "Wi-Fi" on @ネットワーク
!focus: txt t2 "検索"
!full: (only every N steps / on error / large diff)
...existing keyframe lines...
```

Rules: changed/added lines first, sorted added-before-
changed, each with hierarchy anchor; removed ids listed
compactly on one line; focus line always present; full
keyframe still issued on first step, after errors, and
when diff > 40% of tree (existing threshold). In
stateless mode, emit diff-first header + full tree (cost
is the diff lines duplicated, ~5–15% — acceptable on CPU
prefill at current snapshot sizes, and it puts the
decision-relevant lines where a 3B actually attends:
the top).

Expected effect, tied to verdicts: search-candidate and
menu-open shapes (candidates/menu items appear as `+`
lines at top with anchors) — the two shapes that killed
sets A/B; AMBIG duplicates separated by anchor; YES-BUT
and NO verdicts unchanged (they need actuator/observation
work, not presentation). This is a presentation change
only: same nodes, same grammar, same ids, so regression
suites should hold; measure on the next fresh unknown set
with/without, plus blind oracle rerun via the extractor.

## Bottom line

The oracle ceiling on D/H snapshots is low: a perfect
reader closes roughly the Zenity-dialog class plus
navigation guesses, not the majority. The binding
constraints remain observation completeness (target in
tree, labelled) and actuation semantics (pressable rows,
paste chords, copy verb), with setup-pack native drivers
as the proven bypass for gsettings-backed surfaces.
Policy improvement via shape rules is working; policy
improvement via bigger/distilled operators is not yet
the lever. Re-run this test blind (extractor + strong
reader) on each fresh set; when YES exceeds ~50% of
failures, revisit distillation.
