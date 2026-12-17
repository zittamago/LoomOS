# Geminiレビュー要約（2026-12-15、Taskモード、Neon）

セッション: https://gemini.google.com/app/f67d9b8ea6210eb6
zipは中身が読めず、結合bundle.txtを添付して実施。Muse側レビューも並行実施し、指摘は概ね一致。

## 重大指摘
- agent.py: 履歴・エラーがプロンプトに入らず、temperature=0で同じ失敗を繰り返し無限ループ。demoは裏口グローバル状態で通っていた
- actions.py: 不正エスケープで json.JSONDecodeError が未捕捉、ループが落ちる
- fail動詞がなく、done自己申告を信じる
- 全体単一revは実環境（時計・通知・プログレス）でライブロック。対象ウィンドウ/ノード単位の検証が要る
- ID重複未検査、ID文字種とGBNF規則名（_不可）の不整合、実IDの安定マッピング不在
- 祖先disabled/modal/visible未伝播、フォーカス・キー操作・ロール不足、demoのrev二重増加
- GBNF歪み: disabled要素が候補から消え無関係ボタンへ確率質量が流れる、verb-firstプレフィックスロック、未制限string/wait、思考トークン剥奪、文法コンパイルコスト
- 評価: ok_correctがvalidと独立（偽陽性）、タスクが簡単すぎる、few-shotなしでGBNFなし条件が不利、マルチステップなし、実トークナイザ/レイテンシ未計測

## 今夜実装したもの（v2）
fail/key/chk冪等化、履歴・エラー注入、ループブレーカ、done verifier、
ID不変条件・重複拒否、祖先disabled伝播、secretマスク、destructiveゲート、
selクォート形式、GBNF安全化（規則名連番・JSON安全文字列・数値上限）、
評価採点修正＋ネガティブ/冪等タスク追加、system/user分離、実トークン数・生成時間ログ。
テスト39件通過。

## 未実装（次回以降）
- revの対象単位化（win_rev＋ノード指紋）と再ベース
- 実コンポジタ接続（Wayland/AT-SPI、安定IDマッピング、座標フォールバック）
- ロール拡張（tab/menu/radio/slider/dialog、readonly/password等の一部は実装済み）
- 評価30件＋マルチステップ5本、カテゴリ別集計、GPU実行とCPUレイテンシ分離
- プロンプトキャッシュ最適化の実測、文法コンパイル時間の計測
