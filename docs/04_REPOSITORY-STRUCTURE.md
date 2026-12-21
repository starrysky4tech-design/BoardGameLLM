# リポジトリ構造定義書 (Repository Structure Document)

> **本書が単一情報源とする範囲**: ファイル配置、命名規則、依存ルール、実装ファイル一覧。
> レイヤーの責務と理由は `03_ARCHITECTURE-DESIGN.md`、各コンポーネントの内容は `02_FUNCTIONAL-DESIGN.md` を参照すること。

パッケージ名は `bglm` とする。実装前の計画であり、`src/` 以下は実装時に本書へ合わせて作成する。

## プロジェクト構造

```text
BoardGameLLM/
├── src/bglm/               # ソースコード
│   ├── cli/                # コマンド
│   ├── application/        # 実行ループ、リプレイ、評価
│   ├── infrastructure/     # 画面取得、入力、VLM、ログ保存
│   ├── toolkit/            # 認識の共通部品
│   ├── core/               # データモデル、Protocol
│   └── plugins/            # ゲームごとのプラグイン
│       ├── kahuna/
│       ├── hive/
│       ├── coltexpress/
│       └── ssb2/
├── tests/                  # テスト
│   ├── common/             # 共通基盤のテスト(ゲームを問わない)
│   └── plugins/<game>/     # ゲーム固有のテスト
├── config/                 # ゲームごとの設定、キャリブレーション結果
├── scripts/                # 開発補助スクリプト(common/ と <game>/)
├── notebooks/              # クラウドGPUでの学習(F9)
├── docs/                   # プロジェクトドキュメント
├── .steering/              # 作業単位のドキュメント
├── assets/                 # テンプレート画像(Git管理外)
├── models/                 # CNNの重み、LoRA(Git管理外)
├── datasets/               # 評価セット、学習データ、撮影素材(Git管理外)
├── runs/                   # 実行ログ(Git管理外)
├── cache/                  # マップの地形キャッシュ(Git管理外)
├── apk/                    # 取得したAPK(Git管理外)
└── pyproject.toml
```

## ディレクトリ詳細

### src/bglm/ (ソースコード)

#### cli/

**役割**: `docs/02` の「CLI設計」のコマンドを実装する。

**依存関係**:
- 依存可能: `application`、`infrastructure`(組み立てのみ)、`core`
- 依存禁止: `plugins` の内部モジュール

#### application/

**役割**: ゲームに依存しない実行の制御。

**依存関係**:
- 依存可能: `core`
- 依存禁止: `plugins`、`infrastructure` の具象クラス

具象クラスは `cli` が組み立てて渡す。プラグインは `registry.py` が設定のゲーム名から動的に読み込む。

#### infrastructure/

**役割**: 外部とのやり取り。

**依存関係**:
- 依存可能: `core`
- 依存禁止: `application`、`plugins`、`cli`

#### toolkit/

**役割**: 複数のプラグインが使う認識の部品。

**依存関係**:
- 依存可能: `core`
- 依存禁止: `application`、`infrastructure`、`plugins`、`cli`

#### core/

**役割**: 共通のデータモデルと `Protocol`。標準ライブラリ、NumPy、pydanticのみ使う。

**依存関係**:
- 依存禁止: `bglm` の他のすべてのパッケージ

#### plugins/

**役割**: ゲームごとの `GamePlugin`。ゲームごとに次の構成とする。

```text
plugins/<game>/
├── __init__.py             # GamePluginの実装と公開
├── logic/                  # ルールと思考。画面に依存しない
├── vision/                 # 認識と操作変換
└── data/                   # 静的データ(JSON)
```

**依存関係**:
- `logic` の依存可能: `core`、同じプラグインの `logic`
- `logic` の依存禁止: `vision`、`toolkit`、OpenCV、`infrastructure`
- `vision` の依存可能: `core`、`toolkit`、同じプラグインの `logic`
- 依存禁止: 他のプラグイン

### tests/ (テスト)

共通基盤のテストとゲーム固有のテストを、最上位で分ける。どちらも中は同じ種別(`unit/`、`integration/`、`device/`)で分ける。

```text
tests/
├── common/                     # 共通基盤。ゲームのコードを import しない
│   ├── unit/                   # src/bglm/ の core・application・infrastructure・toolkit・cli と同じ構造
│   │                           # test_import_contracts.py(依存方向)、test_package.py もここ
│   ├── integration/            # 偽のゲームでの結合(Runner + Logger など)
│   └── support/                # 偽のゲームと共有の組み立て補助(fake_game.py)
└── plugins/
    └── <game>/                 # ゲーム固有。他のゲームのテストを import しない
        ├── unit/{logic,vision}/    # src/bglm/plugins/<game>/ と同じ構造
        ├── integration/            # そのゲームの録画や実プラグインを通す結合
        ├── device/                 # 実機やゲームが必要なテスト(-m device で実行)
        ├── support/                # そのゲームの盤面組み立て補助(helpers.py)
        └── fixtures/               # 自作の盤面データなど、Git管理してよいもの
```

| 種別 | 内容 |
|---|---|
| `unit/` | 単一モジュールのテスト |
| `integration/` | 複数モジュールの結合。実機なし |
| `device/` | 実機やゲームが必要なテスト。`device` マーカーで通常の実行から外す |
| `support/` | 複数のテストが共有する偽物と組み立て補助。共通は `tests/common/support/`、ゲーム固有は `tests/plugins/<game>/support/` |

import は `tests.common.support.fake_game`、`tests.plugins.<game>.support.helpers` の形で書く。

### docs/ (ドキュメント)

| ファイル | 内容 |
|---|---|
| `01_PRODUCT-REQUIREMENTS.md` | プロダクト要求定義書 |
| `02_FUNCTIONAL-DESIGN.md` | 機能設計書 |
| `03_ARCHITECTURE-DESIGN.md` | 技術仕様書 |
| `04_REPOSITORY-STRUCTURE.md` | リポジトリ構造定義書(本書) |
| `05_DEVELOPMENT-GUIDELINES.md` | 開発ガイドライン |
| `06_GLOSSARY.md` | 用語集 |
| `ideas/` | 検討メモ、ルールブックPDF(PDFはGit管理外) |

### config/ (設定)

```text
config/
├── kahuna.toml             # 接続先、閾値、読み取り手段の順序
├── hive.toml
├── ssb2.toml
└── calibration/
    ├── kahuna-1080x2432.json
    ├── hive-1080x2432.json
    └── ssb2-<解像度>.json
```

### scripts/ (スクリプト)

```text
scripts/
├── check.ps1               # lint、型検査、依存方向、テストを一括実行する
├── common/                 # ゲームを問わない道具
│   ├── adb_capture.py      # 端末の画面取得・タップ・速度測定
│   ├── win_capture.py      # PCウィンドウの取得・クリック・キー
│   ├── vram_log.py         # GPUメモリ使用量の記録
│   ├── observe.py          # 入力を送らず画面を保存する(--game で指定)
│   ├── record_session.py   # 人が遊んでいる間の画面の記録(素材集め)
│   └── step_once.py        # 実機で1手だけ、認識 → 思考 → 操作(--game で指定。GamePlugin の形のゲーム)
└── <game>/                 # そのゲーム専用(kahuna: 認識素材の収集・テンプレート作成など。coltexpress: テンプレート作成、評価セットでの認識の採点、自己対戦による方針の比較、画面の撮影、対局の開始(`start_game.py`)と終局後の後始末(`finish_game.py`、画面送りは `flow.py`)。wingspan: 対局の開始(`start_game.py`)と終局後の得点の記録(`finish_game.py`)、画面の撮影(`shot.py`)と切り出し(`crop.py`)、評価セットでの認識の採点、テンプレート作成(桁・肖像の印)、模擬の端末への故障の混入による停止理由の集計(`fault_injection.py`))
    └── step_hooks.py       # step_once へのゲーム固有の差し込み(任意。kahuna: 引く操作が残っている印、hive: 初期状態から読む)
```

実行は `uv run python -m scripts.<common|game>.<名前>`。新しい道具は、ゲーム名が要るなら `<game>/`、`--game` で切り替えられるなら `common/` に置く。

### notebooks/ (学習、F9)

| ファイル | 役割 |
|---|---|
| `train_lora.ipynb` | KaggleとColabで共通に使う学習ノートブック |

## 実装ファイル一覧

本書が正本である。実装時に増減があれば本表を更新する。

### 共通基盤

| ファイル(`src/bglm/` 以下) | 主なコンポーネント |
|---|---|
| `cli/main.py` | CLIの入口 |
| `cli/wiring.py` | CLI の部品の組み立て(実機・ファイル・コンソールとの接続。`execute_run` は取得元と入力先を引数で受け取る) |
| `application/runner.py` | `AgentRunner`(止まる理由の詳細の記録、失敗した手の回復と回復の記録) |
| `application/safety.py` | `SafetyGuard` |
| `application/game_io.py` | `GameIo` の実行用とリプレイ用 |
| `application/serialization.py` | 手・盤面・認識結果をログに保存する形へ変換する |
| `application/replay.py` | `Replayer` |
| `application/resume.py` | 止まった実行の続きから、同じ対局を動かす(途中再開)。`snapshot.py` の直前の状態を読み戻す。再開した実行は完走の数に入れない |
| `application/snapshot.py` | 認識の直前の状態の保存と読み戻し(`bglm` のクラスだけを作る) |
| `application/evaluation.py` | `EvalHarness` |
| `application/registry.py` | `PluginRegistry` |
| `application/dataset.py` | `DatasetBuilder` |
| `application/diagnosis.py` | 停止した画面の分類 |
| `core/models.py` | `Frame`、`InputAction`、`Recognition`、`StepRecord`、`RunSummary`(`resumed_from`、`recoveries`)など |
| `core/protocols.py` | `ScreenSource`、`InputDriver`、`GamePlugin`、`RecoverableExecutor`(失敗した手の後に盤を戻せる executor)など |
| `core/errors.py` | 例外の定義 |
| `core/config.py` | 設定のモデル |
| `infrastructure/pc_window.py` | PC用の `ScreenSource` と `InputDriver` |
| `infrastructure/adb_device.py` | Android用の `ScreenSource` と `InputDriver` |
| `infrastructure/change_detector.py` | `ChangeDetector` |
| `infrastructure/run_logger.py` | `RunLogger` |
| `infrastructure/vlm_client.py` | `VlmClient` |
| `toolkit/calibration.py` | `Calibration` の共通処理 |
| `toolkit/template_reader.py` | テンプレートマッチングの `ElementReader` |
| `toolkit/ocr_reader.py` | OCRの `ElementReader` |
| `toolkit/cnn_reader.py` | 小型CNNの `ElementReader` |
| `toolkit/vlm_reader.py` | VLMの `ElementReader` |
| `toolkit/reader_chain.py` | 読み取り手段の段階的な実行 |
| `toolkit/images.py` | 画像ファイルの読み込み(日本語のパスでも読める)、グレースケール、領域 `(x0, y0, x1, y1)` の切り出し |
| `toolkit/matching.py` | テンプレートとの正規化相関(最大値と位置、山の列挙) |
| `toolkit/components.py` | 2 値画像の連結成分(箱・面積・重心) |
| `toolkit/waiting.py` | 「取得して確かめる。だめなら待って取り直す」(`poll`) |
| `toolkit/screen.py` | 取得画像の大きさ(SHG11 の横向き 2432x1080)と、その確認 |

### プラグイン

| ファイル(`src/bglm/plugins/` 以下) | 主なコンポーネント |
|---|---|
| `kahuna/__init__.py` | Kahunaの `GamePlugin` |
| `kahuna/logic/models.py` | `BoardDef`、`KahunaState`、`KahunaMove` |
| `kahuna/logic/rules.py` | Kahunaの `Rules` |
| `kahuna/logic/strategy.py` | Kahunaの `Strategy` |
| `kahuna/logic/simulation.py` | 両者の手札を持つ自己対戦(logic だけで1ゲームを完走する) |
| `kahuna/vision/recognizer.py` | Kahunaの `Recognizer` |
| `kahuna/vision/executor.py` | Kahunaの `MoveExecutor` |
| `kahuna/vision/alignment.py` | 画面の位置合わせ(端末の表示が録画と横にずれるため、認識の前に録画の座標へ戻す) |
| `kahuna/vision/screens.py` | 画面の種類の判別(固定位置の色とボタン文字のテンプレート) |
| `kahuna/vision/cards.py` | 場札と手札の名前の読み取り |
| `kahuna/vision/numbers.py` | 山札・ラウンド・得点の数字の読み取り |
| `kahuna/vision/glyphs.py` | 白い文字の切り出しと色のマスク |
| `kahuna/vision/sticks.py` | 盤上の杖コマの検出 |
| `kahuna/vision/stones.py` | 島のカフナコマの検出 |
| `kahuna/vision/templates.py` | 認識テンプレート(Git管理外の `assets/kahuna/templates/`)の読み込み |
| `kahuna/vision/describe.py` | 認識結果を評価セットの正解と比べる要素ごとの値に分解する |
| `kahuna/data/board.json` | 島と点線の定義 |
| `kahuna/data/strategy.toml` | 評価関数の重み |
| `hive/__init__.py` | Hiveの `GamePlugin`(`create_plugin`)。組み立てと公開だけ |
| `hive/logic/models.py` | `HexCoord`、`Color`、`Kind`、`Piece`、`HiveState`、`HiveMove` |
| `hive/logic/rules.py` | Hiveの `Rules`(配置、移動、ワンハイブ、滑り込み、勝敗、パス) |
| `hive/logic/strategy.py` | Hiveの `Strategy`(反復深化のアルファベータ) |
| `hive/logic/simulation.py` | 両者の手札を持つ自己対戦(logic だけで1ゲームを完走する) |
| `hive/vision/recognizer.py` | Hiveの `Recognizer`(盤を読み、直前の状態と合法手1手で照合する) |
| `hive/vision/grid.py` | マスの検出、画面座標 ↔ 軸座標の相互変換 |
| `hive/vision/pieces.py` | 絵の色から駒の種類を判定する(テンプレートは使わない) |
| `hive/vision/screens.py` | 画面種別の判定(盤を読んだ結果から、盤・盤なし・重なり・格子の不一致を分ける) |
| `hive/vision/stitch.py` | 左右へ寄せた複数の画面のマスを、1つの格子に継ぎ合わせる |
| `hive/vision/wide.py` | 盤が画面より広いときの読み取り(`WideBoardRecognizer`、`wide_read`)と寄せる操作(`pan_content`、`board_clipped`) |
| `hive/vision/executor.py` | Hiveの `MoveExecutor`(置く・動かす。Pass は未確認のため実行しない) |
| `hive/data/strategy.toml` | 評価関数の重み |
| `monopoly/sync.py` | 手番ごとの同期(Log・現金・所有・抵当・家を台帳へ反映し、全体盤と照合する。再同期。保存・再開) |
| `monopoly/runtime.py` | 実行ループ(`Agent`、`step`、`run`)。1 画面を判別して、判断し、操作を高々 1 つ送る。画面ごとの処理は `_HANDLERS` に集約。**`GamePlugin` の形にはまだしていない**(`.steering/20261104-monopoly-autoplay-handoff`) |
| `monopoly/logic/board.py`、`catalogue.py`、`cards.py` | 盤の 40 マス、28 の土地の定義(価格・賃料・建設費)、Chance / Community Chest。値は実機とルールブックで確かめた |
| `monopoly/logic/rules.py`、`engine.py`、`simulation.py` | ルールと、自己対戦(方針の比較用)。画面に依存しない |
| `monopoly/logic/policies.py` | 方針(`ExpectedValuePolicy`: 購入・競りの上限・建設・取引の価値)。購入と競りの上限は、同じ `deed_value` から出す |
| `monopoly/logic/decisions.py` | 実機の状態から、方針へ問い合わせる(`Decider`: 購入、入札、建設、取引の応答、保釈、資金調達) |
| `monopoly/logic/auction_bid.py` | 入札額(推定のすぐ上から入札、相手の現金と同額で落札、勝てないときは相手に払わせる入札) |
| `monopoly/logic/opponent_model.py` | 相手の入札の上限の推定(`BidModel`。対局中の観測から学習。観測が無い間は保守的) |
| `monopoly/logic/landing_odds.py` | 相手が次の手番で各マスに止まる確率(ダブルの振り直し、刑務所を含む)。建設の期待収益に使う |
| `monopoly/logic/reconcile.py`、`cash_check.py` | 台帳と全体盤の照合(差のある土地・色グループだけ直す)、現金の食い違いの扱い・金額の読めない競りの逆算 |
| `monopoly/logic/jail.py` | 刑務所の判断(釈放カード、保釈金、ゾロ目待ち)。基準はユーザー指示 |
| `monopoly/logic/funding.py` | 負債の資金調達の順序(揃っていない街の抵当 → 鉄道・会社 → 取引 → 家の売却) |
| `monopoly/logic/trade_advisor.py` | 取引の提案への応答(受ける・断る・対案) |
| `monopoly/logic/events.py` | Log の文型の解析(`parse_line`)。OCR の誤読(空白の欠落、`o`→`0`、`A`→`M`)を許す。読めない行は `UnknownLine` |
| `monopoly/logic/log_replay.py` | Log から位置・刑務所・GO の通過を追う。出目の行が無い移動(カード)は、「landed on」に合わせる |
| `monopoly/logic/ledger.py`、`state_update.py`、`snapshot.py` | 現金の予測(Log から)、所有・家・抵当の反映、画面の読み取りからの状態の組み立て |
| `monopoly/vision/screens.py` | 画面の種類の判別(固定位置のテンプレート照合。購入・競り・取引・建設・刑務所・負債・終了など)。盤の色の確認(端末の色補正) |
| `monopoly/vision/cash.py`、`dice.py`、`roll_reader.py` | 所持金(桁ごとのテンプレート)、ダイスの出目、誰が振ったか |
| `monopoly/vision/log_reader.py`、`dialog_reader.py`、`trade_reader.py`、`ocr_engine.py` | Log(RapidOCR)、購入・競りの文言、取引画面の双方の提供。RapidOCR のエンジンは `ocr_engine.py` で共有する |
| `monopoly/vision/board_geometry.py`、`board_scan.py` | 全体盤 1 枚の読み取り(射影変換、所有・抵当・ホテル・家の見積もり、所持金・出目と合わせた `observe`) |
| `monopoly/vision/bars.py`、`ownership.py`、`holdings.py` | 拡大盤・建設画面の所有者(土地の下の棒の色)・家・ホテル、色グループだけを開く読み取り(`read_group_houses`)、28 か所の読み直し(予備) |
| `monopoly/vision/executor.py`、`builder.py`、`property_manager.py` | 操作: Roll・End Turn・購入・入札・Forfeit・保釈・釈放カード・取引の応答 / 建設と家の売却(`builder.change_houses`。+ / − を押し、Make Changes) / 抵当・解除 |
| `monopoly/vision/navigation.py` | 盤・拡大盤・建設画面の移動の共通部品: 盤の通常の画面へ戻る(`return_to_board`)、色グループを開いて案内を消す(`open_group`)。通知の OK などの共通の座標・待ち秒 |
| `monopoly/data/screens/` | 画面判別のテンプレート |
| `monopoly/data/digits/`、`monopoly/data/yen/` | 所持金の数字(0〜9)と ₼ のテンプレート。`scripts/monopoly/build_digit_templates.py` で、ラベル付き画像から作る |
| `maquis/logic/models.py` | Maquis の手(`Place`、`Resolve`、`EndPhase`)、`MaquisState`、`Resources`、`Phase` |
| `maquis/logic/rules.py` | Maquis の `Rules`(確認済みの範囲: 配置、巡回の出現、確認済みの行動、帰還と捕縛、敗北。任務・士気は未実装) |
| `maquis/data/actions.json` | 実機で確かめた地点の行動(医者・食料品店・カフェ、任務Bの★2つ) |
| `maquis/vision/layout.py` | 画面の座標(地点の中心、資材の丸、任務の枠、ボタン、山札の画面)。盤が固定なので定数 |
| `maquis/vision/screens.py` | 画面の種類の判別(盤・確認ダイアログ・終局・山札・タイトル・不明) |
| `maquis/vision/nodes.py` | 地点と任務の枠の団員・巡回・「!」・監獄の読み取り(基準画像との相関) |
| `maquis/vision/counters.py`、`digits.py` | 資材、団員数(N/M)、フェイズ、★、任務の種類の読み取り |
| `maquis/vision/cards.py`、`deck_reader.py` | 山札の画面のカード(絵のテンプレート)と、山札を開いて捨札の先頭を読む操作 |
| `maquis/vision/board_reading.py`、`recognizer.py` | 盤1枚の読み取りと整合の確認、前の状態との照合で `MaquisState` にする |
| `maquis/data/templates/` | 認識のテンプレート(空き地の基準、数字、画面、カードの絵、任務の絵)。`scripts/maquis/build_templates.py` が記録画面から作る |
| `maquis/logic/board.py` | 地点と道、隠れ家への到達判定(`reachable_from_hideout`)、帰還不可の地点(`stranded`) |
| `maquis/logic/patrol.py` | 巡回カードの山札(残りの多重集合。橙の数字 = ①がその地点の残り枚数) |
| `maquis/data/board.json`、`patrol_cards.json` | 地点・道と巡回カード10枚(実機の画面から。出典は各ファイルの `_source`) |
| `kna/logic/models.py`、`board.py`、`shove.py`、`rules.py` | King & Assassins の状態と手、盤、押し、`Rules`(両陣営) |
| `kna/logic/tracking.py` | 相手の手番の前後で市民の個体を対応づける(見た目の似かたと AP の制約。僅差なら失敗) |
| `kna/logic/strategy.py`、`evaluation.py`、`belief.py`、`deck.py`、`threat.py`、`simulation.py` | 手番内のビーム探索と評価、暗殺者の候補、山札、自己対戦 |
| `kna/vision/screens.py`、`layout.py` | 画面の種類と行動ボタンの判別、画面の座標 |
| `kna/vision/pieces.py`、`appearance.py`、`hud.py` | 駒の種類(輪の色)、市民の個体(服の色の分布)、AP・手かせ・ラウンド・王の負傷 |
| `kna/vision/reading.py`、`recognizer.py`、`describe.py` | 盤1枚の読み取りと前の局面との照合(King 側のみ)、評価用の要素分解 |
| `kna/vision/executor.py`、`buttons.py`、`memo.py` | King 側の手をタップに変える(選択 → ボタン → チェック → 盤の照合 → 選択の解除)。ボタンと選択の枠の読み取り。AP を使い切った行動の後の局面の引き継ぎ |
| `kna/data/citizens.json`、`templates/` | 市民の参照の分布と画面のテンプレート。`scripts/kna/build_templates.py` が記録画面から作る |
| `coltexpress/__init__.py` | Colt Express の `GamePlugin`(`create_plugin`)。組み立てと公開だけ |
| `coltexpress/logic/models.py` | `ColtState`、`Bandit`、`Loot`、`RoundCard`、`Pending`、手(`PlayCard`、`MoveTo`、`Shoot`、`Rob`、`Punch` など) |
| `coltexpress/logic/rules.py`、`actions.py`、`events.py` | `Rules`(合法手、手の適用、フェイズの進行、予測との差)、6 種の行動と能力の解決、ラウンド最後のイベント 8 種 |
| `coltexpress/logic/train.py`、`marshal.py`、`cards.py` | 列車の上の位置関係(隣接・射撃と殴打の届く相手)、保安官と中立の弾、各自の山札・手札・弾 |
| `coltexpress/logic/setup.py`、`scoring.py`、`data.py` | 1 局の準備、得点と順位、静的データの読み込み |
| `coltexpress/logic/strategy.py`、`belief.py`、`evaluation.py`、`opponents.py` | 手の選択(隠れた情報の標本化 → 今のラウンドの終わりまで模擬 → 平均の評価)、標本化、ラウンド終わりの評価、模擬用の規則ベースの相手 |
| `coltexpress/logic/simulation.py` | 自己対戦(固定シードで再現できる。logic だけで 1 局を完走する) |
| `coltexpress/logic/tracking.py` | 画面から分からない相手の選択を、合法な進み方の候補として持ち、観測(`Sight`)と合わない候補を捨てる |
| `coltexpress/vision/screens.py`、`layout.py` | 画面の種類の判別(未知は UNKNOWN)、画面の固定の座標と押してはいけない領域(`FORBIDDEN`) |
| `coltexpress/vision/train_view.py`、`tokens.py`、`board_scan.py` | 車両の位置と番号(カメラの倍率をそろえる)、車両ごとの盗賊・保安官・略奪品、横ドラッグで撮った複数画面から最初の盤面を作る |
| `coltexpress/vision/hud.py`、`turn_track.py`、`hand.py`、`played_cards.py`、`prompts.py` | 上部の丸(手番・弾・略奪品)と所持金、ターンの枠とラウンド・フェイズの表示、手札、場に出たカード、選択の印 |
| `coltexpress/vision/sight.py`、`recognizer.py`、`observer.py` | 画面 1 枚から追跡の観測を作る、追跡中の状態との照合、共通基盤の `Recognizer` の実装(追跡と待ち・停止の判断) |
| `coltexpress/vision/executor.py` | `MoveExecutor`(手札のドラッグ、ボタンのタップ、選択の印のタップ。送る前後に画面と対象を確かめ、禁止領域には送らない) |
| `coltexpress/vision/describe.py`、`templates.py` | 評価セットの正解と比べる要素への分解、テンプレートの読み込み |
| `coltexpress/data/*.json`、`strategy.toml` | 行動カード、車両、略奪品、ラウンドカードの定義(出典は各ファイル)、評価の重み |
| `coltexpress/data/templates/` | 認識のテンプレート(グループごと。ボタン・立ち絵・数字・札・イベントなど)。`scripts/coltexpress/build_templates.py` が記録画面から作る |
| `ssb2/__init__.py` | 大戦略SSB2の `GamePlugin` |
| `ssb2/logic/models.py` | `Ssb2State`、`Ssb2Move`、`WeaponSpec` など |
| `ssb2/logic/rules.py` | 大戦略SSB2の `Rules` |
| `ssb2/logic/pathfinding.py` | 移動範囲の探索 |
| `ssb2/logic/strategy.py` | 大戦略SSB2の `Strategy` と `ForecastReviewer` |
| `ssb2/vision/recognizer.py` | 大戦略SSB2の `Recognizer` |
| `ssb2/vision/map_scanner.py` | `MapScanner` |
| `ssb2/vision/executor.py` | 大戦略SSB2の `MoveExecutor` |
| `ssb2/data/terrain.json` | 地形の定義(出典ページ付き) |
| `ssb2/data/bases.json` | 拠点の定義(出典ページ付き) |
| `ssb2/data/weapons.json` | 兵器の性能(ゲーム画面から収集) |

**対応規則**: 共通基盤 `src/bglm/<path>/<name>.py` のテストは `tests/common/unit/<path>/test_<name>.py`、プラグイン `src/bglm/plugins/<game>/<path>/<name>.py` のテストは `tests/plugins/<game>/unit/<path>/test_<name>.py` に置く。

> 以下は 2026-12-16 に、実ファイルの先頭の説明(docstring)から追記した。ColtExpress・Jaipur・KNA・Maquis・Monopoly・Wingspan の分。説明の正本は各ファイルの docstring。

| ファイル(`src/bglm/plugins/` 以下) | 説明 |
|---|---|
| `coltexpress/logic/actions.py` | 6 種の行動の解決(p.4)と、能力の効果(p.5)。選べる手の列挙と、選んだ手の適用 |
| `coltexpress/logic/belief.py` | 隠れた情報の標本化: 相手の手札と山札、裏向きのカード、伏せた財布の額、自分の山札の順 |
| `coltexpress/logic/cards.py` | 各自の山札・手札・弾。山札の中身は「行動 10 枚 + 受けた弾 − 手札 − 場の自分のカード」で求める |
| `coltexpress/logic/data.py` | 静的データ(data/*.json)の読み込み。出典は各ファイルに書く |
| `coltexpress/logic/evaluation.py` | ラウンドの終わりの局面の評価値。重みは data/strategy.toml。単位は $ |
| `coltexpress/logic/events.py` | ラウンドの最後のイベント 8 種(p.5) |
| `coltexpress/logic/marshal.py` | 中立の弾と、保安官との遭遇。盗賊を動かす操作はここを通し、遭遇を必ず判定する |
| `coltexpress/logic/opponents.py` | 規則ベースの方針。模擬の相手と、模擬の中の自分の残りの手に使う |
| `coltexpress/logic/scoring.py` | 得点と順位(p.3) |
| `coltexpress/vision/board_scan.py` | 盤を横ドラッグで撮り、最初の盤面(ColtState)を作る。座標は `RESULT.md` §3.6 の実機の値 |
| `coltexpress/vision/hand.py` | 手札(縮んだ状態)の読み取り |
| `coltexpress/vision/layout.py` | 画面の固定の領域。取得画像(横向き 2432x1080)の座標で、実機 SHG11 で測った値 |
| `coltexpress/vision/observer.py` | 共通基盤の `Recognizer` の実装。画面 1 枚の読み取り(`recognizer.py`)を、追跡中の盤面と照合して返す |
| `coltexpress/vision/played_cards.py` | 場に出たカードの読み取り |
| `coltexpress/vision/prompts.py` | 実行フェイズの選択の印(橙の枠の正方形)の読み取り |
| `coltexpress/vision/recognizer.py` | 画面 1 枚の読み取りをまとめ、追跡中の状態(ColtState)と照合する |
| `coltexpress/vision/templates.py` | テンプレートの読み込み。画像は scripts/coltexpress/build_templates.py が記録画面から作る(グレースケール) |
| `coltexpress/vision/tokens.py` | 車両ごとの盗賊・保安官・略奪品を読み、複数の画面を 1 つの盤面にまとめる |
| `coltexpress/vision/turn_track.py` | 画面下の左側の読み取り: ターンの枠の並びと、その上の「ラウンド N : 計画/実行フェイズ!」 |
| `coltexpress/data/action_cards.json` | 行動カード 10 枚の定義 |
| `coltexpress/data/cars.json` | 車両ごとの略奪品 |
| `coltexpress/data/loot.json` | 略奪品の種類と額 |
| `coltexpress/data/round_cards.json` | ラウンドカード(ターンの並びとイベント) |
| `coltexpress/data/strategy.toml` | 思考の重み |
| `jaipur/__init__.py` | jaipur の `GamePlugin` |
| `jaipur/logic/actions.py` | 合法手の列挙と検査(交換の組み合わせ生成を含む)。並びは `Action` の順序で決定的 |
| `jaipur/logic/determinize.py` | 見えている情報と矛盾しない全情報の状態を 1 つ作る(探索の各反復の入口) |
| `jaipur/logic/engine.py` | Jaipur のルールの進行(準備、手の適用、ラウンドの終了と勝者、マッチ) |
| `jaipur/logic/inference.py` | 次に読めた盤面から、見ていない間の出来事(自分の補充の札と、相手の手)を推定する |
| `jaipur/logic/ismcts.py` | ISMCTS(Single-Observer Information Set MCTS)。ネットなし版 |
| `jaipur/logic/knowledge.py` | 公開情報の追跡。自分の手札と公開イベントだけから `PlayerView` を作る(実機と同じ経路) |
| `jaipur/logic/models.py` | Jaipur の札・手・状態・視点の型。画面に依存しない |
| `jaipur/logic/rollout.py` | プレイアウト方策と葉の評価。ルールだけで決まり、画面に依存しない |
| `jaipur/logic/ruleset.py` | Jaipur のルールの数値(data/ruleset.json)の読み込み。出典と未確認の項目は JSON に書く |
| `jaipur/logic/simulation.py` | 自己対戦(1 マッチを完走させる)。両者とも追跡(`KnowledgeTracker`)の視点だけで判断する |
| `jaipur/logic/strategy.py` | 探索の設定(data/strategy.toml)と、持ち時間で ISMCTS を回す窓口 |
| `jaipur/data/ruleset.json` | ルールの数値(出典と未確認の項目つき) |
| `jaipur/data/strategy.toml` | ISMCTS の設定 |
| `kna/__init__.py` | King & Assassins のプラグイン。`create_plugin()` を registry が動的に読み込む |
| `kna/logic/belief.py` | King 側から見た、暗殺者の候補の組。均等な重みで持つ |
| `kna/logic/board.py` | 盤(通り・屋根・城門)と、隣接・移動の費用・攻撃の届く範囲 |
| `kna/logic/deck.py` | ラウンドカードの山札(残りの多重集合)。山札は切り直さない(p.7) |
| `kna/logic/evaluation.py` | 局面の評価値。手番を終えたときの局面を、手番を持っていた側から見て採点する |
| `kna/logic/rules.py` | King & Assassins のルール(ルールブック Galakta 2013 の p.4〜8)。画面に依存しない |
| `kna/logic/shove.py` | 押す(p.6)。騎士が市民・暗殺者のいるマスへ入るとき、同じ向きに1マスずつ押し出す |
| `kna/logic/simulation.py` | 両陣営を方針で動かして、1ゲームを完走する自己対戦。山札は暫定(`deck.provisional_deck`) |
| `kna/logic/threat.py` | 暗殺者が王を攻撃するまでに要る AP の見積もりと、王が城へ着くまでの距離 |
| `kna/vision/appearance.py` | 市民12体の見た目。服の色の分布で個体を区別する |
| `kna/vision/buttons.py` | 行動のボタンと、駒の選択の枠の読み取り |
| `kna/vision/describe.py` | 認識の結果を、評価セットの正解と比べる要素に分解する |
| `kna/vision/hud.py` | 画面の周りの表示の読み取り: AP の菱形、手かせの印、ラウンドの数、王の負傷 |
| `kna/vision/layout.py` | 画面の配置。座標は取得画像(2432x1080)の原寸。値は実機の画像で測った(RESULT.md §2c) |
| `kna/vision/memo.py` | executor から recognizer への引き継ぎ |
| `kna/vision/recognizer.py` | 画面の認識。King 側の対局だけに対応する |
| `kna/data/round_cards.json` | ラウンドカード 15 枚の値 |
| `kna/data/strategy.toml` | 思考の設定 |
| `maquis/__init__.py` | Maquis のプラグイン。`create_plugin()` を registry が動的に読み込む。設定の既定は config/maquis.toml |
| `maquis/logic/resume.py` | 実行ログ(runs/*/steps/*/step.json)に保存した状態から、`MaquisState` を復元する(対局の途中からの再開) |
| `maquis/logic/simulation.py` | Maquis の自己プレイ(固定シードで再現できる)。方針の比較と、不正な手が出ないことの確認に使う |
| `maquis/logic/strategy.py` | Maquis の思考。配置はモンテカルロ、行動は貪欲(docs/02 の「Maquis の判断」) |
| `maquis/vision/alignment.py` | 画面の横ずれの補正 |
| `maquis/vision/deck_reader.py` | 山札の画面を開いて、捨札の先頭(最も新しく引かれた)カードを読み、閉じる |
| `maquis/vision/describe.py` | 1 枚の画面から、評価セットの正解と比べる要素を読む(前の状態なし) |
| `maquis/vision/digits.py` | `N/M`(未配置の団員 / 使える団員)の数字の読み取り |
| `maquis/vision/executor.py` | Maquis の手を、タップに変えて実行する(docs/02 の「MoveExecutor」) |
| `maquis/vision/recognizer.py` | Maquis の認識。1枚の取得画像から盤を読み、直前の状態と照らして状態を決める(docs/02「Recognizer」) |
| `maquis/data/patrol_cards.json` | 巡回カードの定義 |
| `maquis/data/strategy.toml` | 思考の設定 |
| `monopoly/__init__.py` | Monopoly のプラグイン。`create_plugin()` を registry が動的に読み込む |
| `monopoly/guard.py` | 実機の操作を、例外と想定外の画面から守る実行の枠(手順1) |
| `monopoly/logic/cards.py` | チャンスとコミュニティチェストのカード(各 16 枚)と、山札 |
| `monopoly/logic/cash_check.py` | Log から予測した所持金と、画面の所持金の食い違いを、どう扱うか決める(画面には依存しない) |
| `monopoly/logic/catalogue.py` | 土地・鉄道・会社の定義(全 28 件) |
| `monopoly/logic/engine.py` | Monopoly の模擬エンジン。手番の流れを、2 人のプレイヤーの方針(Policy)で最後まで進める |
| `monopoly/logic/landing_table.py` | 各マスに止まる頻度(着地 1 回あたり。合計 1)。方針の「期待値」の計算に使う |
| `monopoly/logic/models.py` | Monopoly の状態と、土地・鉄道・会社の定義(仕様の正本は .steering/20261101-phase-monopoly/LOGIC_SPEC.md) |
| `monopoly/logic/moves.py` | Monopoly の手の型。画面の種類ごとに、合法な手の集合を決める(adapter が使う) |
| `monopoly/logic/simulation.py` | 方針どうしを自己対戦させて、勝率を測る。先手と後手は、交互に入れ替える |
| `monopoly/logic/snapshot.py` | 画面から読んだ土地の状態を、対局の状態(MonopolyState)に変える。画面には依存しない(vision を import しない) |
| `monopoly/logic/state_update.py` | Log の出来事を、所有・家・抵当の状態(MonopolyState の holdings)へ反映する(画面には依存しない) |
| `monopoly/vision/board_scan.py` | 全体盤(通常の盤の画面)1 枚から、所有・抵当・家とホテルを読む。タップは要らない |
| `monopoly/vision/builder.py` | 家の建設(実機)。色グループを押して建設画面を開き、土地の + を押し、Make Changes → Yes で確定する |
| `monopoly/vision/dialog_reader.py` | 購入画面とオークション画面の文字(土地名、価格、最高入札、所持金)を読む。座標は原寸(2432x1080) |
| `monopoly/vision/dice.py` | Monopoly の静止した盤のダイスの目を読む。座標は原寸(2432x1080) |
| `monopoly/vision/holdings.py` | 起動時に、28 か所の所有者と家の数を、実機から読み直す(拡大盤の下辺の棒と、上端の家) |
| `monopoly/vision/ownership.py` | 土地の詳細画面(MANAGE PROPERTY)の所有者の判定と、全体盤・拡大盤・詳細画面の座標 |
| `monopoly/vision/property_manager.py` | 土地の管理(抵当に入れる・解除する・家を売る)の実機操作。資金調達(logic/funding.py)の実行に使う |
| `monopoly/vision/roll_reader.py` | Roll の後の出目を、人手なしで取る(視点の確認、静止の確認、今回の出目の切り分け) |
| `monopoly/vision/trade_reader.py` | 取引の画面(TRADE)から、双方の提供(土地と現金)を読む |
| `wingspan/__init__.py` | Wingspan のプラグイン。`create_plugin()` を registry が動的に読み込む |
| `wingspan/logic/belief.py` | 隠れた情報の標本化(02_DESIGN.md 論点 2) |
| `wingspan/logic/board.py` | プレイヤーマットの数値(行動の強さ、卵のコスト)。出典はルールブック(R)と、実機の全体ボードの表示 |
| `wingspan/logic/bonus.py` | ボーナスカードの数え方と点(出典: 付録 A p.4〜5) |
| `wingspan/logic/cards.py` | 札の表(data/birds.json)の読み込みと検査 |
| `wingspan/logic/evaluation.py` | 局面の評価値(自分から見た、ゲーム終了時の得点差の見込み)。重みは経験的な初期値で、自己対戦で調整する |
| `wingspan/logic/goals.py` | ラウンドの目的タイルの数え方と採点(出典: ルールブック R p.11、付録 A p.3) |
| `wingspan/logic/helpers.py` | 状態を更新する補助(山札、ダイス、卵、餌)。どれも新しい状態を返し、元の状態は変えない |
| `wingspan/logic/models.py` | Wingspan の状態とデータモデル(docs の正本は .steering/20261112-phase-wingspan/02_DESIGN.md) |
| `wingspan/logic/payment.py` | 鳥のプレイの餌の払い方の列挙(出典: ルールブック R p.6) |
| `wingspan/logic/powers.py` | 鳥の能力(実装済みの種類だけ。出典は各札の文と付録 A p.6〜12) |
| `wingspan/logic/rounds.py` | 手番の終わりとラウンドの終わり(出典: ルールブック R p.5、p.9、p.11) |
| `wingspan/logic/rules.py` | Wingspan のルール(`Rules` の実装)。合法手、手の適用、終局と勝敗、予測との差 |
| `wingspan/logic/scoring.py` | 最終得点(出典: ルールブック R p.5、アプリの終局の画面の「詳細」。RESULT.md §10) |
| `wingspan/logic/setup.py` | ゲームの準備(出典: ルールブック R p.2)。自己対戦と、再開のときの状態づくりに使う |
| `wingspan/logic/simulation.py` | 両者の方針だけで 1 ゲームを完走させる自己対戦。画面なし |
| `wingspan/logic/state.py` | ゲームの状態と、手番の途中の「いま答える決定」(Task)、手(Move)の定義 |
| `wingspan/logic/strategy.py` | 手の選択。各手を打った後、その手番の残りを貪欲に進めた局面を評価し、標本の平均が最も高い手を選ぶ |
| `wingspan/logic/turn.py` | 手番の進行: 行動を選ぶ → 餌・卵・札を選ぶ → 鳥の能力を 1 羽ずつ使うか決める(アプリと同じ順) |
| `wingspan/vision/badges.py` | 札の右下のバッジ: 蓄えた餌(円形。色つきの餌の絵)と、差し込んだ札(四角。白い四角に黒い札の絵) |
| `wingspan/vision/board_reader.py` | 全体ボードの 1 画面から、見えるものをまとめて読む(札、卵、バッジ、数、ダイス、トレイ) |
| `wingspan/vision/counters.py` | 右端の数(キューブ、餌 5 種)の読み取り。位置は layout、桁は digits(テンプレート照合) |
| `wingspan/vision/describe.py` | 1 枚の画面(追跡の状態なし)から、評価セットの正解と比べる要素を読む |
| `wingspan/vision/dialogs.py` | 中央のダイアログの種別の判別(`screens.classify` が DIALOG と決めた画面の、文言による区別) |
| `wingspan/vision/digits.py` | 右端の数(キューブ、餌 5 種)の読み取り: 桁の切り出しとテンプレート照合 |
| `wingspan/vision/executor.py` | Wingspan の手を、入力の列に変えて実行する(docs/02「MoveExecutor」、02_DESIGN.md 論点 7) |
| `wingspan/vision/feeder.py` | 餌箱のダイスの目の読み取り(全体ボードの表示。トレイの上にダイスが散らばる) |
| `wingspan/vision/final_score.py` | 終局の画面の得点の読み取り(総得点と、「詳細」を押したときの内訳 6 項目) |
| `wingspan/vision/hand.py` | 手札の配置(画面下の扇状の札の、各札の位置) |
| `wingspan/vision/hand_reader.py` | 手札の札名を、1 枚ずつタップで拡大して読む(盤を変えない操作。02_DESIGN.md「Recognizer」の入力の例外) |
| `wingspan/vision/layout.py` | 画面の固定の座標(原寸 2432x1080 の画素)。実機の全体ボードの表示(RESULT.md §2)で測った値 |
| `wingspan/vision/mat.py` | 全体ボードの読み取り: 枠ごとの札の有無と札名(02_DESIGN.md 論点 5) |
| `wingspan/vision/names.py` | 札名の照合。OCR で読んだ文字列を、札の表の名前に当てはめる(02_DESIGN.md 論点 4) |
| `wingspan/vision/ocr.py` | 日本語の OCR で領域を読み、行ごとの文字列にする(`mat.LineReader` の実装) |
| `wingspan/vision/power_panel.py` | 能力の決定の画面の読み取り(餌箱から得て蓄える、手札からの差し込み。実画面 158〜163 で測った) |
| `wingspan/vision/prompt.py` | 右下の案内パネルの文言から、いま答える決定の種類を決める(02_DESIGN.md 論点 5) |
| `wingspan/vision/recognizer.py` | Wingspan の認識。1 枚の画面から、画面種別と(読めるときは)状態を決める(docs/02「Recognizer」) |
| `wingspan/vision/screens.py` | 画面種別の判別。盤を読んでよい画面か、どんな表示かを、色の特徴だけで決める(OCR もテンプレートも使わない) |
| `wingspan/vision/tracker.py` | プラグイン内で、認識と executor が共有する「追跡している状態」 |
| `wingspan/vision/tray.py` | カードトレイの 3 枚の読み取り(全体ボードの表示。盤の下の右) |
| `wingspan/vision/viewing.py` | 全体ボードに、誰の盤が映っているか(自分 / 相手)と、相手の手番の最中かを、画面上部の肖像と印から決める |
| `wingspan/data/birds.json` | 鳥カードの表 |
| `wingspan/data/bonus.json` | ボーナスカードの表 |

## ファイル配置規則

### ソースファイル

| ファイル種別 | 配置先 | 命名規則 | 例 |
|---|---|---|---|
| 共通のデータモデル | `core/` | `snake_case.py` | `models.py` |
| 外部接続の実装 | `infrastructure/` | `<対象>.py` | `adb_device.py` |
| 読み取り手段 | `toolkit/` | `<手段>_reader.py` | `template_reader.py` |
| 認識・操作の共通部品(2 つ以上のゲームが使うもの) | `toolkit/` | 役割名 | `matching.py` |
| ゲームのルールと思考 | `plugins/<game>/logic/` | 役割名 | `rules.py` |
| ゲームの認識と操作 | `plugins/<game>/vision/` | 役割名 | `executor.py` |
| ゲームの静的データ | `plugins/<game>/data/` | `<種類>.json` | `weapons.json` |

### テストファイル

| テスト種別 | 配置先 | 命名規則 | 例 |
|---|---|---|---|
| ユニットテスト | `tests/common/unit/` または `tests/plugins/<game>/unit/` | `test_<対象>.py` | `test_rules.py` |
| 統合テスト | `tests/common/integration/` または `tests/plugins/<game>/integration/` | `test_<機能>.py` | `test_runner_with_logger.py` |
| 実機テスト | `tests/plugins/<game>/device/` | `test_<ゲーム>_<機能>.py` | `test_kahuna_capture.py` |

### 実行時に生成されるファイル

| データ | 配置先 |
|---|---|
| 実行ログ | `runs/<run_id>/` |
| 評価セット | `datasets/eval/<game>/` |
| 学習データ | `datasets/train/<game>/` |
| 撮影した素材、実測用の画像、集計の途中結果 | `datasets/raw/<game>/`(ゲームを問わないものは `datasets/raw/common/`) |
| 観察で保存した画面、作業用の印 | `runs/capture/`、`runs/<game>/`、`runs/scratch/` |
| テンプレート画像 | `assets/<game>/templates/` |
| CNNの重み | `models/<game>/` |
| LoRA | `models/lora/<game>/` |
| 地形キャッシュ | `cache/ssb2/<map>.json` |

## 命名規則

### ディレクトリ名

- Pythonパッケージは `snake_case`
- ゲーム名は短い小文字の識別子にする(`kahuna`、`ssb2`)。設定ファイル、CLIの `--game`、`plugins/` のフォルダ名で同じ値を使う

### ファイル名

- Pythonファイル: `snake_case.py`
- クラス: `PascalCase`
- 関数と変数: `snake_case`
- 定数: `UPPER_SNAKE_CASE`
- テスト: `test_<対象>.py`

## 依存関係のルール

### レイヤー間の依存

```mermaid
graph TD
    CLI[cli] --> App[application]
    CLI --> Infra[infrastructure]
    App --> Core[core]
    Infra --> Core
    Vision[plugins/*/vision] --> Logic[plugins/*/logic]
    Vision --> Toolkit[toolkit]
    Toolkit --> Core
    Logic --> Core
```

**禁止される依存**:
- `core` から他のパッケージへ
- `application` から `plugins` の import(動的読み込みのみ許可)
- `application` から `infrastructure` の具象クラスへ
- `logic` から `vision`、`toolkit`、OpenCV、VLMへ
- プラグイン同士

`import-linter` の設定で機械的に検証する。

### 循環依存

禁止する。共有が必要な型は `core` か、同じプラグインの `logic/models.py` に移す。

## スケーリング戦略

### ゲームの追加

1. `plugins/<game>/` をフォルダ構成どおりに作る
2. `config/<game>.toml` を追加する
3. `assets/<game>/` と `datasets/eval/<game>/` を用意する
4. `tests/plugins/<game>/{unit,integration,device,support}/` と、必要なら `scripts/<game>/` を作る
5. 本書の「実装ファイル一覧」にプラグイン分を追記する

共通基盤を変更する必要が出たら、インターフェースの不足として記録する(`docs/01` のKPIの確認対象)。

### 読み取り手段の追加

`toolkit/<手段>_reader.py` を追加し、ゲームの設定から順序を指定する。

### ファイルサイズの管理

- 1ファイル300行以下を推奨し、500行を超えたら分割する
- `ssb2/logic/rules.py` は大きくなる見込みなので、移動、戦闘、生産の単位で分割してよい。分割したら本書の一覧を更新する

## 特殊ディレクトリ

### .steering/

作業単位の計画と進捗を置く。

```text
.steering/
└── [YYYYMMDD]-[task-name]/
    ├── 01_REQUIREMENTS.md
    ├── 02_DESIGN.md
    └── 03_TASKLIST.md
```

### .claude/

Claude Code のプロジェクト設定を置く。

## 除外設定

### .gitignore

ゲームの著作物を含むもの、機械が生成するものを除外する。

| パターン | 理由 |
|---|---|
| `apk/` | ゲームの著作物 |
| `docs/ideas/*.pdf` | マニュアルの複製禁止の記載 |
| `assets/` | ゲーム画面の切り出し |
| `datasets/` | ゲーム画面 |
| `runs/` | ゲーム画面、容量が大きい |
| `models/` | 容量が大きい |
| `cache/` | 再生成できる |
| `.venv/`、`__pycache__/`、`.mypy_cache/`、`.pytest_cache/`、`.ruff_cache/`、`.coverage` | 開発環境 |

`.steering/` は作業履歴としてGit管理に含める。
