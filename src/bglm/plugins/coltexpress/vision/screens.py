"""画面の種類の判別。どれにも当たらない画面は UNKNOWN(推測で別の画面にしない)。

「ゲームに参加」などの禁止の入口があるのは MENU / CLASSIC / CREATE。自動の実行はこれらの画面で入力を送らない。
"""

from enum import Enum

import numpy as np
from numpy.typing import NDArray

from bglm.plugins.coltexpress.vision import layout
from bglm.plugins.coltexpress.vision.templates import load_group
from bglm.toolkit.images import Box, crop, gray
from bglm.toolkit.matching import match_score
from bglm.toolkit.screen import has_size

MATCH_MIN = 0.85
# ラウンドカードの文字は中央寄せで、ラウンドの数字の幅により半端な画素だけ動く。
# 実測で正しい相手は 0.81 以上、違う相手は 0.39 以下。
CARD_MATCH_MIN = 0.75
SEARCH_MARGIN = 8  # 領域のずれの許容(画素)


class ScreenKind(Enum):
    MENU = "menu"
    CLASSIC = "classic"
    CREATE = "create"
    SELECT = "select"  # キャラクターの選択
    PAUSE = "pause"
    ERROR = "error"  # 「おっと!」(通信の切断など)
    WINNER = "winner"  # 「勝利!!」の帯
    RESULT = "result"
    CARD_PLANNING = "card_planning"  # ラウンドカードの表示(タップで閉じる)
    CARD_EXECUTION = "card_execution"
    TABLE = "table"  # 対局中の盤
    UNKNOWN = "unknown"


TITLES = {
    "menu": ScreenKind.MENU,
    "classic": ScreenKind.CLASSIC,
    "create": ScreenKind.CREATE,
    "select": ScreenKind.SELECT,
    "pause": ScreenKind.PAUSE,
    "result": ScreenKind.RESULT,
}


def score(image: NDArray[np.uint8], box: Box, name: str, offset: int) -> float:
    """領域(ずれを足し、少し広げる)の中でのテンプレートとの相関の最大値。"""
    x0, y0, x1, y1 = layout.shifted(box, offset)
    wide = (x0 - SEARCH_MARGIN, y0 - SEARCH_MARGIN, x1 + SEARCH_MARGIN, y1 + SEARCH_MARGIN)
    return match_score(gray(crop(image, wide)), load_group("screens")[name])


def classify_screen(image: NDArray[np.uint8]) -> tuple[ScreenKind, float]:
    """(種類, 相関)。"""
    if not has_size(image, layout.SCREEN_SIZE):
        return ScreenKind.UNKNOWN, 0.0
    offset = layout.content_offset(image)
    if offset is None:
        return ScreenKind.UNKNOWN, 0.0
    for box, name, kind in (
        (layout.ERROR_BOX, "error", ScreenKind.ERROR),
        (layout.WINNER_BOX, "winner", ScreenKind.WINNER),
    ):
        found = score(image, box, name, offset)
        if found >= MATCH_MIN:
            return kind, found
    titles = {name: score(image, layout.TITLE_BOX, f"title_{name}", offset) for name in TITLES}
    best = max(titles, key=titles.__getitem__)
    if titles[best] >= MATCH_MIN:
        return TITLES[best], titles[best]
    word = score(image, layout.CARD_WORD_BOX, "card_word", offset)
    if word >= CARD_MATCH_MIN:
        planning = score(image, layout.CARD_PHASE_BOX, "card_planning", offset)
        execution = score(image, layout.CARD_PHASE_BOX, "card_execution", offset)
        if max(planning, execution) < CARD_MATCH_MIN:
            return ScreenKind.UNKNOWN, max(planning, execution)
        kind = ScreenKind.CARD_PLANNING if planning > execution else ScreenKind.CARD_EXECUTION
        return kind, min(word, max(planning, execution))
    pause = score(image, layout.PAUSE_BOX, "pause_button", offset)
    if pause >= MATCH_MIN:
        return ScreenKind.TABLE, pause
    return ScreenKind.UNKNOWN, pause
