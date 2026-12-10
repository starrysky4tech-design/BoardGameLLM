"""盤の右側を覆うパネル(ログ、任務の説明)があるときは、盤を読まない。"""

import numpy as np

from bglm.plugins.maquis.logic.board import default_board
from bglm.plugins.maquis.vision import layout
from bglm.plugins.maquis.vision.board_reading import read_board


def test_open_panel_makes_the_board_unreadable() -> None:
    image = np.zeros((1080, 2432, 3), dtype=np.uint8)
    x0, y0, x1, y1 = layout.PANEL_PROBE
    image[y0:y1, x0:x1] = layout.PANEL_COLOR
    got = read_board(image, default_board())
    assert got.reading is None and got.problems == ("panel_open",)
    assert not got.fatal  # パネルが閉じれば読める
