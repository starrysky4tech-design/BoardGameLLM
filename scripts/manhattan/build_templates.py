"""保存画面(Git 管理外)から、テンプレートを切り出して `assets/manhattan/` に作る。

    python -m scripts.manhattan.build_templates

切り出し元は、実機で中身を目で確かめた画面。新しいカードを見たら、ここと data/cards.toml に足す。
"""

from pathlib import Path

import cv2

from bglm.plugins.manhattan.vision import layout

ROOT = Path(__file__).resolve().parents[2]
SCREENS = ROOT / "datasets" / "raw" / "manhattan" / "feasibility"
OUT = ROOT / "assets" / "manhattan"

# テンプレート名: (画面, 市場の番号)
BUILDINGS = {
    "university_engineer": ("011_start", 0),
    "mine_2": ("011_start", 1),
    "factory_fighter": ("011_start", 2),
    "mine_1": ("011_start", 3),
    "factory_bomber": ("011_start", 4),
    "university_scientist": ("011_start", 5),
    "factory_aircraft_2": ("011_start", 6),
    "factory_bomber_3": ("036_before_quit", 5),
    "enrichment_1": ("036_before_quit", 6),
}
BOMBS = {
    "compensator": ("011_start", 0),
    "split_pea": ("011_start", 1),
    "dear_john": ("011_start", 2),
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
    anchor = cv2.imread(str(SCREENS / "036_before_quit.png"))
    if anchor is None:
        raise SystemExit("画面が無い: 036_before_quit")
    OUT.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(OUT / "anchor_factories.png"), anchor[ay : ay + 35, ax : ax + 134])
    start = cv2.imread(str(SCREENS / "011_start.png"))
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


if __name__ == "__main__":
    main()
