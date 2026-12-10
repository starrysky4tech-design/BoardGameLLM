"""地点の在・不在の読み取りのテスト(基準画像から作った合成画面)。"""

import cv2
import numpy as np

from bglm.plugins.maquis.vision import layout, nodes

H = layout.NODE_REF_HALF
CX, CY = layout.NODE_CENTER["field_e"]


def screen_with(patch: np.ndarray) -> np.ndarray:
    image = np.zeros((1080, 2432, 3), dtype=np.uint8)
    image[CY - H : CY + H, CX - H : CX + H] = cv2.cvtColor(patch, cv2.COLOR_GRAY2BGR)
    return image


def reference() -> np.ndarray:
    return nodes._references()["field_e"][0].copy()


def test_empty_node_with_a_resource_icon_on_its_corner_is_empty() -> None:
    patch = reference()
    cv2.circle(patch, (2 * H - 14, 0), 13, 80, thickness=-1)  # 右上に重なるアイコン
    got = nodes.read_node(screen_with(patch), "field_e")
    assert got.score < nodes.EMPTY_MIN
    assert got.occupant is nodes.Occupant.EMPTY and got.problem is None


def test_change_in_the_lower_part_stays_ambiguous() -> None:
    patch = reference()
    cv2.circle(patch, (14, 2 * H - 14), 11, 120, thickness=-1)  # 下側が違うのは、別の状態
    got = nodes.read_node(screen_with(patch), "field_e")
    assert nodes.OCCUPIED_MAX <= got.score < nodes.EMPTY_MIN
    assert got.occupant is None and got.problem == "ambiguous:field_e"
