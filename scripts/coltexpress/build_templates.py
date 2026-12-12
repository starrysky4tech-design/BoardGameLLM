"""記録画面(datasets/raw/coltexpress/feasibility)から、認識のテンプレートを切り出す。

使い方: uv run python -m scripts.coltexpress.build_templates
出力は src/bglm/plugins/coltexpress/data/templates/<group>/<name>.png(グレースケール。見出しの文字とイベントの絵は 2 値)。
"""

from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.plugins.coltexpress.vision import layout
from bglm.plugins.coltexpress.vision.hud import (
    BULLET_DIGIT_HEIGHT,
    LOOT_DIGIT_HEIGHT,
    MONEY_DIGIT_HEIGHT,
    arrow_shape,
    glyphs,
    start_markers,
)
from bglm.plugins.coltexpress.vision.prompts import frame_boxes, normalized
from bglm.plugins.coltexpress.vision.templates import TEMPLATE_ROOT, black_mask, white_mask
from bglm.toolkit.images import Box, crop, gray, load_image

SOURCE = Path("datasets/raw/coltexpress/feasibility")

# p0_149 の手札の、山ごとの右の角の絵の中心
HAND_X = {"move": 1130, "floor": 1238, "rob": 1347, "fire": 1453, "punch": 1562, "marshal": 1671}

# (group, name, 元の画面, 領域)
SPECS: list[tuple[str, str, str, Box]] = [
    # 盤の盗賊と保安官(頭と胸)。左右の反転は読むときに作る
    ("bandits", "ghost", "c0_012_myturn", (736, 612, 764, 662)),
    ("bandits", "belle", "c0_012_myturn", (826, 609, 856, 665)),
    ("bandits", "django", "c0_012_myturn", (1240, 592, 1274, 646)),
    ("bandits", "cheyenne", "c0_012_myturn", (1344, 603, 1370, 652)),
    ("bandits", "doc", "p0_023", (727, 604, 757, 648)),
    ("bandits", "tuco", "p0_023", (1336, 596, 1366, 645)),
    ("bandits", "marshal", "c0_013_drag_front", (1240, 598, 1270, 650)),
    # 屋根の上の姿勢(シャイアン、トゥーコは見本が無い)。c4_level_* は倍率をそろえた画像(`Train.view`)
    ("bandits", "belle-roof", "c1_009_fire_choice", (742, 642, 766, 698)),
    ("bandits", "django-roof", "c1_009_fire_choice", (1260, 616, 1292, 676)),
    ("bandits", "ghost-roof", "c1_009_fire_choice", (1758, 646, 1786, 698)),
    ("bandits", "doc-roof", "c4_level_marshal", (1976, 362, 2012, 420)),
    # 床の略奪品。purses は 2 個以上の束、purse は 1 個の袋
    ("floor", "gem", "c0_012_myturn", (622, 755, 672, 795)),
    ("floor", "gems", "c0_013_drag_front", (738, 734, 816, 768)),
    ("floor", "purses", "c0_012_myturn", (752, 740, 808, 766)),
    ("floor", "purse", "p0_119_middle", (1290, 745, 1345, 792)),
    ("floor", "purses-two", "c1_007_marshal_choice", (464, 750, 500, 768)),
    ("floor", "strongbox", "c0_013_drag_front", (1222, 762, 1288, 796)),
    # 床の数(白字に茶の縁)。5 以上は見本が無い
    ("floor_digits", "2", "c1_007_marshal_choice", (451, 768, 483, 806)),
    ("floor_digits", "3", "c0_012_myturn", (1303, 768, 1333, 806)),
    ("floor_digits", "4", "c0_012_myturn", (755, 768, 789, 806)),
    ("screens", "error", "p0_104_trophy", layout.ERROR_BOX),
    ("screens", "winner", "p0_172_end", layout.WINNER_BOX),
    ("screens", "title_menu", "p0_001", layout.TITLE_BOX),
    ("screens", "title_classic", "p0_002", layout.TITLE_BOX),
    ("screens", "title_create", "p0_003", layout.TITLE_BOX),
    ("screens", "title_select", "p0_006", layout.TITLE_BOX),
    ("screens", "title_pause", "p0_035", layout.TITLE_BOX),
    ("screens", "title_result", "p0_173_end_list", layout.TITLE_BOX),
    ("screens", "card_word", "p0_111_round1", layout.CARD_WORD_BOX),
    ("screens", "card_planning", "p0_111_round1", layout.CARD_PHASE_BOX),
    ("screens", "card_execution", "p0_127_exec_card", layout.CARD_PHASE_BOX),
    ("screens", "pause_button", "p0_147_r3_plan", layout.PAUSE_BOX),
    # ターンの枠(<種類>-<大きさ>)。大きい枠は今のターン
    ("turns", "normal-large", "p0_113_planning", (407, 956, 477, 1056)),
    ("turns", "normal-small", "p0_113_planning", (492, 966, 547, 1046)),
    ("turns", "tunnel-large", "p0_123_tunnel_turn", (545, 956, 616, 1056)),
    ("turns", "tunnel-small", "p0_113_planning", (560, 966, 616, 1046)),
    ("turns", "reverse-large", "p0_126_reverse_turn", (613, 956, 684, 1056)),
    ("turns", "reverse-small", "p0_113_planning", (629, 966, 684, 1046)),
    ("turns", "double-large", "p0_137_r2_accel", (445, 956, 516, 1056)),
    ("turns", "double-small", "p0_136_r2_plan", (461, 966, 515, 1046)),
    ("banner_round", "1", "p0_113_planning", layout.BANNER_ROUND_BOX),
    ("banner_round", "2", "p0_136_r2_plan", layout.BANNER_ROUND_BOX),
    ("banner_round", "3", "p0_147_r3_plan", layout.BANNER_ROUND_BOX),
    ("banner_round", "4", "p0_160_r4_plan", layout.BANNER_ROUND_BOX),
    ("banner_round", "5", "p0_167_r5_t3", layout.BANNER_ROUND_BOX),
    ("banner_phase", "planning", "p0_113_planning", layout.BANNER_PHASE_BOX),
    ("banner_phase", "execution", "p0_128_exec1", layout.BANNER_PHASE_BOX),
    # 手札の角の絵と、2 枚目の飛び出し(山札を引き切った画面)
    *[("hand", name, "p0_149_draw2", (x - 17, 899, x + 17, 933)) for name, x in HAND_X.items()],
    *[
        ("hand_behind", name, "p0_149_draw2", (x - 17, 867, x + 17, 884))
        for name, x in HAND_X.items()
        if name in ("move", "floor", "rob", "fire")
    ],
]

# イベントの絵。領域の中の純黒の部分を、外接する矩形に詰めて保存する
EVENT_SPECS: list[tuple[str, str, Box]] = [
    ("angry_marshal", "p0_113_planning", (692, 950, 850, 1064)),
    ("braking", "p0_013", (692, 950, 850, 1064)),
    ("rebellion", "p0_147_r3_plan", (762, 950, 920, 1064)),
    ("take_it_all", "p0_160_r4_plan", (692, 950, 850, 1064)),
    ("hostage", "p0_167_r5_t3", (692, 950, 880, 1064)),
    ("swivel_arm", "c2_r2_swivel", (692, 950, 850, 1064)),
    ("pickpocketing", "c3_r5_pickpocket", (692, 950, 850, 1064)),
]


# 選択の印。(名前, 元の画面, 印の中の 1 点)。枠の検出は認識と同じ処理を使う
MARKER_SPECS: list[tuple[str, str, tuple[int, int]]] = [
    ("left", "p0_143_punch_step3", (978, 518)),
    ("right", "p0_143_punch_step3", (1516, 518)),
    ("up", "p0_130_exec2", (1248, 570)),
    ("down", "p0_165_r4_choice2", (1248, 570)),
    ("punch", "p0_141_r2_exec1", (1226, 492)),
    ("shoot", "p0_128_exec1", (860, 540)),
    ("purse", "p0_142_punch_step2", (1368, 508)),
    ("jewel", "c1_004_rob_choice", (1117, 553)),
    ("back", "p0_144_roof_move", (744, 603)),
    ("forward", "p0_144_roof_move", (1164, 603)),
]


# 上部の表示。(group, name, 元の画面, 領域)。「x」と「$」は白い部分だけを使う
HUD_SPECS: list[tuple[str, str, str, Box]] = [
    ("portraits", "tuco", "p0_126_reverse_turn", (718, 96, 762, 148)),
    ("portraits", "doc", "p0_126_reverse_turn", (996, 96, 1040, 148)),
    ("portraits", "cheyenne", "p0_126_reverse_turn", (1274, 96, 1318, 148)),
    ("portraits", "django", "p0_113_planning", (1553, 96, 1597, 148)),
    ("portraits", "belle", "p0_013", (1274, 96, 1318, 148)),
    ("portraits", "ghost", "c0_012_myturn", (718, 96, 762, 148)),
    ("loot_icons", "purse-large", "p0_113_planning", (996, 240, 1028, 294)),
    ("loot_icons", "purse-small", "p0_113_planning", (719, 217, 749, 268)),
    ("loot_icons", "gem-small", "p0_129_after_shot", (1038, 226, 1060, 254)),
    ("signs", "times", "p0_113_planning", (1093, 91, 1115, 116)),
    ("signs", "dollar", "p0_126_reverse_turn", (1598, 190, 1624, 229)),
]

# 数字の見本。(名前, 元の画面, 領域, 字の高さの範囲, 領域内の左から何番目)
DIGIT_SPECS: list[tuple[str, str, Box, tuple[int, int]]] = [
    ("6-bullet", "p0_113_planning", (1118, 85, 1160, 125), BULLET_DIGIT_HEIGHT),
    ("5-bullet", "p0_167_r5_t3", (830, 75, 865, 110), BULLET_DIGIT_HEIGHT),
    ("4-bullet", "p0_167_r5_t3", (1672, 88, 1710, 125), BULLET_DIGIT_HEIGHT),
    ("1-loot", "p0_113_planning", (1022, 256, 1062, 302), LOOT_DIGIT_HEIGHT),
    ("2-loot", "p0_136_r2_plan", (978, 230, 1010, 268), LOOT_DIGIT_HEIGHT),
    ("3-loot", "p0_149_draw2", (978, 230, 1010, 268), LOOT_DIGIT_HEIGHT),
    ("4-loot", "p0_156_r3_choice2", (978, 230, 1010, 268), LOOT_DIGIT_HEIGHT),
    ("5-loot", "p0_158_r3_rob", (978, 230, 1010, 268), LOOT_DIGIT_HEIGHT),
    ("6-loot", "p0_164_r4_choice", (978, 230, 1010, 268), LOOT_DIGIT_HEIGHT),
    ("7-loot", "p0_167_r5_t3", (978, 230, 1010, 268), LOOT_DIGIT_HEIGHT),
    ("2-money", "p0_126_reverse_turn", (1526, 193, 1550, 226), MONEY_DIGIT_HEIGHT),
    ("5-money", "p0_126_reverse_turn", (1548, 193, 1571, 226), MONEY_DIGIT_HEIGHT),
    ("0-money", "p0_156_r3_choice2", (1548, 193, 1576, 226), MONEY_DIGIT_HEIGHT),
]


# 実行中のカードの角の絵(種類-左右)。自分(ジャンゴ)のカードから切る
ACTIVE_ICON_SOURCES = {
    "move": "p0_144_roof_move",
    "floor": "p0_130_exec2",
    "rob": "p0_158_r3_rob",
    "fire": "p0_128_exec1",
    "punch": "p0_141_r2_exec1",
    "marshal": "p0_132_exec3",
}


def _source(name: str) -> tuple[NDArray[np.uint8], int]:
    image = load_image(SOURCE / f"{name}.png")
    if image is None:
        raise SystemExit(f"元の画面が無い: {name}")
    offset = layout.content_offset(image)
    if offset is None:
        raise SystemExit(f"描画領域の位置が分からない: {name}")
    return image, offset


def _save(group: str, name: str, template: NDArray[np.uint8]) -> None:
    out = TEMPLATE_ROOT / group
    out.mkdir(parents=True, exist_ok=True)
    ok, data = cv2.imencode(".png", template)
    if not ok:
        raise SystemExit(f"書き出せない: {group}/{name}")
    (out / f"{name}.png").write_bytes(data.tobytes())


def main() -> None:
    for group, name, source, box in SPECS:
        image, offset = _source(source)
        part = crop(image, layout.shifted(box, offset))
        _save(group, name, white_mask(part) if group.startswith("banner_") else gray(part))
    for name, source, box in EVENT_SPECS:
        image, offset = _source(source)
        mask = black_mask(crop(image, layout.shifted(box, offset)))
        ys, xs = np.nonzero(mask)
        _save("events", name, mask[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1])
    for name, source, (x, y) in MARKER_SPECS:
        image, offset = _source(source)
        hits = [
            box
            for box in frame_boxes(image, offset)
            if box[0] <= x + offset < box[2] and box[1] <= y < box[3]
        ]
        if len(hits) != 1:
            raise SystemExit(f"印が 1 つに定まらない: {name}({len(hits)} 件)")
        _save("markers", name, normalized(image, hits[0]))
    for group, name, source, box in HUD_SPECS:
        image, offset = _source(source)
        part = crop(image, layout.shifted(box, offset))
        _save(group, name, white_mask(part) if group == "signs" else gray(part))
    for name, source, box, heights in DIGIT_SPECS:
        image, offset = _source(source)
        found = glyphs(image, layout.shifted(box, offset), heights)
        if len(found) != 1:
            raise SystemExit(f"数字が 1 つに定まらない: {name}({len(found)} 件)")
        _save("digits", name, found[0])
    for name, source in (("right", "p0_113_planning"), ("left", "p0_126_reverse_turn")):
        image, offset = _source(source)
        (box,) = start_markers(image, offset)
        _save("start", name, arrow_shape(image, box))
    for kind, source in ACTIVE_ICON_SOURCES.items():
        image, offset = _source(source)
        for side, box in (("left", layout.ACTIVE_ICON_LEFT), ("right", layout.ACTIVE_ICON_RIGHT)):
            _save("active_icons", f"{kind}-{side}", gray(crop(image, layout.shifted(box, offset))))
    total = len(SPECS) + len(EVENT_SPECS) + len(MARKER_SPECS) + len(HUD_SPECS) + len(DIGIT_SPECS)
    total += 2 * len(ACTIVE_ICON_SOURCES)
    print(f"{total} 件")


if __name__ == "__main__":
    main()
