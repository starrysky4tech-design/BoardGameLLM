# タスクリスト

## タスク完了の原則

このファイルは作業の正式な進捗記録である。全タスクが `[x]` になるまで作業を続ける。
タスクは完了した直後に 1 件ずつ `[x]` にする。技術的な理由(方針の変更で不要になった等)以外でスキップしない。

---

## フェーズ1: 共通基盤

- [x] `application/snapshot.py`(`Snapshot`、`dump` / `load`、制限付きの読み込み)と単体テスト
- [x] `core/protocols.py` に `ReplayablePlugin`、`RunSink.save_memory`、`RunReader.memory`
- [x] `infrastructure/run_logger.py` に `memory.pkl` の読み書きと単体テスト
- [x] `application/runner.py` で認識の直前の状態を保存し、単体テストを足す
- [x] `application/replay.py` で読み戻し、単体テストを足す(2 手目の一致、古いログ)

## フェーズ2: Colt Express と Wingspan

- [x] Colt Express: 記憶の保存と読み戻し、思考を 1 つにする
- [x] Wingspan: 記憶の保存と読み戻し(乱数はプラグインが持って思考に渡す。思考の側は変えていない)
- [x] 両ゲームの統合テストで、全部の手と `--step N` の一致を確かめる

## フェーズ3: ほかのプラグイン

- [x] King & Assassins: 認識器の印を `Memo` へ移し、記憶を保存する
- [x] Maquis: 横ずれと乱数を保存し、思考を 1 つにする(既存の統合テストは、成功する手が無い台本なので 1 件の記録の一致まで。記憶の往復は `tests/plugins/test_snapshot_memory.py`)
- [x] Hive: 乱数を保存し、思考を 1 つにする

## フェーズ4: 検証とドキュメント

- [x] `.\scripts\check.ps1`
- [x] `docs/02` の「データ保存形式」「RunLogger / Replayer / EvalHarness」を更新
- [x] `docs/04` の実装ファイル一覧を更新
- [x] 実装後の振り返り(このファイルの下部に記録)

---

## 実装後の振り返り

- **完了日**: 2026-12-10
- **計画との差**
  - 乱数は、思考に取り出し口を足さず、プラグインが `random.Random` を持って思考に渡す形にした(思考の側は変更なし)
  - `cli/wiring.py` の `ConsoleSink`(`RunSink` を包むクラス)にも `save_memory` が要った。設計で挙げ忘れていた
  - `run_logger.py` の読み書きは、専用のテストを足さず、`test_snapshot.py` が実物の `RunLogger` / `FsRunReader` を通して確かめる
  - Maquis の既存の統合テストは成功する手が無いので、2 手目以降の一致はドライランでは確かめていない(記憶の往復だけ確認)
- **確かめていないこと**: 実機で残した実行ログでのリプレイ。King & Assassins、Maquis、Hive の、実画面を使った 2 手目以降の一致
- **申し送り**: プラグインに認識と実行の間の記憶を足すときは、`snapshot_memory` / `restore_memory` にも足す(足し忘れは、リプレイの不一致で分かる)

### 追記(2026-12-10): 実画面の通しで見つかった不具合

- King & Assassins の実機の記録を実行ループに通すと、捕らえた市民が増えた手からリプレイが不一致になった
- 原因: 集合の反復の順は作り方で変わるため、状態を読み戻すと、ログに書く順が変わる
- 対応: `jsonable` で集合を並べ替える。テストは `tests/plugins/kna/integration/test_dry_run.py` と `test_serialization.py`
