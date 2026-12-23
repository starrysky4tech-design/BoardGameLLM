"""建物と爆弾のカードをテンプレートで読む。

似たカードは、上の労働者の絵と下の産出の絵だけが違う。全体の相関では差が小さいので、
上・下・全体の相関の最小を点にする。点が低いか、2 番手と近いカードは読まない(None)。

視点を動かした後は画面が 1 画素未満ずれて止まり、正しいカードの点が 0.83〜0.99 と揺れる。
縦に半画素ずつずらした画像でも照合する。ずれ量は、1 番の点が最も高いもの 1 つに揃える
(テンプレートごとに選ぶと、似たカードの点も上がって差が縮む)。
"""

from collections.abc import Callable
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
SUBPIXEL = (-0.5, -0.25, 0.0, 0.25, 0.5)  # 縦にずらす量(画素)

Templates = dict[str, NDArray[np.uint8]]


def load_templates(directory: Path) -> Templates:
    return {
        path.stem: np.asarray(cv2.imread(str(path)), dtype=np.uint8)
        for path in sorted(directory.glob("*.png"))
    }


def aligned(window: NDArray[np.uint8]) -> list[NDArray[np.uint8]]:
    """縦に 1 画素未満ずらした画像。"""
    h, w = window.shape[:2]
    shifted = []
    for dy in SUBPIXEL:
        move = np.array([[1, 0, 0], [0, 1, dy]], dtype=np.float32)
        moved = cv2.warpAffine(window, move, (w, h), borderMode=cv2.BORDER_REPLICATE)
        shifted.append(np.asarray(moved, dtype=np.uint8))
    return shifted


def ranked(
    window: NDArray[np.uint8],
    templates: Templates,
    score: Callable[[NDArray[np.uint8], NDArray[np.uint8]], float],
) -> list[tuple[float, str]]:
    """点の高い順の (点, 名前)。全テンプレートを同じずれ量で比べる。"""
    results = [
        sorted(((score(w, t), name) for name, t in templates.items()), reverse=True)
        for w in aligned(window)
    ]
    return max(results, key=lambda r: r[0][0] if r else 0.0)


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
    scores = ranked(window, templates, _score)
    if not scores or scores[0][0] < CARD_THRESHOLD:
        return None
    if len(scores) > 1 and scores[0][0] - scores[1][0] < CARD_MARGIN_SCORE:
        return None
    return scores[0][1]


def card_present(image: NDArray[np.uint8], at: Point, shift: tuple[int, int]) -> bool | None:
    """at にカードがあるか。画面の外なら None。"""
    x, y = at.x + shift[0], at.y + shift[1]
    half, edge = layout.CARD_SIZE[1] // 2, layout.CARD_EDGE
    if x - edge - 3 < 0 or y - half < 0 or y + half > image.shape[0]:
        return None
    gray = cv2.cvtColor(image[y - half : y + half, x - edge - 3 : x + edge + 4], cv2.COLOR_BGR2GRAY)
    columns = gray.mean(axis=0)
    # 左右の縁のそれぞれで、最も明るい列を見る
    return bool(min(columns[:7].max(), columns[-7:].max()) >= layout.CARD_EDGE_BRIGHT)
