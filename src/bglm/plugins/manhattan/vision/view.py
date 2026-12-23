"""盤の位置(視点のずれ)を測る。目印が見つからなければ、盤は読まない。"""

import numpy as np
from numpy.typing import NDArray

from bglm.plugins.manhattan.vision import layout
from bglm.toolkit.matching import best_match

# 同じ盤の目印は 0.9 以上で一致する(実画面)。相関は明るさを打ち消すので、
# ログの窓などで暗くなった盤は、画素の差で除く
ANCHOR_THRESHOLD = 0.9
BRIGHTNESS_LIMIT = 20.0  # 画素の差の平均の上限


def locate_board(image: NDArray[np.uint8], anchor: NDArray[np.uint8]) -> tuple[int, int] | None:
    """基準の視点からのずれ(dx, dy)。盤が読めない画面なら None。"""
    match = best_match(image, anchor)
    if match.score < ANCHOR_THRESHOLD:
        return None
    h, w = anchor.shape[:2]
    found = image[match.y : match.y + h, match.x : match.x + w]
    if float(np.mean(np.abs(found.astype(np.int16) - anchor.astype(np.int16)))) > BRIGHTNESS_LIMIT:
        return None
    return match.x - layout.ANCHOR_AT.x, match.y - layout.ANCHOR_AT.y
