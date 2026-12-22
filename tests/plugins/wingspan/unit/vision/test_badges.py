"""札の右下のバッジ(蓄えた餌、差し込んだ札)のテスト。実画面の正解は、画像を目視した値。

注意: しきい値は同じ保存画面群で測った(学習データ内の確認)。バッジが両方ある札や 2 桁の数は、まだ画面が無い。
"""

from pathlib import Path

import cv2
import numpy as np
import pytest

from bglm.plugins.wingspan.logic.models import Habitat
from bglm.plugins.wingspan.vision.badges import Badge, BadgeKind, read_badge

F, G, W = Habitat.FOREST, Habitat.GRASSLAND, Habitat.WETLAND
DATA = Path("datasets/raw/wingspan/feasibility")
needs_real = pytest.mark.skipif(not (DATA / "274.png").exists(), reason="実画面が無い(Git 管理外)")


def test_blank_card_has_no_badge() -> None:
    assert read_badge(np.full((1080, 2432, 3), 200, dtype=np.uint8), F, 0) is None


@needs_real
@pytest.mark.parametrize(
    ("name", "habitat", "column", "expected"),
    [
        # 164a(森林): ムナジロゴジュウカラ、ヒガシハイエボシガラ、ドングリキツツキ、ノドジロハリオアマツバメ
        ("164a", F, 0, Badge(BadgeKind.CACHED, 3)),
        ("164a", F, 1, Badge(BadgeKind.CACHED, 3)),
        ("164a", F, 2, Badge(BadgeKind.CACHED, 1)),
        ("164a", F, 3, Badge(BadgeKind.TUCKED, 1)),
        ("131_mat", F, 0, Badge(BadgeKind.CACHED, 1)),
        ("131_mat", F, 1, Badge(BadgeKind.CACHED, 1)),
        ("253_t5", F, 0, Badge(BadgeKind.CACHED, 2)),  # 相手の盤
        # バッジの無い札(鳥の絵の暗い画素を桁と取り違えない)
        ("274", F, 0, None),
        ("274", W, 0, None),
        ("297_hand6", F, 0, None),
        ("131_mat", G, 0, None),
        ("164a", G, 0, None),
    ],
)
def test_real_screens_badges(
    name: str, habitat: Habitat, column: int, expected: Badge | None
) -> None:
    image = cv2.imread(str(DATA / f"{name}.png"))
    assert read_badge(image, habitat, column) == expected


@needs_real
def test_cached_rodent_badge_is_a_dark_gray_icon() -> None:
    # 474: アカケアシノスリの右下に、ネズミを 1 個蓄えた印(ネズミの絵は色の無い暗い灰色)。色の絵と取り違えて停止した(実機 2026-12-22)
    image = cv2.imread(str(DATA / "474_cached_mouse_grassland.png"))
    assert read_badge(image, G, 0) == Badge(BadgeKind.CACHED, 1)
    assert read_badge(image, G, 1) is None  # 隣の札にバッジは無い


@needs_real
def test_tucked_badge_with_a_little_bird_color_at_its_edge() -> None:
    # 477: アメリカワシミミズクに差し込んだ札 1 枚。アイコンの縁に鳥の絵の色が入り(色 0.051)、停止した(実機 2026-12-22)
    image = cv2.imread(str(DATA / "477_tucked_owl_forest.png"))
    assert read_badge(image, Habitat.FOREST, 0) == Badge(BadgeKind.TUCKED, 1)


@needs_real
def test_cached_badge_count_is_read_from_a_second_shape_of_one() -> None:
    # 蓄えた餌のバッジの「1」は、差し込みのバッジの「1」と形が違い、類似度 0.52 で読めずに停止した(実機 2026-12-21)。
    # 画面(463): 森の 4 羽目(ドングリキツツキ)の右下に、種を蓄えた印「1」。3 羽目は差し込み 2
    image = cv2.imread(str(DATA / "463_cached1_forest4.png"))
    assert read_badge(image, F, 3) == Badge(BadgeKind.CACHED, 1)
    assert read_badge(image, F, 2) == Badge(BadgeKind.TUCKED, 2)
