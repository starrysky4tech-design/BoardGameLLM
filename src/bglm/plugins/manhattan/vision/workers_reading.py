"""メインボードの労働者を読む。色で持ち主を分ける。

契約(灰色)の労働者と、技師・科学者の見分けは、まだ観測が足りないので読まない。
札(黒地)があるのに色が分からないマスは `UNKNOWN` にする(空とは扱わない)。
"""

from enum import Enum

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.plugins.manhattan.logic.models import Space
from bglm.plugins.manhattan.vision import layout

DARK_VALUE = 45  # 札の地の明るさの上限
# 札の黒地と人の色の割合は、同じ盤でも撮影ごとに揺れる(暗い画素 0.25〜0.40、色 0.079〜0.09)。
# 空のマスは暗い画素 0.023 以下、色 0.019 以下なので、その間に置く
DARK_FRACTION = 0.1  # 札があるとみなす、暗い画素の割合
COLOR_FRACTION = 0.05  # 人の色とみなす割合
SATURATION = 110
# 建設のマスの色の画素数。空は 0、技師は白衣と帽子で少なく 150 程度(実画面)
CONSTRUCTION_PIXELS = 80


class Token(Enum):
    BLUE = "blue"
    GREEN = "green"
    UNKNOWN = "unknown"


HUES = {Token.GREEN: (40, 90), Token.BLUE: (95, 130)}


def _colors(hsv: NDArray[np.uint8]) -> dict[Token, NDArray[np.bool_]]:
    hue, sat, value = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    vivid = (sat > SATURATION) & (value > DARK_VALUE)
    return {token: vivid & (hue >= lo) & (hue <= hi) for token, (lo, hi) in HUES.items()}


def color_pixels(image: NDArray[np.uint8], token: Token) -> int:
    """image の中の、token の色の画素数。"""
    hsv = np.asarray(cv2.cvtColor(image, cv2.COLOR_BGR2HSV), dtype=np.uint8)
    return int(_colors(hsv)[token].sum())


def read_token(image: NDArray[np.uint8], x: int, y: int) -> Token | None:
    """(x, y) を中心とする労働者の札の色。札が無ければ None。"""
    w, h = layout.SLOT_SIZE
    left, top = x - w // 2, y - h // 2
    patch = image[max(0, top) : top + h, max(0, left) : left + w]
    if patch.shape[:2] != (h, w):
        return None
    hsv = np.asarray(cv2.cvtColor(patch, cv2.COLOR_BGR2HSV), dtype=np.uint8)
    if np.mean(hsv[..., 2] < DARK_VALUE) < DARK_FRACTION:
        return None
    shares = {token: float(np.mean(mask)) for token, mask in _colors(hsv).items()}
    best = max(shares, key=lambda t: shares[t])
    return best if shares[best] >= COLOR_FRACTION else Token.UNKNOWN


def read_slots(image: NDArray[np.uint8], shift: tuple[int, int]) -> dict[Space, Token]:
    """労働者のいるマスと、その色。空のマスは含めない。"""
    found: dict[Space, Token] = {}
    for space, at in layout.SLOTS.items():
        token = read_token(image, at.x + shift[0], at.y + shift[1])
        if token is not None:
            found[space] = token
    return found


def read_construction(image: NDArray[np.uint8], shift: tuple[int, int]) -> set[Token]:
    """建設のマスにいる色。札が重なるので、人数は数えない。"""
    x0, y0, x1, y1 = layout.CONSTRUCTION_AREA
    dx, dy = shift
    patch = image[max(0, y0 + dy) : y1 + dy, max(0, x0 + dx) : x1 + dx]
    if patch.size == 0:
        return set()
    hsv = np.asarray(cv2.cvtColor(patch, cv2.COLOR_BGR2HSV), dtype=np.uint8)
    return {t for t, mask in _colors(hsv).items() if int(mask.sum()) > CONSTRUCTION_PIXELS}
