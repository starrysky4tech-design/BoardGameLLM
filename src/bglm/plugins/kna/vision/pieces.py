"""盤の駒の読み取り。駒の種類は足元の輪の色、市民の個体は服の色の分布で判別する。"""

from dataclasses import dataclass

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.plugins.kna.logic.board import Board
from bglm.plugins.kna.logic.models import Cell
from bglm.plugins.kna.vision import appearance, layout

# OpenCV の HSV(H は 0〜179)。輪の色の範囲
RING_HSV = {
    "N": ((110, 150, 120), (130, 255, 255)),  # 騎士
    "C": ((24, 180, 200), (34, 255, 255)),  # 市民
    "K": ((0, 190, 180), (4, 255, 255)),  # 王
    "A": ((135, 90, 100), (160, 255, 255)),  # 公開された暗殺者
}
RING_RADII = (22, 34)
RING_PIXELS = 120


@dataclass(frozen=True)
class Pieces:
    rings: dict[Cell, str]  # 駒のあるマス → "K" "N" "C" "A"
    scores: dict[Cell, dict[int, float]]  # 市民のいるマス → 市民の番号ごとの似かた

    def cells(self, ring: str) -> list[Cell]:
        return sorted(cell for cell, found in self.rings.items() if found == ring)


def read_ring(hsv: NDArray[np.uint8], x: int, y: int) -> str | None:
    """マスの中心の円環で、最も多い輪の色。足りなければ駒なし。"""
    inner, outer = RING_RADII
    patch = hsv[y - 38 : y + 39, x - 38 : x + 39]
    yy, xx = np.mgrid[-38:39, -38:39]
    radius = np.hypot(xx, yy)
    ring = (radius >= inner) & (radius <= outer)
    counts = {
        name: int(((cv2.inRange(patch, np.array(lo), np.array(hi)) > 0) & ring).sum())
        for name, (lo, hi) in RING_HSV.items()
    }
    name, count = max(counts.items(), key=lambda item: item[1])
    return name if count >= RING_PIXELS else None


def read_pieces(image: NDArray[np.uint8], board: Board) -> Pieces:
    hsv = np.asarray(cv2.cvtColor(image, cv2.COLOR_BGR2HSV), dtype=np.uint8)
    rings: dict[Cell, str] = {}
    scores: dict[Cell, dict[int, float]] = {}
    for cell in sorted(board.streets | board.roofs):
        x, y = layout.cell_center(board, cell)
        if ring := read_ring(hsv, x, y):
            rings[cell] = ring
            if ring == "C":
                scores[cell] = appearance.similarities(appearance.feature(image, x, y))
    return Pieces(rings, scores)
