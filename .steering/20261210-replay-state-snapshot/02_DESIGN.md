# 設計書

## 方針

**認識を呼ぶ直前の「直前の局面・プラグインの記憶・乱数の位置」を 1 つにまとめて保存し、リプレイはその手の前に読み戻す。**

手を順に流し直す方法は採らない。待ちの間の画像を保存していないので、記憶を作り直せない。
保存した状態を読み戻す方式なら、`--step N` も前の手に頼らない。

## 保存の形式

| 案 | 内容 | 判断 |
|---|---|---|
| **pickle(読み込みを制限)** | 型をそのまま保存する。読むときは `bglm` のクラスだけを許す | **採用**。プラグインごとの変換が要らない |
| JSON(今の `jsonable`) | 人が読める。型を戻す仕組みを新しく作る | 不採用。辞書の鍵が文字列になるなど、元の型に戻せない部分があり、ゲームが増えるたびに変換が要る |

pickle は、読むだけで任意の処理を実行できる形式なので、`find_class` を上書きして、
**`bglm.` で定義されたクラスだけ**を許し、それ以外(関数、モジュール、他のパッケージ)は拒否する。

## 構成

```
steps/000012/
├── frame_01.png
├── step.json         # 変えない
└── memory.pkl        # 追加。認識を呼ぶ直前の状態
```

### `application/snapshot.py`(新規)

- `Snapshot(previous, memory)`: 直前の局面と、プラグインの記憶(無ければ None)
- `dump(snapshot) -> bytes` / `load(data) -> Snapshot`: 制限付きの読み込み。拒否や型の不一致は `SnapshotError`

### `core/protocols.py`

```python
@runtime_checkable
class ReplayablePlugin(Protocol):
    def snapshot_memory(self) -> object: ...          # pickle にできる値
    def restore_memory(self, memory: object) -> None: ...
```

任意の拡張(`RecognitionDescriber` と同じ形)。記憶を持たないプラグイン(Kahuna、Hive の一部)は実装しない。
`RunSink` に `save_memory(step, data)`、`RunReader` に `memory(run_id, step) -> bytes | None` を足す。
`StepRecord` は変えない。

### 実行ループ(`runner.py`)

1. `observe` の直前に、`Snapshot` を **bytes にしておく**(認識と実行が記憶を書き換えるため)
2. その回の `StepRecord` を保存するときに、同じ手の番号で書く
3. 待ち(WAITING)の回は保存しない

### リプレイ(`replay.py`)

- `memory.pkl` があれば、`restore_memory` してから `observe(io, previous)` を呼ぶ
- 無ければ、今と同じ(`previous=None`)

### プラグイン側

| プラグイン | 保存する記憶 | あわせて必要な直し |
|---|---|---|
| Wingspan | 追跡の状態、読んだラウンド、乱数 | なし |
| Colt Express | 直前の手、乱数 | `strategy()` が毎回新しく作るので、1 つを持つようにする |
| King & Assassins | `Memo`、相手の手番を見た印、視点を戻した印 | 2 つの印を認識器から `Memo` へ移す |
| Maquis | 描画の横ずれ、乱数 | `strategy()` を 1 つにする |
| Hive | 乱数 | `strategy()` を 1 つにする |
| Kahuna | なし(`previous` は共通で保存) | なし |

乱数は `random.Random.getstate()` / `setstate()` で保存し、各思考に取り出し口を足す。

## エラーハンドリング

- 状態を bytes にできないときは、例外をそのまま出す(欠けた記録を黙って残さない)。各プラグインのテストで確かめる
- 読めないとき(古い形式、許していないクラス)は `ReplayError` にして、理由を表示する

## テスト戦略

- 単体: `snapshot.py`(往復、`bglm` 以外のクラスを拒否)、`runner`(記憶が書き換わる前の値が残る)、`replay`(偽ゲームで、`previous` が要る 2 手目が一致。古いログも再実行できる)
- 単体: 各プラグインの `snapshot_memory` → bytes → `restore_memory` の往復
- 統合: Wingspan と Colt Express のドライランで、全部の手が一致(今は 1 手目だけ)

## セキュリティ・性能

- `runs/` は Git 管理外。他人のログを読み込んでも、`bglm` のクラス以外は作れない
- 1 手あたり数 KB 程度。画像(1 枚で数 MB)に比べて無視できる

## ドキュメントの変更(この設計の承認に含める)

- `docs/02`: 「データ保存形式」に `memory.pkl` を足し、「RunLogger / Replayer / EvalHarness」に読み戻しの 1〜2 文を足す
- `docs/04`: 実装ファイル一覧に `application/snapshot.py` を足す

## 実装の順序

1. `snapshot.py` と共通基盤(protocols、runner、replay、run_logger)
2. Colt Express と Wingspan、統合テストで全部の手の一致を確かめる
3. King & Assassins、Maquis、Hive
4. ドキュメント、全体の検証
