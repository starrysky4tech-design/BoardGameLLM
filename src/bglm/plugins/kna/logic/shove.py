"""押す(p.6)。騎士が市民・暗殺者のいるマスへ入るとき、同じ向きに1マスずつ押し出す。"""

from bglm.plugins.kna.logic.board import Board
from bglm.plugins.kna.logic.models import Cell, Kind, KnaState


def shove_chain(
    state: KnaState, board: Board, source: Cell, target: Cell
) -> dict[int, Cell] | None:
    """`source` の騎士が `target` へ入るときに押される駒と行き先。移動そのものができなければ None。

    押される駒が無ければ空の辞書。次の場合は押せない: 通りから屋根へ、盤の外へ、
    騎士か王のいるマスへ(連鎖の途中も同じ)。屋根から通りへは押せる。
    """
    dc, dr = target.col - source.col, target.row - source.row
    occupancy = state.occupancy()
    moved: dict[int, Cell] = {}
    cell = target
    while (piece := occupancy.get(cell)) is not None:
        if piece.kind is not Kind.CITIZEN:
            return None
        beyond = Cell(cell.col + dc, cell.row + dr)
        if beyond not in board or (not board.is_roof(cell) and board.is_roof(beyond)):
            return None
        moved[piece.id] = beyond
        cell = beyond
    return moved
