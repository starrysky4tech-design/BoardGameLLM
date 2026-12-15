"""画面上部の読み取り。期待値は、記録画面を拡大して目で確かめたもの。

書式: 「名前(* は手番の丸):弾 b、財布 p、宝石 g」を手番の順に並べ、最後に
スタートプレイヤーの丸の番号(> は順回り、< は逆回り)と、自分の所持金。
"""

from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray

from bglm.plugins.coltexpress.vision.hud import read_hud
from bglm.toolkit.images import load_image

RECORDED = Path("datasets/raw/coltexpress/feasibility")

CASES = [
    # 1 局目(左端 279)。キャラクターの組み合わせも 2 局目と違う
    ("p0_013", "doc:b6p1g0 tuco*:b6p1g0 belle:b6p1g0 django:b6p1g0 | 0> | 250"),
    ("p0_023", "doc:b6p1g0 tuco:b6p1g0 belle:b6p1g0 django*:b6p1g0 | 0> | 250"),
    ("p0_030_5", "doc:b6p2g0 tuco:b6p1g0 belle:b6p1g1 django*:b5p1g0 | 0> | 250"),
    # 2 局目
    ("p0_113_planning", "tuco:b6p1g0 doc*:b6p1g0 cheyenne:b6p1g0 django:b6p1g0 | 0> | 250"),
    ("p0_126_reverse_turn", "tuco:b6p1g0 doc:b6p1g0 cheyenne:b6p1g0 django*:b6p1g0 | 0< | 250"),
    ("p0_129_after_shot", "tuco:b6p1g0 doc:b6p1g1 cheyenne:b6p1g1 django*:b5p1g0 | 0> | 250"),
    ("p0_136_r2_plan", "tuco:b6p1g1 doc:b6p2g1 cheyenne:b6p1g0 django*:b5p1g0 | 1> | 250"),
    ("p0_144_roof_move", "tuco:b6p1g0 doc:b6p3g2 cheyenne:b6p0g0 django*:b5p1g0 | 1> | 250"),
    ("p0_149_draw2", "tuco:b6p1g0 doc:b6p3g2 cheyenne*:b6p0g0 django:b5p1g0 | 2> | 250"),
    ("p0_156_r3_choice2", "tuco:b6p1g0 doc:b6p4g2 cheyenne:b6p1g0 django*:b5p0g0 | 2> | 0"),
    ("p0_158_r3_rob", "tuco:b6p1g0 doc:b6p5g2 cheyenne:b6p1g0 django*:b4p0g0 | 2> | 0"),
    ("p0_164_r4_choice", "tuco*:b6p1g0 doc:b6p6g2 cheyenne:b6p1g0 django:b4p0g0 | 3> | 0"),
    ("p0_167_r5_t3", "tuco:b5p1g0 doc:b6p7g2 cheyenne:b5p1g0 django*:b4p0g0 | 0> | 0"),
    ("p0_170_r5_choice2", "tuco:b5p1g0 doc:b5p7g2 cheyenne:b4p1g0 django*:b4p0g0 | 0> | 0"),
]


def _load(name: str) -> NDArray[np.uint8]:
    image = load_image(RECORDED / f"{name}.png")
    if image is None:
        pytest.skip("記録画面が無い(Git管理外)")
    return image


@pytest.mark.parametrize(("name", "expected"), CASES)
def test_hud(name: str, expected: str) -> None:
    hud = read_hud(_load(name))

    assert hud is not None
    panels = " ".join(
        f"{p.character}{'*' if p.active else ''}:b{p.bullets}p{p.purses}g{p.gems}"
        for p in hud.panels
    )
    start = f"{hud.start_slot}{'<' if hud.reverse else '>'}"
    assert f"{panels} | {start} | {hud.money}" == expected


def test_unreadable_faces_read_nothing() -> None:
    image = np.zeros((1080, 2432, 3), dtype=np.uint8)
    image[:, 351:2154] = 128

    assert read_hud(image) is None
    assert read_hud(np.zeros((1080, 2432, 3), dtype=np.uint8)) is None


def test_start_marker_on_belle_in_the_first_slot() -> None:
    # 印の洋紅色がベルの丸の紫とつながり、盤が作れなかった(実機 20261214)
    hud = read_hud(_load("g11_belle_starts"))

    assert hud is not None
    assert (hud.start_slot, hud.reverse) == (0, False)


@pytest.mark.parametrize("name", ["g13_purse_shrinking", "g13_purse_large"])
def test_loot_on_a_panel_that_is_changing_size(name: str) -> None:
    # ゴーストの財布 2 を 0 と読み、正しい追跡の候補が捨てられた(実機 20261215)
    hud = read_hud(_load(name))

    assert hud is not None
    ghost = hud.panels[0]
    assert (ghost.character, ghost.purses, ghost.gems) == ("ghost", 2, 1)
