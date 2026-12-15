"""ターン表示と見出しの読み取り。期待値は、記録画面を目で見て決めたもの。"""

from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray

from bglm.plugins.coltexpress.logic.models import Phase, Turn
from bglm.plugins.coltexpress.vision import layout
from bglm.plugins.coltexpress.vision.templates import load_group
from bglm.plugins.coltexpress.vision.turn_track import (
    Banner,
    _identify,
    read_banner,
    read_turn_track,
)
from bglm.toolkit.images import load_image

RECORDED = Path("datasets/raw/coltexpress/feasibility")
PLAN = Phase.PLANNING
EXEC = Phase.EXECUTION

# (画面, ラウンド, フェイズ, カード, 大きい枠の番号)
CASES = [
    ("p0_013", 1, PLAN, "braking", 0),
    ("p0_017b", 1, PLAN, "braking", 1),
    ("p0_023", 1, PLAN, "braking", 3),
    ("p0_025", 1, EXEC, "braking", 0),
    ("p0_034", 2, PLAN, "tunnels", 0),
    ("p0_113_planning", 1, PLAN, "angry_marshal", 0),
    ("p0_123_tunnel_turn", 1, PLAN, "angry_marshal", 2),
    ("p0_126_reverse_turn", 1, PLAN, "angry_marshal", 3),
    ("p0_128_exec1", 1, EXEC, "angry_marshal", 0),
    ("p0_136_r2_plan", 2, PLAN, "speeding", 0),
    ("p0_137_r2_accel", 2, PLAN, "speeding", 1),
    ("p0_139_r2_turn3", 2, PLAN, "speeding", 2),
    ("p0_141_r2_exec1", 2, EXEC, "speeding", 0),
    ("p0_147_r3_plan", 3, PLAN, "rebellion", 0),
    ("p0_153_turn5", 3, PLAN, "rebellion", 4),
    ("p0_160_r4_plan", 4, PLAN, "take_it_all", 0),
    ("p0_167_r5_t3", 5, PLAN, "hostage", 2),
]


def _load(name: str) -> NDArray[np.uint8]:
    image = load_image(RECORDED / f"{name}.png")
    if image is None:
        pytest.skip("記録画面が無い(Git管理外)")
    return image


@pytest.mark.parametrize(("name", "number", "phase", "card", "current"), CASES)
def test_banner_and_track(name: str, number: int, phase: Phase, card: str, current: int) -> None:
    image = _load(name)

    track = read_turn_track(image)

    assert read_banner(image) == Banner(number, phase)
    assert track is not None
    assert (track.card.id, track.current) == (card, current)


@pytest.mark.parametrize("name", ["p0_015", "p0_017a", "p0_120_hand"])
def test_expanded_hand_hides_both(name: str) -> None:
    image = _load(name)

    assert read_banner(image) is None
    assert read_turn_track(image) is None


def test_blank_screen_reads_nothing() -> None:
    blank = np.zeros((1080, 2432, 3), dtype=np.uint8)

    assert read_banner(blank) is None
    assert read_turn_track(blank) is None


def test_loot_count_over_the_round_number_keeps_the_phase() -> None:
    # 寄った視点で、床の略奪品の数字がラウンドの数字に重なる(実機 20261212)。フェイズだけは読める
    assert read_banner(_load("c5_tunnel_rob_choice")) == Banner(None, EXEC)


def _phase_screen(background: bool) -> NDArray[np.uint8]:
    """「実行」の文字だけを描いた画面。background なら、文字の後ろに白い帯を重ねる。"""
    image = np.zeros((1080, 2432, 3), dtype=np.uint8)
    image[:, layout.BASE_LEFT] = 100  # 画面の左端
    x0, y0, _, _ = layout.BANNER_PHASE_BOX
    text = load_group("banner_phase")["execution"]
    height, width = text.shape
    image[y0 : y0 + height, x0 : x0 + width][text > 0] = 255
    if background:
        image[y0 + height - 8 : y0 + height + 4, x0 - 8 : x0 + width + 8] = 255
        image[y0 - 8 : y0 + 6, x0 - 8 : x0 + 30] = 255
    return image


@pytest.mark.parametrize("background", [False, True])
def test_white_behind_the_phase_text_keeps_the_phase(background: bool) -> None:
    # 文字の後ろに車内の白い部分が来ると、帯が読めず、自分の番を待ち続けた(実機 20261213)
    assert read_banner(_phase_screen(background)) == Banner(None, EXEC)


def test_white_area_is_not_a_banner() -> None:
    image = _phase_screen(background=False)
    x0, y0, x1, y1 = layout.BANNER_PHASE_BOX
    image[y0 - 8 : y1 + 8, x0 - 8 : x1 + 8] = 255

    assert read_banner(image) is None


def test_recorded_white_behind_the_banner() -> None:
    assert read_banner(_load("g9_white_behind_banner")) == Banner(3, EXEC)


def _event_side(name: str | None) -> NDArray[np.uint8]:
    """枠の右側の画像。name のイベントの絵を純黒で描く。"""
    side = np.full((140, 200), 128, dtype=np.uint8)
    if name is not None:
        mask = load_group("events")[name]
        side[10 : 10 + mask.shape[0], 10 : 10 + mask.shape[1]][mask > 0] = 0
    return np.dstack([side] * 3)


N, R = Turn.NORMAL, Turn.REVERSE


@pytest.mark.parametrize(
    ("slots", "event", "expected"),
    [
        ((N, N, None, R), "angry_marshal", "angry_marshal"),  # トンネルの絵が欠けた(実機)
        ((N, None, None, R), "angry_marshal", None),  # 空白が 2 か所
        ((None, N, Turn.TUNNEL, R), "angry_marshal", None),  # 空白の位置がトンネルではない
        ((N, None, Turn.DOUBLE), None, None),  # イベントの絵が無いと決められない
    ],
)
def test_blank_tunnel_box(
    slots: tuple[Turn | None, ...], event: str | None, expected: str | None
) -> None:
    card = _identify(slots, _event_side(event))

    assert (None if card is None else card.id) == expected


def test_recorded_blank_tunnel_box() -> None:
    track = read_turn_track(_load("g10_blank_tunnel_box"))

    assert track is not None
    assert (track.card.id, track.current) == ("angry_marshal", 0)
