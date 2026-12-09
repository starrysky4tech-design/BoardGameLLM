"""選択の印の読み取り。期待値は、記録画面を目で見て決めたもの。

テンプレートは 2 局目(p0_1xx)から作っている。1 局目(p0_0xx)は別の対局での確認になる。
"""

from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray

from bglm.plugins.coltexpress.vision.prompts import read_markers
from bglm.toolkit.images import load_image

RECORDED = Path("datasets/raw/coltexpress/feasibility")

# (画面, 左から順の「種類」または「種類:相手」)
CASES = [
    ("p0_026_2", "purse"),
    ("p0_028_4", "shoot:doc"),  # 右のベルの印は半透明(選べない)ので含めない
    ("p0_030_5", "right"),
    ("p0_128_exec1", "shoot:cheyenne shoot:tuco"),
    ("p0_130_exec2", "up"),
    ("p0_132_exec3", "left"),
    ("p0_141_r2_exec1", "punch:tuco punch:cheyenne"),
    ("p0_142_punch_step2", "purse"),
    ("p0_143_punch_step3", "left right"),
    ("p0_144_roof_move", "back forward forward forward"),
    ("p0_145_exec_next", "back back forward forward"),
    ("p0_156_r3_choice2", "shoot:cheyenne shoot:tuco"),  # トンネルの中
    ("p0_158_r3_rob", "purse"),
    ("p0_165_r4_choice2", "down"),
    ("p0_170_r5_choice2", "purse"),  # 背景が橙の内装
]


def _load(name: str) -> NDArray[np.uint8]:
    image = load_image(RECORDED / f"{name}.png")
    if image is None:
        pytest.skip("記録画面が無い(Git管理外)")
    return image


@pytest.mark.parametrize(("name", "expected"), CASES)
def test_markers(name: str, expected: str) -> None:
    markers = read_markers(_load(name))

    got = [
        f"{m.kind.value if m.kind else '?'}{':' + m.target if m.target else ''}" for m in markers
    ]
    assert " ".join(got) == expected


@pytest.mark.parametrize(
    "name",
    [
        "p0_013",
        "p0_113_planning",
        "p0_123_tunnel_turn",
        "p0_149_draw2",
        "p0_155_r3_choice",  # 他人の解決中
        "p0_167_r5_t3",
    ],
)
def test_screens_without_a_choice(name: str) -> None:
    assert read_markers(_load(name)) == ()


def test_unknown_glyph_is_reported_not_dropped() -> None:
    """知らない絵の枠も、選択肢として返す。"""
    image = np.zeros((1080, 2432, 3), dtype=np.uint8)
    image[:, 351:2154] = 128
    orange = (20, 120, 220)  # BGR
    image[500:620, 1000:1120] = orange
    image[515:605, 1015:1105] = 128

    markers = read_markers(image)

    assert [(m.kind, m.x, m.y) for m in markers] == [(None, 1060, 560)]
