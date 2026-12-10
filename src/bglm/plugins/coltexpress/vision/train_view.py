"""通常の倍率の盤から、車両の位置と番号を読む。実測は `RESULT.md` §3.6 の画面(2026-12-10)。

車両は屋根の帯の色(客車は灰青、機関車は黒)で見つける。屋根の平らな部分は幅 294 画素、車両の間隔は
544 画素で一定。カメラは屋根の盗賊に寄ると上下にずれるので、帯の行を探して縦のずれ `dy` を出す。
座標は基準の左端(351)のもの。倍率が違う画面と、暗い画面(トンネル)は読めない(None)。
"""

from dataclasses import dataclass

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.plugins.coltexpress.vision import layout
from bglm.plugins.coltexpress.vision.screens import ScreenKind, classify_screen
from bglm.toolkit.screen import has_size

ROOF_ROW = 542  # 通常の高さでの、帯の中ほどの行
ROOF_FLAT = 294  # 帯の平らな部分の幅
FLAT_TOLERANCE = 14
PITCH = 544
LOCO_FLAT_END = 326  # 機関車の黒い帯の右端は、車両の基準から右へこの画素
CAR_WIDTH = 430  # 車内の右端まで(基準から)
SEARCH_ROWS = range(440, 820, 5)
BAND = (-6, 7)  # 車両の有無を調べる、帯の行からの範囲
PRESENT_MIN = 0.4
SAND_ROWS = (40, 75)  # 車両が無ければ、帯の下のこの範囲は砂漠
SAND_MIN = 0.8
CONTENT = (layout.BASE_LEFT, layout.BASE_LEFT + 1803)


@dataclass(frozen=True)
class CarView:
    anchor: int  # 客車なら屋根の帯の左端(基準の座標)
    locomotive: bool
    index: int | None  # 最後尾を 0 とする番号。端が映らず決まらなければ None
    whole: bool  # 車内の全体が画面に入っている


@dataclass(frozen=True)
class Train:
    dy: int
    cars: tuple[CarView, ...]  # 左から順


def roof_masks(image: NDArray[np.uint8]) -> tuple[NDArray[np.bool_], NDArray[np.bool_]]:
    """(客車の屋根の灰青, 機関車の黒)。"""
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    grey = (hue >= 90) & (hue <= 125) & (sat > 15) & (sat < 120) & (val > 80) & (val < 205)
    return grey, val < 50


def _runs(line: NDArray[np.bool_]) -> list[tuple[int, int]]:
    edges = np.flatnonzero(np.diff(np.concatenate(([0], line.astype(np.int8), [0]))))
    return [(int(a), int(b)) for a, b in zip(edges[::2], edges[1::2], strict=True)]


def _anchor(grey: NDArray[np.bool_]) -> tuple[int, int] | None:
    """(帯の行, 客車の基準の x)。幅の合う帯が最も多い行を選ぶ。"""
    rows: list[tuple[int, int, int]] = []  # (本数, 行, 左端)
    for y in SEARCH_ROWS:
        flat = [a for a, b in _runs(grey[y]) if abs(b - a - ROOF_FLAT) <= FLAT_TOLERANCE]
        if flat:
            rows.append((len(flat), y, flat[0]))
    if not rows:
        return None
    most = max(count for count, _, _ in rows)
    best = [(y, x) for count, y, x in rows if count == most]
    return best[len(best) // 2]


def _ratio(mask: NDArray[np.bool_], x: int, row: int) -> float | None:
    """帯の範囲のうち画面に入る部分で、色の合う割合。入る部分が短ければ None。"""
    left, right = max(x, CONTENT[0]), min(x + ROOF_FLAT, CONTENT[1])
    if right - left < ROOF_FLAT // 3:
        return None
    return float(mask[row + BAND[0] : row + BAND[1], left:right].mean(axis=1).max())


def _is_sand(image: NDArray[np.uint8], x: int, row: int) -> bool:
    left, right = max(x, CONTENT[0]), min(x + ROOF_FLAT, CONTENT[1])
    patch = image[row + SAND_ROWS[0] : row + SAND_ROWS[1], left:right]
    hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
    sand = (hsv[..., 0] >= 12) & (hsv[..., 0] <= 28) & (hsv[..., 1] > 60) & (hsv[..., 2] > 180)
    return float(sand.mean()) >= SAND_MIN


def find_train(image: NDArray[np.uint8], total: int) -> Train | None:
    """`total` は機関車を含む車両の数。読めなければ None。"""
    # ラウンドカードなどが重なる画面は、車両の色を取り違えるので読まない
    if not has_size(image, layout.SCREEN_SIZE) or classify_screen(image)[0] is not ScreenKind.TABLE:
        return None
    offset = layout.content_offset(image)
    if offset is None:
        return None
    # 基準の左端の座標へそろえる
    image = np.roll(image, -offset, axis=1) if offset else image
    grey, black = roof_masks(image)
    found = _anchor(grey)
    if found is None:
        return None
    row, x = found
    first = x - PITCH * ((x - CONTENT[0]) // PITCH + 1)
    slots: list[tuple[int, str]] = []  # (基準の x, "car" / "loco" / "empty" / "unknown")
    for anchor in range(first, CONTENT[1], PITCH):
        body = _ratio(grey, anchor, row)
        if body is None:
            continue
        if body >= PRESENT_MIN:
            kind = "car"
        elif (_ratio(black, anchor + LOCO_FLAT_END - ROOF_FLAT, row) or 0.0) >= PRESENT_MIN:
            kind = "loco"
        else:
            kind = "empty" if _is_sand(image, anchor, row) else "unknown"
        slots.append((anchor, kind))
    return Train(row - ROOF_ROW, _numbered(slots, total))


def _numbered(slots: list[tuple[int, str]], total: int) -> tuple[CarView, ...]:
    """機関車が見えれば右から、左隣が砂漠なら最後尾から番号を振る。"""
    present = [(i, a, k) for i, (a, k) in enumerate(slots) if k in ("car", "loco")]
    if not present:
        return ()
    base: int | None = None  # slots の添字から車両の番号を引く値
    loco = [i for i, _, k in present if k == "loco"]
    first = present[0][0]
    if loco and loco != [present[-1][0]]:
        return ()  # 機関車は右端に 1 両だけ。合わなければ見間違い
    if loco:
        base = loco[0] - (total - 1)
    elif first > 0 and slots[first - 1][1] == "empty":
        base = first
    cars = []
    for i, anchor, kind in present:
        index = None if base is None or not 0 <= i - base < total else i - base
        whole = anchor >= CONTENT[0] and anchor + CAR_WIDTH <= CONTENT[1]
        cars.append(CarView(anchor, kind == "loco", index, whole))
    return tuple(cars)
