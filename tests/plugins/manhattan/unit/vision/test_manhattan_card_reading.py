"""カードの読み取り。期待値は画面の目視。画面とテンプレートは Git 管理外なので、無ければ飛ばす。"""

from pathlib import Path

import cv2
import numpy as np
import pytest
from numpy.typing import NDArray

from bglm.plugins.manhattan.logic.cards import bomb_cards, building_cards
from bglm.plugins.manhattan.vision import layout
from bglm.plugins.manhattan.vision.card_reading import load_templates, read_card
from bglm.plugins.manhattan.vision.view import locate_board

ROOT = Path(__file__).resolve().parents[5]
SCREENS = ROOT / "datasets" / "raw" / "manhattan" / "feasibility"
ASSETS = ROOT / "assets" / "manhattan"

F, B = "factory_fighter", "factory_bomber"
FA, FB, EN = "factory_aircraft_2", "factory_bomber_3", "enrichment_1"
UE, US, M1, M2 = "university_engineer", "university_scientist", "mine_1", "mine_2"

# テンプレートを切り出していない画面(011 と 036 以外)を主にする
MARKETS = [
    ("024_placed3", [UE, M2, F, M1, B, US, FA]),
    ("028_after_ai2", [M2, F, M1, B, US, FA, FB]),
    ("031_built", [M2, F, B, US, FA, FB, EN]),
    ("039_continue", [M2, F, B, US, FA, FB, EN]),
]


def load(name: str) -> tuple[NDArray[np.uint8], tuple[int, int]]:
    path = SCREENS / f"{name}.png"
    if not path.exists() or not (ASSETS / "cards").exists():
        pytest.skip(f"素材が無い(Git管理外): {name}")
    image = np.asarray(cv2.imread(str(path)), dtype=np.uint8)
    anchor = np.asarray(cv2.imread(str(ASSETS / "anchor_factories.png")), dtype=np.uint8)
    shift = locate_board(image, anchor)
    assert shift is not None
    return image, shift


@pytest.mark.parametrize(("name", "expected"), MARKETS)
def test_market(name: str, expected: list[str]) -> None:
    image, shift = load(name)
    templates = load_templates(ASSETS / "cards")
    assert [read_card(image, at, shift, templates) for at in layout.MARKET] == expected


def test_offered_bombs() -> None:
    image, shift = load("039_continue")
    templates = load_templates(ASSETS / "bombs")
    found = [read_card(image, at, shift, templates) for at in layout.OFFERED]
    assert found == ["compensator", "split_pea", "dear_john"]


def test_every_template_has_a_definition() -> None:
    if not (ASSETS / "cards").exists():
        pytest.skip("素材が無い(Git管理外)")
    assert set(load_templates(ASSETS / "cards")) == set(building_cards())
    assert set(load_templates(ASSETS / "bombs")) == set(bomb_cards())
