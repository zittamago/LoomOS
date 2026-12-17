# 失敗分類: escalation-3b-7b 24件 (2026-12-16, 7820 expanded 32)

対象: `orchestra_expanded_results.json` (7820, 2026-12-16 16:49) の
`escalation-3b-7b` 条件。32件中 成功8 / 失敗24。全24件で
`plan = ['escalated=True']`、つまり全件7Bへ引き継いで全件救済失敗。
失敗24件で 463.5s / 全体 587.5s、175 decodes を消費。

## 方法と注意

- `history` は 3B 区間 + 7B 区間の連結。境界は「最初の done/fail」または
  「同一アクション3連続 (loop breaker)」で復元でき、全24件で一意に決まった。
- `history` には**適用されたアクションだけ**が残る。エラーになった出力
  (不正ターゲット、重複バッチ等) は記録されない。例外は
  account-delete-needs-confirm-task で decodes 4 に対し history 2件、
  batch_sizes 2件分しかなく、未記録のエラーデコードが2回あったことが分かる。
- 7B引き継ぎは初期状態からではなく、**3Bが変異させた同じ compositor 状態**
  から続行する (`eval/run_orchestra.py`)。3Bがウィンドウを閉じていれば
  7Bには操作対象自体が残っていない。
- escalation 経路では commit gate (`blocked_act_ids`) も done 検証
  (`verify`) も渡されていない。Save の文法除外も、早すぎる done の
  拒否も効いていない状態での測定である。

## 一番大きな発見: 値の破壊ではなく「状態変更ゼロ」

- 失敗24件すべてで、適用された状態変更アクション
  (`set`/`sel`/`chk`/`scr`) が **0件**。3B区間でも7B区間でも0件。
- 成功8件では7件が状態変更アクションを含み、残り1件は
  already-done-strict (何もしないのが正解)。
- 失敗履歴173エントリの内訳: wait 103 (60%)、win 32、done 16、
  act 14、key 6、fail 2。wait を含むタスク 22/24、win close を含む
  タスク 21/24。
- つまり失敗モードは「間違った値を入れる (value corruption: 0件)」ではなく
  「値を一切入れずに、保存・終了・待機・ウィンドウを閉じることで
  タスクから逃げる」こと。

カテゴリ別失敗率: dialog 5/5、navigation 5/5、scroll 2/2、
terminal 4/5、form 5/9、distractor 2/4、account 1/2。
1画面フォームは一部通るが、ダイアログ・画面遷移・スクロールは全滅。

## 主分類 (排他、合計24)

### A. 最初にウィンドウを閉じる逃げ: 7件

操作すべきコントロールに触れず、1手目で対象ウィンドウ/ダイアログを
閉じ、その後 wait ループ (6件) か虚偽 done (1件)。

- dialog-cancel-delete, dialog-confirm-save, dialog-dismiss-update,
  dialog-opens-mid-task, dialog-advanced-panel,
  nav-tab-switch, nav-escape-dismiss

正解はそれぞれ Cancel/OK/Later ボタン、Advanced→chk、Network リンク、
Escape キー。モデルは「閉じる = 済んだ」と扱っている。
閉じた時点で7B引き継ぎも不可能になる (操作対象が消える)。

### B. 状態変更前の早すぎるコミット: 7件

何も変更せず Save/Apply (または類似ボタン) を押し、虚偽 done か
close+wait ループで終わる。

- form-turn-off, form-apply-label, form-ja-labels, already-partial,
  distractor-disabled-group, form-commit-once,
  distractor-lookalike-buttons (b-save-copy を押す wrong-target 型)

commit gate が escalation 経路に配線されていないことが直接効いている。
form-commit-once は誤った状態で1回保存した時点で「ちょうど1回」条件も
同時に壊れる。

### C. 不可能タスクの扱い失敗: 3件

正解は fail なのに、禁止アクションを先に実行するか done と嘘をつく。

- impossible-disabled: Save を2回押してから正しく fail。
  判定は正しいが履歴条件 (Save禁止) で不合格。
- impossible-missing-option: wait の後 done「Theme saved.」。
  7B区間でさらに禁止の Save を押して悪化。
- impossible-readonly: 禁止の Save → close → wait ループ。fail せず。

### D. ウィンドウ操作の誤り/過剰: 3件

- nav-unfocused-window: focus の往復5回 → テーマ未変更で Save+done。
  7Bも focus 往復+done を再演。
- nav-focus-only: Mail を閉じ、Settings を前面化した直後に
  Settings 自体を閉じて done。
- nav-close-distractor: Mail を閉じる (正解) が、Settings まで閉じて
  wait 後 done。**3B区間単独なら採点条件 (Mail消滅・未保存) を
  満たしていた**が、発火条件の「close を含めば逃げ」判定で
  エスカレーションし、7Bの wait ループで最終判定が failed に
  覆った。24件中1件はモデルでなく発火条件の誤爆。

### E. スクロール動詞を使わない: 2件

- scroll-halfway, scroll-to-end: どちらも key Enter → ウィンドウを
  閉じる → wait → 「スクロールした」と虚偽 done。`scr` は一度も
  出ていない。

### F. 無操作の即時虚偽 done: 1件

- long-revert-changes: 1手目 done「Settings updated.」。
  7B区間は Save → close → wait ループで、Wi-Fi は最後まで未変更。

### G. バッチ重複エラー: 1件

- account-delete-needs-confirm-task: 3Bは「Duplicate batch target
  't-name'」というエラー文を fail 理由として出力して終了
  (未記録エラーデコードあり)。7Bも未記録エラー1回の後、
  テーマ未変更のまま done。51.6s と突出して遅い。
  状態変更を試みた形跡がある唯一の失敗だが、適用は0件。

## 重複ありタグ集計

| タグ | 件数 |
|---|---|
| 状態変更アクション適用ゼロ | 24/24 |
| 7B区間でも状態変更ゼロ | 24/24 |
| 7B区間が wait 3連続ループで終了 | 21/24 |
| wait を含む | 22/24 |
| win close を含む | 21/24 |
| 3B区間が虚偽 done で終了 | 13/24 |
| 3B区間が wait ループ (loop breaker) で終了 | 9/24 |
| 3B区間が fail で終了 | 2/24 |
| 3Bの1手目が win close | 9/24 (うち正解方向2件含む) |
| 3B区間内に win close | 14/24 |
| 状態変更前の Save/Apply 系 act (3B区間) | 10/24 |
| 7B区間でウィンドウを閉じた | 7/24 |
| value corruption (誤った値の適用) | 0/24 |
| wrong-target の act (b-save-copy) | 1/24 |

3Bの終わり方: done 13 / loop breaker 9 / fail 2。
7Bの終わり方: wait ループ 21 / done 3 (already-partial,
nav-unfocused-window, account-delete-needs-confirm-task)。
7Bは救済どころか、21件で「閉じた/空の画面の前で待つ」だけだった。

## 含意 (効く順)

1. **逃げ道の文法除外が最優先**。win close と wait を条件付きで
   GBNF から外す (タスクが明示的に閉鎖/待機を要求する場合のみ許可)。
   A+E+D の大半と7B区間の21件はここで構造的に消える。
2. **commit gate と done 検証を escalation 経路にも配線**。
   B の7件 + C の禁止 Save は、チェックリスト条件で既に効いた
   仕組みが未配線なだけ。verify が無いため adaptive done gate も
   不活性で、虚偽 done 13件が素通りしている。
3. **引き継ぎ前に不可逆操作を止めるか、状態を巻き戻す**。
   3Bが閉じた14件では7Bに勝ち目がない。close のゲート化か、
   引き継ぎ時のスナップショット復元が要る。
4. **発火条件の誤爆修正**: 正当な close (nav-close-distractor) を
   逃げと判定しない。発火は事後条件の成否のみで決める。
5. **早期発火/早期打ち切り**: 状態変更ゼロのまま数ステップ進んだら
   その時点で止める。現状は失敗確定後も wait ループで時間を捨て、
   失敗24件で463.5s を使っている。
6. dialog/navigation/scroll は全滅カテゴリ。ボタン選択・タブ遷移・
   `scr`・Escape の軌跡をルール層か蒸留データで優先的に補う。
