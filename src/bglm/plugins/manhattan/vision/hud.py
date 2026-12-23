"""右下の得点札の読み取り(2 人戦)。札は視点を動かしても動かない。

手番の側の札は少し上がる。札の位置はコインの絵で探し、その下の数字を OCR で読む。
数字として読めないときは None(既定値で埋めない)。
"""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from bglm.plugins.manhattan.vision import layout
from bglm.toolkit.matching import best_match
from bglm.toolkit.ocr_reader import recognize_line

COIN_THRESHOLD = 0.8
RAISED_GAP = 20  # 上がった札と下がった札の高さの差は約 40
_ZERO = str.maketrans({"o": "0", "O": "0", "。": "0"})


@dataclass(frozen=True)
class PlayerHud:
    money: int | None
    yellow: int | None
    score: int | None = None


@dataclass(frozen=True)
class Hud:
    players: tuple[PlayerHud, ...]
    current: int | None  # 札が上がっている側。分からなければ None


def parse_number(text: str) -> int | None:
    text = text.strip().translate(_ZERO)
    return int(text) if text.isdigit() else None


def read_hud(image: NDArray[np.uint8], coin: NDArray[np.uint8]) -> Hud | None:
    """2 人分の所持金・イエローケーキと手番。札が見つからなければ None。"""
    players: list[PlayerHud] = []
    heights: list[int] = []
    top, bottom = layout.COIN_Y_RANGE
    for x0 in layout.PANEL_XS:
        match = best_match(image[top:bottom, x0 : x0 + layout.COIN_SEARCH_WIDTH], coin)
        if match.score < COIN_THRESHOLD:
            return None
        x, y = x0 + match.x, top + match.y
        money = recognize_line(image, (x - 6, y + 12, x + 30, y + 40), 4)
        yellow = recognize_line(image, (x + 45, y + 12, x + 75, y + 40), 4)
        x0_, y0_, x1_, y1_ = layout.SCORE_OFFSET
        score = recognize_line(image, (x + x0_, y + y0_, x + x1_, y + y1_), 4)
        players.append(PlayerHud(parse_number(money), parse_number(yellow), parse_number(score)))
        heights.append(y)
    gap = heights[1] - heights[0]
    current = 0 if gap > RAISED_GAP else 1 if gap < -RAISED_GAP else None
    return Hud(tuple(players), current)
