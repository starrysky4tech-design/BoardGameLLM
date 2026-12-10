"""クモとアリの移動先。盤面と期待する移動先は、アプリ内の説明から手で作る。

クモは、ちょうど 3 マスを戻らずに滑る(Tutorial 9/12)。アリは、ハイブの周りをどこへでも滑る
(Tutorial 10/12)。どちらも、2 つの駒が作る門は通れない(Tutorial 11/12)。
座標は軸座標 (q, r)。
"""

from collections.abc import Iterable

import pytest
from tests.plugins.hive.support.helpers import B, Spec, W, at, state

from bglm.plugins.hive.logic.models import HexCoord, Kind, Move
from bglm.plugins.hive.logic.rules import HiveRules

RULES = HiveRules()

# 直線に並ぶ 2 駒。周りは 8 マスの輪になる(動かす駒は (-1,0) に置く)
LINE: list[Spec] = [(0, 0, W, Kind.QUEEN), (1, 0, B, Kind.QUEEN)]
LINE_RING = [(-1, 0), (0, -1), (1, -1), (2, -1), (2, 0), (1, 1), (0, 1), (-1, 1)]

# (0,0) を 5 駒が囲むくぼみ。口は (1,0) だけで、(1,0) と (0,0) の間は門になる
# (動かす駒は (-2,0) に置く)
CUP: list[Spec] = [
    (1, -1, B, Kind.GRASSHOPPER),
    (0, -1, B, Kind.QUEEN),
    (-1, 0, B, Kind.GRASSHOPPER),
    (-1, 1, W, Kind.QUEEN),
    (0, 1, B, Kind.GRASSHOPPER),
]
# くぼみの外周。(-2,0) から時計回りに順に隣り合う 12 マス
CUP_RING = [
    (-2, 0),
    (-1, -1),
    (0, -2),
    (1, -2),
    (2, -2),
    (2, -1),
    (1, 0),
    (1, 1),
    (0, 2),
    (-1, 2),
    (-2, 2),
    (-2, 1),
]


def destinations(pieces: Iterable[Spec], kind: Kind, start: tuple[int, int]) -> set[HexCoord]:
    s = state([*pieces, (*start, W, kind)], turn=12)
    return {m.to for m in RULES.legal_moves(s) if isinstance(m, Move) and m.frm == at(*start)}


def cells(*coords: tuple[int, int]) -> set[HexCoord]:
    return {at(*c) for c in coords}


@pytest.mark.parametrize(
    ("pieces", "start", "expected"),
    [
        # 8 マスの輪を、左右どちらかに 3 マス
        (LINE, (-1, 0), cells((2, -1), (1, 1))),
        # 12 マスの外周を、左右どちらかに 3 マス
        (CUP, (-2, 0), cells((1, -2), (-1, 2))),
    ],
)
def test_spider_moves_exactly_three_steps_without_going_back(
    pieces: list[Spec], start: tuple[int, int], expected: set[HexCoord]
) -> None:
    assert destinations(pieces, Kind.SPIDER, start) == expected


def test_ant_reaches_every_other_cell_around_the_hive() -> None:
    assert destinations(LINE, Kind.ANT, (-1, 0)) == cells(*LINE_RING) - cells((-1, 0))


def test_ant_cannot_slide_into_a_gated_pocket() -> None:
    # 外周は口の (1,0) まで行けるが、その奥の (0,0) には門があって入れない
    assert destinations(CUP, Kind.ANT, (-2, 0)) == cells(*CUP_RING) - cells((-2, 0))


@pytest.mark.parametrize("kind", [Kind.ANT, Kind.SPIDER])
def test_piece_inside_a_gated_pocket_cannot_leave(kind: Kind) -> None:
    assert destinations(CUP, kind, (0, 0)) == set()
