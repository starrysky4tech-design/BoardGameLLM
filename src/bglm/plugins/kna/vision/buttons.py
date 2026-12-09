"""行動のボタンと、駒の選択の枠の読み取り。

ボタンの位置は場面で変わる(RESULT.md §2b)ので、白い絵の形で探す。
"""

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.plugins.kna.logic.board import Board
from bglm.plugins.kna.logic.models import Cell
from bglm.plugins.kna.vision import layout, screens
from bglm.toolkit.images import Box, crop
from bglm.toolkit.matching import correlation, find_peaks

SEARCH_AREA: Box = (700, 0, 1750, 1060)
THRESHOLD = 0.8
# 選択の枠は単色の黄緑(HSV 40,166,223)。到達マスの塗り(38,120,214)は彩度で除く
FRAME_HSV = ((38, 148, 210), (42, 190, 235))
FRAME_HALF = 46  # 隣のマスの枠が入らない幅
FRAME_PIXELS = 500  # 正しい枠は600px以上、隣の枠の重なりは500px未満


def find(
    image: NDArray[np.uint8], name: str, threshold: float = THRESHOLD
) -> list[tuple[int, int]]:
    """ボタン(`check`、`icon_move` など)の中心。"""
    mask = screens.white_mask(crop(image, SEARCH_AREA))
    shape = np.asarray(cv2.cvtColor(screens.template(name), cv2.COLOR_BGR2GRAY), dtype=np.uint8)
    height, width = shape.shape
    peaks = find_peaks(correlation(mask, shape), threshold, width, height)
    left, top = SEARCH_AREA[:2]
    return [(left + p.x + width // 2, top + p.y + height // 2) for p in peaks]


def selected_cells(image: NDArray[np.uint8], board: Board) -> list[Cell]:
    """選択の枠が出ているマス。"""
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, np.array(FRAME_HSV[0]), np.array(FRAME_HSV[1]))
    found = []
    for cell in sorted(board.streets | board.roofs):
        x, y = layout.cell_center(board, cell)
        patch = mask[
            max(0, y - FRAME_HALF) : y + FRAME_HALF + 1, x - FRAME_HALF : x + FRAME_HALF + 1
        ]
        if cv2.countNonZero(patch) >= FRAME_PIXELS:
            found.append(cell)
    return found
