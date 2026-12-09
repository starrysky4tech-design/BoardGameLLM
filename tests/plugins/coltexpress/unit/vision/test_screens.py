"""画面の種類の判別。期待する種類は、記録画面を目で見て決めたもの。"""

from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray

from bglm.plugins.coltexpress.vision import layout
from bglm.plugins.coltexpress.vision.screens import ScreenKind, classify_screen
from bglm.toolkit.images import load_image

RECORDED = Path("datasets/raw/coltexpress/feasibility")

# 描画領域の左端は、p0_0xx が 279、p0_1xx が 351。両方の向きを入れる。
CASES = [
    ("p0_001", ScreenKind.MENU),
    ("p0_102_menu", ScreenKind.MENU),
    ("p0_002", ScreenKind.CLASSIC),
    ("p0_103_classic", ScreenKind.CLASSIC),
    ("p0_003", ScreenKind.CREATE),
    ("p0_106_create", ScreenKind.CREATE),
    ("p0_006", ScreenKind.SELECT),
    ("p0_107_select", ScreenKind.SELECT),
    ("p0_035", ScreenKind.PAUSE),
    ("p0_104_trophy", ScreenKind.ERROR),
    ("p0_172_end", ScreenKind.WINNER),
    ("p0_173_end_list", ScreenKind.RESULT),
    ("p0_011", ScreenKind.CARD_PLANNING),
    ("p0_146_r2_end", ScreenKind.CARD_PLANNING),
    ("p0_166_r5_card", ScreenKind.CARD_PLANNING),
    ("p0_024", ScreenKind.CARD_EXECUTION),
    ("p0_154_r3_exec_card", ScreenKind.CARD_EXECUTION),
    ("p0_013", ScreenKind.TABLE),
    ("p0_123_tunnel_turn", ScreenKind.TABLE),
    ("p0_142_punch_step2", ScreenKind.TABLE),
    ("p0_009", ScreenKind.UNKNOWN),  # 決定後の切り替え中
    ("p0_101_relaunch", ScreenKind.UNKNOWN),  # 起動中
    ("p0_109_start", ScreenKind.UNKNOWN),  # 読み込み中
    ("p0_110_load", ScreenKind.UNKNOWN),  # 列車の紹介の演出
]


@pytest.mark.parametrize(("name", "expected"), CASES)
def test_recorded_screen_kind(name: str, expected: ScreenKind) -> None:
    image = load_image(RECORDED / f"{name}.png")
    if image is None:
        pytest.skip("記録画面が無い(Git管理外)")

    assert classify_screen(image)[0] is expected


def _frame(left: int) -> NDArray[np.uint8]:
    width, height = layout.SCREEN_SIZE
    image = np.zeros((height, width, 3), dtype=np.uint8)
    image[:, left : left + 1803] = 128
    return image


def test_content_offset_follows_the_two_orientations() -> None:
    assert layout.content_offset(_frame(351)) == 0
    assert layout.content_offset(_frame(279)) == -72


def test_content_offset_rejects_an_unknown_position() -> None:
    assert layout.content_offset(_frame(315)) is None
    assert layout.content_offset(np.zeros((1080, 2432, 3), dtype=np.uint8)) is None


def test_blank_or_wrong_size_screen_is_unknown() -> None:
    assert classify_screen(_frame(351))[0] is ScreenKind.UNKNOWN
    assert classify_screen(np.zeros((720, 1280, 3), dtype=np.uint8))[0] is ScreenKind.UNKNOWN
