# 要求内容

## 概要

停止した画面を、ローカルの Qwen3-VL-4B で menu / play / dialog / result に分類し、記録に残す(F8 の一部)。

## 背景

無人で続けて実行すると、停止の原因を画像を 1 枚ずつ開いて調べることになる。分類が記録にあれば、先に仕分けできる。
測定(`.steering/20261213-llm-vlm-measurement/RESULT.md`)では 4B が 25 枚中 23 枚、約 21 秒だった。

## 受け入れ条件

- [x] `bglm diagnose <画像 または run_id>` が分類を表示する。run_id のときは実行ログに `diagnosis.json` を残す
- [x] 設定で有効にした場合、`UNKNOWN_SCREEN` / `LOW_CONFIDENCE` / `NO_SCREEN_CHANGE` / `REPEATED_STATE` の停止後に自動で分類する(既定は無効)
- [x] 接続先が自分の PC でなければ、設定の読み込みで止める
- [x] VLM に接続できない、応答がスキーマに合わない場合も、停止理由と終了の動きは変わらない
- [x] 分類の結果は入力の判断に使わない

## 前提・仮定

- 対象の自動実行は `AgentRunner` を通るもの(`bglm` の CLI、`scripts/kna/play_games.py`)。Monopoly などの独自ループは `diagnose` に画像を渡して使う — 根拠: `scripts/`、`plugins/monopoly/runtime.py`

## スコープ外

- `VlmReader`(要素の読み取り)、カードの読み取り、鳥表の下書き
- 分類結果にもとづく操作や復帰
