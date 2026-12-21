"""同じ桁の別の形のテンプレート(`<桁>_<番号>`)。実画面の値は、画像を目で見て確かめた。"""

from pathlib import Path

import cv2
import pytest

from bglm.plugins.wingspan.vision.counters import read_counters

IMAGE = Path("datasets/raw/wingspan/feasibility/501_counter_seven.png")


@pytest.mark.skipif(not IMAGE.exists(), reason="実画面が無い(Git 管理外)")
def test_real_counters_with_a_second_shape_of_seven() -> None:
    counters = read_counters(cv2.imread(str(IMAGE)))
    # 画面: キューブ 2、果実 7、魚 6、虫 7、ネズミ 3、種 1。返す並びは 虫、種、魚、果実、ネズミ
    assert (counters.cubes, counters.food) == (2, (7, 1, 6, 7, 3))


FIVE = Path("datasets/raw/wingspan/feasibility/462_cube5_shifted.png")


@pytest.mark.skipif(not FIVE.exists(), reason="実画面が無い(Git 管理外)")
def test_real_counters_with_a_second_shape_of_five() -> None:
    # ずれた画面(−43)のキューブ「5」は、最初の形では類似度 0.65 で読めず、停止した(実機 2026-12-21)。
    # 画面: キューブ 5、果実 0・魚 1・虫 3・ネズミ 0・種 0(返す並びは 虫、種、魚、果実、ネズミ)
    counters = read_counters(cv2.imread(str(FIVE)))
    assert (counters.cubes, counters.food) == (5, (3, 0, 1, 0, 0))
