"""手札の読み取り。期待値は、記録画面を拡大して目で数えたもの。"""

from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray

from bglm.plugins.coltexpress.vision.hand import read_hand
from bglm.toolkit.images import load_image

RECORDED = Path("datasets/raw/coltexpress/feasibility")

# (画面, 左から順の「種類と枚数」)
CASES = [
    ("p0_023", "move2 floor1 rob1 fire1 punch1 marshal1"),
    ("p0_034", "move1 floor1 rob1 fire2 punch1"),
    ("p0_113_planning", "floor1 rob2 fire1 punch1 marshal1"),
    ("p0_122_played_updown", "rob2 punch1 marshal1"),
    ("p0_136_r2_plan", "move2 floor1 rob2 punch1"),
    ("p0_138_accel_second", "move1 floor1 rob2"),
    ("p0_139_r2_turn3", "floor1 rob2"),
    ("p0_147_r3_plan", "move1 floor1 rob1 fire1 punch1 marshal1"),
    ("p0_148_draw", "move2 floor2 rob1 fire2 punch1 marshal1"),
    ("p0_149_draw2", "move2 floor2 rob2 fire2 punch1 marshal1"),
    ("p0_153_turn5", "move1 floor2 rob2 fire1 punch1 marshal1"),
    ("p0_163_r4_t4", "move2 floor2 fire2 punch1 marshal1"),
]


def _load(name: str) -> NDArray[np.uint8]:
    image = load_image(RECORDED / f"{name}.png")
    if image is None:
        pytest.skip("記録画面が無い(Git管理外)")
    return image


@pytest.mark.parametrize(("name", "expected"), CASES)
def test_collapsed_hand(name: str, expected: str) -> None:
    hand = read_hand(_load(name))

    assert hand is not None
    assert " ".join(f"{s.card.value}{s.count}" for s in hand) == expected
    assert [s.x for s in hand] == sorted(s.x for s in hand)


@pytest.mark.parametrize(
    "name",
    [
        "p0_015",  # 拡大中
        "p0_017a",
        "p0_120_hand",
        "p0_022",  # カードを引く演出の途中
        "p0_161_r4_t2",  # 少し大きい途中の状態
    ],
)
def test_enlarged_hand_is_not_read(name: str) -> None:
    assert read_hand(_load(name)) is None


def test_drag_start_follows_the_orientation() -> None:
    """同じ部品の横の位置は、描画領域の左端の違い(72 画素)だけずれる。"""
    first = read_hand(_load("p0_023"))  # 左端 279
    second = read_hand(_load("p0_149_draw2"))  # 左端 351

    assert first is not None and second is not None
    assert second[0].x - first[0].x == 72
