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
