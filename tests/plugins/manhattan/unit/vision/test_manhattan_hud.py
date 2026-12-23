"""得点札の読み取り。期待値は画面の目視(ログの支払いとも合う)。素材が無ければ飛ばす。"""

from pathlib import Path

import cv2
import numpy as np
import pytest

from bglm.plugins.manhattan.vision.hud import Hud, PlayerHud, parse_number, read_hud

ROOT = Path(__file__).resolve().parents[5]
SCREENS = ROOT / "datasets" / "raw" / "manhattan" / "feasibility"
COIN = ROOT / "assets" / "manhattan" / "coin.png"

# (画面, 自分の所持金とイエローケーキ, 相手, 手番)
CASES = [
    ("011_start", (10, 0), (12, 0), 0),
    ("024_placed3", (10, 3), (12, 1), 0),
    ("025_endturn", (10, 3), (9, 1), 1),  # 相手が $3 の大学を使っている途中
    ("031_built", (5, 3), (7, 1), 0),
    ("035_on_building", (5, 4), (7, 1), 0),
]


@pytest.mark.parametrize(("name", "mine", "theirs", "current"), CASES)
def test_hud(name: str, mine: tuple[int, int], theirs: tuple[int, int], current: int) -> None:
    path = SCREENS / f"{name}.png"
    if not path.exists() or not COIN.exists():
        pytest.skip(f"素材が無い(Git管理外): {name}")
    image = np.asarray(cv2.imread(str(path)), dtype=np.uint8)
    coin = np.asarray(cv2.imread(str(COIN)), dtype=np.uint8)
    assert read_hud(image, coin) == Hud(
        (PlayerHud(*mine, score=0), PlayerHud(*theirs, score=0)), current
    )


def test_unreadable_number_is_none() -> None:
    assert parse_number("。") == 0 and parse_number("?") is None and parse_number("") is None
