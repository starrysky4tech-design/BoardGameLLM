"""実行フェイズの選択の印(橙の枠の正方形)の読み取り。

印はカメラの拡大率で大きさが変わるので、枠を色で拾い、大きさをそろえてから中の絵を照合する。
射撃の印は、左辺が上のバッジに隠れる。相手を選ぶ印は、左下の顔の丸の色が相手を表す。
絵が分からない枠も kind=None で返す(黙って落とすと、選択肢を見落とす)。
"""

from dataclasses import dataclass
from enum import Enum

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.plugins.coltexpress.vision import layout
from bglm.plugins.coltexpress.vision.templates import kind_of, load_group
from bglm.toolkit.images import Box, crop, gray
from bglm.toolkit.matching import match_score

# 枠の橙(HSV)。砂地や岩は彩度が低い
FRAME_HUE = (8, 26)
# 傾いた枠は上の辺が淡く、200 では辺が切れる。200 で見つからない枠だけを、下げた値で足す
FRAME_SATURATION_MINS = (200, 180)
FRAME_VALUE_MIN = 90

HEIGHT_RANGE = (55, 220)
FULL_ASPECT = (0.8, 1.2)  # 幅 / 高さ
PARTIAL_ASPECT = (0.45, 0.75)  # 左辺が隠れた枠
PARTIAL_HEIGHT_RATIO = 0.94  # 見えている高さ / 枠全体の高さ

NORMAL_SIZE = 100
GLYPH_BOX: Box = (26, 24, 78, 72)  # テンプレートのうち、照合に使う中央部
SEARCH_BOX: Box = (6, 6, 96, 92)  # そろえた画像のうち、中央部を探す範囲
# 絵は脈打つように大きさが変わる(枠は同じ)ので、倍率を変えて照合する
GLYPH_SCALES = (0.8, 0.84, 0.88, 0.92, 0.96, 1.0, 1.04, 1.08, 1.12)
GLYPH_MIN = 0.8  # 実測: 正しい絵は 0.86 以上、次点は 0.69 以下

TARGET_PIXELS_MIN = 0.12  # 顔の丸の領域のうち、その色が占める割合
# 色相の範囲 → キャラクター。黒(ジャンゴ)と白(ゴースト)は背景と区別できないので読まない
TARGET_HUES = {
    "tuco": ((0, 7), (172, 180)),
    "cheyenne": ((40, 85),),
    "doc": ((88, 108),),
    "belle": ((135, 165),),
}


class MarkerKind(Enum):
    LEFT = "left"
    RIGHT = "right"
    UP = "up"
    DOWN = "down"
    PUNCH = "punch"
    SHOOT = "shoot"
    PURSE = "purse"
    JEWEL = "jewel"  # 金庫の印は未観測
    BACK = "back"  # 屋根の移動(後ろ向き)
    FORWARD = "forward"


@dataclass(frozen=True)
class Marker:
    kind: MarkerKind | None  # None は知らない絵
    x: int  # 枠の中心(画面の座標)
    y: int
    size: int
    target: str | None  # 射撃・殴打の相手。色で読めなければ None


def frame_boxes(image: NDArray[np.uint8], offset: int) -> list[Box]:
    """橙の枠の外形(画面の座標の正方形)。左から順。"""
    left, top, right, bottom = layout.shifted(layout.MARKER_BOX, offset)
    hsv = np.asarray(cv2.cvtColor(image[top:bottom, left:right], cv2.COLOR_BGR2HSV), np.uint8)
    boxes: list[Box] = []
    for saturation_min in FRAME_SATURATION_MINS:
        for x0, y0, x1, y1 in _rings(hsv, saturation_min):
            box = (left + x0, top + y0, left + x1, top + y1)
            if not any(_overlap(box, other) for other in boxes):
                boxes.append(box)
    return sorted(boxes)


def _overlap(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _rings(hsv: NDArray[np.uint8], saturation_min: int) -> list[Box]:
    """枠の形をした橙の成分の外形(切り出した範囲の座標)。"""
    hue, saturation, value = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    mask = (
        (hue >= FRAME_HUE[0])
        & (hue <= FRAME_HUE[1])
        & (saturation >= saturation_min)
        & (value >= FRAME_VALUE_MIN)
    ).astype(np.uint8)
    closed = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(closed)
    boxes: list[Box] = []
    for index in range(1, count):
        x, y, width, height = (int(v) for v in stats[index][:4])
        if not HEIGHT_RANGE[0] <= height <= HEIGHT_RANGE[1]:
            continue
        aspect = width / height
        full = FULL_ASPECT[0] <= aspect <= FULL_ASPECT[1]
        if not full and not PARTIAL_ASPECT[0] <= aspect <= PARTIAL_ASPECT[1]:
            continue
        if not _is_ring(labels[y : y + height, x : x + width] == index):
            continue
        if not full:
            side = round(height / PARTIAL_HEIGHT_RATIO)
            x, y, width, height = x + width - side, y + height - side, side, side
        boxes.append((x, y, x + width, y + height))
    return boxes


def _is_ring(shape: NDArray[np.bool_]) -> bool:
    """右・上・下の辺があり、中央が空いている。"""
    height, width = shape.shape
    edge = max(3, width // 8)
    return bool(
        shape[:, -edge:].any(axis=1).mean() >= 0.7
        and shape[:edge, :].any(axis=0).mean() >= 0.5
        and shape[-edge:, :].any(axis=0).mean() >= 0.45
        and shape[height // 4 : 3 * height // 4, width // 4 : 3 * width // 4].mean() <= 0.05
    )


def normalized(image: NDArray[np.uint8], box: Box) -> NDArray[np.uint8]:
    """枠を NORMAL_SIZE 角のグレースケールにそろえる。"""
    part = gray(crop(image, box))
    return np.asarray(cv2.resize(part, (NORMAL_SIZE, NORMAL_SIZE)), dtype=np.uint8)


def _classify(image: NDArray[np.uint8], box: Box) -> MarkerKind | None:
    region = crop(normalized(image, box), SEARCH_BOX)
    scores = {}
    for name, template in load_group("markers").items():
        glyph = crop(template, GLYPH_BOX)
        scores[name] = max(
            match_score(region, np.asarray(cv2.resize(glyph, None, fx=s, fy=s), np.uint8))
            for s in GLYPH_SCALES
        )
    best = max(scores, key=scores.__getitem__)
    return MarkerKind(kind_of(best)) if scores[best] >= GLYPH_MIN else None


def _target(image: NDArray[np.uint8], box: Box) -> str | None:
    x0, y0, x1, y1 = box
    side = x1 - x0
    circle = image[
        y0 + int(side * 0.8) : y0 + int(side * 1.2), max(0, x0 - side // 20) : x0 + int(side * 0.45)
    ]
    hsv = cv2.cvtColor(circle, cv2.COLOR_BGR2HSV)
    vivid = (hsv[..., 1] >= 150) & (hsv[..., 2] >= 60)
    shares = {
        name: float(
            np.mean(
                vivid & np.any([(hsv[..., 0] >= a) & (hsv[..., 0] <= b) for a, b in ranges], axis=0)
            )
        )
        for name, ranges in TARGET_HUES.items()
    }
    best = max(shares, key=shares.__getitem__)
    return best if shares[best] >= TARGET_PIXELS_MIN else None


def read_markers(image: NDArray[np.uint8]) -> tuple[Marker, ...]:
    """盤の上の選択の印。対局中の盤(ScreenKind.TABLE)で呼ぶ。"""
    offset = layout.content_offset(image)
    if offset is None:
        return ()
    markers = []
    for box in frame_boxes(image, offset):
        kind = _classify(image, box)
        target = _target(image, box) if kind in (MarkerKind.SHOOT, MarkerKind.PUNCH) else None
        x0, y0, x1, y1 = box
        markers.append(Marker(kind, (x0 + x1) // 2, (y0 + y1) // 2, x1 - x0, target))
    return tuple(markers)
