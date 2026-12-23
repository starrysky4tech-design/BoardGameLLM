"""手元の労働者の人数と、実機で後から見た画面(phase3)の読み取り。期待値は画面の目視。

画面とテンプレートは Git 管理外なので、無ければ飛ばす。
"""

from pathlib import Path

import cv2
import numpy as np
import pytest
from numpy.typing import NDArray

from bglm.plugins.manhattan.logic.models import Role
from bglm.plugins.manhattan.vision import layout
from bglm.plugins.manhattan.vision.card_reading import load_templates, read_card
from bglm.plugins.manhattan.vision.screens import Screen, classify
from bglm.plugins.manhattan.vision.supply import read_supply
from bglm.plugins.manhattan.vision.view import locate_board
from bglm.plugins.manhattan.vision.workers_reading import Token

ROOT = Path(__file__).resolve().parents[5]
SCREENS = ROOT / "datasets" / "raw" / "manhattan"
ASSETS = ROOT / "assets" / "manhattan"


def load(name: str) -> NDArray[np.uint8]:
    path = SCREENS / f"{name}.png"
    if not path.exists() or not (ASSETS / "tokens").exists():
        pytest.skip(f"素材が無い(Git管理外): {name}")
    return np.asarray(cv2.imread(str(path)), dtype=np.uint8)


def anchor() -> NDArray[np.uint8]:
    return np.asarray(cv2.imread(str(ASSETS / "anchor_factories.png")), dtype=np.uint8)


# (画面, 自分の(肉体労働者, 科学者, 技師), 相手の同じ並び)
SUPPLIES = [
    ("feasibility/011_start", (4, 0, 0), (4, 0, 0)),
    ("phase3/002_continue", (2, 0, 0), (0, 1, 2)),
    ("phase3/007_hired", (1, 0, 1), (0, 1, 2)),
    ("phase3/011_retrieved", (4, 0, 1), (0, 0, 1)),
    ("phase3/020_after_ai", (2, 0, 1), (4, 1, 2)),
    ("phase3/023_hired_scientist", (2, 1, 1), (4, 1, 2)),
]


@pytest.mark.parametrize(("name", "mine", "theirs"), SUPPLIES)
def test_supply(name: str, mine: tuple[int, ...], theirs: tuple[int, ...]) -> None:
    image = load(name)
    shift = locate_board(image, anchor())
    assert shift is not None
    templates = load_templates(ASSETS / "tokens")
    roles = (Role.LABORER, Role.SCIENTIST, Role.ENGINEER)
    for token, expected in ((Token.BLUE, mine), (Token.GREEN, theirs)):
        found = read_supply(image, token, shift, templates)
        assert tuple(found[r] for r in roles) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("phase3/004_hire_engineer", Screen.HIRE),
        ("phase3/022_hire_scientist", Screen.HIRE),
        ("phase3/008_after_end", Screen.BOMB_DESIGN),
        ("phase3/009_bomb_selected", Screen.BOMB_DESIGN),
        ("phase3/023_hired_scientist", Screen.BOARD),
    ],
)
def test_screen_kind(name: str, expected: Screen) -> None:
    image = load(name)
    assert classify(image, load_templates(ASSETS / "screens"), anchor()) is expected


def test_cards_seen_later() -> None:
    image = load("phase3/020_after_ai")
    shift = locate_board(image, anchor())
    assert shift is not None
    buildings = load_templates(ASSETS / "cards")
    assert read_card(image, layout.MARKET[6], shift, buildings) == "mine_3"
    bombs = load_templates(ASSETS / "bombs")
    found = [read_card(image, at, shift, bombs) for at in layout.OFFERED]
    assert found == ["big_enchilada", "tear_drop", "tomboy"]
