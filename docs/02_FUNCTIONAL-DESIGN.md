# 機能設計書 (Functional Design Document)

> **本書が単一情報源とする範囲**: データモデル、コンポーネント責務、CLI、エラーハンドリング方針。
> 要件と優先度は `01_PRODUCT-REQUIREMENTS.md`、技術スタックとレイヤー構成は `03_ARCHITECTURE-DESIGN.md`、
> ファイル配置は `04_REPOSITORY-STRUCTURE.md`、テスト戦略は `05_DEVELOPMENT-GUIDELINES.md`、用語定義は `06_GLOSSARY.md` を参照すること。
>
> **注記**: 既定値に「(仮)」を付けたものは、実機計測前の暫定値である。`docs/01` と同じく Phase 0 以降の計測で確定する。

## 要件とコンポーネントの対応

| PRD機能 | 主なコンポーネント | 分類 |
|---|---|---|
| F1 画面取得・操作 | `ScreenSource` / `InputDriver` / `GameIo` / `ChangeDetector` | 共通基盤 |
| F2 盤面認識 | `Recognizer` / `ElementReader` / `Calibration` / `MapScanner` | プラグイン(部品は共通基盤) |
| F3 ルール実装 | `Rules` | プラグイン |
| F4 思考ロジック | `Strategy` | プラグイン |
| F5 実行ループと安全装置 | `AgentRunner` / `SafetyGuard` | 共通基盤 |
| F6 ログ・失敗リプレイ | `RunLogger` / `Replayer` / `EvalHarness` | 共通基盤 |
| F7 プラグイン機構 | `GamePlugin` / `PluginRegistry` | 共通基盤 |
| F8 VLM連携 | `VlmClient` / `VlmReader` | 共通基盤 |
| F9 LoRA学習 | `DatasetBuilder` / 学習ノートブック | 共通基盤 |

## システム構成図

```mermaid
graph TB
    User[開発者]
    CLI[CLI]

    subgraph Core[共通基盤]
        Runner[AgentRunner]
        Guard[SafetyGuard]
        Screen[ScreenSource]
        Input[InputDriver]
        Change[ChangeDetector]
        Logger[RunLogger]
        Eval[EvalHarness / Replayer]
        Vlm[VlmClient]
    end

    subgraph Plugin[GamePlugin]
        Recognizer[Recognizer]
        Rules[Rules]
        Strategy[Strategy]
        Mapper[MoveExecutor]
    end

    Game[(ゲーム画面: PCウィンドウ / Android端末)]
    VlmServer[(ローカルVLMサーバ)]
    RunData[(実行ログ / 評価セット)]

    User --> CLI
    CLI --> Runner
    CLI --> Eval
    Runner --> Guard
    Runner --> Screen
    Runner --> Recognizer
    Runner --> Rules
    Runner --> Strategy
    Runner --> Mapper
    Runner --> Input
    Runner --> Change
    Runner --> Logger
    Eval --> Recognizer
    Eval --> Strategy
    Screen --> Game
    Input --> Game
    Recognizer -. 任意 .-> Vlm
    Vlm --> VlmServer
    Logger --> RunData
    Eval --> RunData
```

**設計の要点**: `Strategy` と `Rules` は画面にもVLMにも依存しない(F4)。画面に触れるのは `Recognizer` と `MoveExecutor` だけなので、ゲーム画面なしでも思考とルールを単体で検証できる。

## データモデル定義

型は Python のデータクラスと `Protocol` で示す。

### 共通モデル

```python
@dataclass(frozen=True)
class Frame:
    image: np.ndarray        # BGR、ゲーム画面のみ(ウィンドウ枠を含まない)
    width: int               # 画面取得の基準解像度
    height: int
    captured_at: datetime

@dataclass(frozen=True)
class Point:
    x: int                   # Frame座標(左上原点、ピクセル)
    y: int

@dataclass(frozen=True)
class Tap:
    at: Point

@dataclass(frozen=True)
class Drag:
    start: Point
    end: Point
    duration_ms: int

@dataclass(frozen=True)
class KeyPress:
    key: str                 # 例: "e", "enter"。Androidでは使わない

InputAction = Tap | Drag | KeyPress

class UiKind(Enum):
    PLAYABLE = "playable"    # 自分が操作できる状態
    WAITING = "waiting"      # 相手の手番や演出の待ち
    GAME_OVER = "game_over"
    FORBIDDEN = "forbidden"  # オンライン対戦など、操作してはいけない画面
    UNKNOWN = "unknown"      # 想定外の画面

@dataclass(frozen=True)
class UiState:
    kind: UiKind
    screen: str              # プラグインが定義する画面名。例: "battle_forecast"

@dataclass(frozen=True)
class Recognition(Generic[S]):
    ui: UiState
    state: S | None          # PLAYABLE以外ではNoneでよい
    confidence: float        # 0.0〜1.0。読み取った要素の最小値
    low_confidence: tuple[str, ...] = ()  # 閾値未満だった要素の名前
```

**制約**:
- 座標はすべて `Frame` 座標で扱い、ウィンドウ位置や端末の向きへの変換は `InputDriver` が担う
- `Recognition.confidence` が閾値未満のときは `state` を信用せず停止する。大戦略SSB2の索敵範囲外は「不明」という正しい読み取り結果であり、低信頼度とは区別する

### 実行ログのモデル

```python
class StopReason(Enum):
    GAME_OVER = "game_over"
    USER_ABORT = "user_abort"            # 緊急停止キー
    STEP_LIMIT = "step_limit"
    NO_SCREEN_CHANGE = "no_screen_change"
    REPEATED_STATE = "repeated_state"
    LOW_CONFIDENCE = "low_confidence"
    UNKNOWN_SCREEN = "unknown_screen"
    FORBIDDEN_SCREEN = "forbidden_screen"
    NO_LEGAL_MOVE = "no_legal_move"
    SOURCE_LOST = "source_lost"          # ウィンドウ消失、端末切断

@dataclass
class StepRecord:
    run_id: str
    step: int                # 1始まりの連番
    frame_paths: list[str]   # 1手で取得した画像。スクロールや途中確認で複数枚になる
    recognition: dict        # Recognitionをシリアライズしたもの
    legal_move_count: int
    chosen_move: dict | None
    actions: list[dict]      # 実行したInputAction
    predicted_diff: dict | None # 予測盤面と実際の盤面の差異(F3)
    screen_changed: bool
    elapsed_ms: dict[str, int] # capture / recognize / think / act の所要時間
    detail: str | None       # 手を実行できなかった・止めたときの理由(executor の reason、認識の問題)

@dataclass
class RunSummary:
    run_id: str
    game: str
    mode: str                # "step" | "auto"
    started_at: datetime
    ended_at: datetime
    stop_reason: StopReason
    result: str | None       # "win" | "lose" | "draw" | None
    steps: int
    detail: str | None       # 止まった理由の詳細(StopReason は粗いので、その中身)
    resumed_from: str | None # 途中再開した実行の run_id(完走の数には入れない)
    recoveries: list[dict]   # 止まらずに回復した失敗の記録(手の番号、手、理由、種類)
```

### Kahunaのモデル

実装は `plugins/kahuna/logic/models.py`。島・点線・プレイヤーは添字で表し、盤面の定義(島の名前、27本の点線とその画像座標)は `plugins/kahuna/data/board.json` にある。

```python
class Player(IntEnum):       # 杖コマ・カフナコマの持ち主。自分の視点では ME、相手は OPPONENT
    ME = 0
    OPPONENT = 1

@dataclass(frozen=True)
class BoardDef:              # 盤面の静的定義。ゲーム中に変わらない
    islands: tuple[str, ...]              # 12島
    lines: tuple[Line, ...]               # 点線: 結ぶ2島(a < b)、画像座標、位置を確認済みか
    lines_of: tuple[tuple[int, ...], ...] # 島ごとの、接する点線の添字

@dataclass(frozen=True)
class KahunaState:           # 自分の視点の盤面。相手の手札と山札の順序は持たない
    sticks: tuple[Player | None, ...]   # 点線ごとの杖コマの持ち主
    stones: tuple[Player | None, ...]   # 島ごとのカフナコマの持ち主(=支配している者)
    hand: tuple[int, ...]               # 自分の手札(島の添字、上限5枚。UNKNOWN_CARD は未判明)
    market: tuple[int, ...]             # 場札(島の添字、3枚)
    deck_count: int                     # 山札の残り枚数
    round: int                          # 1〜3
    scores: tuple[int, int]             # (自分, 相手)
    round3_points: tuple[int, int]      # 3ラウンド目に得た点。同点の判定に使う
    must_draw: bool                     # 相手が引かずに終えたため、必ず引く
    opponent_to_move: bool              # 予測盤面: 自分の手番が終わった
    over: bool
    winner: Player | None

# 手(1回の操作)。手番は、カードを使う/捨てる手を0回以上、最後に引く/終える手を1回で終わる
PlaceStick(card, line)       # 手札のカードの島に接する空いた点線に杖コマを置く
RemoveStick(cards, line)     # 2枚1組(その点線が結ぶ2島の名前だけ)で相手の杖コマを1本取り除く
DiscardCard(card)            # カードを伏せて捨てる。手札が5枚だと、引く前に必要
DrawMarket(card)             # 場札から引く(手番が終わる)
DrawDeck()                   # 山札の一番上を引く(手番が終わる)
PassDraw()                   # 引かずに終える(相手が次に必ず引く)
```

**制約**(出典は `docs/ideas/Kahuna_アプリ内ルール.md`):
- 島の支配は `自分の杖コマ数 * 2 > その島の点線数` で判定する。支配を得たら、その島に接する相手の杖コマはすべて取り除く。それで相手が隣の島の支配を失ったら、その島のカフナコマも取り除く
- 手札は5枚まで。1手番に使えるカードも最大5枚なので、使った枚数の上限は手札の枚数で自然に決まる
- 手番が終わるのは、引く(場札・山札)か、引かずに終えると宣言したとき
- 引かずに終えると、相手は次の手番で必ず引く(引ける札が無ければ終えられる)
- 決算は、山札と場札の最後の1枚が取られたとき。得点は1ラウンド目が1点、2ラウンド目が2点(島の数が多い方。同数なら0点)、3ラウンド目は島の数の差。3ラウンド目は、最後のカードが取られた後、各プレイヤーがもう1手番ずつ行ってから終了する
- 勝敗は、合計点 → 3ラウンド目の得点 → 盤上の杖コマの数 → 引き分けの順で決める
- **途中終了は無い**(ご指示)。杖コマが0本になっても負けず、3ラウンドを戦って決める。アプリ内の説明には「2・3ラウンド目に杖コマが0本になると負け」とあるが適用しない。`Ruleset.early_end_without_sticks` で切り替えられ、既定は無し
- 杖コマは各プレイヤー25本まで(ご確認済み)。カフナコマは10個とご確認いただいたが、**上限としては扱わない**(実機で1人が11島を支配した。島は12なので、12個なら上限は効かない)
- 相手の手札は見えないため状態に持たない。自己対戦(`simulation.py`)は両者の手札を持つ

### Hiveのモデル

実装は `plugins/hive/logic/models.py`。盤は固定せず、駒の集まりから作る。位置は軸座標 `HexCoord(q, r)` で持ち、座標ごとに駒のスタック(下から上)を置く。画面の座標は認識側で `HexCoord` に変換する(`vision/grid.py`)。

```python
class Color(IntEnum):        # 白が先手。自分の視点では ME、相手は OPPONENT ではなく色で区別する
    WHITE = 0
    BLACK = 1

class Kind(Enum):            # 基本の5種。拡張駒の3種(てんとう虫、モスキート、ダンゴムシ)は後段
    QUEEN = "queen"
    ANT = "ant"
    BEETLE = "beetle"
    GRASSHOPPER = "grasshopper"
    SPIDER = "spider"

class HexCoord(NamedTuple):  # 探索でハッシュと比較を多用するので、dataclass にしない
    q: int
    r: int

@dataclass(frozen=True)
class Piece:
    color: Color
    kind: Kind               # 同じ色・種類の駒は区別しない(盤面の同一性は種類と位置で決まる)

@dataclass(frozen=True)
class HiveState:
    stacks: Mapping[HexCoord, tuple[Piece, ...]]  # 下から上。空のマスは含めない
    hand: Mapping[tuple[Color, Kind], int]        # 手持ちの残り数。(色, 種類) → 数
    to_move: Color
    turn: int                                     # 手番の通し番号。パスも1手番に数える。女王の期限の判定に使う

    def normalized(self) -> "HiveState": ...      # 最小のqとrを原点に平行移動した状態

@dataclass(frozen=True)
class Place:  kind: Kind; to: HexCoord           # 手持ちの駒を置く
@dataclass(frozen=True)
class Move:   frm: HexCoord; to: HexCoord        # 盤の一番上の駒を動かす
@dataclass(frozen=True)
class Pass:   ...                                # 動ける手が無いときだけ使う

HiveMove = Place | Move | Pass
```

- 手持ちの数は、実機の表示から目視で数えた値を初期値とする(アリ3、カブトムシ2、バッタ3、クモ2、女王1、色ごと)。**Phase 2 で、ルールの記述と照らして確定する**
- 同一性の比較は `normalized()` の結果で行う。盤の絶対位置を持つと、盤の拡大・移動で状態が変わったように見えるため
- 駒の動きの細則(ワンハイブ、滑り込み、ゲートの禁止)は `docs/ideas/Hive_アプリ内ルール.md` が正本。実装の期待値はそこから手で作る

### Colt Expressのモデル

実装は `plugins/coltexpress/logic/models.py`。車両の番号は最後尾が 0、機関車が末尾。ルールの正本はルールブック(出典と細則は `.steering/20261111-phase-coltexpress/RESULT.md` §3)。

```python
@dataclass(frozen=True)
class Spot:     car: int; roof: bool = False                 # 車両と、車内か屋根か

@dataclass(frozen=True)
class Loot:     kind: LootKind; value: int | None = None     # None は伏せられた財布(額が分からない)

@dataclass(frozen=True)
class Bandit:                                                # 盗賊1人
    character: Character; spot: Spot; loot: tuple[Loot, ...]
    bullets_left: int; bullets_received: int; hand_count: int
    hand: tuple[Card, ...] | None                            # None は中身が分からない(相手)
    deck: tuple[Card, ...] | None                            # 山札の順。模擬のときだけ持つ

@dataclass(frozen=True)
class ColtState:
    players: tuple[Bandit, ...]                              # 時計回りの席順。me が自分
    marshal: int; floor: tuple[tuple[Spot, Loot], ...]      # 保安官の車両、床の略奪品
    rounds: tuple[RoundCard | None, ...]                     # 5 ラウンド。None はまだめくられていない
    phase: Phase                                             # DEAL / PLANNING / EXECUTION / FINISHED
    stack: tuple[PlayedCard, ...]                            # 場に出たカード。先に出したものが先頭(解決もこの順)
    pending: Pending | None                                  # 実行フェイズで、いま選ぶもの(Stage)と選ぶ人

ColtMove = Acknowledge | PlayCard | DrawCards | MoveTo | ChangeFloor | Shoot | Rob | Punch | DropLoot | Knock | MoveMarshal
```

- 1 操作 = 1 手。計画フェイズは `PlayCard` か `DrawCards`、実行フェイズは `pending` の段階に応じた選択(`MoveTo`、`Shoot` など)
- 相手の手札と、裏向きのカードの中身は `None`(分からない)。思考は `belief.sample` で標本化してから使う
- `apply` は乱数を使わない。配り直し(`Phase.DEAL`)だけ、乱数を引数で受ける `deal` で行う
- 行動カードの 10 枚の内訳、車両ごとの略奪品、ラウンドカードの並びは、ルールブックに本文が無い。実機の対局から起こした(`data/*.json`)

### 大戦略SSB2のモデル

```python
@dataclass(frozen=True)
class Hex:
    col: int                 # 0〜63
    row: int                 # 0〜63

class Visibility(Enum):
    VISIBLE = "visible"
    HIDDEN = "hidden"        # 索敵範囲外。敵の有無は不明

@dataclass(frozen=True)
class Unit:
    id: str                  # 実行中のみ有効なID
    weapon: str              # WeaponSpecのキー
    faction: str             # BLUE / RED / GREEN / YELLOW
    at: Hex
    count: int               # 編成数・耐久。0で全滅
    fuel: int | None         # 敵部隊はNone
    morale: int | None       # 敵部隊はNone
    acted: bool

@dataclass(frozen=True)
class Base:
    kind: str                # 首都 / 都市 / 空軍基地 など8種
    at: Hex
    owner: str | None        # Noneは中立

@dataclass(frozen=True)
class Ssb2State:
    turn: int                # 1〜99
    me: str
    funds: int               # 軍資金
    fuel_stock: int          # 保有燃料
    industry: int            # 工業力
    terrain: Mapping[Hex, str]         # マップごとに1回読み、以後はキャッシュ
    visibility: Mapping[Hex, Visibility]
    units: tuple[Unit, ...]            # 見えている部隊のみ
    bases: tuple[Base, ...]
    selected: Unit | None

@dataclass(frozen=True)
class WeaponSpec:            # ゲーム内の兵器詳細画面から収集する静的データ
    name: str
    altitude: str            # 高空 / 低空 / 地上・海上 / 海中
    move: int
    move_cost: dict[str, int | None]   # 地形 → 移動力消費。Noneは進入不可
    search_range: int
    defense: dict[str, int]
    arms: tuple["ArmSpec", ...]
    can_capture: bool
    cost: int

@dataclass(frozen=True)
class ArmSpec:
    name: str
    range_min: int
    range_max: int
    attack: dict[str, int]   # 対航空 / 対ヘリ / 対車両 / 対歩兵 / 対艦船 / 対潜水
    ammo: int
    after_move: bool         # Falseは移動後に使えない

@dataclass(frozen=True)
class MoveUnit:
    unit_id: str
    to: Hex

@dataclass(frozen=True)
class Attack:
    unit_id: str
    arm: str
    target: Hex

@dataclass(frozen=True)
class Wait:                  # 拠点上の歩兵はこれで占領になる
    unit_id: str

@dataclass(frozen=True)
class Store:                 # 拠点への収納
    unit_id: str

@dataclass(frozen=True)
class Produce:
    weapon: str
    at: Hex

@dataclass(frozen=True)
class EndTurn:
    pass

Ssb2Move = MoveUnit | Attack | Wait | Store | Produce | EndTurn

@dataclass(frozen=True)
class BattleForecast:        # 戦果予測画面の読み取り結果
    damage_dealt: int
    damage_taken: int
```

**MVPの行動範囲**: 移動、攻撃、待機(占領を含む)、収納、生産。搭載・発進、換装、合流、解散は対象マップで必要と判明してから追加する。生産は地上部隊から始める。

**制約**:
- ルールブックに載っている値(地形防御、拠点の性能)は該当ページを出典として静的データに持つ(F3)
- `WeaponSpec` と `move_cost` はルールブックに無いため、ゲーム内の画面から収集する。収集結果はプラグインの静的データとして保存する

### ER図

```mermaid
erDiagram
    RUN_SUMMARY ||--o{ STEP_RECORD : contains
    SSB2_STATE ||--o{ UNIT : has
    SSB2_STATE ||--o{ BASE : has
    UNIT }o--|| WEAPON_SPEC : references
    WEAPON_SPEC ||--o{ ARM_SPEC : has
    KAHUNA_STATE }o--|| BOARD_DEF : references

    RUN_SUMMARY {
        string run_id PK
        string game
        string stop_reason
        string result
    }
    STEP_RECORD {
        string run_id FK
        int step PK
        string frame_paths
        boolean screen_changed
    }
```

## コンポーネント設計

### ScreenSource / InputDriver

**責務**:
- 画面を `Frame` として取得し、`InputAction` を実際の入力に変換する
- PCとAndroidの差をここで吸収し、プラグインに見せない(F1)

**インターフェース**:
```python
class ScreenSource(Protocol):
    def capture(self) -> Frame: ...

class InputDriver(Protocol):
    def perform(self, action: InputAction) -> None: ...
```

| 実装 | 取得 | 入力 | 注意点 |
|---|---|---|---|
| PCウィンドウ | PrintWindowでクライアント領域を取得(前面でなくてもよい) | ウィンドウ相対座標をスクリーン座標へ変換。前面化に失敗したら入力を送らない。クリックは「移動→待機→押す→待機→離す」の順 | ウィンドウの消失を `SOURCE_LOST` として検出。前面化はAltキーを挟んで再試行する |
| Android | `adb` の画面取得(端末の解像度が基準) | `adb` のtap / swipe | シリアルを設定で必須にする。SHG11では取得した画像の座標をそのまま入力に使える(Phase 0で実測)。端末ごとに座標系が違い得るので、座標系は設定で持つ |

**依存関係**: なし(プラグインから直接呼ばない)

### GameIo

**責務**: プラグインに渡す唯一の入出力の窓口。取得した画像と送った入力をすべて記録し、入力の直前に緊急停止を確認する。

```python
class GameIo(Protocol):
    def capture(self) -> Frame: ...
    def perform(self, action: InputAction) -> None: ...
```

| 実装 | 用途 |
|---|---|
| 実行用 | `ScreenSource` と `InputDriver` を呼び、画像と入力を `StepRecord` へ記録する |
| リプレイ用 | 保存した画像を順に返し、入力は記録だけして送らない |

1手の処理で何枚の画面を読み、何回操作するかはゲームによって違う。この窓口を通すことで、`AgentRunner` はその違いを知らずに済み、リプレイもゲームに依存しない。

### ChangeDetector

**責務**: 操作前後の `Frame` を比較し、画面が変わったかを返す。比較領域はプラグインが指定できる(時計やアニメーションで誤検出しないため)。

```python
class ChangeDetector(Protocol):
    def changed(self, before: Frame, after: Frame, region: Rect | None = None) -> bool: ...
```

### GamePlugin

**責務**: ゲームごとの認識・ルール・思考・操作変換をひとまとめにして提供する(F7)。

```python
class GamePlugin(Protocol[S, M]):
    name: str
    def recognizer(self) -> "Recognizer[S]": ...
    def rules(self) -> "Rules[S, M]": ...
    def strategy(self) -> "Strategy[S, M]": ...
    def executor(self) -> "MoveExecutor[S, M]": ...
    def vlm_profile(self) -> "VlmProfile | None": ...  # 任意。LoRAとプロンプトの設定
```

**依存関係**: 共通基盤の部品(`ElementReader`、`VlmClient`)のみ。共通基盤はプラグインの具象型に依存しない。

### Recognizer / ElementReader

**責務**:
- 画面を読んで `Recognition` を作る(F2)。必要な画面の枚数はプラグインが決める
- 要素ごとに読み取り手段を差し替えられる

```python
class Recognizer(Protocol[S]):
    def observe(self, io: GameIo, previous: S | None) -> Recognition[S]: ...
    def debug_overlay(self, frame: Frame, result: Recognition[S]) -> np.ndarray: ...

class ElementReader(Protocol):
    def read(self, patch: np.ndarray) -> "Reading": ...

@dataclass(frozen=True)
class Reading:
    value: str
    confidence: float
```

**読み取り手段の段階**: 要素ごとに設定で順序を決め、信頼度が閾値を超えた時点で打ち切る。

```text
テンプレートマッチング → 小型CNN / OCR → VLM
```

VLMは「読み取りの最後の手段」であり、要素単位の切り出し画像だけを渡す。

### Calibration / MapScanner

**責務**:
- `Calibration`: 画面座標と盤面座標を相互に変換する。基準点の手動指定から変換行列を求めて保存する
- `MapScanner`(大戦略SSB2): スクロールで画面を分割取得し、64×64ヘックス全体の盤面を再構成する。大戦略SSB2の `Recognizer` の内部で使い、共通基盤からは見えない

```python
class Calibration(Protocol):
    def to_screen(self, board_pos: Hashable) -> Point: ...
    def to_board(self, point: Point) -> Hashable | None: ...

class MapScanner(Protocol):
    def scan_full(self, io: GameIo) -> "ScanResult": ...
    def scan_around(self, io: GameIo, center: Hex, radius: int) -> "ScanResult": ...
```

大戦略SSB2はカメラの拡大率と角度を固定し、ヘクスの変形は射影変換で補正する。具体的なヘクスの向きとスクロール量の求め方は Phase 0 の実機確認で決める。

### Rules

**責務**: 合法手の列挙と、手を打った後の盤面の予測を行う(F3)。

```python
class Rules(Protocol[S, M]):
    def legal_moves(self, state: S) -> list[M]: ...
    def apply(self, state: S, move: M) -> S: ...       # 予測盤面を返す
    def is_terminal(self, state: S) -> bool: ...
    def outcome(self, state: S) -> str | None: ...     # 終了した盤面の勝敗(win/lose/draw)
    def diff(self, predicted: S, actual: S) -> dict: ... # 予測と実際の差異
```

大戦略SSB2の戦闘結果は計算式が不明なので、`apply` は戦闘の結果を予測せず、`diff` の比較対象から外す。

### Strategy

**責務**: 合法手から1手を選ぶ(F4)。画面にもVLMにも依存しない。

```python
class Strategy(Protocol[S, M]):
    def choose(self, state: S, legal: Sequence[M], budget: "TimeBudget") -> M: ...
```

`TimeBudget` の残り時間が尽きたら、それまでの最善手を返す。

大戦略SSB2の攻撃は、画面の戦果予測を見てから実行を判断するため、次の口を追加で持つ。読み取った結果だけを受け取るので `Strategy` は画面に依存せず、呼び出しは大戦略SSB2の `MoveExecutor` の内部に閉じる。

```python
class ForecastReviewer(Protocol[S]):
    def accept(self, state: S, forecast: BattleForecast) -> bool: ...
```

### MoveExecutor

**責務**: `Move` を実際の操作として実行する。ゲーム固有の画面遷移(部隊を選ぶ → 移動を選ぶ → 移動先を選ぶ、など)と、途中の画面確認の知識はここに閉じ込める。

```python
class MoveExecutor(Protocol[S, M]):
    def execute(self, io: GameIo, state: S, move: M) -> "ExecutionResult": ...
```

途中の画面が想定と違えば、それ以上の操作を送らず `ExecutionResult` で失敗を返す。

入力の途中で失敗した手の後に盤を戻せる executor は、`RecoverableExecutor.recover(io, result) -> bool` も実装する。戻すのは、画面で取り消せると確かめられたときだけ。戻せたら True、戻せない(その画面から先を読んで続ける)ならそのまま True、状態が分からず先へ進めないなら False(実行ループが止まる)。

### AgentRunner / SafetyGuard

**責務**:
- `AgentRunner`: 取得 → 認識 → 思考 → 操作 → 変化確認のループを回す(F5)
- `SafetyGuard`: 緊急停止キーの監視と、停止条件の判定を担う。ループの各段階の前に確認する

```python
class AgentRunner[S, M]:
    def run(self) -> RunSummary: ...   # モード、プラグイン、GameIo、ログの書き込み先は生成時に渡す

class SafetyGuard:
    def abort_requested(self) -> bool: ...
    def check_ui(self, recognition: Recognition) -> StopReason | None: ...   # 禁止・想定外・低信頼度
    def check_progress(self, *, steps_done, repeated, unchanged, waited_sec) -> StopReason | None: ...
```

**実行ループの規則**(実装は `application/runner.py`):
- 1手の判断ごとに、緊急停止 → 上限(`STEP_LIMIT`) → 取得と認識 → 前の手の確定 → 画面の判定 → 進行の判定 → 思考 → 実行の順に進む
- 「前の手の確定」は、次の観測の最初の画像と、操作の対象にした画像を `ChangeDetector` で比べ、予測盤面との差異を `Rules.diff` で求めて、前の手の `StepRecord` を保存する。**画面を余分に取得しない**
- 画面が変わらなかった連続回数が `unchanged_limit`(既定2)に達したら `NO_SCREEN_CHANGE`。1回目は同じ手をやり直す
- 止めるときは、原因の画像と認識結果の重ね描きを `StepRecord` として保存し、操作は送らない
- `Strategy` が合法手以外を返したら、停止ではなくバグとして例外にする
- **失敗の回復**(`RunnerConfig.recovery_limit` 回まで。既定 0 = 回復せず止める。詳細な表は Wingspan の `.steering/20261112-phase-wingspan/02_DESIGN.md`「失敗の回復」):
  - 失敗は 3 種類に分ける。入力前の失敗は画面を読み直して同じ手をやり直す。入力途中の失敗は読み直して続ける。認識の失敗は待って撮り直す
  - 連続の失敗が `recovery_limit` を超えたら停止する(理由は `detail`)。手が 1 つ成功したら、失敗の数と外した手を忘れる
  - 失敗は手の種類で数える。2 回続いたらその種類を候補から外し(入力途中の失敗は、取り消せるときだけ取り消してから)、候補が尽きたら停止する
  - 回復中も、確認できた画面でしか入力を送らない。取り消しは、取り消しの印が見えているときだけ押す
  - 回復は `run.json` の `recoveries` に記録する。回復処理の弱点は `scripts/wingspan/fault_injection.py`(模擬の端末に誤読・画面の遅れ・実行の失敗を混ぜて、停止理由を集計する)で、実機の前に洗い出す
- `RunSink`(ログの書き込み先)は `core` の Protocol で、`RunLogger` がそれを満たす。`application` は `infrastructure` に依存しない

**依存関係**: `ScreenSource`、`InputDriver`、`ChangeDetector`、`GamePlugin`、`RunLogger`

### RunLogger / Replayer / EvalHarness

**責務**:
- `RunLogger`: 各手の `StepRecord` と画像を保存する(F6)
- `Replayer`: 保存した画像から認識〜思考を再実行する。入力は行わない。手ごとに、認識を呼ぶ直前の状態(直前の局面、プラグインの記憶、思考の乱数の位置)を読み戻すので、途中の手だけでも再現できる。認識と実行の間で記憶を持つプラグインは `ReplayablePlugin` を実装する
- 途中再開(`application/resume.py`): 止まった実行の最後の保存状態(手ごとの「認識を呼ぶ直前の状態」)から、同じ対局を続ける。続きの最初の観測は画面から読み直す。再開した実行は完走の数に入れない
- `EvalHarness`: 評価セットで認識の正答率を計測し、誤認識の画面を評価セットへ追加する

```python
class EvalHarness:
    def evaluate(self, game: str) -> "EvalReport": ...   # 要素種別ごとの正答率
    def add_case(self, frame_path: str, label: dict) -> None: ...
```

### VlmClient

**責務**: OpenAI互換APIでローカルVLMを呼び、応答をスキーマで検証する(F8)。

```python
class VlmClient(Protocol):
    def ask(self, image: np.ndarray, prompt: str, schema: type[BaseModel],
            adapter: str | None = None) -> BaseModel: ...
```

**制約**:
- 応答がスキーマに合わなければ読み取り失敗として扱い、推測で補わない
- `VlmReader` は `ElementReader` の実装であり、選択肢を限定した分類として使う
- 想定外画面の判断も、選択肢からの分類に限る。VLMの出力をそのまま操作にしない
- 停止した画面の分類(`application/diagnosis.py`)は、全ゲーム共通の4種類(`menu` / `play` / `dialog` / `result`)で、記録にだけ使う。VLMを利用できなくても、停止理由と終了の扱いは変えない
- 接続先は自分のPCだけを許し、システムのプロキシを使わない。`adapter` は未対応

### DatasetBuilder

**責務**: 実行ログと自動生成した盤面画像から `(画像, 正解)` の学習データを作る(F9)。アカウント情報などの領域はマスクする。学習自体はノートブックで行う。

## ユースケース図

### 1手の実行

```mermaid
sequenceDiagram
    participant R as AgentRunner
    participant G as SafetyGuard
    participant P as Recognizer
    participant L as Rules
    participant T as Strategy
    participant M as MoveExecutor
    participant D as RunLogger

    R->>G: abort_requested()
    R->>P: observe(io, previous)
    P-->>R: Recognition
    alt 停止すべき状態
        R->>D: 原因画像とStopReasonを保存
    else WAITING
        R->>R: 待機して取得からやり直す
    else PLAYABLE
        R->>L: legal_moves(state)
        L-->>R: 合法手
        R->>T: choose(state, legal, budget)
        T-->>R: Move
        R->>M: execute(io, state, move)
        M-->>R: ExecutionResult
        R->>R: 画面変化と予測との差異を確認
        R->>D: StepRecordを保存
    end
```

**フロー説明**:
1. 緊急停止の要求を確認してから画面を取得する
2. `FORBIDDEN`、`UNKNOWN`、低信頼度のいずれかなら、操作せずに停止する
3. `WAITING` なら待機時間を置いて取り直す。待機が上限を超えたら `NO_SCREEN_CHANGE` で停止する
4. `step` モードでは、選んだ手を表示して人の確認を待ってから操作する
5. 操作後の盤面が予測と違っても、それだけでは止めない。差異を記録し、次の手は読み直した盤面で判断する。遭遇戦で移動が途中で止まった場合もこの経路に入る

### 大戦略SSB2の1ターン

`AgentRunner` から見れば、上の「1手の実行」を繰り返しているだけである。大戦略SSB2に固有の処理は、次の図のとおりプラグインの内部に閉じる。

```mermaid
sequenceDiagram
    participant R as AgentRunner
    box 大戦略SSB2プラグイン
        participant P as Recognizer
        participant S as MapScanner
        participant T as Strategy
        participant M as MoveExecutor
        participant F as ForecastReviewer
    end

    R->>P: observe(io, previous)
    alt ターン開始時
        P->>S: scan_full(io)
    else 部隊の行動後
        P->>S: scan_around(io, 移動先, 索敵範囲)
    end
    P-->>R: Recognition
    R->>T: choose(次の部隊の合法手)
    T-->>R: Move
    R->>M: execute(io, state, move)
    opt 攻撃
        M->>F: accept(state, 読み取った戦果予測)
        alt 拒否
            M->>M: 攻撃を取り消して待機する
        end
    end
    M-->>R: ExecutionResult
```

**フロー説明**:
1. 地形はマップごとに1回だけ読んでキャッシュする
2. ターン開始時に部隊・拠点・視界を全体スキャンする
3. 部隊が動いたら周辺だけ読み直す。全体の読み直しをしないことで、最大50部隊の1ターンを `docs/01` の時間基準に収める
4. 部隊の選択は次部隊のショートカットで行う
5. 全部隊の行動後に `Produce` を選び、最後に `EndTurn` を選ぶ

## 実行状態の遷移

```mermaid
stateDiagram-v2
    [*] --> Capture
    Capture --> Recognize
    Recognize --> Waiting: 相手の手番、演出中
    Waiting --> Capture: 待機後
    Recognize --> Think: 操作可能
    Think --> Confirm: stepモード
    Think --> Act: autoモード
    Confirm --> Act: 人が承認
    Confirm --> Stopped: 人が中止
    Act --> Verify
    Verify --> Capture: 次の手へ
    Recognize --> Finished: GAME_OVER
    Recognize --> Stopped: 想定外、低信頼度、禁止画面
    Verify --> Stopped: 変化なし、同一状態の繰り返し
    Stopped --> [*]
    Finished --> [*]
```

## アルゴリズム設計

重みはすべて初期値であり、対戦結果を見て調整する。

### Kahunaの手の選択

**目的**: 手札と場札から、決算で島の支配数を上回る手を選ぶ。実装は `plugins/kahuna/logic/strategy.py`、重みは `plugins/kahuna/data/strategy.toml`。

盤面を次の式で採点する(自分から見た良さ)。

```text
score = 島の重み × (自分のカフナコマ数 - 相手のカフナコマ数)
      + 3 × (自分があと1本で支配できる島の数 - 相手の数)
      + 1 × (自分の杖コマ数 - 相手の杖コマ数)

島の重み = ラウンドごとに 10 / 14 / 20。山札と場札の残りが4枚以下なら2倍
```

呼び出しごとに「次の1手」を返す。

1. **杖コマを置く/除去する手**: 各候補を `apply_unchecked` で進めて、採点の増分からカードの代価(1枚あたり1.5。除去は2枚)を引く。最良の手の正味が0.2を超えれば、それを選ぶ。手札は1手番に1枚しか増えないので、カードを使うこと自体に代価をつけた
2. **手番を終える**: 1の手が無ければ、引く。場札のカードは「持ったとき杖コマを置いて得られる増分の最大値」で比べ、山札は12島の平均の0.8倍で見積もる
3. **手札が5枚で引けない**ときは、同じ指標が最も低いカードを捨ててから引く。引く札が無ければ、引かずに終える
4. 思考時間の上限に達したら、杖コマの候補の評価を打ち切り、引く/終えるへ進む

- 途中終了で勝つ手は+1,000,000、負ける手は-1,000,000と評価する
- 相手の応手を読む探索は入れていない(F10)。評価関数の1手選択だけで、自己対戦でランダムに勝てている(受け入れ条件は `docs/01`)

### Hiveの手の選択

**目的**: 合法手から、持ち時間内で相手の女王を囲む手を選ぶ。実装は `plugins/hive/logic/strategy.py`、重みは `plugins/hive/data/strategy.toml`。

盤面は、女王の周りの埋まり方だけで採点する(手番の側から見た値)。

```text
score = 2 × (相手の女王の周囲の埋まり数 - 自分の女王の周囲の埋まり数)

周囲の埋まり数: 女王の隣6マスのうち、駒があるマスの数(0〜6)。女王を置く前は 0
終局: 勝ち +1,000,000 / 負け -1,000,000 / 引き分け 0
```

動ける手の数は評価に入れない。葉の局面で両者の合法手を作ると、探索が遅すぎるため。

1. 合法手を列挙する(ワンハイブ、滑り込み、ゲート、女王の期限を満たすもの)。動ける手が0なら `Pass`
2. 打った後の盤が画面に収まる手(列の範囲が7以下)を優先する。収まる手が無ければ、全部から選ぶ
3. 同点の手を乱数で選ぶため、候補を `random.Random`(引数で受ける)で並べ替える(グローバル乱数は使わない。ruffで禁止)
4. 反復深化のアルファベータで、深さ1から最大4まで読む。持ち時間が切れたら、最後に読み切った深さの手を返す。2手目以降の読みは、評価の良い順に並べて枝を刈る

- 持ち時間は `config/hive.toml` の5秒。深さ4は中盤の局面(合法手47)で約1.2秒
- 両方の女王が囲まれた局面の扱い、パスの表示は**未確認**(`RESULT.md`)。実装は既定値(パスは動ける手が無いときだけ、同時囲みは引き分け)とし、画面で確かめて差し替える
- 自己対戦(`simulation.py`)で、不正な手が出ないことを確かめる

### Hiveの認識

実装は `plugins/hive/vision/`。取得画像 1080x2432 を基準にする。自分の色は黒(CPU戦で、先手の白と対局する)。テンプレートは使わない。駒の種類は絵の色で決まり、側は地の色で決まるため。

| ファイル | 担当 |
|---|---|
| `grid.py`、`pieces.py` | マスの検出と座標の変換、絵の色からの種類の判定 |
| `recognizer.py`、`screens.py` | 盤の読み取りと照合、画面の種類の判定 |
| `stitch.py`、`wide.py` | 盤が画面より広いときの継ぎ合わせと、寄せる操作 |

1. **マスの検出**: 白系の地のマスを、侵食で隣と切り離して数え、重心を中心とする。白が1つも見えないときは、黒系の地も同様に数える。
2. **格子**: 面積が中央値に近い白のマスを基準に、盤の格子の全点を求める(公称は横 1.5R、縦 √3R、R=77.3画素。間隔は白のマスの位置から最小二乗で合わせる)。各格子点の中心の周り(半径45画素)で、白系・黒系の地が占める割合を見る。0.3以上なら駒がある。盤の範囲(上端 360、下端 2110)の外、および中心の円が盤からはみ出す点は見ない。白のマスの中心が格子点から12画素を超えてずれるときは、盤の大きさが違う画面(説明など)とみなし、1 の方法に戻す。
3. **種類**: 中心の絵の色(彩度と明度が高い画素)の中央値の、色相と明度を基準色と比べる。橙(明)=女王、茶=クモ、青=アリ、緑=バッタ、紫=カブトムシ。明るさの差は90で1とみなす(黒いマスの絵は白より少し暗く写るため)。確信度が閾値(0.5)未満なら読まない(`kind@q,r`)。
4. **隠れた駒**: 駒で覆われていない地のうち、マス1つ分の大きさに収まる塊の画素が閾値(2000画素)を超えると、下に隠れた駒があるとみなして止める(`hidden_piece`)。横長の通知や影は数えない。
5. **採用**: 直前の状態(`previous`)から、0手・1手・2手のどれかで読んだ盤になれば採用する。2手は、自分の手と、その後の相手の応手に当たる(runner は、自分の手の後も直前の状態を打つ前の盤のままにするため)。どれにも一致しなければ UNKNOWN(`no_matching_move`)で止まる。
6. **最初の観測**: `previous` が無いときは、空の盤(初期状態)から1手進んだ盤とみなして照合する(対局の開始)。
7. **手持ち**: 画像からは読まない。採用した状態の手持ちを使う。
8. **画面の状態**: 盤が読めない、または照合できない → UNKNOWN。採用した状態が囲みで終わっている → GAME_OVER。手番が自分 → PLAYABLE、相手 → WAITING。

**盤が画面より広いとき**: 画面の左右の端に地の色があれば、盤が切れているとみなす。盤の外の木目を引いて左右へ寄せ(マスから引くと駒が動くため)、中央・左・右の3枚を取って中央へ戻す。画面どうしのずれを位相相関で求めてマスをまとめ、上の 3 と 5 以降で状態を決める(4 の隠れた駒の判定は行わない)。認識の途中で入力を送るのは、この寄せる操作だけ。

**手の実行**(`executor.py`):
- 置くときは、手持ちの駒をタップしてから置き先をタップする。動かすときは、駒のマス、移動先の順にタップする
- 打つ前に盤の全体を読み、駒の配置が状態と一致しなければ打たない(`geometry_mismatch`)。打つマスが写っていなければ、寄せて読み直す
- 打った後に読み直し、予測した盤、またはそこから相手が1手進めた盤になれば成功とする
- Pass は操作が未確認のため実行しない(`pass_not_confirmed`)
- 実機の1局(step モード、24手)で実行した。手が意図どおり動いたかを人が画面で見る確認と、盤が広いときの読み取り・操作の確認は**未了**

既知の限界: メニュー、説明、選択の表示が盤に重なると 4 で止まる(安全側)。手番の表示(「Black's turn」など)は読んでいない。手番は照合した手から決める。

### Monopoly の判断

**目的**: 2 人対局(自分 Top Hat、AI は別の駒)で、AI の独占の完成を妨げながら、自分の独占を完成させて勝つ。実装は `plugins/monopoly/logic/`(画面に依存しない)。実機の入出力は `vision/`、実行ループは `runtime.py`。基準の多くは、実機の対局でのユーザー指示である。

**判断の入口**(`decisions.py` の `Decider` が、方針 `ExpectedValuePolicy` へ問い合わせる)

| 場面 | 基準 | 根拠 |
|---|---|---|
| 購入画面 | `deed_value` が定価を上回り、残す現金を割らないとき買う(見送りの条件は、次の「購入画面の見送り」) | 指示(2026-11-05) |
| 競り | ① 最初の入札で、相手の入札の上限の推定が信頼でき(観測がある)、相手の現金と同額より安く落札できそうなら、推定のすぐ上から入札する ② 外れて相手が上回ったら、相手の現金と同額で入札して落札する ③ 落札できないときは、相手に払わせる入札を重ねる(推定の上限の 90%、自分の価値 + 定価の 10%、残す現金のうち最小まで)。観測が無い間は、②③だけ(現行)。推定は、対局中の観測(相手が上回れたのに降りた額)から学習する | 指示(2026-11-05)、2026-11-10 |
| 購入画面の見送り | 定価を払えない相手には、見送って競りへ回す。さらに、相手の上限の推定が定価の 75% 以下で、その額で自分が落札できるなら見送る(独占に関わる土地、相手が同色を持つ土地は、定価で買う) | 指示(2026-11-05)、2026-11-10(仮) |
| 建設 | 期待収益(相手が次の手番でその土地に止まる確率 × 賃料の増分 ÷ 建設費)が `BUILD_MIN_RETURN`(0.01)以上のとき建てる。均等に建てる規則のため、同色の他の土地を先に建てる分を含めた「束」で比べる。ホテルも同じ式。現金に大きな余裕(₼600 以上)があるときは、下限を 0.005 に下げる。**自分の手番の End Turn の直前**に建てる(払い・購入を終えた現金で判断し、建てた直後に相手が動く)。色グループは、収益率(`group_return_factor`)の高い順 | 2026-11-10(模擬対戦: 強欲に 51.0%、旧ルールに 50.2%) |
| 刑務所 | 残りの土地が多い、または取ると揃う土地が残っている → 釈放カード、なければ ₼50 を払って早く出る。欲しい土地が無い → ゾロ目を待ち、3 回出なければカード(無ければ、ゲームが ₼50 を払わせる) | 指示(2026-11-08) |
| 取引の応答 | ① 自分だけが揃う、または鉄道・会社が増える → 受ける ② 双方が揃うが、自分の土地の評価が高い → 受ける ③ 相手だけが揃う → 1 枚 : 2〜3 枚(+ お金)の対案、不利なら断る | 指示(2026-11-08) |
| 負債 | 止まって所持金がマイナスになってから調達する(先回りしない)。順序: 揃っていない街を安い順に抵当 → 鉄道・会社を収益の低い順に抵当 → 抵当のまま取引 → 家・ホテルを、評価の低い色から売る。手が尽きたら止める(Auto Sell と Resign は、人が決める) | 指示(2026-11-08) |

**状態の最新化**(`sync.py`。2026-11-10)

台帳(Log と操作の結果で更新した状態)が主で、画面は照合に使う。画面の取得は 1 枚 約 2 秒かかるので、取得の回数が、時間を決める。

- **全体盤 1 枚から、タップなしで読む**(`vision/board_scan.py`): 所持金、28 か所の所有(盤の外側の棒の色)、抵当(赤い印)、ホテル、色グループごとの家の見積もり(±1 軒)、出目。盤を射影変換で真上から見た座標にして、マスごとの領域を格子から計算する(`board_geometry.py`)。マス単位の家の軒数は、家が重なって積み上がるため読めない
- **差のあった土地だけ直す**(`logic/reconcile.py`): 所有・抵当は、全体盤の読みが 2 回続けて同じなら採る(駒・演出の重なりによる 1 回の誤読で、台帳を書き換えない)。家は、見積もりが台帳と 2 軒以上違う独占の色グループだけ、拡大盤・建設画面を開いて軒数を読む
- **価格の読めない競りの落札**は、現金の差額から価格を逆算する(`logic/cash_check.infer_unpriced_auction`)。再同期しない
- **再同期**は、全体盤 1 枚 + 食い違う独占の色だけを開く。全体盤で読めない土地があるときだけ、全 28 か所を拡大盤から読み直す(約 130 秒)
- Log は、前回の読みにつながるまで読む(`read_until_joined`。通常 1〜2 ページ。初回は 3 ページ)

**安全規則**(`runtime.py`): 推測で操作しない。読めない画面・金額・土地名、色補正、食い違う現金では、入力を送らない。確認ダイアログは、本文を読んで期待の操作と合うときだけ Yes を押す(抵当と解除の取り違え対策)。座標は画面ごとに、実機で確かめた値だけを使う。

**強化が必要な欠陥**(ここを、次の対局の前に直す)

1. **相手の独占を分断する価値が無い。** `deed_value` は、相手が残りを**全部**持つときだけ阻止の価値を加え、相手が 1〜2 枚持つ段階では割り引く。2026-11-08 の対局で、ピンクの Virginia と St. Charles を、評価が定価をわずかに下回るとして見送り、競りで AI に取らせて、ピンクと黄を揃えさせた。ホテルの家賃(₼750〜₼1,200)で現金が尽き、敗北した。**原則: 未所有の色グループの土地には、最初の 1 枚から妨害価値を持たせ、購入・見送り・競りの上限に同じ値を使う。自分が持つ 1 枚は、AI との取引材料として価値を見る。**
2. **購入画面の判断と競りの上限が、別の計算だった。** B&O Railroad を見送り、競りで ₼63 多く払った。阻止価値(AI の 4 つ目の鉄道は賃料が倍)を、購入側が見ていなかった。**原則: 購入画面の判断と競りの上限は、同じ価値から出す。**
3. **現金の予備が薄く、揃えた色に家を建てる余力が無かった。** 購入と競りに、上限まで現金を使った。揃った色の建設の資金を、購入の予備に入れる(未実装)。
4. **取引で対案を出す操作が無い。** 判定は実装したが、実機で出す操作は未実装で、毎回断る。
5. **AI の方針の把握が足りない。** Easy の AI は、購入を拒まず、定価を超えて競り、1 : 1 の提案には対案を返す。記録は `.steering/20261104-monopoly-autoplay-handoff/scripts/events_game2_easy.log`。

### Colt Expressの手の選択

**目的**: 計画フェイズの出すカード、実行フェイズの選択から、5 ラウンド終了時の所持金の差と順位を高める手を選ぶ。実装は `plugins/coltexpress/logic/strategy.py`、重みと試行回数は `data/strategy.toml`(値はすべて仮で、自己対戦と実機の対局で直す)。

1. 合法手が 1 つなら、それを返す
2. `belief.sample` で、見えない情報(相手の手札と山札、裏向きのカード、伏せた財布の額、自分の山札の順)を標本化する。標本化の最初に `hide` を通すので、全部が分かる状態(自己対戦)を渡しても、見えないはずの情報は使わない
3. 候補の手ごとに、今のラウンドの終わりまで模擬する(自分の残りの手と相手は `opponents.py` の規則ベースの方針)。標本と相手の乱数は候補の手の間で共通にして、差のばらつきを減らす
4. 評価値(`evaluation.py`、単位 $)の平均が最も高い手を返す。試行は `min_samples` 回(4)は回し、持ち時間が切れるか `max_samples`(40)に達したら止める。探索木は作らない
5. 次のラウンドカードは扱わない(模擬は今のラウンドの終わりまで)

```text
評価値 = 自分の略奪品の合計 - rival × 相手の最大の合計
       + gunslinger × (ガンスリンガーを取る見込み) × (進行度 + 撃った数)
       - bullet_received × 受けた弾 × (1 - 進行度)
       - roof_distance × 金庫・宝石までの車両数
終局: 上の式の略奪品の合計を、ガンスリンガーを含む最終の所持金に替え、1 位なら final_rank を加える
```

自己対戦(`simulation.py`、`scripts/coltexpress/selfplay.py`)で、不正な手が出ないことと、規則ベースの相手 3 人に対する 1 位の割合を測る。

### Colt Expressの認識と追跡

実装は `plugins/coltexpress/vision/` と `logic/tracking.py`。取得画像(横向き 2432x1080)を基準にする。

**盤面の位置は画面から読まず、論理側で追跡する。** カメラが動くので、盗賊・保安官・略奪品の場所を固定の座標で読めず、相手のカードは裏向き・演出中で取りこぼすため。画面は追跡の検算に使う。

| 場面 | 認識と追跡 |
|---|---|
| 最初の盤面 | ラウンド 1 の最初の自分の番でだけ、盤を横ドラッグして複数枚撮り(`board_scan.py`)、車両ごとの盗賊・略奪品から作る。ルールの開始時の配置と合わなければ、理由を返して止まる。認識が入力を送るのは、この視点の移動だけ |
| 計画フェイズ | 相手は中身の分からないカードを 1 枚出したとする。3 枚引いていた場合は、実行フェイズの食い違いで分かる |
| 実行フェイズ | 相手の裏のカードと選択を、合法な進み方の候補(`Node`)として持つ。解決中のカード、上段の数、映っている車両、選択の印(`Sight`)と合わない候補を捨てる。候補の上限は 60 万で、超えたら止まる |
| 手を決める画面 | 間をあけて 2 回、同じに読めたときだけ使う。読めないもの(None)は比べない。手を決める根拠(選択の印)は、読めたもの全部が合法な選択肢と一致することを求める |

- 画面の種類は `screens.py`。どれにも当たらない画面は UNKNOWN(推測で別の画面にしない)。撮り直しは 1 回の認識の中で 5 回まで
- 数字は白い字の見本との照合、車両は屋根の帯の色、立ち絵・札・イベントはテンプレートで読む。VLM は使わない
- 読めなかったものは既定値で埋めず、止める(UNKNOWN)か待つ(WAITING)

**手の実行**(`executor.py`): 操作は 3 種類(手札のカードを上へドラッグ、ボタンのタップ、盤の上の選択の印のタップ)。どれも確認が無く、誤操作がそのまま 1 手になる。

- 送る前に、画面の種類と対象を確かめる。画面が想定と違う、対象が 1 つに決まらない、押す点が禁止領域(`layout.FORBIDDEN`)に入るのどれかなら、入力を送らず止まる。選択の印は、読めた印だけで 1 つに決まるときだけ押す
- 送った後に、画面が変わったかを確かめる
- 座標は、画像ごとの左端のずれ(`layout.content_offset`)を足して送る

**確認の範囲と限界**(`RESULT.md` §3.9〜3.11): 4 人のローカル対局(ジャンゴ)を、終局まで 1 局打った(1 位)。ただし途中で 7 回止まり、直して保存した記憶から再開した。止まらずに通せることは**未確認**。弱点は、相手の行動を取りこぼすと候補が数十万に増え、画面が 1 分近く止まって見えること、屋根の姿勢の見本が一部のキャラクターに無いこと、3・5・6 人の配置が未観測なこと。

### 大戦略SSB2の1部隊の判断

**目的**: ターン全体の組み合わせを探索せず、1部隊ずつ行動を決める。

#### ステップ1: 移動範囲の計算

`WeaponSpec.move_cost` を重みとする最短経路探索で到達可能ヘックスを求める。見えている敵の支配エリアは通過不可として扱う。

#### ステップ2: 行動候補の採点

```text
行動の採点(大きいほど良い)
  占領      : 拠点の価値 + 首都なら大きな加点
  攻撃      : 与ダメージ見積 - 被ダメージ見積 + 地形防御の補正
  前進      : 目標(敵首都、最寄りの未占領拠点)への距離の短縮
  後退・収納: 耐久や燃料が少ないときに加点
```

ダメージ見積は `WeaponSpec` の攻撃力と防御力の差から求める粗い値で、候補の絞り込みにだけ使う。実行するかは `ForecastReviewer` が画面の戦果予測で決める。

#### ステップ3: 行動順

1. 占領が可能な歩兵
2. 攻撃が可能な部隊(与ダメージ見積の大きい順)
3. その他の部隊(目標に近い順)

#### ステップ4: 生産

資金の範囲で、歩兵の数と前線の不足を見て決める。部隊数の上限50に達していれば生産しない。

#### 見えない敵の扱い

敵の位置は見えている範囲だけで判断する。見えない敵は状態に含めず、`Visibility.HIDDEN` のヘックスは前進の採点を少し下げる。予定外の遭遇戦は再認識で吸収する。

## CLI設計

```bash
bglm run --game kahuna --mode step          # 1手ずつ確認して実行
bglm run --game ssb2 --mode auto            # 連続実行
bglm calibrate --game ssb2                  # 座標キャリブレーション
bglm capture --game kahuna                  # 画面取得と入力の疎通確認
bglm eval --game kahuna                     # 認識の正答率を計測
bglm eval add <run_id> <step>               # 誤認識の画面を評価セットへ追加
bglm replay <run_id> [--step N]             # ログから認識〜思考を再実行
bglm run --game wingspan --mode auto --resume <run_id>   # 止まった実行の保存状態から、同じ対局を続ける
bglm diagnose <画像 | run_id> [--game G]    # 停止した画面をVLMで分類
```

- `--dry-run` を付けると、操作だけを行わずにループを回す
- 実行中は1行ごとに `手番 / 画面名 / 信頼度 / 選択手 / 所要時間` を表示する
- 停止時は `StopReason`、対象の画像パス、再現用の `bglm replay` コマンドを表示する
- 設定の `[vlm]` で `enabled = true` のときは、画面を読めずに止まった後(`UNKNOWN_SCREEN` / `LOW_CONFIDENCE` / `NO_SCREEN_CHANGE` / `REPEATED_STATE`)に画面を分類する。`AgentRunner` を使わないゲーム(Monopoly など)は `diagnose` に画像を渡す

## データ保存形式

配置場所は `docs/04` を参照。

```text
<実行ログのルート>/<run_id>/
├── run.json                  # RunSummary(detail、resumed_from、recoveries を含む)
└── steps/
    └── 000001/
        ├── frame_01.png      # 取得した画像。1手に複数枚あり得る
        ├── overlay.png       # 認識結果の重ね描き
        ├── step.json         # StepRecord
        └── memory.pkl        # 認識を呼ぶ直前の状態(リプレイ用)
# run.json と同じ階層に、分類したときは diagnosis.json(対象の手と画像、分類、モデル名)

<評価セットのルート>/<game>/
├── <case_id>.png
└── <case_id>.json            # 正解ラベル
```

`memory.pkl` は pickle 形式で、読み込みで作れる型は `bglm` で定義されたクラスに限る(pickle は読むだけで任意の処理を実行できるため)。無い実行ログは、何も覚えていない状態から再実行する。

`step.json` の例:

```json
{
  "run_id": "20261030-190000-kahuna",
  "step": 12,
  "frame_paths": ["steps/000012/frame_01.png"],
  "recognition": {"ui": {"kind": "playable", "screen": "my_turn"}, "confidence": 0.97},
  "legal_move_count": 8,
  "chosen_move": {"type": "PlaceStick", "card": "Aloha", "line": 14},
  "actions": [{"type": "Tap", "at": {"x": 512, "y": 1880}}],
  "predicted_diff": null,
  "screen_changed": true,
  "elapsed_ms": {"capture": 420, "recognize": 310, "think": 40, "act": 900}
}
```

`card` の値は説明用の例である。実際の島名はアプリの表示に合わせる。

## 既定値

| 設定 | 既定値 | 根拠 |
|---|---|---|
| 認識の信頼度の閾値 | 0.8(仮) | 評価セットの計測で調整 |
| ステップ上限 | Kahuna 1000、大戦略SSB2 15000(仮) | 大戦略SSB2は99ターン×50部隊×3操作程度を上限の目安にした |
| 同一状態の繰り返し上限 | 3回(仮) | 同じ手の空振りを早く止めるため |
| 待機の上限 | 300秒(仮) | 相手の手番の所要時間を計測して調整 |
| 待機中の取り直しの間隔 | 2秒(仮) | 相手の手番の演出の長さを計測して調整 |
| 失敗から回復を試みる回数の上限(`recovery_limit`) | 0(Wingspan は 3。0〜10) | 同じ手のやり直しと、取り消し・手の入れ替えを一巡できる最小の回数(仮) |
| 画面が変わらない回数の上限 | 2回 | 1回だけやり直し、それでも変わらなければ停止する(エラーハンドリングの方針) |
| 緊急停止キー | F12 | 設定で変えられる。ゲーム側のキー割り当てと衝突したら変える |
| 思考時間の上限 | `docs/01` の非機能要件に従う | `docs/01` が正本 |
| `[vlm] enabled` | `false` | 停止後の分類は数十秒かかるので、使うときだけ有効にする |
| `[vlm] base_url` | `http://127.0.0.1:11434/v1` | Ollama。自分のPC以外は設定の読み込みで拒否する |
| `[vlm] model` | `qwen3-vl:4b-instruct` | 2026-12-13 の測定で、8Bと正解数が同じで2倍以上速い |
| `[vlm] timeout_sec` | 180(10〜600) | 読み込み約43秒 + 推論約21秒の実測に余裕を足した値 |

値の変更時は `docs/05` のパラメータ境界値の方針に従う。

## パフォーマンス最適化

- **再認識の範囲を絞る**: 大戦略SSB2は地形をキャッシュし、部隊の行動後は周辺だけ読み直す
- **軽い手段を先に使う**: 信頼度が十分なら重い読み取り手段を呼ばない
- **ゲーム側の演出を切る**: 大戦略SSB2の戦闘シーンと移動演出はオプションで省略する
- **VLMは切り出し画像だけ**: 画面全体を送らないことで、処理時間とメモリ使用量を抑える。停止した画面の分類だけは例外で、画面全体を幅1280pxに縮小して渡す(実行ループの外)

## セキュリティ考慮事項

- **外部送信の防止**: VLMの接続先はローカルのみ許可する。別ホストの指定は既定で拒否する
- **個人情報**: ログと評価セットはGitの管理外に置く。学習データ化の際に `DatasetBuilder` がマスクする
- **対象外の操作**: `FORBIDDEN` 画面では入力を送らない
- **緊急停止**: キー監視はループと別スレッドで行い、ループが処理中でも検知する

## エラーハンドリング

**基本方針**: 自動プレイ中に判断できないことが起きたら、推測で操作せず止める。盤面が壊れていない失敗は、確認できた範囲で回復して続ける。止まった後は、原因を直してから `--resume` で同じ対局を続けられる。

| エラー種別 | 処理 | ユーザーへの表示 |
|---|---|---|
| 緊急停止キー | 入力を止めて終了する | 「緊急停止しました」 |
| 低信頼度 | 操作せず停止。対象画像と要素名を保存する | 「認識の信頼度が不足しています: <要素名>」 |
| 想定外の画面 | 操作せず停止。VLM連携が有効なら分類を試み、結果をログに残す | 「想定外の画面です: <画像パス>」 |
| 禁止画面 | 直ちに停止する | 「対象外の画面のため停止しました」 |
| 画面変化なし | 1回だけ操作をやり直し、変わらなければ停止する | 「操作が反映されませんでした」 |
| 同一状態の繰り返し | 上限で停止する | 「同じ状態が繰り返されています」 |
| 合法手なし | 手番を終える操作が無ければ停止する | 「合法手がありません」 |
| 実行の失敗(手を実行できない、画面を読めない) | `recovery_limit` の回数まで、やり直し・取り消し・手の入れ替えで回復する。超えたら停止する | ログのみ(停止時は `detail`) |
| 予測との差異 | 停止せず記録し、読み直した盤面で続ける | ログのみ |
| ウィンドウ消失、端末切断 | 停止する。端末の自動再接続はしない | 「画面を取得できません: <対象>」 |
| VLMサーバ不通、応答不正 | その読み取り手段を失敗扱いにする。他に手段が無ければ低信頼度として停止する | 「VLMを利用できません」 |
| 設定不正 | 起動前に検証して終了する | 「設定が不正です: <項目>」 |

## テスト戦略

`docs/05_DEVELOPMENT-GUIDELINES.md` の「テスト戦略」を単一情報源とする(種別・配置・カバレッジ目標・書き方)。
