"""車両と中身の読み取り。期待値は記録画面を目で見て付けた(読み取り結果から作っていない)。無ければ飛ばす。"""

from pathlib import Path

import cv2
import numpy as np
import pytest
from numpy.typing import NDArray

from bglm.plugins.coltexpress.vision.tokens import (
    Board,
    Floor,
    read_board,
    read_car,
    read_frame_cars,
)
from bglm.plugins.coltexpress.vision.train_view import find_train

RAW = Path("datasets/raw/coltexpress/feasibility")
CARS = 5  # 4 人戦
pytestmark = pytest.mark.skipif(not RAW.exists(), reason="記録画面が無い")


def load(name: str) -> NDArray[np.uint8]:
    path = RAW / f"{name}.png"
    if not path.exists():
        pytest.skip(f"記録画面が無い: {name}")
    image = cv2.imread(str(path))
    assert image is not None
    return image.astype(np.uint8)


def test_rear_end_numbers_cars_from_zero() -> None:
    cars = read_frame_cars(load("c0_015_drag_rear"), CARS)

    assert sorted(cars) == [0, 1]
    assert cars[0].floor == Floor(gems=1, purses=4, strongbox=False)
    assert cars[0].bandits == (("belle", False), ("ghost", False))
    assert cars[1].floor == Floor(gems=1, purses=3, strongbox=False)
    assert cars[1].bandits == (("cheyenne", False), ("django", False))


def test_locomotive_end_reads_marshal_and_strongbox() -> None:
    cars = read_frame_cars(load("c0_013_drag_front"), CARS)

    assert sorted(cars) == [3, 4]
    assert cars[3].floor == Floor(gems=3, purses=0, strongbox=False)
    assert cars[3].bandits == ()
    assert cars[4].floor == Floor(gems=0, purses=0, strongbox=True)
    assert cars[4].marshal


def test_another_game_reads_the_other_characters() -> None:
    cars = read_frame_cars(load("p0_113_planning"), CARS)

    assert cars[0].bandits == (("cheyenne", False), ("tuco", False))
    assert cars[1].bandits == (("django", False), ("doc", False))


def test_view_without_an_end_has_no_numbers() -> None:
    train = find_train(load("c0_012_myturn"), CARS)

    assert train is not None
    assert [car.index for car in train.cars] == [None, None, None]


@pytest.mark.parametrize("name", ["p0_127_exec_card", "p0_144_roof_move", "p0_030_4"])
def test_other_views_are_not_read(name: str) -> None:
    assert read_frame_cars(load(name), CARS) == {}


def test_board_needs_every_car() -> None:
    frames = [load("c0_015_drag_rear"), load("c0_013_drag_front")]

    result = read_board(frames, CARS, ["ghost", "cheyenne", "belle", "django"])

    assert result == "映っていない車両: [2]"


def test_board_from_both_ends_and_the_middle() -> None:
    frames = [load(n) for n in ("c0_015_drag_rear", "c0_012_myturn", "c0_013_drag_front")]

    result = read_board(frames, CARS, ["ghost", "cheyenne", "belle", "django"])

    assert result == Board(
        floor=(
            Floor(1, 4, False),
            Floor(1, 3, False),
            Floor(0, 3, False),
            Floor(3, 0, False),
            Floor(0, 0, True),
        ),
        bandits={
            "ghost": (0, False),
            "belle": (0, False),
            "cheyenne": (1, False),
            "django": (1, False),
        },
        marshal=4,
    )


def test_a_zoomed_out_view_is_read_at_the_normal_scale() -> None:
    # 保安官の移動を選ぶ画面は引いた視点になる(車両の間隔が 406 画素)
    image = load("c4_zoomout_marshal")
    train = find_train(image, CARS)
    cars = read_frame_cars(image, CARS)

    assert train is not None and train.zoom < 1
    assert sorted(cars) == [2, 3, 4]
    assert cars[2].bandits == (("belle", True), ("ghost", False))
    assert cars[3].marshal and cars[3].floor == Floor(gems=0, purses=3, strongbox=False)
    assert cars[4].bandits == (("doc", True),)
    assert cars[4].floor == Floor(gems=0, purses=0, strongbox=True)


def test_one_stray_thin_band_does_not_make_a_zoomed_in_view_zoomed_out() -> None:
    # 寄った画面(帯 643 が 4 本)に、324 の帯が 1 行だけある(実機 20261212)。倍率は多い方で決める
    train = find_train(load("c5_zoomed_with_stray_band"), CARS)

    assert train is not None and train.zoom == pytest.approx(1.476)


def test_a_cut_roof_band_does_not_make_a_normal_view_zoomed_out() -> None:
    # 欠けた帯が引いた画面の幅と合い、人も床の物も「無い」と読んで追跡が止まった(実機 20261215)
    train = find_train(load("g13_cut_roof_band"), CARS)

    assert train is not None and train.zoom == 1.0
    contents = [read_car(train.view, car, train.dy) for car in train.cars if car.whole]
    assert [sorted(c.bandits) for c in contents] == [
        [],
        [("belle", True), ("django", False), ("tuco", False)],
        [("ghost", True)],
    ]
