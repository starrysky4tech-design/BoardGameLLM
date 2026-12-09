"""テスト用の小さな盤と局面。盤の文字列は、左上が (0, 0)。"""

from bglm.plugins.kna.logic.board import Board
from bglm.plugins.kna.logic.models import Cell, Kind, KnaState, Piece, RoundCard, Side
from bglm.plugins.kna.logic.rules import draw

CARD = RoundCard(assassin_ap=5, king_ap=2, knight_ap=7, cuffs=True)


def board(*rows: str, total_rounds: int = 15) -> Board:
    cells = {Cell(c, r): m for r, line in enumerate(rows) for c, m in enumerate(line)}
    return Board(
        name="test",
        streets=frozenset(c for c, m in cells.items() if m in ".G"),
        roofs=frozenset(c for c, m in cells.items() if m == "R"),
        gates=frozenset(c for c, m in cells.items() if m == "G"),
        king_start=Cell(0, 0),
        knight_starts=(),
        citizen_starts=(),
        total_rounds=total_rounds,
    )


def king(col: int, row: int) -> Piece:
    return Piece(0, Kind.KING, Cell(col, row))


def knight(number: int, col: int, row: int) -> Piece:
    return Piece(number, Kind.KNIGHT, Cell(col, row))


def citizen(number: int, col: int, row: int, revealed: bool = False) -> Piece:
    return Piece(number, Kind.CITIZEN, Cell(col, row), revealed)


def king_turn(*pieces: Piece, card: RoundCard = CARD, **fields: object) -> KnaState:
    state = KnaState(tuple(sorted(pieces, key=lambda p: p.id)), **fields)  # type: ignore[arg-type]
    return draw(state, card)


def assassin_turn(*pieces: Piece, card: RoundCard = CARD, **fields: object) -> KnaState:
    from dataclasses import replace

    fields.setdefault("assassins", frozenset({8, 9, 10}))
    state = king_turn(*pieces, card=card, **fields)
    return replace(
        state, side=Side.ASSASSIN, king_ap=0, knight_ap=0, cuffs=False, assassin_ap=card.assassin_ap
    )
