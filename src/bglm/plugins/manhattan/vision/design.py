"""爆弾を選ぶ画面の、並んでいるカードを読む。並ぶ枚数で位置が変わるので、範囲全体を探す。

絵が似たカードがある(Dear John と Oopsie Daisy は照合の差が 0.02)ので、
絵の照合は位置を決めるだけにして、名前は札の文字を読んで決める。
"""

from dataclasses import dataclass
from difflib import SequenceMatcher

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.core.models import Point
from bglm.plugins.manhattan.vision import layout
from bglm.plugins.manhattan.vision.card_reading import Templates
from bglm.toolkit.matching import correlation, find_peaks
from bglm.toolkit.ocr_reader import recognize_line

CHOICE_THRESHOLD = 0.9  # 実画面で、正しいカードは 0.94 以上
CHOICE_GAP = 70  # これより近い山は同じカード
NAME_THRESHOLD = 0.75  # 文字の一致率。実画面の読み取りは、正しい名前に 0.8 以上
NAME_MARGIN = 0.15


@dataclass(frozen=True)
class Choice:
    name: str
    at: Point


def match_name(text: str, names: list[str]) -> str | None:
    """読んだ文字に最も近いカード名。どれとも遠いか、2 つに近ければ None。"""

    def letters(value: str) -> str:
        return "".join(c for c in value.upper() if c.isalpha())

    read = letters(text)
    ranked = sorted(
        ((SequenceMatcher(None, read, letters(name)).ratio(), name) for name in names),
        reverse=True,
    )
    if not ranked or ranked[0][0] < NAME_THRESHOLD:
        return None
    if len(ranked) > 1 and ranked[0][0] - ranked[1][0] < NAME_MARGIN:
        return None
    return ranked[0][1]


def read_choices(image: NDArray[np.uint8], templates: Templates) -> list[Choice] | None:
    """左から順のカード。1 枚でも見分けがつかなければ None。"""
    x0, y0, x1, y1 = layout.DESIGN_STRIP
    strip = image[y0:y1, x0:x1]
    found: list[tuple[float, Point]] = []
    for template in templates.values():
        for scale in layout.DESIGN_SCALES:
            resized = np.asarray(cv2.resize(template, None, fx=scale, fy=scale), dtype=np.uint8)
            h, w = resized.shape[:2]
            for match in find_peaks(correlation(strip, resized), 0.8, CHOICE_GAP, h):
                at = Point(x0 + match.x + w // 2, y0 + match.y + h // 2)
                found.append((match.score, at))
    best: list[tuple[float, Point]] = []
    for score, at in sorted(found, key=lambda f: f[0], reverse=True):
        if all(abs(other.x - at.x) >= CHOICE_GAP for _, other in best):
            best.append((score, at))
    choices = []
    for score, at in best:
        if score < CHOICE_THRESHOLD:
            return None
        left, top, right, bottom = layout.DESIGN_NAME
        box = (at.x + left, at.y + top, at.x + right, at.y + bottom)
        name = match_name(recognize_line(image, box, 4), list(templates))
        if name is None:
            return None
        choices.append(Choice(name, at))
    return sorted(choices, key=lambda c: c.at.x) or None
