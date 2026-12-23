"""保存画面(Git 管理外)から、テンプレートを切り出して `assets/manhattan/` に作る。

    python -m scripts.manhattan.build_templates

切り出し元は、実機で中身を目で確かめた画面。新しいカードを見たら、ここと data/cards.toml に足す。
"""

from pathlib import Path

import cv2
import numpy as np

from bglm.plugins.manhattan.logic.models import Role
from bglm.plugins.manhattan.vision import layout
from bglm.plugins.manhattan.vision.view import locate_board

ROOT = Path(__file__).resolve().parents[2]
SCREENS = ROOT / "datasets" / "raw" / "manhattan"
OUT = ROOT / "assets" / "manhattan"

# テンプレート名: (画面, 市場の番号)
BUILDINGS = {
    "university_engineer": ("feasibility/011_start", 0),
    "mine_2": ("feasibility/011_start", 1),
    "factory_fighter": ("feasibility/011_start", 2),
    "mine_1": ("feasibility/011_start", 3),
    "factory_bomber": ("feasibility/011_start", 4),
    "university_scientist": ("feasibility/011_start", 5),
    "factory_aircraft_2": ("feasibility/011_start", 6),
    "factory_bomber_3": ("feasibility/036_before_quit", 5),
    "enrichment_1": ("feasibility/036_before_quit", 6),
    "mine_3": ("phase3/020_after_ai", 6),
}
BOMBS = {
    "compensator": ("feasibility/011_start", 0),
    "split_pea": ("feasibility/011_start", 1),
    "dear_john": ("feasibility/011_start", 2),
    "big_enchilada": ("phase3/020_after_ai", 0),
    "tear_drop": ("phase3/020_after_ai", 1),
    "tomboy": ("phase3/020_after_ai", 2),
    "fat_chance": ("phase3/029_picked", 0),
    "small_fry": ("phase3/029_picked", 1),
    "oopsie_daisy": ("phase3/029_picked", 2),
    "big_bertha": ("phase3/052_after_end", 0),
    "nutcracker": ("phase3/052_after_end", 1),
    "large_marge": ("phase3/052_after_end", 2),
}
# 画面の種類の目印を切り出す画面
SCREEN_SOURCES = {
    "main_menu": "feasibility/001_launch",
    "offline_menu": "feasibility/005_offline",
    "setup": "feasibility/006_newgame",
    "construction": "feasibility/029_construction",
    "gear_menu": "feasibility/033_gear",
    "quit_confirm": "feasibility/037_after_quit",
    "log": "feasibility/016_log",
    "hire": "phase3/004_hire_engineer",
    "bomb_design": "phase3/008_after_end",
    "buttons": "feasibility/011_start",
    "repair": "phase3/065_repair",
    "turn_banner": "phase3/053_construction_role",
}
# 飛行機の目盛りの駒: (画面, 中心 x, 中心 y)。024 は盤が 172 上にずれている
MARKERS = {
    "green_fighter": ("feasibility/011_start", 170, 316),
    "green_bomber": ("feasibility/011_start", 170, 365),
    "blue_fighter": ("feasibility/024_placed3", 1062, 791),
    "blue_bomber": ("feasibility/024_placed3", 1062, 839),
}
# 手元の労働者の札: (画面, 束の位置の持ち主, 役割, 束の人数)。盤のずれは画面ごとに測る
TOKENS = {
    "blue_laborer": ("phase3/023_hired_scientist", layout.OWN_STACKS, Role.LABORER, 2),
    "blue_scientist": ("phase3/023_hired_scientist", layout.OWN_STACKS, Role.SCIENTIST, 1),
    "blue_engineer": ("phase3/023_hired_scientist", layout.OWN_STACKS, Role.ENGINEER, 1),
    "green_laborer": ("phase3/020_after_ai", layout.OPPONENT_STACKS, Role.LABORER, 4),
    "green_scientist": ("phase3/020_after_ai", layout.OPPONENT_STACKS, Role.SCIENTIST, 1),
    "green_engineer": ("phase3/020_after_ai", layout.OPPONENT_STACKS, Role.ENGINEER, 2),
}


# 押せるときのボタンの絵: (画面, 範囲)
BUTTONS = {
    "end_turn": ("phase3/042_drop_top", layout.END_TURN_BUTTON),
    "retrieve": ("phase3/040_resume", layout.RETRIEVE_BUTTON),
}


def crop(screen: str, x: int, y: int, size: tuple[int, int], out: Path) -> None:
    image = cv2.imread(str(SCREENS / f"{screen}.png"))
    if image is None:
        raise SystemExit(f"画面が無い: {screen}")
    w, h = size
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), image[y - h // 2 : y + h // 2, x - w // 2 : x + w // 2])


def main() -> None:
    ax, ay = layout.ANCHOR_AT.x, layout.ANCHOR_AT.y
    anchor = cv2.imread(str(SCREENS / "feasibility/036_before_quit.png"))
    if anchor is None:
        raise SystemExit("画面が無い: 036_before_quit")
    OUT.mkdir(parents=True, exist_ok=True)
    aw, ah = layout.ANCHOR_SIZE
    cv2.imwrite(str(OUT / "anchor.png"), anchor[ay : ay + ah, ax : ax + aw])
    start = cv2.imread(str(SCREENS / "feasibility/011_start.png"))
    if start is None:
        raise SystemExit("画面が無い: 011_start")
    x, y, w, h = layout.COIN_REFERENCE
    cv2.imwrite(str(OUT / "coin.png"), start[y : y + h, x : x + w])
    for name, (screen, i) in BUILDINGS.items():
        at = layout.MARKET[i]
        crop(screen, at.x, at.y, layout.CARD_SIZE, OUT / "cards" / f"{name}.png")
    for name, (screen, i) in BOMBS.items():
        at = layout.OFFERED[i]
        crop(screen, at.x, at.y, layout.CARD_SIZE, OUT / "bombs" / f"{name}.png")
    for name, screen in SCREEN_SOURCES.items():
        x0, y0, x1, y1 = layout.SCREEN_MARKS[name]
        center, size = ((x0 + x1) // 2, (y0 + y1) // 2), (x1 - x0, y1 - y0)
        crop(screen, center[0], center[1], size, OUT / "screens" / f"{name}.png")
    for name, (screen, stacks, role, count) in TOKENS.items():
        image = cv2.imread(str(SCREENS / f"{screen}.png"))
        if image is None:
            raise SystemExit(f"画面が無い: {screen}")
        anchor_image = np.asarray(cv2.imread(str(OUT / "anchor.png")), dtype=np.uint8)
        shift = locate_board(np.asarray(image, dtype=np.uint8), anchor_image)
        if shift is None:
            raise SystemExit(f"盤の位置が測れない: {screen}")
        at = stacks[role]
        x = round(at.x + (count - 1) * layout.STACK_STEP) + shift[0]
        crop(screen, x, at.y + shift[1], layout.STACK_TOKEN_SIZE, OUT / "tokens" / f"{name}.png")
    for name, (screen, (x0, y0, x1, y1)) in BUTTONS.items():
        center = ((x0 + x1) // 2, (y0 + y1) // 2)
        crop(screen, center[0], center[1], (x1 - x0, y1 - y0), OUT / "buttons" / f"{name}.png")
    for name, (screen, x, y) in MARKERS.items():
        crop(screen, x, y, layout.MARKER_SIZE, OUT / "markers" / f"{name}.png")


if __name__ == "__main__":
    main()
