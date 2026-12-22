"""記録した実画面での読み取り。画面とテンプレートは Git 管理外なので、無ければ飛ばす。

期待値は、実機で操作した記録(置いたマス、ログの文章)と画面の目視から手で作った。
"""

from pathlib import Path

import cv2
import numpy as np
import pytest
from numpy.typing import NDArray

from bglm.plugins.manhattan.logic.models import Space
from bglm.plugins.manhattan.vision.view import locate_board
from bglm.plugins.manhattan.vision.workers_reading import Token, read_construction, read_slots

ROOT = Path(__file__).resolve().parents[5]
SCREENS = ROOT / "datasets" / "raw" / "manhattan" / "feasibility"
ANCHOR = ROOT / "assets" / "manhattan" / "anchor_factories.png"


def load(path: Path) -> NDArray[np.uint8]:
    if not path.exists():
        pytest.skip(f"素材が無い(Git管理外): {path.name}")
    return np.asarray(cv2.imread(str(path)), dtype=np.uint8)


# (画面, 視点のずれ, マスの労働者, 建設にいる色)
BOARDS = [
    ("011_start", (0, 0), {}, set()),
    ("024_placed3", (0, -172), {Space.MINE_SHARED: Token.BLUE}, set()),
    (
        "028_after_ai2",
        (0, -172),
        {Space.UNIVERSITY_PAY: Token.GREEN},
        {Token.GREEN},
    ),
    (
        "036_before_quit",
        (0, 0),
        {Space.UNIVERSITY_SCIENTIST: Token.GREEN, Space.UNIVERSITY_PAY: Token.GREEN},
        {Token.BLUE, Token.GREEN},
    ),
]


@pytest.mark.parametrize(("name", "shift", "slots", "construction"), BOARDS)
def test_board(
    name: str, shift: tuple[int, int], slots: dict[Space, Token], construction: set[Token]
) -> None:
    image = load(SCREENS / f"{name}.png")
    found = locate_board(image, load(ANCHOR))
    assert found is not None
    assert abs(found[0] - shift[0]) <= 2 and abs(found[1] - shift[1]) <= 2
    assert read_slots(image, found) == slots
    assert read_construction(image, found) == construction


@pytest.mark.parametrize("name", ["001_launch", "016_log", "037_after_quit"])
def test_other_screens_are_not_read_as_board(name: str) -> None:
    assert locate_board(load(SCREENS / f"{name}.png"), load(ANCHOR)) is None
