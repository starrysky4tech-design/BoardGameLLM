"""建物と爆弾のカードをテンプレートで読む。

似たカードは、上の労働者の絵と下の産出の絵だけが違う。全体の相関では差が小さいので、
上・下・全体の相関の最小を点にする。点が低いか、2 番手と近いカードは読まない(None)。
"""

from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.core.models import Point
from bglm.plugins.manhattan.vision import layout
from bglm.toolkit.matching import match_score

CARD_THRESHOLD = 0.85
CARD_MARGIN_SCORE = 0.05  # 2 番手との差の下限
BAND = 36  # 上と下の帯の高さ
ICON = 40  # 左下の産出の絵の幅

Templates = dict[str, NDArray[np.uint8]]


def load_templates(directory: Path) -> Templates:
    return {
        path.stem: np.asarray(cv2.imread(str(path)), dtype=np.uint8)
        for path in sorted(directory.glob("*.png"))
    }


def _score(window: NDArray[np.uint8], template: NDArray[np.uint8]) -> float:
    m = layout.CARD_MARGIN
    top = window[: BAND + 2 * m]
    bottom = window[-(BAND + 2 * m) :]
    return min(
        match_score(window, template),
        match_score(top, template[:BAND]),
        match_score(bottom, template[-BAND:]),
        # 産出の左の絵。戦闘機と爆撃機の工場は、ここしか違わない
        match_score(bottom[:, : ICON + 2 * m], template[-BAND:, :ICON]),
    )


def read_card(
    image: NDArray[np.uint8], at: Point, shift: tuple[int, int], templates: Templates
) -> str | None:
    """at の位置のカードの名前。分からなければ None。"""
    w, h = layout.CARD_SIZE
    m = layout.CARD_MARGIN
    x = at.x + shift[0] - w // 2 - m
    y = at.y + shift[1] - h // 2 - m
    if x < 0 or y < 0:  # 画面の外に出ている
        return None
    window = image[y : y + h + 2 * m, x : x + w + 2 * m]
    if window.shape[:2] != (h + 2 * m, w + 2 * m):
        return None
    scores = sorted(((_score(window, t), name) for name, t in templates.items()), reverse=True)
    if not scores or scores[0][0] < CARD_THRESHOLD:
        return None
    if len(scores) > 1 and scores[0][0] - scores[1][0] < CARD_MARGIN_SCORE:
        return None
    return scores[0][1]
