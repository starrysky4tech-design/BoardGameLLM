"""能力の決定の画面の読み取り(餌箱から得て蓄える、手札からの差し込み。実画面 158〜163 で測った)。

案内のパネルは対局によって左右にずれるので、パネル内の位置は `dx`(`hud_shift`)だけ動かす。
"""

from collections.abc import Iterable

import numpy as np

from bglm.core.models import Point
from bglm.plugins.wingspan.logic.models import UNKNOWN_CARD
from bglm.plugins.wingspan.vision.mat import Image, LineReader
from bglm.plugins.wingspan.vision.names import match_name

# 餌箱から得る能力のダイスの段。条件に合わないダイスは薄く、合うダイスだけに暗い画素がある
DIE_REGION = (1555, 845, 2050, 900)
DIE_Y = 873
DIE_DARK = 90  # これより暗い画素を数える(薄いダイスには無い)
DIE_MIN_PIXELS = 50
DIE_GAP = 10  # 横にこれだけ離れていれば、別のダイス
DIE_MARK_REGION = (1555, 835, 2060, 900)  # 選んだダイスの右上に緑の印が出る範囲
# 「(餌)を蓄える」の左の欄。印が付くと緑になる
KEEP_BOX = (1598, 977)
KEEP_HALF = 28
KEEP_MIN_PIXELS = 100
# 差し込む札を置く斜線の枠と、置いた札の札名の範囲
TUCK_SLOT = (1200, 480)
SLOT_NAME_REGION = (1085, 236, 1322, 298)


def offered_die(image: Image, dx: int = 0) -> Point | None:
    """餌箱から得る能力で、選べる(薄くない)ダイスのうち左端の位置。無ければ None。"""
    x0, y0, x1, y1 = DIE_REGION
    dark = np.asarray(image[y0:y1, x0 + dx : x1 + dx]).max(axis=2) < DIE_DARK
    if int(dark.sum()) < DIE_MIN_PIXELS:
        return None
    columns = np.flatnonzero(dark.any(axis=0))
    first = last = int(columns[0])
    for column in columns[1:]:
        if int(column) - last > DIE_GAP:
            break
        last = int(column)
    return Point(x0 + dx + (first + last) // 2, DIE_Y)


def _green_pixels(box: Image) -> int:
    values = np.asarray(box).astype(np.int16)
    blue, green, red = values[..., 0], values[..., 1], values[..., 2]
    return int(((green > red + 30) & (green > blue + 30)).sum())


def die_selected(image: Image, dx: int = 0) -> bool:
    """ダイスが 1 つ選ばれているか(緑の印)。アプリは、条件に合うダイスを最初から選んで案内を出す。"""
    x0, y0, x1, y1 = DIE_MARK_REGION
    return _green_pixels(image[y0:y1, x0 + dx : x1 + dx]) >= KEEP_MIN_PIXELS


def keep_checked(image: Image, dx: int = 0) -> bool:
    """「蓄える」の欄に緑の印が付いているか。"""
    x, y = KEEP_BOX
    box = image[y - KEEP_HALF : y + KEEP_HALF, x + dx - KEEP_HALF : x + dx + KEEP_HALF]
    return _green_pixels(box) >= KEEP_MIN_PIXELS


def read_slot_name(image: Image, read_lines: LineReader, names: Iterable[str]) -> str:
    """差し込みの枠に置いた札の名前。読めない・表に無ければ UNKNOWN_CARD。"""
    lines = read_lines(image, SLOT_NAME_REGION)
    pool = list(names)
    matches = [match_name(text, pool) for text in [*lines, "".join(lines)]]
    found = [m for m in matches if m is not None]
    return max(found, key=lambda m: m.score).name if found else UNKNOWN_CARD
