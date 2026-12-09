"""調査用: 真上の視点の画像から、駒の輪の色と到達マスを読み、logic の到達範囲と突き合わせる。

例: uv run python -m scripts.kna.read_board IMAGE.png [--select 8,7 --knight-ap 6]
盤の文字: K=王 N=騎士 C=市民 A=公開された暗殺者 *=到達の色 .=通り -=屋根
"""

import argparse
import heapq
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.plugins.kna.logic.board import Board, load_board
from bglm.plugins.kna.logic.models import Cell, Kind, KnaState, Piece
from bglm.plugins.kna.logic.shove import shove_chain
from bglm.plugins.kna.vision.layout import cell_center
from bglm.plugins.kna.vision.pieces import read_pieces


def read_highlight(image: NDArray[np.uint8], x: int, y: int) -> str | None:
    """到達マスの塗り。緑とベージュの間で明滅するので、その範囲をまとめて "mark" とする。"""
    patch = image[y - 20 : y + 21, x - 20 : x + 21].astype(int)
    b, g, r = patch[..., 0], patch[..., 1], patch[..., 2]
    tint = (abs(g - 213) < 10) & (r > 170) & (r < 228) & (b > 95) & (b < 188) & (g - b > 25)
    return "mark" if tint.mean() > 0.35 else None  # 城門の印や屋根の縁に一部が隠れる


def read(image: NDArray[np.uint8], board: Board) -> tuple[dict[Cell, str], dict[Cell, str]]:
    pieces = read_pieces(image, board).rings
    marks: dict[Cell, str] = {}
    for cell in sorted(board.streets | board.roofs):
        if cell not in pieces and (mark := read_highlight(image, *cell_center(board, cell))):
            marks[cell] = mark
    return pieces, marks


def to_state(pieces: dict[Cell, str]) -> KnaState:
    """読んだ輪から、番号を仮に振った局面を作る(個体は区別しない)。"""
    kinds = {"K": Kind.KING, "N": Kind.KNIGHT, "C": Kind.CITIZEN, "A": Kind.CITIZEN}
    numbers = {"K": iter([0]), "N": iter(range(1, 8)), "C": iter(range(8, 20))}
    result = [
        Piece(next(numbers["C" if ring == "A" else ring]), kinds[ring], cell, ring == "A")
        for cell, ring in pieces.items()
    ]
    return KnaState(tuple(sorted(result, key=lambda p: p.id)))


def knight_reach(state: KnaState, board: Board, start: Cell, ap: int) -> dict[Cell, int]:
    """騎士が、押さずに空きマスだけを通って届くマスと費用。"""
    knight = state.piece_at(start)
    if knight is None or knight.kind is not Kind.KNIGHT:
        raise ValueError(f"{start} に騎士がいない")
    occupied = set(state.occupancy()) - {start}
    best = {start: 0}
    queue = [(0, start)]
    while queue:
        cost, cell = heapq.heappop(queue)
        for nxt in board.neighbors(cell):
            step = board.move_cost(knight, cell, nxt)
            if nxt in occupied or step is None or cost + step > ap:
                continue
            if cost + step < best.get(nxt, ap + 1):
                best[nxt] = cost + step
                heapq.heappush(queue, (cost + step, nxt))
    del best[start]
    return best


def shove_neighbors(state: KnaState, board: Board, start: Cell) -> list[Cell]:
    occupancy = state.occupancy()
    return [
        c
        for c in board.neighbors(start)
        if c in occupancy and shove_chain(state, board, start, c) is not None
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--select", help="選択中の騎士のマス 列,行")
    parser.add_argument("--knight-ap", type=int, default=0)
    args = parser.parse_args()

    board = load_board()
    image = cv2.imread(str(args.image))
    if image is None or image.shape[:2] != (1080, 2432):
        parser.error("2432x1080 の画像を指定する")
    pieces, marks = read(np.asarray(image, dtype=np.uint8), board)
    for row in range(10):
        line = ""
        for col in range(10):
            cell = Cell(col, row)
            line += pieces.get(cell) or (
                "*" if cell in marks else "-" if board.is_roof(cell) else "."
            )
        print(row, line)
    kinds = {name: sum(1 for v in pieces.values() if v == name) for name in "KNCA"}
    print("count", kinds, "marks", len(marks), sorted(set(marks.values())))
    if args.select:
        col, row = (int(v) for v in args.select.split(","))
        state = to_state(pieces)
        # 選択中のマスは枠が重なって輪を読めないことがあるので、騎士として補う
        if Cell(col, row) not in pieces:
            state = to_state(pieces | {Cell(col, row): "N"})
        reach = knight_reach(state, board, Cell(col, row), args.knight_ap)
        only_app = sorted(set(marks) - set(reach))
        only_logic = sorted(set(reach) - set(marks))
        print("app only  :", [tuple(c) for c in only_app])
        print("logic only:", [(tuple(c), reach[c]) for c in only_logic])
        print(
            "shovable neighbours:",
            [tuple(c) for c in shove_neighbors(state, board, Cell(col, row))],
        )


if __name__ == "__main__":
    main()
