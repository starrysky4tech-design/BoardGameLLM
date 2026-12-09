"""手札(縮んだ状態)の読み取り。

種類ごとに 1 つの山になり、手前のカードの角の絵が 1 行に並ぶ。同じ種類が 2 枚のときは、
後ろのカードが手前の上に飛び出す。左端のカードだけは左右両方の角が見える。
拡大した状態や演出の途中は、絵が大きくなって上に移る。位置が変わるので読まない(ドラッグもしてはいけない)。

弾のカードの見た目は未確認で、ここでは数えない。呼び出し側は、追跡している手札の枚数と照合する。
"""

from dataclasses import dataclass

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.plugins.coltexpress.logic.models import Card
from bglm.plugins.coltexpress.vision import layout
from bglm.plugins.coltexpress.vision.templates import kind_of, load_group
from bglm.toolkit.images import Box, crop, gray
from bglm.toolkit.matching import correlation, find_peaks, match_score

ICON_MIN = 0.85
BEHIND_MIN = 0.85  # 実測: 2 枚目ありは 0.95 超、なしは 0.65 以下
BEHIND_MARGIN = 6
RAISED_SCALES = (1.0, 1.2, 1.5)  # 実測: 拡大中は 1.5 倍、途中の状態に 1.2 倍


@dataclass(frozen=True)
class Stack:
    card: Card
    count: int  # 1 か 2
    x: int  # 山の右の角の絵の中心(画面の座標)。ドラッグを始める横の位置
    y: int


def _icons(image: NDArray[np.uint8], box: Box) -> dict[Card, tuple[int, int]]:
    """領域内の絵を、種類ごとに 1 つ(右端のもの)返す。値は領域内の中心の座標。"""
    region = gray(crop(image, box))
    found: dict[Card, tuple[int, int]] = {}
    for name, template in load_group("hand").items():
        height, width = template.shape
        card = Card(kind_of(name))
        for peak in find_peaks(correlation(region, template), ICON_MIN, width, height):
            center = (peak.x + width // 2, peak.y + height // 2)
            if card not in found or center[0] > found[card][0]:
                found[card] = center
    return found


def read_hand(image: NDArray[np.uint8]) -> tuple[Stack, ...] | None:
    """左から順の山。拡大している、演出の途中、または描画領域の位置が分からなければ None。

    空のタプルは「手札の絵が 1 つも見えない」で、実行フェイズなど手札を出していない画面も含む。
    カードが動いている途中の画面は区別できないことがある。呼び出し側は、続けて同じ結果になることと、
    追跡している手札との一致を確かめる。
    """
    offset = layout.content_offset(image)
    if offset is None:
        return None
    if _is_raised(image, layout.shifted(layout.HAND_RAISED_BOX, offset)):
        return None
    x0, y0, _, _ = layout.shifted(layout.HAND_ICON_BOX, offset)
    stacks = [
        Stack(card, 2 if _has_second(image, card, x0 + cx) else 1, x0 + cx, y0 + cy)
        for card, (cx, cy) in _icons(image, layout.shifted(layout.HAND_ICON_BOX, offset)).items()
    ]
    return tuple(sorted(stacks, key=lambda stack: stack.x))


def _is_raised(image: NDArray[np.uint8], box: Box) -> bool:
    region = gray(crop(image, box))
    return any(
        match_score(region, np.asarray(cv2.resize(template, None, fx=s, fy=s), np.uint8))
        >= ICON_MIN
        for template in load_group("hand").values()
        for s in RAISED_SCALES
    )


def _has_second(image: NDArray[np.uint8], card: Card, x: int) -> bool:
    template = load_group("hand_behind").get(card.value)
    if template is None:  # 山札に 1 枚しかない種類
        return False
    width = template.shape[1]
    left = x - width // 2 - BEHIND_MARGIN
    _, top, _, bottom = layout.HAND_BEHIND_ROW
    region = crop(image, (left, top, left + width + 2 * BEHIND_MARGIN, bottom))
    return match_score(gray(region), template) >= BEHIND_MIN
