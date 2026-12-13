"""倍率は屋根の帯の幅で決める。画面の端で切れた帯は、幅が偶然に決まるので根拠にしない。"""

import numpy as np
from numpy.typing import NDArray

from bglm.plugins.coltexpress.vision import layout, train_view


def _grey(left: int, width: int) -> NDArray[np.bool_]:
    mask = np.zeros((layout.SCREEN_SIZE[1], layout.SCREEN_SIZE[0]), bool)
    mask[540:560, left : left + width] = True
    return mask


def test_a_whole_narrow_band_means_zoomed_out() -> None:
    assert train_view._zoom(_grey(900, train_view.ZOOM_OUT_ONLY_FLAT)) == train_view.ZOOM_OUT


def test_a_band_cut_off_at_the_left_edge_is_ignored() -> None:
    edge = train_view.CONTENT[0]
    assert train_view._zoom(_grey(edge, train_view.ZOOM_OUT_ONLY_FLAT)) == 1.0


def test_a_band_cut_off_at_the_right_edge_is_ignored() -> None:
    left = train_view.CONTENT[1] - train_view.ZOOM_OUT_ONLY_FLAT
    assert train_view._zoom(_grey(left, train_view.ZOOM_OUT_ONLY_FLAT)) == 1.0
