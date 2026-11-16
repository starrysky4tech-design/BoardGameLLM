"""巡回カードの画面(山札ボタンを押すと開く)から、カードの3つの地点を読む。

カード1枚は縦長の枠(幅 446 の間隔で並ぶ)で、①②③に地点の絵と名前が出る。名前は文字なので、絵を
テンプレート(data/templates/icons/)と比べて地点を決める。山札(左)と捨札(右)があり、捨札は新しい順に
左から並ぶ(実機で確認)。
"""

from functools import cache
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.plugins.maquis.logic.patrol import PatrolCard
from bglm.plugins.maquis.vision import layout
from bglm.toolkit.images import gray, load_image
from bglm.toolkit.matching import best_match

ICON_DIR = Path(__file__).resolve().parent.parent / "data" / "templates" / "icons"
WINDOW_W = 120  # 絵の探索窓(幅)。テンプレートはこの中央を切り出してある
WINDOW_H = 85
MATCH_MIN = 0.85  # 絵の相関の下限
MARGIN_MIN = 0.05  # 1位の地点と、別の地点の最良との差の下限
BORDER_DARK = 70
BORDER_FRACTION = 0.9  # 枠線(縦に連続する濃い画素)の割合
BORDER_ROWS = (520, 900)
CARD_LEFT_SEARCH = 36  # 左枠の探索範囲の幅


@cache
def _icons() -> dict[str, list[NDArray[np.uint8]]]:
    out: dict[str, list[NDArray[np.uint8]]] = {}
    for path in sorted(ICON_DIR.glob("*.png")):
        image = load_image(path, cv2.IMREAD_GRAYSCALE)
        if image is not None:
            out.setdefault(path.stem.split("__")[0], []).append(image)
    return out


def find_left(image: NDArray[np.uint8], x_range: tuple[int, int]) -> int | None:
    """カードの左枠線(縦の濃い線)の x。`x_range` の中で最初のもの。無ければ None(カードが無い)。

    捨札をスクロールすると、パネルの左端に前のカードの右枠が細く残る。その枠の続き(`x_range` の手前から
    続く濃い線)は、左枠ではないので除く(線の始まりだけを数える)。
    """
    g = gray(image)
    x0, x1 = x_range
    y0, y1 = BORDER_ROWS
    lead = 12  # 範囲の手前の何画素かを見て、線の始まりかを決める
    fraction = np.mean(g[y0:y1, x0 - lead : x1 + CARD_LEFT_SEARCH] < BORDER_DARK, axis=0)
    dark = fraction >= BORDER_FRACTION
    starts = [i for i in range(lead, len(dark)) if dark[i] and not dark[i - 1]]
    return x0 + starts[0] - lead if starts else None


def read_icon(window: NDArray[np.uint8]) -> tuple[str | None, float]:
    """絵の窓から地点を決める。確信が足りなければ (None, 最良の相関)。"""
    scores = sorted(
        (
            (max(best_match(window, t).score for t in templates), place)
            for place, templates in _icons().items()
        ),
        reverse=True,
    )
    if not scores:
        return None, 0.0
    best, place = scores[0]
    second = scores[1][0] if len(scores) > 1 else 0.0
    if best < MATCH_MIN or best - second < MARGIN_MIN:
        return None, best
    return place, best


def read_card(image: NDArray[np.uint8], left: int) -> tuple[PatrolCard | None, float]:
    """左枠が `left` のカードの3地点。1つでも読めなければ (None, 最小の相関)。"""
    g = gray(image)
    places: list[str] = []
    confidence = 1.0
    for y0, _ in layout.CARD_ICON_Y:
        x0 = left + layout.CARD_ICON_X[0]
        window = g[y0 : y0 + WINDOW_H, x0 : x0 + WINDOW_W]
        place, score = read_icon(window)
        confidence = min(confidence, score)
        if place is None:
            return None, confidence
        places.append(place)
    return (places[0], places[1], places[2]), confidence


def read_discard_top(
    image: NDArray[np.uint8], x_range: tuple[int, int] = layout.DISCARD_FIRST_LEFT
) -> tuple[PatrolCard | None, float, bool]:
    """捨札の先頭(最も新しい)カード。返り値は (カード, 確信度, 捨札にカードがあるか)。

    `x_range` は先頭カードの左枠の x の範囲。スクロールした後は `layout.DISCARD_SCROLLED_LEFT`。
    """
    left = find_left(image, x_range)
    if left is None:
        return None, 1.0, False
    card, confidence = read_card(image, left)
    return card, confidence, True


def border_starts(image: NDArray[np.uint8], x_range: tuple[int, int]) -> list[int]:
    """`x_range` の中の、縦の濃い線の始まりの x(左から順)。"""
    g = gray(image)
    x0, x1 = x_range
    y0, y1 = BORDER_ROWS
    lead = 12
    fraction = np.mean(g[y0:y1, x0 - lead : x1 + 1] < BORDER_DARK, axis=0)
    dark = fraction >= BORDER_FRACTION
    return [x0 + i - lead for i in range(lead, len(dark)) if dark[i] and not dark[i - 1]]


def visible_cards(image: NDArray[np.uint8]) -> list[tuple[PatrolCard, float]]:
    """捨札のパネルに、全体が見えているカード(左から順)。読めないカードは含めない。

    カード1枚の幅(446)より近い線は、同じカードの枠の内側の線なので、前の線の1枚分あとだけを数える。
    """
    out: list[tuple[PatrolCard, float]] = []
    last = -10_000
    for left in border_starts(image, layout.DISCARD_READABLE_LEFT):
        if left - last < layout.DECK_CARD_PITCH - 60:
            continue
        card, score = read_card(image, left)
        last = left
        if card is not None:
            out.append((card, score))
    return out


def deck_visible_cards(image: NDArray[np.uint8]) -> list[tuple[PatrolCard, float]]:
    """山札のパネルに、読めるカード(左から順)。山札は左の列にあり、カードの枠は x 480〜1000 の範囲に出る。

    山札のカードは、読めるほど左にあるものだけ読む(絵が右のパネルの端で切れる分は読まない)。
    """
    out: list[tuple[PatrolCard, float]] = []
    for left in border_starts(image, (470, 1000)):
        if left > 820:
            continue  # 絵(枠の +95〜+215)がパネルの右端で切れるカードは、読まない
        card, score = read_card(image, left)
        if card is not None:
            out.append((card, score))
    return out
