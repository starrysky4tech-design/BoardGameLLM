"""床の宝石 2 個(重なりの上に数字が載る)を読むこと。"""

from pathlib import Path

import pytest

from bglm.plugins.coltexpress.vision.tokens import Floor, read_row
from bglm.toolkit.images import load_image

RECORDED = Path("datasets/raw/coltexpress/feasibility/g11_two_gems.png")


def test_two_gems_on_the_floor_are_counted() -> None:
    # 見本が無く「何も無い」と読み、配り直しの候補が全部外れた(実機 20261214)
    image = load_image(RECORDED)
    if image is None:
        pytest.skip("記録画面が無い(Git管理外)")

    floors = [contents.floor for _, _, contents in read_row(image, 5)]

    assert floors == [Floor(0, 2, False), Floor(0, 3, False), Floor(2, 0, False)]
