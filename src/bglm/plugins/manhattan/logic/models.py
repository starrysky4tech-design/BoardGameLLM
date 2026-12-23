"""局面と手のデータ。ページ番号はアプリ内ルールブックのもの。画面には依存しない。"""

from dataclasses import dataclass
from enum import Enum


class Role(Enum):
    LABORER = "laborer"
    ENGINEER = "engineer"
    SCIENTIST = "scientist"


class Fuel(Enum):
    PLUTONIUM = "plutonium"
    URANIUM = "uranium"


class Space(Enum):
    """メインボードの労働者のマス(p.8〜p.12)。航空攻撃・修理・諜報は占有の記録だけに使う。"""

    CONSTRUCTION = "construction"
    MINE_PAY = "mine_pay"  # $5 を払って 4
    MINE_SHARED = "mine_shared"  # 3。相手も 1
    MINE_ENGINEER = "mine_engineer"  # 2
    UNIVERSITY_LABORERS = "university_laborers"
    UNIVERSITY_ENGINEER = "university_engineer"
    UNIVERSITY_SCIENTIST = "university_scientist"
    UNIVERSITY_PAY = "university_pay"  # $3 で技師か科学者
    FACTORY_FIGHTERS = "factory_fighters"
    FACTORY_BOMBERS = "factory_bombers"
    FACTORY_YELLOW = "factory_yellow"  # イエローケーキ 3 で $5
    FACTORY_SHARED = "factory_shared"  # $5。相手も $2
    FACTORY_EXPERT = "factory_expert"  # 技師か科学者で $3
    DESIGN_BOMB = "design_bomb"
    REACTOR = "reactor"
    ENRICHMENT = "enrichment"
    AIR_STRIKE_1 = "air_strike_1"
    AIR_STRIKE_2 = "air_strike_2"
    REPAIR = "repair"
    ESPIONAGE = "espionage"


@dataclass(frozen=True)
class Workers:
    laborers: int = 0
    engineers: int = 0
    scientists: int = 0

    def count(self, role: Role) -> int:
        return {
            Role.LABORER: self.laborers,
            Role.ENGINEER: self.engineers,
            Role.SCIENTIST: self.scientists,
        }[role]

    def add(self, role: Role, amount: int) -> "Workers":
        value = self.count(role) + amount
        if value < 0:
            raise ValueError(f"労働者が足りない: {role.value} {value}")
        counts = {r: self.count(r) for r in Role}
        counts[role] = value
        return Workers(counts[Role.LABORER], counts[Role.ENGINEER], counts[Role.SCIENTIST])

    @property
    def total(self) -> int:
        return self.laborers + self.engineers + self.scientists


@dataclass(frozen=True)
class Worker:
    """置く労働者 1 人。contractor は灰色の契約労働者(p.6)。"""

    role: Role
    contractor: bool = False


@dataclass(frozen=True)
class Placed:
    owner: int  # 置いたプレイヤー
    worker: Worker


@dataclass(frozen=True)
class Gain:
    """産出 1 つ分。"""

    money: int = 0
    yellow: int = 0
    fighters: int = 0
    bombers: int = 0
    uranium: int = 0
    plutonium: int = 0
    workers: Workers = Workers()
    either_expert: bool = False  # 技師か科学者を 1 人(選ぶ)


@dataclass(frozen=True)
class Cost:
    money: int = 0
    yellow: int = 0
    uranium: int = 0


@dataclass(frozen=True)
class BuildingCard:
    """建物カードの中身。slots の None は「どの労働者でもよい」(p.6)。

    costs と outputs は「どれか 1 つ」を選ぶ(スラッシュ区切り。p.8, p.13)。
    """

    kind: str  # mine / factory / university / reactor / enrichment
    slots: tuple[Role | None, ...]
    outputs: tuple[Gain, ...]
    costs: tuple[Cost, ...] = (Cost(),)


@dataclass(frozen=True)
class Building:
    card: BuildingCard | None  # None は中身を読めていない建物(手を作らない)
    workers: tuple[Placed, ...] = ()
    damage: int = 0


@dataclass(frozen=True)
class BombCard:
    name: str
    fuel: Fuel
    fuel_amount: int
    scientists: int
    engineers: int
    load_cost: int
    points: int
    tested_points: int  # ウランの爆弾は points と同じ(p.14)


@dataclass(frozen=True)
class Bomb:
    """建造した爆弾。"""

    card: BombCard
    loaded: bool = False
    workers: tuple[Placed, ...] = ()


@dataclass(frozen=True)
class Player:
    money: int = 0
    yellow: int = 0
    fighters: int = 0
    bombers: int = 0
    uranium: int = 0
    plutonium: int = 0
    spies: int = 0
    supply: Workers = Workers()  # 手元の常用労働者
    contractors: Workers = Workers()  # 手元の契約労働者
    buildings: tuple[Building, ...] = ()
    hand: tuple[BombCard, ...] = ()
    bombs: tuple[Bomb, ...] = ()
    test_counter: int | None = None  # 実験をしたら、その点(p.15)
    test_workers: tuple[Placed, ...] = ()  # 実験の札の上の労働者(p.15)
    score: int = 0


@dataclass(frozen=True)
class State:
    players: tuple[Player, ...]
    me: int
    current: int
    main: tuple[tuple[Space, Placed], ...] = ()
    market: tuple[BuildingCard | None, ...] = (None,) * 7
    offered: tuple[BombCard, ...] = ()  # 表向きの爆弾カード
    bribe: int = 0
    used_main: bool = False  # この手番にメインボードへ置いた(p.5)
    used_building: bool = False  # この手番に建物へ置いた
    retrieved: bool = False  # この手番は回収した
    used_bomb: bool = False  # この手番に爆弾の操作をした(置く手番。p.14)
    picking: tuple[BombCard, ...] = ()  # 爆弾の設計で、今選ぶ候補(p.11)
    repairing: bool = False  # 建物の修理を選ぶ場面(p.11)


@dataclass(frozen=True)
class PlaceMain:
    space: Space
    workers: tuple[Worker, ...]
    building: int | None = None  # 建設: 市場の番号
    hire: Role | None = None  # $3 の大学で選ぶ


@dataclass(frozen=True)
class PlaceBuilding:
    building: int
    workers: tuple[Worker, ...]
    output: int = 0
    cost: int = 0


@dataclass(frozen=True)
class Retrieve:
    pass


@dataclass(frozen=True)
class EndTurn:
    pass


@dataclass(frozen=True)
class BuildBomb:
    hand: int
    workers: tuple[Worker, ...]


@dataclass(frozen=True)
class LoadBomb:
    bomb: int


@dataclass(frozen=True)
class TestBomb:
    __test__ = False  # pytest に収集させない

    bomb: int


@dataclass(frozen=True)
class PickBomb:
    index: int  # State.picking の番号


@dataclass(frozen=True)
class SkipRepair:
    """修理せずに閉じる。修理は任意(p.11)。"""


Move = (
    PlaceMain
    | PlaceBuilding
    | Retrieve
    | EndTurn
    | BuildBomb
    | LoadBomb
    | TestBomb
    | PickBomb
    | SkipRepair
)
