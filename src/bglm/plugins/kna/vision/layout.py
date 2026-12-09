"""画面の配置。座標は取得画像(2432x1080)の原寸。値は実機の画像で測った(RESULT.md §2c)。

座標は、左の黒帯が309pxの向きを基準にする。端末の横向きが逆だと、画面全体が72px左にずれるので、
`normalize` で基準の向きに揃えてから読み、タップする座標には `shift` の値を足す。
"""

import numpy as np
from numpy.typing import NDArray

from bglm.plugins.kna.logic.board import Board
from bglm.plugins.kna.logic.models import Cell
from bglm.toolkit.images import Box
from bglm.toolkit.screen import LANDSCAPE_SIZE

SCREEN_SIZE = LANDSCAPE_SIZE
LEFT_BAR = 309  # 基準の向きの、左の黒帯の幅
SHIFTS = (0, -72)  # 実機で見た向き。ほかの値(読み込み中の画面など)はずれとしない
BLACK_LEVEL = 12
ROOF_LIFT = 32  # 屋根のマスは、真上の視点でも少し上にずれて描かれる

# 画面を判別するテンプレートを探す範囲。タイトルと終局後のダイアログは、横位置が約73pxずれることがある
SCREEN_BOXES: dict[str, Box] = {
    "finish_turn": (1755, 955, 2010, 1010),
    "end_turn": (1755, 955, 2010, 1010),
    "opponent": (2055, 915, 2135, 1005),
    "eye_top": (375, 760, 455, 850),
    "eye_oblique": (375, 760, 455, 850),
    "turn_banner": (700, 440, 2432, 530),  # 右から滑り込むので、右端まで探す
    "options": (860, 330, 1110, 420),
    "good_game": (700, 275, 1200, 340),
    "title": (1000, 560, 1500, 640),
    "setup": (780, 85, 1180, 150),
    "lost": (1100, 175, 1405, 248),
    "won": (1100, 175, 1405, 248),
}

BOARD_AREA: Box = (760, 100, 1730, 1040)
EYE_BUTTON = (417, 807)  # 視点の切り替え。認識が送ってよい唯一の入力
ROUND_DIGIT_BOX: Box = (367, 923, 423, 967)
KING_PORTRAIT_BOX: Box = (430, 30, 620, 215)
ASSASSIN_PORTRAIT_BOX: Box = (1990, 50, 2110, 170)


def cell_center(board: Board, cell: Cell) -> tuple[int, int]:
    """マスの駒の輪の中心。"""
    x = 1672 - 95 * (9 - cell.col)
    y = 995 - 93 * (9 - cell.row)
    return x, y - (ROOF_LIFT if board.is_roof(cell) else 0)


def shift(image: NDArray[np.uint8]) -> int:
    """基準の向きからの、画面の横のずれ。"""
    lit = np.flatnonzero(image.max(axis=(0, 2)) > BLACK_LEVEL)
    found = int(lit[0]) - LEFT_BAR if lit.size else 0
    return found if found in SHIFTS else 0


def normalize(image: NDArray[np.uint8]) -> tuple[NDArray[np.uint8], int]:
    """基準の向きに揃えた画像と、ずれ。"""
    dx = shift(image)
    if dx == 0:
        return image, 0
    result = np.zeros_like(image)
    result[:, -dx:] = image[:, :dx]
    return result, dx
