"""各自の盤の建物の 10 マスを読む。

労働者の札が載ったカードは中央が隠れるので、札の範囲を除いて照合する。
読めないマス(画面の外、知らないカード、札が 2 枚以上)は None にする(空とは扱わない)。
"""

from dataclasses import dataclass

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.core.models import Point
from bglm.plugins.manhattan.vision import layout
from bglm.plugins.manhattan.vision.card_reading import Templates, ranked, read_card
from bglm.plugins.manhattan.vision.workers_reading import Token, read_token
from bglm.toolkit.matching import match_score

FLAT_STD = 15.0  # 空のマスの明るさのばらつきの上限(実画面で、空は 9 以下、カードは 54 以上)
OCCUPIED_THRESHOLD = 0.85  # 実画面で、正しいカードは 0.88 以上、ほかは 0.7 以下
OCCUPIED_MARGIN = 0.05
ICON = 40  # 左下の産出の絵の幅


@dataclass(frozen=True)
class SlotReading:
    card: str | None  # None は空のマス
    worker: Token | None = None


def _occupied_score(window: NDArray[np.uint8], template: NDArray[np.uint8]) -> float:
    h, w = template.shape[:2]
    x0, y0, x1, y1 = layout.TOKEN_COVER
    mask = np.full(template.shape, 255, dtype=np.uint8)
    mask[h // 2 + y0 : h // 2 + y1, w // 2 + x0 : w // 2 + x1] = 0
    result = cv2.matchTemplate(window, template, cv2.TM_CCOEFF_NORMED, mask=mask)
    whole = float(np.max(np.nan_to_num(result, nan=0.0, posinf=0.0, neginf=0.0)))
    # 戦闘機と爆撃機の工場は左下の絵しか違わないので、札より下の左側も照合する
    strip = h // 2 - y1
    m = layout.CARD_MARGIN
    corner = match_score(window[-(strip + 2 * m) :, : ICON + 2 * m], template[-strip:, :ICON])
    return min(whole, corner)


def _read_occupied(window: NDArray[np.uint8], templates: Templates) -> str | None:
    scores = ranked(window, templates, _occupied_score)
    if not scores or scores[0][0] < OCCUPIED_THRESHOLD:
        return None
    if len(scores) > 1 and scores[0][0] - scores[1][0] < OCCUPIED_MARGIN:
        return None
    return scores[0][1]


def _read_slot(
    image: NDArray[np.uint8], at: Point, shift: tuple[int, int], templates: Templates
) -> SlotReading | None:
    w, h = layout.CARD_SIZE
    m = layout.CARD_MARGIN
    cx, cy = at.x + shift[0], at.y + shift[1]
    x, y = cx - w // 2 - m, cy - h // 2 - m
    if x < 0 or y < 0:
        return None
    window = image[y : y + h + 2 * m, x : x + w + 2 * m]
    if window.shape[:2] != (h + 2 * m, w + 2 * m):
        return None
    if float(np.std(cv2.cvtColor(window, cv2.COLOR_BGR2GRAY))) < FLAT_STD:
        return SlotReading(None)
    worker = read_token(image, cx, cy)
    card = None if worker is not None else read_card(image, at, shift, templates)
    # 労働者がいなくても、置ける印の白い枠がカードの中央に重なる。中央を除いて照合し直す
    if card is None:
        card = _read_occupied(window, templates)
    return None if card is None else SlotReading(card, worker)


def read_buildings(
    image: NDArray[np.uint8],
    slots: tuple[Point, ...],
    shift: tuple[int, int],
    templates: Templates,
) -> tuple[SlotReading | None, ...]:
    """slots(`layout.OWN_SLOT_CENTERS` など)の順の読み取り。"""
    return tuple(_read_slot(image, at, shift, templates) for at in slots)
