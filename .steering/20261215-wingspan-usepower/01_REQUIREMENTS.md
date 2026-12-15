# 要求内容: Wingspan の executor の UsePower 対応

## 背景

実機の executor は `UsePower` と `TuckCard` に未対応で、決定を挟む能力は常にスキップしていた。

## 今回やること

保存済みの実画面で、案内から確定までの流れを確かめられる 2 種類を実行できるようにする。

| kind | 鳥の例 | 根拠の画面(`datasets/raw/wingspan/feasibility/`) |
|---|---|---|
| `tuck_from_hand_then_gain` | コマツグミ、ノドジロハリオアマツバメ | `158_ok`、`159_tuck`、`160_tuck_ok`、`286` |
| `gain_feeder_cache` | ドングリキツツキ、シマセゲラ | `161_next`、`163a`、`162_reroll` |

## やらないこと

- `tuck_from_hand_then_lay`、`discard_food_tuck_from_deck`: 後続の画面を観測していない
- 餌箱の振り直し、「取る」の選択
- 実機の操作(実機での確認は、対局の開始の許可を得てから別に行う)

## 受け入れ条件

- 案内の種類、画素の状態が想定と違えば、確定を押さずに止まる
- Wingspan のテスト、ruff、mypy、lint-imports が通る
