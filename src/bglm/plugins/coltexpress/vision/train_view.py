"""盤から車両の位置と番号を読む。実測は `RESULT.md` §3.6、§3.9 の画面(2026-12-10)。

実行フェイズでカメラが寄った画面(1.476 倍)と引いた画面(0.746 倍。保安官の移動の選択など)は、
通常の倍率へそろえた画像(`Train.view`)にして読む。

車両は屋根の帯の色(客車は灰青、機関車は黒)で見つける。屋根の平らな部分は幅 294 画素、車両の間隔は
544 画素で一定。カメラは屋根の盗賊に寄ると上下にずれるので、帯の行を探して縦のずれ `dy` を出す。
座標は基準の左端(351)で通常の倍率のもの。ほかの倍率の画面と、暗い画面(トンネル)は読めない(None)。
"""

from dataclasses import dataclass, field, replace

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.plugins.coltexpress.vision import layout
from bglm.plugins.coltexpress.vision.screens import ScreenKind, classify_screen
from bglm.toolkit.images import Box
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
ZOOM = 1.476  # 寄った画面の倍率(車両の間隔 803 / 544)
ZOOM_ROW = 544  # 倍率が違っても、屋根の帯がほぼ同じ高さに映る行(縮める中心)
ZOOM_ONLY_FLAT = 643  # 寄った画面にだけある帯の幅(通常の画面の帯は 294 と 436)
ZOOM_OUT = 0.746  # 引いた画面の倍率(車両の間隔 406 / 544)
ZOOM_OUT_ONLY_FLAT = 324  # 引いた画面にだけある帯の幅(436 の帯が縮んだもの)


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
    view: NDArray[np.uint8] = field(compare=False, repr=False)  # `cars` の座標で読む画像
    zoom: float = 1.0  # 元の画面の倍率(`view` は 1 倍にそろえてある)

    def level_x(self, x: int) -> int:
        """元の画面(左端をそろえた座標)の x を、`view` の x にする。"""
        return round(CONTENT[0] + (x - CONTENT[0]) / self.zoom)

    def level_box(self, box: Box) -> Box:
        """画面に固定の枠が、`view` で重なる範囲。縦は、屋根の帯の行を中心に縮めて(広げて)いる。"""
        left, top, right, bottom = box
        upper, lower = (round(ZOOM_ROW + (y - ZOOM_ROW) / self.zoom) for y in (top, bottom))
        return (self.level_x(left), upper, self.level_x(right), lower)


def roof_masks(image: NDArray[np.uint8]) -> tuple[NDArray[np.bool_], NDArray[np.bool_]]:
    """(客車の屋根の灰青, 機関車の黒)。"""
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    grey = (hue >= 90) & (hue <= 125) & (sat > 15) & (sat < 120) & (val > 80) & (val < 205)
    return grey, val < 50


def _runs(line: NDArray[np.bool_]) -> list[tuple[int, int]]:
    edges = np.flatnonzero(np.diff(np.concatenate(([0], line.astype(np.int8), [0]))))
    return [(int(a), int(b)) for a, b in zip(edges[::2], edges[1::2], strict=True)]


def _zoom(grey: NDArray[np.bool_]) -> float:
    """帯の幅の本数で、倍率を決める。他の物が 1 行だけ同じ幅に見えることがあるので、多い方を取る。

    描画領域の端で切れた帯は、幅が偶然に決まるので数えない。通常の画面の帯も、手前の物に欠けると
    寄った・引いた画面の幅と偶然に合うので、通常の画面にしか無い幅(294)の方が多ければ通常とする。
    """
    near, far, normal = 0, 0, 0
    for y in SEARCH_ROWS:
        for a, b in _runs(grey[y]):
            if a <= CONTENT[0] or b >= CONTENT[1]:
                continue
            near += abs(b - a - ZOOM_ONLY_FLAT) <= FLAT_TOLERANCE
            far += abs(b - a - ZOOM_OUT_ONLY_FLAT) <= FLAT_TOLERANCE
            normal += abs(b - a - ROOF_FLAT) <= FLAT_TOLERANCE
    if normal >= max(near, far):
        return 1.0
    return ZOOM if near >= far else ZOOM_OUT


def _anchor(grey: NDArray[np.bool_], zoom: float) -> tuple[int, int] | None:
    """(帯の行, 客車の基準の x)。幅の合う帯が最も多い行を選ぶ。"""
    rows: list[tuple[int, int, int]] = []  # (本数, 行, 左端)
    # 引いた画面の細い帯は数画素の高さしか無い。左端が同じ太い帯で見つける
    width = ZOOM_OUT_ONLY_FLAT if zoom == ZOOM_OUT else ROOF_FLAT * zoom
    for y in SEARCH_ROWS:
        flat = [a for a, b in _runs(grey[y]) if abs(b - a - width) <= FLAT_TOLERANCE]
        if flat:
            rows.append((len(flat), y, flat[0]))
    if not rows:
        return None
    most = max(count for count, _, _ in rows)
    best = [(y, x) for count, y, x in rows if count == most]
    return best[len(best) // 2]


def _ratio(mask: NDArray[np.bool_], x: int, row: int, flat: int) -> float | None:
    """帯の範囲のうち画面に入る部分で、色の合う割合。入る部分が短ければ None。"""
    left, right = max(x, CONTENT[0]), min(x + flat, CONTENT[1])
    if right - left < flat // 3:
        return None
    return float(mask[row + BAND[0] : row + BAND[1], left:right].mean(axis=1).max())


def _is_sand(image: NDArray[np.uint8], x: int, row: int, zoom: float) -> bool:
    left, right = max(x, CONTENT[0]), min(x + round(ROOF_FLAT * zoom), CONTENT[1])
    patch = image[row + round(SAND_ROWS[0] * zoom) : row + round(SAND_ROWS[1] * zoom), left:right]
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
    zoom = _zoom(grey)
    found = _anchor(grey, zoom)
    if found is None:
        return None
    row, x = found
    pitch, flat = round(PITCH * zoom), round(ROOF_FLAT * zoom)
    first = x - pitch * ((x - CONTENT[0]) // pitch + 1)
    slots: list[tuple[int, str]] = []  # (画面の x, "car" / "loco" / "empty" / "unknown")
    for anchor in range(first, CONTENT[1], pitch):
        body = _ratio(grey, anchor, row, flat)
        if body is None:
            continue
        if body >= PRESENT_MIN:
            kind = "car"
        elif (_ratio(black, anchor + round(LOCO_FLAT_END * zoom) - flat, row, flat) or 0.0) >= (
            PRESENT_MIN
        ):
            kind = "loco"
        else:
            kind = "empty" if _is_sand(image, anchor, row, zoom) else "unknown"
        slots.append((anchor, kind))
    cars = _numbered(slots, total, round(CAR_WIDTH * zoom))
    if zoom == 1.0:
        return Train(row - ROOF_ROW, cars, image)
    level_row = round(ZOOM_ROW + (row - ZOOM_ROW) / zoom)
    cars = tuple(
        replace(car, anchor=round(CONTENT[0] + (car.anchor - CONTENT[0]) / zoom)) for car in cars
    )
    return Train(level_row - ROOF_ROW, cars, _levelled(image, zoom), zoom)


def _levelled(image: NDArray[np.uint8], zoom: float) -> NDArray[np.uint8]:
    """描画領域を通常の倍率へ直し、左端と屋根の行をそろえた画像。はみ出す所は黒。

    引いた画面を広げると描画領域が横に伸びるので、画像の幅も広げる(車両を落とさない)。
    """
    part = image[:, CONTENT[0] : CONTENT[1]]
    scaled = cv2.resize(part, None, fx=1 / zoom, fy=1 / zoom, interpolation=cv2.INTER_AREA)
    height, width = scaled.shape[:2]
    rows = image.shape[0]
    canvas = np.zeros((rows, max(image.shape[1], CONTENT[0] + width), 3), np.uint8)
    top = round(ZOOM_ROW * (1 - 1 / zoom))  # 引いた画面では負(上がはみ出す)
    start, end = max(top, 0), min(top + height, rows)
    canvas[start:end, CONTENT[0] : CONTENT[0] + width] = scaled[start - top : end - top]
    return canvas


def _numbered(slots: list[tuple[int, str]], total: int, car_width: int) -> tuple[CarView, ...]:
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
        whole = anchor >= CONTENT[0] and anchor + car_width <= CONTENT[1]
        cars.append(CarView(anchor, kind == "loco", index, whole))
    return tuple(cars)
