"""Colt Express の状態と手の表現。画面にも VLM にも依存しない(docs/04 の logic の規則)。

車両の番号は最後尾が 0、機関車が末尾。p.N はルールブック(.steering/20261111-phase-coltexpress/RESULT.md §3)。
"""

from dataclasses import dataclass, replace
from enum import Enum


class Character(Enum):
    DOC = "doc"
    CHEYENNE = "cheyenne"
    TUCO = "tuco"
    BELLE = "belle"
    DJANGO = "django"
    GHOST = "ghost"


class Card(Enum):
    MOVE = "move"
    FLOOR = "floor"
    ROB = "rob"
    FIRE = "fire"
    PUNCH = "punch"
    MARSHAL = "marshal"
    BULLET = "bullet"  # 受けた弾。出せない(p.2)


class LootKind(Enum):
    PURSE = "purse"
    JEWEL = "jewel"
    STRONGBOX = "strongbox"


class Turn(Enum):
    NORMAL = "normal"
    TUNNEL = "tunnel"  # 裏向きに出す
    DOUBLE = "double"  # 加速: 各自が続けて 2 回
    REVERSE = "reverse"  # 転換: 逆回り


class Event(Enum):
    ANGRY_MARSHAL = "angry_marshal"
    SWIVEL_ARM = "swivel_arm"
    BRAKING = "braking"
    TAKE_IT_ALL = "take_it_all"
    REBELLION = "rebellion"
    PICKPOCKETING = "pickpocketing"
    MARSHALS_REVENGE = "marshals_revenge"
    HOSTAGE = "hostage"


class Phase(Enum):
    DEAL = "deal"  # 配り直し待ち(乱数が要るので apply では進めない)
    PLANNING = "planning"
    EXECUTION = "execution"
    FINISHED = "finished"


class Stage(Enum):
    """実行フェイズで、いま選ぶもの。"""

    MOVE = "move"
    FLOOR = "floor"
    FIRE = "fire"
    ROB = "rob"
    PUNCH_TARGET = "punch_target"
    PUNCH_LOOT = "punch_loot"
    PUNCH_DIRECTION = "punch_direction"
    MARSHAL = "marshal"


@dataclass(frozen=True)
class Spot:
    car: int
    roof: bool = False


@dataclass(frozen=True)
class Loot:
    kind: LootKind
    value: int | None = None  # None は伏せられた財布(額が分からない)


@dataclass(frozen=True)
class Bandit:
    character: Character
    spot: Spot
    loot: tuple[Loot, ...] = ()
    cash: int = 0  # 車掌の人質の身代金
    bullets_left: int = 6
    bullets_received: int = 0
    hand_count: int = 0
    hand: tuple[Card, ...] | None = None  # None は中身が分からない
    deck: tuple[Card, ...] | None = None  # 山札の順(先頭が上)。模擬のときだけ持つ


@dataclass(frozen=True)
class RoundCard:
    id: str
    turns: tuple[Turn, ...]
    event: Event | None = None
    station: bool = False


@dataclass(frozen=True)
class PlayedCard:
    owner: int
    card: Card | None  # None は裏向きで中身が分からない
    face_down: bool = False
    turn: int = 0  # 出されたターン(実機の追跡で、画面のターン表示と比べる)


@dataclass(frozen=True)
class Pending:
    stage: Stage
    actor: int
    target: int | None = None  # 殴打の相手
    drop: LootKind | None = None  # 落とす略奪品。画面に出るのは、飛ばす向きを選んだあと


@dataclass(frozen=True)
class ColtState:
    """1 局の状態。`players` は時計回りの席順。`floor` は (場所, 略奪品) の並び。"""

    players: tuple[Bandit, ...]
    me: int
    marshal: int
    floor: tuple[tuple[Spot, Loot], ...]
    rounds: tuple[RoundCard | None, ...]  # 5 ラウンド。None はまだめくられていない
    round_index: int = 0
    first_player: int = 0
    phase: Phase = Phase.DEAL
    turn_index: int = 0
    seat: int = 0  # このターンで何人目か
    repeat: int = 0  # 加速のターンの何回目か
    stack: tuple[PlayedCard, ...] = ()  # 先に出したものが先頭(解決もこの順)
    pending: Pending | None = None
    neutral_bullets: int = 13
    spare_strongbox: bool = True
    notice: bool = False  # ラウンドカードなどの表示が出ている

    @property
    def cars(self) -> int:
        return len(self.players) + 1  # 客車は人数分 + 機関車(p.2)

    @property
    def round_card(self) -> RoundCard:
        card = self.rounds[self.round_index]
        if card is None:
            raise ValueError("今のラウンドカードが分からない")
        return card

    def with_player(self, index: int, bandit: Bandit) -> "ColtState":
        players = (*self.players[:index], bandit, *self.players[index + 1 :])
        return replace(self, players=players)

    def loot_at(self, spot: Spot) -> tuple[Loot, ...]:
        return tuple(loot for at, loot in self.floor if at == spot)

    def actor(self) -> int | None:
        """次に選ぶ人。選ぶ場面でなければ None。"""
        if self.phase is Phase.PLANNING:
            turn = self.round_card.turns[self.turn_index]
            step = -self.seat if turn is Turn.REVERSE else self.seat
            return (self.first_player + step) % len(self.players)
        if self.phase is Phase.EXECUTION and self.pending is not None:
            return self.pending.actor
        return None


# --- 手(1 操作 = 1 手) ---


@dataclass(frozen=True)
class Acknowledge:
    """表示(ラウンドカードなど)を閉じる。"""


@dataclass(frozen=True)
class PlayCard:
    card: Card
    face_down: bool = False  # トンネルのターンと、ゴーストの能力(p.5)


@dataclass(frozen=True)
class DrawCards:
    pass


@dataclass(frozen=True)
class MoveTo:
    car: int


@dataclass(frozen=True)
class ChangeFloor:
    pass


@dataclass(frozen=True)
class Shoot:
    target: int


@dataclass(frozen=True)
class Rob:
    kind: LootKind


@dataclass(frozen=True)
class Punch:
    target: int


@dataclass(frozen=True)
class DropLoot:
    kind: LootKind


@dataclass(frozen=True)
class Knock:
    car: int


@dataclass(frozen=True)
class MoveMarshal:
    car: int


ColtMove = (
    Acknowledge
    | PlayCard
    | DrawCards
    | MoveTo
    | ChangeFloor
    | Shoot
    | Rob
    | Punch
    | DropLoot
    | Knock
    | MoveMarshal
)
