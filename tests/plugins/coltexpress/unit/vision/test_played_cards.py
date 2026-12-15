"""実行中のカードの読み取り。期待値は、記録画面を目で見て決めたもの。

見本は自分(ジャンゴ)のカードから切っている。他人のカードの種類と持ち主は、別の対局の画面での確認になる。
"""

from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray

from bglm.plugins.coltexpress.vision.played_cards import read_active_card
from bglm.toolkit.images import load_image

RECORDED = Path("datasets/raw/coltexpress/feasibility")

CASES = [
    ("p0_025", "move", "doc"),
    ("p0_026_1", "move", "belle"),
    ("p0_028_1", "punch", "tuco"),
    ("p0_028_2", "punch", "belle"),
    ("p0_030_1", "punch", "doc"),
    ("p0_030_2", "floor", "tuco"),
    ("p0_155_r3_choice", "rob", "doc"),
    ("p0_164_r4_choice", "punch", "tuco"),
    ("p0_128_exec1", "fire", "django"),
    ("p0_130_exec2", "floor", "django"),
    ("p0_132_exec3", "marshal", "django"),
    ("p0_141_r2_exec1", "punch", "django"),
    ("p0_144_roof_move", "move", "django"),
    ("p0_158_r3_rob", "rob", "django"),
    # 左へ大きく(下へも)ずれて表示されたカード。読めず、候補が上限を超えて停止した(実機 20261215)
    ("g13_card_shifted_left", "punch", "django"),
    ("g_card_shifted_belle", "marshal", "belle"),
]


def _load(name: str) -> NDArray[np.uint8]:
    image = load_image(RECORDED / f"{name}.png")
    if image is None:
        pytest.skip("記録画面が無い(Git管理外)")
    return image


@pytest.mark.parametrize(("name", "card", "owner"), CASES)
def test_active_card(name: str, card: str, owner: str) -> None:
    active = read_active_card(_load(name))

    assert active is not None
    assert (active.card.value, active.owner) == (card, owner)


@pytest.mark.parametrize(
    "name", ["p0_113_planning", "p0_126_reverse_turn", "p0_149_draw2", "p0_013"]
)
def test_planning_phase_has_no_active_card(name: str) -> None:
    assert read_active_card(_load(name)) is None


def test_blank_screen_reads_nothing() -> None:
    assert read_active_card(np.zeros((1080, 2432, 3), dtype=np.uint8)) is None
