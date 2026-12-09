"""盤の画面1枚の読み取りと、そこからの局面の組み立て・照合。"""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from bglm.plugins.kna.logic import tracking
from bglm.plugins.kna.logic.board import Board
from bglm.plugins.kna.logic.models import (
    CITIZEN_IDS,
    KING_ID,
    KNIGHT_IDS,
    Cell,
    Kind,
    KnaState,
    Piece,
)
from bglm.plugins.kna.vision.hud import Hud, read_hud
from bglm.plugins.kna.vision.pieces import Pieces, read_pieces

APPEARANCE_SLACK = 0.1  # 予測した市民の似かたが、そのマスの最大からこれ以内なら一致とする


@dataclass(frozen=True)
class BoardReading:
    pieces: Pieces
    hud: Hud

    @property
    def signature(self) -> tuple[tuple[tuple[Cell, str], ...], Hud]:
        """2枚の取得が同じ局面かを比べる値。"""
        return tuple(sorted(self.pieces.rings.items())), self.hud

    def problem(self) -> str | None:
        """局面としてあり得ない読み取りなら、その理由。"""
        kings, knights = self.pieces.cells("K"), self.pieces.cells("N")
        citizens = len(self.pieces.cells("C")) + len(self.pieces.cells("A"))
        if len(kings) != 1:
            return f"王が{len(kings)}体"
        if len(knights) > len(KNIGHT_IDS):
            return f"騎士が{len(knights)}体"
        if citizens > len(CITIZEN_IDS):
            return f"市民が{citizens}体"
        return None

    def observation(self) -> tracking.Observation:
        return tracking.Observation(
            king=self.pieces.cells("K")[0],
            knights=frozenset(self.pieces.cells("N")),
            citizens=frozenset(self.pieces.cells("C")),
            assassins=frozenset(self.pieces.cells("A")),
            scores=self.pieces.scores,
            wounds=self.hud.wounds,
        )


def read_board(image: NDArray[np.uint8], board: Board) -> BoardReading:
    return BoardReading(read_pieces(image, board), read_hud(image))


def first_state(reading: BoardReading, board: Board) -> KnaState | None:
    """前の局面が無いときの組み立て(King 側の自分の手番)。HUD が読めなければ None。

    AP は表示の残りをそのままカードとする。盤にいない市民は、捕らえたものとする。
    """
    card = reading.hud.card()
    if card is None or reading.hud.round_no is None:
        return None
    rings = reading.pieces
    numbers = tracking.identify(rings.cells("C"), rings.scores)
    unused = iter(n for n in CITIZEN_IDS if n not in numbers.values())
    pieces = [Piece(KING_ID, Kind.KING, rings.cells("K")[0])]
    pieces += [Piece(i, Kind.KNIGHT, c) for i, c in zip(KNIGHT_IDS, rings.cells("N"), strict=False)]
    pieces += [Piece(n, Kind.CITIZEN, c) for c, n in numbers.items()]
    pieces += [Piece(next(unused), Kind.CITIZEN, c, revealed=True) for c in rings.cells("A")]
    pieces.sort(key=lambda p: p.id)
    present = {p.id for p in pieces}
    return KnaState(
        tuple(pieces),
        round_no=reading.hud.round_no,
        total_rounds=board.total_rounds,
        card=card,
        king_ap=card.king_ap,
        knight_ap=card.knight_ap,
        cuffs=card.cuffs,
        wounds=reading.hud.wounds,
        captured=frozenset(CITIZEN_IDS) - present,
    )


def matches(state: KnaState, reading: BoardReading) -> bool:
    """予測した局面が、読み取りと食い違わないか。"""
    expected = {
        p.cell: "K" if p.kind is Kind.KING else "N" if p.kind is Kind.KNIGHT else "C"
        for p in state.pieces
    }
    expected |= {p.cell: "A" for p in state.pieces if p.revealed}
    if expected != reading.pieces.rings:
        return False
    hud = reading.hud
    if (hud.king_ap, hud.knight_ap, hud.cuffs) != (state.king_ap, state.knight_ap, state.cuffs):
        return False
    for piece in state.pieces:
        if piece.kind is Kind.CITIZEN and not piece.revealed:
            scores = reading.pieces.scores[piece.cell]
            if scores[piece.id] < max(scores.values()) - APPEARANCE_SLACK:
                return False
    return True
