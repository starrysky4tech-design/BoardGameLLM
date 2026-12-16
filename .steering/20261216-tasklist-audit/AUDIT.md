# tasklist 棚卸し(2026-12-16)

15 本の `03_TASKLIST.md` の未チェック約 330 件を、実装の有無で分類した。確認の方法は、タスクが名指しするファイルの実在、`tests/` の対応ファイル、今日の `ruff` / `format` / `mypy` / `lint-imports` / pytest(common 379・coltexpress 350 件通過)。実機の確認が要る項目は、実機で確かめていないので触っていない。

## 今回チェックを入れたもの(証拠あり)

- `20261102-monopoly-log-reader`: `logic/events.py`、`test_dice.py`、`test_log_reader.py` の作成(ファイルとテストが実在)
- `20261030-phase1-kahuna`: ruff・format・mypy・lint-imports の確認(2026-12-16 に全体で通過)

## 計画が実装とずれている(チェックではなく計画の更新が要る)

| 計画 | ずれの内容 | 推奨 |
|---|---|---|
| `20261101-monopoly-vision` | `vision/templates.py` が無い。Log の読み取りは `monopoly-log-reader` の計画に置き換わり、`log_reader.py` は実在 | 該当タスクに「log-reader へ置換」と注記して閉じる |
| `20261102-monopoly-runtime` | `logic/tracker.py`・`adapter.py`・`vision/recognizer.py`・`describe.py` が無い。実際は `runtime.py`(作業用の実行ループ)で進んだ | 残 55 件のうち、実機の座標確認以外は「`GamePlugin` 化(handoff 11)」へ移して閉じる |
| `20261111-phase-jaipur` | 計画の `logic/bar_text.py`・`rules.py`・`vision/*` が無い。実際は `engine.py`・`ismcts.py` など logic 側だけ先に作った(ファイル名の差。`rules.py` に当たるのは `engine.py`)。設計(01・02)の承認は、別セッションで 2026-12-16 に取得済み | `vision/*` が未着手である点を、tasklist の残項目として管理する |
| `20261112-phase-nature` | `src/bglm/plugins/nature/` 自体が無い。docs と実機の観測記録だけ。設計の承認は 2026-12-16 に取得済み | 実装は未着手として扱う |

## 実装済みの疑い(チェック漏れの可能性。確認してから閉じる)

- `phase1-kahuna` 109 行目(山札から引く・捨てる・杖コマ除去の操作): 記憶上は、捨てる手順と杖コマ除去の手順が 2026-10-31 に実機で確認済み
- `phase-coltexpress` の `round_cards.json` の項目: ファイルは実在。未観測の 5〜6 人用 7 枚の記載が残っているかを確認する
- `phase-maquis` の `actions.json` 反映の項目: 一部済みと本文に書いてある。残りの `data/missions.json` は未作成

## 本当に未了(実機・ユーザー立ち会いが要る)

- Kahuna: 評価セットの追加、`auto` での完走、KPI 計測(完走率8割・勝率5割・30秒/手・誤操作2%)
- Hive: 駒の移動と終局の実機確認、Beginner との対局、KPI 計測
- Monopoly: cash-reader の局 B 評価、log-reader の画像収集と評価、handoff の 3・4・6〜12 番、speedup の実測(取得時間・100 手連続)
- ColtExpress・Jaipur(SOLO 1 マッチ)・KNA・Maquis・Wingspan: `RESULT.md` の「未確認」項目の実機観測
- Wingspan: `goals.json`・`vision/goals.py`・`vision/hand.py`(手札)・素材のテンプレート作成、AI との 1 ゲーム人手なし完走

## 全プラン共通の未了

- 各プランの「実装後の振り返り」が 5 本で未記入(hive・monopoly-autoplay-handoff・jaipur・nature・wingspan)
- `docs/04` の実装ファイル一覧の更新(kahuna・hive・log-reader)
- pytest 全件の確認(2026-12-16 実施、領域別): common 379・coltexpress 350・monopoly 631・kahuna 234(実機用 3 件は対象外)・maquis 171・kna 100・jaipur 70・hive 59・snapshot 9、wingspan 30 ファイルすべて成功。失敗 0。wingspan の統合テスト(`test_recorded_game` 77 秒、`test_dry_run` 150 秒)は OCR が CPU を使い切るため、並列実行すると数十倍遅くなる。**領域ごとに順に実行すること**

## 2026-12-16 追記(B1〜B4)

- **Monopoly の `MonopolyPlugin` は骨組みのまま**(`recognizer`・`rules`・`strategy`・`executor` が `NotImplementedError`)。`bglm run --game monopoly` は使えず、`runtime.py` の作業用ループで動かしている。handoff の 11 番が本当の未了項目
- 「実装後の振り返り」が未記入の 5 本は、いずれも作業が終わっていない(hive は Go/No-Go 未判断、handoff は項目 3〜12 が未了、jaipur・nature・wingspan は進行中)。完了していない計画に振り返りは書かない。完了時に記入する
- `docs/04` の実装ファイル一覧に 133 件を追記した(ColtExpress・Jaipur・KNA・Maquis・Monopoly・Wingspan と `cli/wiring.py`)
