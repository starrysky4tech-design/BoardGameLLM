"""寄った画面では、画面下の文字が床の略奪品に重なる。重なる車両の床は、読めないとする。"""

import numpy as np

from bglm.plugins.coltexpress.vision import layout, tokens
from bglm.plugins.coltexpress.vision.train_view import ZOOM, CarView, Train

BLANK = np.zeros((layout.SCREEN_SIZE[1], layout.SCREEN_SIZE[0], 3), np.uint8)


def _text(zoom: float) -> tuple[int, int, int, int]:
    return Train(0, (), BLANK, zoom).level_box(layout.BANNER_TEXT_BOX)


def _floor(anchor: int, zoom: float) -> tokens.Floor | None:
    car = CarView(anchor, locomotive=False, index=None, whole=True)
    return tokens.read_car(BLANK, car, 0, _text(zoom)).floor


def test_floor_under_the_text_is_unread_on_a_zoomed_view() -> None:
    assert _floor(431, ZOOM) is None


def test_floor_beside_the_text_is_read_on_a_zoomed_view() -> None:
    assert _floor(975, ZOOM) == tokens.Floor(0, 0, False)


def test_text_is_below_the_floor_on_a_normal_view() -> None:
    assert _text(1.0) == layout.BANNER_TEXT_BOX
    assert _floor(431, 1.0) == tokens.Floor(0, 0, False)
