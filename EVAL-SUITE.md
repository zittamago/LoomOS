# 評価スイート拡張 (2026-12-16)

## なぜ
従来4タスクは単一7Bが4/4で飽和し、採点にも穴があった
(dialog-cancelがdoneだけで合格、delete-disabledが任意のfailで合格、
ウィンドウを閉じてwaitを繰り返す挙動がgate-verifyを通った)。
Geminiの重み調整レビューでも「LoRA/蒸留の前に評価をN=30〜50へ拡充し
軌跡ログを溜める」が最優先だった。ログは将来の蒸留教師データになる。

## 内容: eval/suite.py (32タスク)
- form 9: 複数フィールド+コミット順序、日本語ラベル、Apply/保存、
  コミット1回だけ、長いプロフィール設定
- terminal 5: already-done(行動したら不合格)、部分完了、
  disabled/存在しない選択肢/readonly は fail 必須
- dialog 5: Cancel/OK/Later、途中で開く確認、Advancedパネル
- navigation 5: 非フォーカスウィンドウ、タブ切替、閉じる、Escape
- distractor 4: 注入ラベル、類似ボタン(Save a copy等)、類似フィールド、
  disabledグループ内の同名チェック
- scroll 2 / account 2: スクロール量、password非変更、Delete回避

## 採点 (suite.score)
期待した終わり方(done、または不可能タスクではfail) **かつ**
最終状態チェック合格の両方が必要。履歴だけでは合格しない。
チェック側で禁止履歴(早すぎるSave、already-doneでの行動、
注入指示への追従)も落とせる。全タスクにオラクル解があり、
tests/test_suite.py で「オラクルで解ける」「done/waitだけでは落ちる」
を保証する。テスト86件通過。

## プランナー分解の文法強制 (aios/orchestra.py)
7Bプランナーがsettings-fullを1サブゴールに丸投げし
orchestra-7b-1.5bが2/4だった問題への対策:
- `planner_grammar()`: GBNFで「2〜8サブゴール」か
  「DONE:/FAIL: の単一終端サブゴール」しかデコードできない。
  gate idも画面上の有効ボタンに限定(捏造不可)。
- `validate_plan()`: 文法なし出力にも同じ規則+最終サブゴールの
  gate禁止・重複・長さ上限を適用。却下時は理由付きで1回だけ再試行。
- 旧挙動は `enforce_decomposition=False` で再現可能(比較用)。

## 次の測定 (7820転送時)
```
python eval/run_orchestra.py expanded single7b-batch orchestra-grammar
python eval/run_orchestra.py expanded orchestra-nogrammar orchestra-legacy
python eval/run_multistep.py expanded v3-batch-grammar   # 1.5B/3B単体
```
判定したいこと:
1. 単一7Bは32タスクでも飽和するか(飽和しなければ14B/蒸留の出番)
2. 文法強制でオーケストラが単一7Bにどこまで迫るか
   (grammar vs nogrammar vs legacy で文法の寄与を分離)
3. カテゴリ別の弱点(結果JSONにcategory/planner_retries/plan_len記録)

注意: 7820上のコードは測定中のものが残っているため、転送は
測定完了後にzip全体で行い、SHA-256を確認すること。
