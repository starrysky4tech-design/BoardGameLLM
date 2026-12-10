"""認識のテンプレートと市民の参照データを、実機の取得画像から作り直す。

入力は `datasets/raw/kna/feasibility/`(Git 管理外)。切り出す範囲と市民の位置は、画像を目で見て決めた。

例: uv run python -m scripts.kna.build_templates
"""

import json
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.plugins.kna.logic.board import load_board
from bglm.plugins.kna.logic.models import CITIZEN_IDS, Cell
from bglm.plugins.kna.vision import appearance, layout
from bglm.plugins.kna.vision.screens import white_mask
from bglm.toolkit.images import Box, crop, load_image

RAW = Path("datasets/raw/kna/feasibility")
DATA = Path("src/bglm/plugins/kna/data")

# 名前: (元の画像, 切り出す範囲)
TEMPLATES: dict[str, tuple[str, Box]] = {
    "finish_turn": ("h_006", (1765, 962, 2000, 1004)),
    "end_turn": ("h_020", (1765, 962, 2000, 1004)),
    "opponent": ("probe1/ai_01_01", (2068, 930, 2122, 992)),
    "eye_top": ("h_006", (385, 772, 445, 840)),
    "eye_oblique": ("g_002", (385, 772, 445, 840)),
    "turn_banner": ("h_004", (1105, 462, 1330, 505)),
    "options": ("g_003", (892, 352, 1080, 400)),
    "good_game": ("h_022", (810, 285, 1072, 330)),
    "title": ("h_002", (1140, 574, 1430, 624)),
    "setup": ("h_003", (795, 95, 1170, 140)),
    "lost": ("h_end_lost", (1118, 185, 1390, 238)),
    "won": ("x_018", (1118, 185, 1390, 238)),
}

# ラウンドの数。2桁の「10」の中の「1」を拾わないよう、数全体の範囲を同じ位置で切り出す
ROUND_BOX: Box = (370, 926, 420, 964)
ROUND_SOURCES = {
    1: "h_006",
    2: "f_021",
    3: "f_028",
    4: "f_037",
    5: "probe1/turn_04",
    6: "r_06",
    7: "r_07",
    8: "r_08",
    9: "r_09",
    10: "r_10",
    12: "y_r12",
}

# 確認ボタンの白いチェックマーク。地の色がボタンごとに違うので、白い画素の形だけを持つ
CHECK_SOURCE: tuple[str, Box] = ("f_010", (1266, 961, 1318, 1013))

# 行動のボタンの白い絵(足跡・押す・手かせ・剣)。これも形だけを持つ
ICON_SOURCES: dict[str, tuple[str, Box]] = {
    "icon_move": ("g_006", (1359, 787, 1414, 866)),
    "icon_push": ("h_012", (1460, 450, 1529, 515)),
    "icon_cuffs": ("h_012", (1458, 575, 1530, 631)),
    "icon_sword": ("f_038", (1072, 954, 1129, 1019)),
    "icon_climb": ("x_011", (893, 332, 942, 393)),  # 屋根の登り降り
}

# 市民の参照: 画像ごとの「マス: 呼び名」。呼び名の順が、駒の番号 8〜19 になる
NAMES = ("orchard green vest monk baker redhead purple scarf merchant smith beggar hunter").split()
REFERENCES = {
    "g_004": "1,2=orchard 1,7=green 2,5=vest 3,8=monk 4,3=baker 5,5=redhead 5,7=purple "
    "5,9=scarf 6,3=merchant 7,1=smith 7,5=beggar 9,5=hunter",
    "f_001": "1,2=smith 1,7=green 2,5=monk 3,8=purple 4,3=scarf 5,5=merchant 5,7=baker "
    "5,9=redhead 6,3=orchard 7,1=vest 7,5=hunter 9,5=beggar",
    "h_006": "1,2=orchard 1,7=vest 2,5=merchant 3,8=redhead 4,3=baker 5,5=beggar 5,7=monk "
    "5,9=hunter 6,3=green 7,1=smith 7,5=purple 9,5=scarf",
    "y_orchard": "1,9=orchard",  # 赤い果物で redhead に似た向き(2026-12-10、信頼度0.49で停止)
}


def load(name: str) -> NDArray[np.uint8]:
    image = load_image(RAW / f"{name}.png")
    if image is None:
        raise SystemExit(f"画像が読めない: {RAW / name}.png")
    return layout.normalize(image)[0]


def main() -> None:
    (DATA / "templates").mkdir(parents=True, exist_ok=True)
    for name, (source, box) in TEMPLATES.items():
        cv2.imwrite(str(DATA / "templates" / f"{name}.png"), crop(load(source), box))

    for number, source in ROUND_SOURCES.items():
        digits = crop(load(source), ROUND_BOX)
        cv2.imwrite(str(DATA / "templates" / f"round_{number}.png"), digits)
    for name, (source, box) in {"check": CHECK_SOURCE, **ICON_SOURCES}.items():
        cv2.imwrite(str(DATA / "templates" / f"{name}.png"), white_mask(crop(load(source), box)))

    board = load_board()
    features: dict[str, list[list[float]]] = {name: [] for name in NAMES}
    for source, text in REFERENCES.items():
        image = load(source)
        for word in text.split():
            position, name = word.split("=")
            cell = Cell(*(int(v) for v in position.split(",")))
            found = appearance.feature(image, *layout.cell_center(board, cell))
            features[name].append([round(float(v), 4) for v in found])
    citizens = [
        {"id": number, "name": name, "features": features[name]}
        for number, name in zip(CITIZEN_IDS, NAMES, strict=True)
    ]
    text = json.dumps({"sources": list(REFERENCES), "citizens": citizens}, separators=(",", ":"))
    (DATA / "citizens.json").write_text(text + "\n", encoding="utf-8")
    print(
        f"templates={len(TEMPLATES) + len(ROUND_SOURCES) + 1 + len(ICON_SOURCES)} citizens={len(citizens)}"
    )


if __name__ == "__main__":
    main()
