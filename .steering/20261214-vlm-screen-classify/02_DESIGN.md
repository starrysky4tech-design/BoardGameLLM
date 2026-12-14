# 設計

## 配置

| 場所 | 内容 |
|---|---|
| `core/protocols.py` | `VlmClient`(`docs/02` の定義) |
| `core/config.py` | `VlmConfig` と `GameConfig.vlm` |
| `infrastructure/vlm_client.py` | OpenAI 互換 API を呼ぶ実装 |
| `application/diagnosis.py` | 4 種類の分類(指示文、スキーマ)。`VlmClient` だけに依存 |
| `cli/main.py`、`cli/wiring.py` | `diagnose` コマンドと、停止後の呼び出し |

`AgentRunner` は変更しない。停止後に `execute_run` で呼ぶので、実行ループと安全装置に影響しない。

## 設定(`[vlm]`)

| 項目 | 既定 | 範囲 |
|---|---|---|
| `enabled` | `false` | - |
| `base_url` | `http://127.0.0.1:11434/v1` | ホストは `127.0.0.1` / `localhost` / `::1` だけ |
| `model` | `qwen3-vl:4b-instruct` | 空は不可 |
| `timeout_sec` | 180 | 10〜600(読み込み約 43 秒 + 推論約 21 秒の実測に余裕を足した値) |

画像は幅 1280px に縮小して渡す(測定と同じ条件)。定数とし、設定にしない。

## 依存

`docs/03` は `openai` SDK を予定しているが、呼ぶのは 1 つの API だけなので標準の `urllib` を使い、依存を増やさない。実装時に `docs/03` を合わせる。

## エラー

接続失敗、時間切れ、スキーマ不一致は `VlmError`(`core/errors.py`)。呼び出し側は「VLM を利用できません」と表示し、分類を残さずに続ける。

## テスト

- 偽の HTTP 応答で `vlm_client`(正常、壊れた JSON、接続失敗、時間切れ)
- 設定の境界値と、外部ホストの拒否
- 偽の `VlmClient` で、停止理由ごとに呼ぶ・呼ばないこと
- 実モデルでの確認は、測定に使った 25 枚で 23 枚以上になること(通常のテストには含めない)
