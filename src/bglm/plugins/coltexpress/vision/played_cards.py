"""場に出たカードの読み取り。

- 実行フェイズ: 解決中のカードが山の位置に大きくまっすぐ表示される。左右の角の絵が種類で、枠の色が持ち主。
- 計画フェイズ: 山の一番上のカードは傾いて重なり、枠の色も下のカードの縁と混ざる(暗い枠の自分のカードは
  色で読めない)ので、読まない。呼び出し側は、手番の進みから出たカードを数え、中身は不明として扱う。
"""

from dataclasses import dataclass

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.plugins.coltexpress.logic.models import Card
from bglm.plugins.coltexpress.vision import layout
from bglm.plugins.coltexpress.vision.prompts import TARGET_HUES
from bglm.plugins.coltexpress.vision.templates import kind_of, load_group
from bglm.toolkit.images import Box, crop, gray
from bglm.toolkit.matching import match_score

ICON_MIN = 0.85
ICON_MARGIN = 6
FRAME_BOX: Box = (404, 200, 410, 380)  # 解決中のカードの左の枠(帯)
SEATS_DARK_VALUE_MAX = 90  # 黒い枠(ジャンゴ)
VIVID_SATURATION_MIN = 85  # 持ち主の色とみなす彩度の下限


@dataclass(frozen=True)
class ActiveCard:
    card: Card
    owner: str | None  # 色で決められなければ None(黒は django、白のゴーストは読まない)


def _owner(hsv: NDArray[np.uint8]) -> str | None:
    """枠の帯(HSV)の中央値から持ち主。"""
    hue, saturation, value = (int(v) for v in np.median(hsv.reshape(-1, 3), axis=0))
    if value < SEATS_DARK_VALUE_MAX and saturation < 80:
        return "django"
    if saturation < VIVID_SATURATION_MIN:
        return None
    for name, ranges in TARGET_HUES.items():
        if any(low <= hue <= high for low, high in ranges):
            return name
    return None


def read_active_card(image: NDArray[np.uint8]) -> ActiveCard | None:
    """実行フェイズの、解決中のカード。見えない(計画フェイズなど)、角の絵が合わなければ None。"""
    offset = layout.content_offset(image)
    if offset is None:
        return None
    sides: dict[str, dict[str, float]] = {"left": {}, "right": {}}
    for side, box in (("left", layout.ACTIVE_ICON_LEFT), ("right", layout.ACTIVE_ICON_RIGHT)):
        x0, y0, x1, y1 = layout.shifted(box, offset)
        wide = (x0 - ICON_MARGIN, y0 - ICON_MARGIN, x1 + ICON_MARGIN, y1 + ICON_MARGIN)
        region = gray(crop(image, wide))
        for name, template in load_group("active_icons").items():
            if name.endswith(side):
                sides[side][kind_of(name)] = match_score(region, template)
    both = {kind: min(score, sides["right"][kind]) for kind, score in sides["left"].items()}
    best = max(both, key=both.__getitem__)
    if both[best] < ICON_MIN:
        return None
    frame = crop(image, layout.shifted(FRAME_BOX, offset))
    hsv = np.asarray(cv2.cvtColor(frame, cv2.COLOR_BGR2HSV), dtype=np.uint8)
    return ActiveCard(Card(best), _owner(hsv))
