"""車両ごとの盗賊・保安官・略奪品を読み、複数の画面を 1 つの盤面にまとめる。

床は通常の高さの画面だけで読む(屋根に寄った画面では手札に隠れる)。読めない・食い違うときは、推測で埋めない。
財布の額は伏せられているので、数だけを読む。盗賊の屋根の上の立ち絵は、姿勢が違うと見つからないことがある
(その場合は盤面が「足りない」になる)。
"""

from collections.abc import Sequence
from dataclasses import dataclass

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.plugins.coltexpress.logic.data import car_types
from bglm.plugins.coltexpress.vision import layout
from bglm.plugins.coltexpress.vision.templates import load_group, white_mask
from bglm.plugins.coltexpress.vision.train_view import PITCH, CarView, find_train
from bglm.toolkit.images import Box, crop, gray
from bglm.toolkit.matching import best_match

MARSHAL = "marshal"
BANDIT_MIN = 0.64  # 実測: いる立ち絵は 0.66 以上、いない立ち絵は 0.61 以下(記録画面)
FLOOR_MIN = 0.75
DIGIT_MIN = 0.8
FLOOR_ZONE = (550, 700)  # 車内の立ち絵の頭の行
ROOF_ZONE = (300, 480)
LOOT_ZONE = (715, 810)
LOOT_BOTTOM_VISIBLE = 855  # これより下は手札に隠れる
INSIDE = (-10, 460)  # 車両の基準からの横の範囲
DIGIT_WHITE_MIN = 60  # 数字があるとみなす白の画素数


@dataclass(frozen=True)
class Floor:
    gems: int
    purses: int
    strongbox: bool


@dataclass(frozen=True)
class CarContents:
    floor: Floor | None  # None は読めない
    bandits: tuple[tuple[str, bool], ...]  # (キャラクター, 屋根の上か)
    marshal: bool


@dataclass(frozen=True)
class Board:
    floor: tuple[Floor, ...]  # 車両の番号順(最後尾が 0)
    bandits: dict[str, tuple[int, bool]]  # キャラクター -> (車両, 屋根の上か)
    marshal: int


def _zone(anchor: int, rows: tuple[int, int], dy: int) -> Box:
    return (anchor + INSIDE[0], rows[0] + dy, anchor + INSIDE[1], rows[1] + dy)


def _find(image: NDArray[np.uint8], box: Box, template: NDArray[np.uint8]) -> tuple[float, Box]:
    """(相関, 見つかった枠)。左右の反転も試す。範囲が画面の外なら相関 0。"""
    x0, y0, x1, y1 = box
    x0, y0 = max(x0, 0), max(y0, 0)
    area = gray(crop(image, (x0, y0, min(x1, image.shape[1]), min(y1, image.shape[0]))))
    height, width = template.shape[:2]
    if area.shape[0] < height or area.shape[1] < width:
        return 0.0, (0, 0, 0, 0)
    sides = (template, cv2.flip(template, 1).astype(np.uint8))
    match = max((best_match(area, side) for side in sides), key=lambda m: m.score)
    left, top = x0 + match.x, y0 + match.y
    return match.score, (left, top, left + width, top + height)


def _count(image: NDArray[np.uint8], icon: Box) -> int | None:
    """略奪品の絵の下の数。数字が無ければ 1、数字があって読めなければ None。"""
    left, _, right, bottom = icon
    middle = (left + right) // 2
    area = (middle - 45, bottom - 12, middle + 45, bottom + 45)
    found = {
        name: _find(image, area, template)[0]
        for name, template in load_group("floor_digits").items()
    }
    name, score = max(found.items(), key=lambda item: item[1])
    if score >= DIGIT_MIN:
        return int(name)
    return 1 if np.count_nonzero(white_mask(crop(image, area))) < DIGIT_WHITE_MIN else None


def _read_floor(image: NDArray[np.uint8], car: CarView, dy: int) -> Floor | None:
    if LOOT_ZONE[1] + dy > LOOT_BOTTOM_VISIBLE:
        return None
    box = _zone(car.anchor, LOOT_ZONE, dy)
    icons = load_group("floor")
    counts: dict[str, int] = {}
    for kind, names in (("gem", ("gems", "gem")), ("purse", ("purses", "purse"))):
        score, found = max((_find(image, box, icons[n]) for n in names), key=lambda r: r[0])
        if score < FLOOR_MIN:
            counts[kind] = 0
            continue
        count = _count(image, found)
        if count is None:
            return None
        counts[kind] = count
    strongbox = _find(image, box, icons["strongbox"])[0] >= FLOOR_MIN
    floor = Floor(counts["gem"], counts["purse"], strongbox)
    if car.locomotive:
        return floor
    # 開始時の客車の中身は決まった組(data/cars.json)。減っていくので、どれかの組以下なら認める
    fits = any(floor.gems <= c.jewels and floor.purses <= c.purses for c in car_types())
    return floor if fits or floor.gems + floor.purses > 0 else None


def read_car(image: NDArray[np.uint8], car: CarView, dy: int) -> CarContents:
    """`image` は基準の左端にそろえた画面。"""
    bandits: list[tuple[str, bool]] = []
    marshal = False
    for name, template in load_group("bandits").items():
        scores = [
            (_find(image, _zone(car.anchor, rows, dy), template)[0], roof)
            for rows, roof in ((FLOOR_ZONE, False), (ROOF_ZONE, True))
        ]
        score, roof = max(scores)
        if score < BANDIT_MIN:
            continue
        if name == MARSHAL:
            marshal = True
        else:
            bandits.append((name, roof))
    return CarContents(_read_floor(image, car, dy), tuple(sorted(bandits)), marshal)


def _row(image: NDArray[np.uint8], total: int) -> list[tuple[int, int | None, CarContents]]:
    """全体が映る車両の (左からの位置, 番号, 中身)。位置は車両の間隔を 1 とする。"""
    train = find_train(image, total)
    if train is None or not train.cars:
        return []
    offset = layout.content_offset(image) or 0
    level = np.roll(image, -offset, axis=1) if offset else image
    first = train.cars[0].anchor
    return [
        (round((car.anchor - first) / PITCH), car.index, read_car(level, car, train.dy))
        for car in train.cars
        if car.whole
    ]


def read_frame_cars(image: NDArray[np.uint8], total: int) -> dict[int, CarContents]:
    """1 枚の画面で、番号が決まり全体が映る車両。"""
    return {index: contents for _, index, contents in _row(image, total) if index is not None}


def _align(
    row: list[tuple[int, int | None, CarContents]], known: dict[int, CarContents], total: int
) -> dict[int, CarContents]:
    """端が映らない画面の車両の番号を、番号の分かる車両との中身の一致で決める。1 通りでなければ空。"""
    fits: list[dict[int, CarContents]] = []
    for base in range(total):
        placed = {base + position: contents for position, _, contents in row}
        shared = placed.keys() & known.keys()
        if shared and max(placed) < total and all(placed[i] == known[i] for i in shared):
            fits.append(placed)
    return fits[0] if len(fits) == 1 else {}


def read_board(
    frames: Sequence[NDArray[np.uint8]], total: int, characters: Sequence[str]
) -> Board | str:
    """両端などの複数の画面(同じ時点のもの)から盤面を作る。作れなければ理由の文字列。"""
    rows = [_row(image, total) for image in frames]
    numbered = [{index: c for _, index, c in row if index is not None} for row in rows]
    known: dict[int, CarContents] = {}
    for cars in numbered:
        known.update(cars)
    pending = [row for row, cars in zip(rows, numbered, strict=True) if not cars]
    extra: list[dict[int, CarContents]] = []
    progress = True
    while progress:  # 位置合わせできた車両を手掛かりに、次の画面を合わせる
        progress = False
        for row in list(pending):
            if aligned := _align(row, known, total):
                known.update(aligned)
                extra.append(aligned)
                pending.remove(row)
                progress = True
    floors: dict[int, Floor] = {}
    places: dict[str, set[tuple[int, bool]]] = {}
    marshals: set[int] = set()
    seen: set[int] = set()
    for cars in (*numbered, *extra):
        for index, contents in cars.items():
            seen.add(index)
            if contents.floor is not None:
                if floors.setdefault(index, contents.floor) != contents.floor:
                    return f"車両 {index} の床が画面で違う"
            for name, roof in contents.bandits:
                places.setdefault(name, set()).add((index, roof))
            if contents.marshal:
                marshals.add(index)
    if missing := sorted(set(range(total)) - seen):
        return f"映っていない車両: {missing}"
    if missing := sorted(set(range(total)) - set(floors)):
        return f"床を読めない車両: {missing}"
    if wrong := sorted(set(places) - set(characters)):
        return f"参加していないキャラクターが映っている: {wrong}"
    if lost := sorted(set(characters) - set(places)):
        return f"見つからない盗賊: {lost}"
    if twice := sorted(name for name, found in places.items() if len(found) > 1):
        return f"位置が 1 つに定まらない盗賊: {twice}"
    if len(marshals) != 1:
        return f"保安官の位置が 1 つに定まらない: {sorted(marshals)}"
    return Board(
        tuple(floors[i] for i in range(total)),
        {name: next(iter(found)) for name, found in places.items()},
        marshals.pop(),
    )
