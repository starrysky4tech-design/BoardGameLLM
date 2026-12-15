"""画面上部の読み取り: 各自の丸(キャラクター、手番、弾、略奪品の数)、スタートプレイヤー、自分の所持金。

4 つの丸が手番の順に並ぶ(4 人の対局。3 人の配置は未観測で、読まない)。手番の丸だけが大きい。
数字は白い字で、3 か所とも同じ字形なので、高さをそろえて 1 組の見本と比べる。
読めない数字は None。金庫の表示は未観測で数えないので、呼び出し側は追跡している略奪品と照合する。
"""

from dataclasses import dataclass

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.plugins.coltexpress.vision import layout
from bglm.plugins.coltexpress.vision.templates import kind_of, load_group, white_mask
from bglm.toolkit.images import Box, crop, gray
from bglm.toolkit.matching import Match, best_match

PORTRAIT_SCALES = (1.0, 1.05, 1.1, 1.15, 1.2, 1.25, 1.3)
LARGE_SCALE_MIN = 1.1  # この倍率以上で合う丸は、手番の大きい丸
PORTRAIT_MIN = 0.7
# 略奪品の絵がある点数と、この点数に満たなければ無い点数。間は読めない。手番の丸が拡大・縮小する
# 途中で撮れた画面は、絵の点数が下がる(記録では、財布はある画面が 0.75 以上、無い画面が 0.55 以下、
# 宝石はある画面が 0.85 以上、無い画面が 0.75 以下)
ICON_MIN = {"purse": 0.72, "gem": 0.8}
ICON_ABSENT = {"purse": 0.65, "gem": 0.8}
SIGN_MIN = 0.7  # 「x」と「$」の字
SIGN_SCALES = (0.9, 0.95, 1.0, 1.05)
ICON_SCALES = tuple(0.9 + 0.025 * i for i in range(11))  # 0.9〜1.15
# 絵の見本の左上から、数字を探す窓の左上までの距離。宝石の見本は背景を含まない中心部だけ
# 手番でない丸の絵は、手番の丸より約 5% 小さい。絵の全体の見本「gem」は、中心部の見本より左上が外側
DIGIT_OFFSET = {"purse": (22, 14), "gem": (23, 15), "gem-small": (14, 2)}
START_HUE = (138, 168)  # スタートプレイヤーの印の洋紅色
START_SATURATION_MIN = 90
START_VALUE_MIN = 200
START_VALUE_BRIGHT = 235  # ベルの丸の紫とつながるときは、明るい画素だけで探し直す
START_SIZE = (40, 62)
START_SHAPE = 32  # 矢印の形をそろえる大きさ
START_MIN = 0.6
DIGIT_MIN = 0.7
DIGIT_GAP_MAX = 6  # 隣り合う数字の間の隙間(画素)
DIGIT_WIDTH_MIN = 9  # 「1」でもこれ以上ある。細い欠片は字ではない
DIGIT_OVERLAP_MAX = 2  # 前の字との横の重なり(画素)
OUTLINE_DARK = 110  # 字の縁取りの明るさの上限
OUTLINE_SHARE_MIN = 0.45  # 字の周りのうち、縁取りの暗さを持つ割合

GLYPH_CANVAS = (28, 28)  # (幅, 高さ)
BULLET_DIGIT_HEIGHT = (15, 26)
LOOT_DIGIT_HEIGHT = (22, 38)
MONEY_DIGIT_HEIGHT = (20, 32)


@dataclass(frozen=True)
class Panel:
    character: str
    active: bool
    bullets: int | None
    purses: int | None
    gems: int | None


@dataclass(frozen=True)
class Hud:
    panels: tuple[Panel, ...]  # 左から順(手番の順)
    start_slot: int | None  # スタートプレイヤーの印がある丸
    reverse: bool  # 印の矢印が左向き
    money: int | None  # 自分の所持金


def _find(region: NDArray[np.uint8], template: NDArray[np.uint8], scale: float = 1.0) -> Match:
    resized = np.asarray(cv2.resize(template, None, fx=scale, fy=scale), dtype=np.uint8)
    return best_match(region, resized)


def _best_scale(region: NDArray[np.uint8], template: NDArray[np.uint8]) -> tuple[float, Match]:
    return max(
        ((scale, _find(region, template, scale)) for scale in SIGN_SCALES),
        key=lambda item: item[1].score,
    )


def glyphs(
    image: NDArray[np.uint8], window: Box, heights: tuple[int, int], *, cut_right: bool = True
) -> list[NDArray[np.uint8]]:
    """領域内の白い字(高さが範囲内の連結成分)のうち、一番左から隣り合って続くものを、
    左から順に、見本と比べる大きさにそろえて返す。離れた白い部分は数に含めない。
    `cut_right=False` は、領域の右端で切れた白い部分を字とみなさない。"""
    x0, y0, x1, y1 = window
    part = crop(image, (max(0, x0), max(0, y0), x1, y1))
    shade = gray(part)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(white_mask(part))
    found: list[tuple[int, int, NDArray[np.uint8]]] = []
    for index in range(1, count):
        x, y, width, height = (int(v) for v in stats[index][:4])
        if not heights[0] <= height <= heights[1] or not DIGIT_WIDTH_MIN <= width <= height:
            continue
        if not cut_right and x + width >= part.shape[1]:
            continue  # 領域の外へ続く背景の白
        if not _has_outline(labels == index, shade):
            continue  # 背景の白(雲など)
        shape = np.where(labels[y : y + height, x : x + width] == index, 255, 0).astype(np.uint8)
        canvas_width, canvas_height = GLYPH_CANVAS
        scaled_width = max(1, min(canvas_width, round(width * canvas_height / height)))
        canvas = np.zeros((canvas_height, canvas_width), dtype=np.uint8)
        left = (canvas_width - scaled_width) // 2
        canvas[:, left : left + scaled_width] = cv2.resize(shape, (scaled_width, canvas_height))
        found.append((x, x + width, canvas))
    run: list[NDArray[np.uint8]] = []
    previous_right: int | None = None
    for left_edge, right_edge, canvas in sorted(found, key=lambda item: item[0]):
        if previous_right is not None:
            if left_edge - previous_right > DIGIT_GAP_MAX:
                break
            if previous_right - left_edge > DIGIT_OVERLAP_MAX:
                continue  # 前の字に重なる白い部分
        run.append(canvas)
        previous_right = right_edge
    return run


def _has_outline(comp: NDArray[np.bool_], shade: NDArray[np.uint8]) -> bool:
    """字は暗い縁取りに囲まれている。背景の白い部分にはそれが無い。"""
    around = cv2.dilate(comp.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool) & ~comp
    return bool(around.any() and (shade[around] < OUTLINE_DARK).mean() >= OUTLINE_SHARE_MIN)


def _digit(glyph: NDArray[np.uint8]) -> int | None:
    scores = {
        name: best_match(glyph, template).score for name, template in load_group("digits").items()
    }
    best = max(scores, key=scores.__getitem__)
    return int(kind_of(best)) if scores[best] >= DIGIT_MIN else None


def _number(parts: list[NDArray[np.uint8]]) -> int | None:
    digits = [_digit(part) for part in parts]
    if not digits or any(d is None for d in digits):
        return None
    return int("".join(str(d) for d in digits))


def _portrait(image: NDArray[np.uint8], center: int) -> tuple[str, bool] | None:
    region = gray(crop(image, (center - 75, 60, center + 75, 260)))
    best = max(
        (_find(region, template, scale).score, name, scale)
        for name, template in load_group("portraits").items()
        for scale in PORTRAIT_SCALES
    )
    score, name, scale = best
    return (kind_of(name), scale >= LARGE_SCALE_MIN) if score >= PORTRAIT_MIN else None


def _bullets(image: NDArray[np.uint8], center: int) -> int | None:
    x0, y0 = center + 30, 55
    region = white_mask(crop(image, (x0, y0, center + 150, 160)))
    template = load_group("signs")["times"]
    scale, sign = _best_scale(region, template)
    if sign.score < SIGN_MIN:
        return None
    left = x0 + sign.x + round(template.shape[1] * scale)
    window = (left, y0 + sign.y - 6, left + 30, y0 + sign.y + 28)
    return _number(glyphs(image, window, BULLET_DIGIT_HEIGHT))


def _loot(image: NDArray[np.uint8], center: int, kind: str) -> int | None:
    """絵が無ければ 0、絵があるか決められないか、数が読めなければ None。"""
    x0, y0 = center - 110, 195
    region = gray(crop(image, (x0, y0, center + 120, 345)))
    found, icon = max(
        (
            (name, _find(region, template, scale))
            for name, template in load_group("loot_icons").items()
            if kind_of(name) == kind
            for scale in ICON_SCALES
        ),
        key=lambda item: item[1].score,
    )
    if icon.score < ICON_ABSENT[kind]:
        return 0
    if icon.score < ICON_MIN[kind]:
        return None
    dx, dy = DIGIT_OFFSET.get(found, DIGIT_OFFSET[kind])
    left, top = x0 + icon.x + dx, y0 + icon.y + dy
    window = (left, top, left + 40, top + 48)
    return _number(glyphs(image, window, LOOT_DIGIT_HEIGHT, cut_right=False))


def _money(image: NDArray[np.uint8], center: int) -> int | None:
    """丸の中の「N$」。無ければ None。"""
    x0, y0 = center - 75, 150
    region = white_mask(crop(image, (x0, y0, center + 75, 240)))
    _, sign = _best_scale(region, load_group("signs")["dollar"])
    if sign.score < SIGN_MIN:
        return None
    right, top = x0 + sign.x, y0 + sign.y
    return _number(glyphs(image, (right - 90, top, right, top + 38), MONEY_DIGIT_HEIGHT))


def start_markers(image: NDArray[np.uint8], offset: int) -> list[Box]:
    """スタートプレイヤーの印(洋紅色の六角形)。画面の座標で、左から順。"""
    return _magenta_boxes(image, offset, START_VALUE_MIN) or _magenta_boxes(
        image, offset, START_VALUE_BRIGHT
    )


def _magenta_boxes(image: NDArray[np.uint8], offset: int, value_min: int) -> list[Box]:
    left, top, right, bottom = layout.shifted(layout.START_BOX, offset)
    hsv = cv2.cvtColor(image[top:bottom, left:right], cv2.COLOR_BGR2HSV)
    hue, saturation, value = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    mask = (
        (hue >= START_HUE[0])
        & (hue <= START_HUE[1])
        & (saturation >= START_SATURATION_MIN)
        & (value >= value_min)
    ).astype(np.uint8)
    closed = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    count, _, stats, _ = cv2.connectedComponentsWithStats(closed)
    boxes: list[Box] = []
    for index in range(1, count):
        x, y, width, height = (int(v) for v in stats[index][:4])
        if START_SIZE[0] <= width <= START_SIZE[1] and 0.85 <= width / height <= 1.15:
            boxes.append((left + x, top + y, left + x + width, top + y + height))
    return sorted(boxes)


def arrow_shape(image: NDArray[np.uint8], box: Box) -> NDArray[np.uint8]:
    """印の中の黒い矢印を、START_SHAPE 角の 2 値画像にそろえる。"""
    part = gray(crop(image, box))
    dark = np.where(part < 70, 255, 0).astype(np.uint8)
    inside = np.zeros_like(dark)
    height, width = dark.shape
    cv2.circle(inside, (width // 2, height // 2), int(min(width, height) * 0.42), 255, -1)
    dark = np.asarray(cv2.bitwise_and(dark, inside), dtype=np.uint8)
    return np.asarray(cv2.resize(dark, (START_SHAPE, START_SHAPE)), dtype=np.uint8)


def _start(image: NDArray[np.uint8], offset: int, centers: list[int]) -> tuple[int | None, bool]:
    """(印のある丸の番号, 矢印が左向きか)。印が無い、向きが決められない、なら (None, False)。"""
    boxes = start_markers(image, offset)
    if len(boxes) != 1:
        return None, False
    x0, _, x1, _ = boxes[0]
    slots = [i for i, c in enumerate(centers) if 30 <= c - (x0 + x1) // 2 <= 150]
    scores = {
        kind_of(name): float(best_match(arrow_shape(image, boxes[0]), template).score)
        for name, template in load_group("start").items()
    }
    best = max(scores, key=scores.__getitem__)
    if len(slots) != 1 or scores[best] < START_MIN:
        return None, False
    return slots[0], best == "left"


def read_hud(image: NDArray[np.uint8]) -> Hud | None:
    """4 つの丸の顔がすべて読めなければ None。"""
    offset = layout.content_offset(image)
    if offset is None:
        return None
    centers = [x + offset for x in layout.SLOT_CENTERS]
    portraits = [_portrait(image, center) for center in centers]
    panels = []
    for center, portrait in zip(centers, portraits, strict=True):
        if portrait is None:
            return None
        character, active = portrait
        panels.append(
            Panel(
                character,
                active,
                _bullets(image, center),
                _loot(image, center, "purse"),
                _loot(image, center, "gem"),
            )
        )
    start_slot, reverse = _start(image, offset, centers)
    money = next((m for c in centers if (m := _money(image, c)) is not None), None)
    return Hud(tuple(panels), start_slot, reverse, money)
