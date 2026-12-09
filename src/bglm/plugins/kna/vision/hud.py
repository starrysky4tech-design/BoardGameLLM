"""画面の周りの表示の読み取り: AP の菱形、手かせの印、ラウンドの数、王の負傷。

読めない項目は None にする(既定値で埋めない)。値は実機の画像(2432x1080)で測った。
"""

from dataclasses import dataclass

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.plugins.kna.logic.models import RoundCard
from bglm.plugins.kna.vision import layout, screens
from bglm.toolkit.images import Box, crop

AP_REGIONS: dict[str, tuple[Box, int]] = {  # 名前: 範囲、菱形1個の画素数
    "king_ap": ((560, 160, 650, 200), 282),
    "knight_ap": ((450, 260, 590, 320), 309),
    "assassin_ap": ((1915, 152, 2025, 205), 278),
}
CUFFS_REGION: Box = (615, 265, 680, 312)
CUFFS_PIXELS = 587
TOLERANCE = 0.12  # 1個の面積に対して許す端数
ROUND_THRESHOLD = 0.97  # 正しい数は1.0近く
OBSERVED_ROUNDS = (
    *range(1, 11),
    12,
)  # 数のテンプレートがあるのは、実機で見た1〜10と12だけ(11・13以降は相手の手番の画面を合図にする)
WOUND_PIXELS = 400  # 王の肖像の赤。無傷は0px、負傷すると1200px前後


@dataclass(frozen=True)
class Hud:
    king_ap: int | None
    knight_ap: int | None
    assassin_ap: int | None
    cuffs: bool | None
    round_no: int | None
    wounds: int  # 王の肖像が赤ければ1(2回目の負傷は終局なので、区別しない)

    def card(self) -> RoundCard | None:
        """手番の最初の表示から読む、このラウンドのカード。読めない項目があれば None。"""
        if None in (self.king_ap, self.knight_ap, self.assassin_ap, self.cuffs):
            return None
        assert self.king_ap is not None and self.knight_ap is not None
        assert self.assassin_ap is not None and self.cuffs is not None
        return RoundCard(self.assassin_ap, self.king_ap, self.knight_ap, self.cuffs)


def read_hud(image: NDArray[np.uint8]) -> Hud:
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    orange = cv2.inRange(hsv, np.array((3, 200, 180)), np.array((14, 255, 255))) > 0

    def pixels(box: Box) -> int:
        left, top, right, bottom = box
        return int(orange[top:bottom, left:right].sum())

    def diamonds(name: str) -> int | None:
        box, unit = AP_REGIONS[name]
        ratio = pixels(box) / unit
        return round(ratio) if abs(ratio - round(ratio)) <= TOLERANCE else None

    found = pixels(CUFFS_REGION)
    cuffs = None if 0.1 * CUFFS_PIXELS < found < 0.9 * CUFFS_PIXELS else found > CUFFS_PIXELS / 2
    return Hud(
        diamonds("king_ap"),
        diamonds("knight_ap"),
        diamonds("assassin_ap"),
        cuffs,
        read_round(image),
        read_wounds(image),
    )


def read_round(image: NDArray[np.uint8]) -> int | None:
    scores = {
        number: screens.score(image, f"round_{number}", layout.ROUND_DIGIT_BOX)
        for number in OBSERVED_ROUNDS
    }
    number, best = max(scores.items(), key=lambda item: item[1])
    return number if best >= ROUND_THRESHOLD else None


def read_wounds(image: NDArray[np.uint8]) -> int:
    hsv = cv2.cvtColor(crop(image, layout.KING_PORTRAIT_BOX), cv2.COLOR_BGR2HSV)
    red = cv2.countNonZero(cv2.inRange(hsv, (0, 180, 120), (4, 255, 255)))
    red += cv2.countNonZero(cv2.inRange(hsv, (176, 180, 120), (180, 255, 255)))
    return int(red >= WOUND_PIXELS)
