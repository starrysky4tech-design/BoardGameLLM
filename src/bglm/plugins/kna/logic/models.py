"""King & Assassins の状態と手。画面に依存しない。

駒の番号は固定: 王 = 0、騎士 = 1〜7、市民 = 8〜19。公開された暗殺者は、市民の駒の `revealed` で表す。
"""

from dataclasses import dataclass
from enum import Enum
from typing import NamedTuple

KING_ID = 0
KNIGHT_IDS = tuple(range(1, 8))
CITIZEN_IDS = tuple(range(8, 20))
ASSASSIN_COUNT = 3
WOUNDS_TO_DIE = 2


class Side(Enum):
    KING = "king"
    ASSASSIN = "assassin"

    @property
    def other(self) -> "Side":
        return Side.ASSASSIN if self is Side.KING else Side.KING


class Kind(Enum):
    KING = "king"
    KNIGHT = "knight"
    CITIZEN = "citizen"


class Cell(NamedTuple):
    col: int
    row: int


@dataclass(frozen=True)
class Piece:
    id: int
    kind: Kind
    cell: Cell
    revealed: bool = False  # 公開された暗殺者(市民の駒だけが True になる)


@dataclass(frozen=True)
class RoundCard:
    assassin_ap: int
    king_ap: int
    knight_ap: int
    cuffs: bool  # このラウンドに市民を1体だけ捕らえられる(p.4)


@dataclass(frozen=True)
class Step:
    """隣の1マスへの移動(登る・降りる・押すを含む)。`to` が None は、王が城門から城へ出る手。"""

    piece: int
    to: Cell | None


@dataclass(frozen=True)
class Kill:
    actor: int
    target: int


@dataclass(frozen=True)
class Capture:
    actor: int
    target: int


@dataclass(frozen=True)
class Reveal:
    piece: int


@dataclass(frozen=True)
class AttackKing:
    actor: int


@dataclass(frozen=True)
class FinishTurn:
    pass


KnaMove = Step | Kill | Capture | Reveal | AttackKing | FinishTurn


@dataclass(frozen=True)
class KnaState:
    """1つの局面。`pieces` は盤上の駒だけを、番号の順に持つ。

    `assassins` は暗殺者の市民の番号。King 側からは分からないので None。
    `card` が None の間は、次のラウンドカードを待っている(`rules.draw`)。
    """

    pieces: tuple[Piece, ...]
    my_side: Side = Side.KING
    side: Side = Side.KING
    round_no: int = 1
    total_rounds: int = 15
    card: RoundCard | None = None
    king_ap: int = 0
    knight_ap: int = 0
    assassin_ap: int = 0
    cuffs: bool = False  # このラウンドの捕縛がまだ使える
    knights_killed: int = 0  # この手番に倒された騎士の数
    wounds: int = 0
    escaped: bool = False
    expired: bool = False  # 全ラウンドを終えた
    assassins: frozenset[int] | None = None
    captured: frozenset[int] = frozenset()  # 捕らえられた市民
    slain: frozenset[int] = frozenset()  # 倒された公開済みの暗殺者

    def piece(self, piece_id: int) -> Piece | None:
        return next((p for p in self.pieces if p.id == piece_id), None)

    def piece_at(self, cell: Cell) -> Piece | None:
        return next((p for p in self.pieces if p.cell == cell), None)

    def occupancy(self) -> dict[Cell, Piece]:
        return {p.cell: p for p in self.pieces}

    @property
    def king(self) -> Piece | None:
        return self.piece(KING_ID)
