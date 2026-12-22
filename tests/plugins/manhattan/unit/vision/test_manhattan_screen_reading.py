"""画面の種類、各自の盤の建物、目盛りの読み取り。期待値は画面の目視。

画面とテンプレートは Git 管理外なので、無ければ飛ばす。
"""

from pathlib import Path

import cv2
import numpy as np
import pytest
from numpy.typing import NDArray

from bglm.plugins.manhattan.vision import layout
from bglm.plugins.manhattan.vision.card_reading import load_templates
from bglm.plugins.manhattan.vision.log_reading import read_log
from bglm.plugins.manhattan.vision.player_board import SlotReading, read_buildings
from bglm.plugins.manhattan.vision.screens import Screen, classify
from bglm.plugins.manhattan.vision.tracks import read_aircraft, read_disc_track
from bglm.plugins.manhattan.vision.view import locate_board
from bglm.plugins.manhattan.vision.workers_reading import Token

ROOT = Path(__file__).resolve().parents[5]
SCREENS = ROOT / "datasets" / "raw" / "manhattan" / "feasibility"
ASSETS = ROOT / "assets" / "manhattan"
EMPTY = SlotReading(None)


def load(name: str) -> NDArray[np.uint8]:
    path = SCREENS / f"{name}.png"
    if not path.exists() or not (ASSETS / "screens").exists():
        pytest.skip(f"素材が無い(Git管理外): {name}")
    return np.asarray(cv2.imread(str(path)), dtype=np.uint8)


def anchor() -> NDArray[np.uint8]:
    return np.asarray(cv2.imread(str(ASSETS / "anchor_factories.png")), dtype=np.uint8)


def shift_of(image: NDArray[np.uint8]) -> tuple[int, int]:
    shift = locate_board(image, anchor())
    assert shift is not None
    return shift


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("001_launch", Screen.MAIN_MENU),
        ("038_menu", Screen.MAIN_MENU),
        ("005_offline", Screen.OFFLINE_MENU),
        ("010_setup", Screen.SETUP),
        ("029_construction", Screen.CONSTRUCTION),
        ("030_selected", Screen.CONSTRUCTION),
        ("033_gear", Screen.GEAR_MENU),
        ("037_after_quit", Screen.QUIT_CONFIRM),
        ("016_log", Screen.LOG),
        ("011_start", Screen.BOARD),
        ("031_built", Screen.BOARD),
        ("032_on_building", Screen.BOARD_AWAY),
        ("035_on_building", Screen.BOARD_AWAY),
        ("002_rulebook", Screen.UNKNOWN),
        ("004_options", Screen.UNKNOWN),
    ],
)
def test_screen_kind(name: str, expected: Screen) -> None:
    image = load(name)
    marks = load_templates(ASSETS / "screens")
    assert classify(image, marks, anchor()) is expected


@pytest.mark.parametrize(
    ("name", "slots", "first"),
    [
        ("011_start", layout.OPPONENT_SLOT_CENTERS, EMPTY),
        (
            "039_continue",
            layout.OPPONENT_SLOT_CENTERS,
            SlotReading("university_engineer", Token.GREEN),
        ),
        ("031_built", layout.OWN_SLOT_CENTERS, SlotReading("mine_1")),
    ],
)
def test_player_board(name: str, slots: tuple, first: SlotReading) -> None:
    image = load(name)
    templates = load_templates(ASSETS / "cards")
    found = read_buildings(image, slots, shift_of(image), templates)
    # 自分の盤の下の段は、この視点では画面の外
    rest = [EMPTY] * 9 if slots == layout.OPPONENT_SLOT_CENTERS else [EMPTY] * 4 + [None] * 5
    assert list(found) == [first, *rest]


def test_board_off_screen_is_not_empty() -> None:
    image = load("036_before_quit")
    found = read_buildings(
        image, layout.OWN_SLOT_CENTERS, shift_of(image), load_templates(ASSETS / "cards")
    )
    assert list(found) == [None] * 10


@pytest.mark.parametrize("name", ["011_start", "024_placed3", "026_after_ai", "039_continue"])
def test_tracks_at_start_values(name: str) -> None:
    image = load(name)
    shift = shift_of(image)
    zero = {Token.BLUE: 0, Token.GREEN: 0}
    for track in (layout.PLUTONIUM_TRACK, layout.URANIUM_TRACK, layout.SPY_TRACK):
        assert read_disc_track(image, track, shift) == zero


def test_aircraft() -> None:
    markers_dir = ASSETS / "markers"
    image = load("031_built")
    markers = load_templates(markers_dir)
    shift = shift_of(image)
    assert read_aircraft(image, Token.BLUE, shift, markers) == (1, 1)
    assert read_aircraft(image, Token.GREEN, shift, markers) == (1, 1)


def test_aircraft_elsewhere_on_the_track() -> None:
    """1 以外の値は未観測。駒の絵を動かした合成画像で、位置の計算だけを確かめる。"""
    image = load("011_start").copy()
    markers = load_templates(ASSETS / "markers")
    zero, fighter_y, _ = layout.OPPONENT_AIRCRAFT
    template = markers["green_fighter"]
    h, w = template.shape[:2]
    old = round(zero + layout.AIRCRAFT_STEP)
    new = round(zero + 4 * layout.AIRCRAFT_STEP)
    top = fighter_y - h // 2
    image[top : top + h, old - w // 2 : old + w // 2] = 0
    image[top : top + h, new - w // 2 : new + w // 2] = template
    assert read_aircraft(image, Token.GREEN, (0, 0), markers) == (4, 1)


def test_disc_elsewhere_on_the_track() -> None:
    """0 以外の値は未観測。丸を描いた合成画像で、位置の計算だけを確かめる。"""
    image = np.zeros((1080, 2432, 3), dtype=np.uint8)
    (x0, _, x1, _), zero, step, _ = layout.URANIUM_TRACK
    x = (x0 + x1) // 2
    cv2.circle(image, (x, round(zero - 3 * step)), 19, (60, 160, 70), -1)  # 緑
    cv2.circle(image, (x, round(zero - 5 * step)), 19, (170, 120, 60), -1)  # 青
    assert read_disc_track(image, layout.URANIUM_TRACK, (0, 0)) == {Token.BLUE: 5, Token.GREEN: 3}


def test_unreadable_track_is_none() -> None:
    image = np.zeros((1080, 2432, 3), dtype=np.uint8)
    found = read_disc_track(image, layout.SPY_TRACK, (0, 0))
    assert found == {Token.BLUE: None, Token.GREEN: None}


def test_log() -> None:
    assert read_log(load("016_log")) == [
        "The game begins.",
        "- Round 1 -",
        "P2 gets $2 bonus.",
        "P1 claims Mine and earns 3 Yellowcake. All opponents earn 1 Yellowcake.",
        "P1 undoes last move.",
    ]
