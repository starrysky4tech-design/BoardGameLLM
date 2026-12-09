"""認識の評価セットを作り直す(`datasets/eval/kna/`)。

正解は、認識器を作る前に画像を目で見て書いた。入力は `datasets/raw/kna/feasibility/`(Git 管理外)。
市民の参照を取った画像(g_004・f_001・h_006)は含めない。

例: uv run python -m scripts.kna.build_eval_set
"""

import json
import shutil
from pathlib import Path
from typing import Any

RAW = Path("datasets/raw/kna/feasibility")
OUT = Path("datasets/eval/kna")

# 画面名だけを確かめる画像
SCREENS = {
    "title": "h_002 h_023 f_042",
    "good_game": "f_041 h_022 h_021",
    "setup": "h_003 g_001",
    "lost": "h_end_lost",
    "won": "x_018",
    "end_turn": "f_012 h_020 f_034",
    "options": "g_003",
    "opponent": "f_017 f_026 probe1/ai_04_01",
    "animating": "h_015 h_018 f_040",
    "oblique": "g_002",
    "banner": "h_004 f_036",
    "unknown": "h_001",
    "buttons": "g_006 h_011 f_003 f_010 f_039 h_016",
    "board": "h_005 f_031",
}

# 盤の画像: 王、騎士、公開された暗殺者のマス、市民の「マス=呼び名」、
# HUD(王のAP、騎士のAP、暗殺者のAP、手かせ、ラウンド、負傷)
BOARDS: dict[str, tuple[str, str, str, str, tuple[int, int, int, bool, int, int]]] = {
    "f_007": (
        "9,9",
        "3,1 0,3 7,7 7,8 8,8 9,8 7,9",
        "",
        "7,1=vest 1,2=smith 4,3=scarf 6,3=orchard 2,5=monk 5,5=merchant 7,5=hunter "
        "9,5=beggar 1,7=green 5,7=baker 3,8=purple 5,9=redhead",
        (1, 4, 5, True, 1, 0),
    ),
    "f_011": (
        "8,9",
        "3,1 0,3 7,7 8,8 9,8 6,9 7,9",
        "",
        "7,1=vest 1,2=smith 4,3=scarf 6,3=orchard 2,5=monk 5,5=merchant 7,5=hunter "
        "9,5=beggar 1,7=green 5,7=baker 3,8=purple",
        (0, 1, 5, False, 1, 0),
    ),
    "f_021": (
        "8,9",
        "3,1 0,3 7,7 8,8 9,8 6,9 7,9",
        "",
        "1,2=smith 4,3=scarf 6,3=orchard 7,3=vest 2,5=monk 5,5=merchant 9,5=beggar "
        "7,6=hunter 1,7=green 5,8=baker 3,9=purple",
        (2, 7, 4, False, 2, 0),
    ),
    "f_025": (
        "6,9",
        "3,1 0,3 7,7 6,8 7,8 5,9 8,9",
        "",
        "1,2=smith 4,3=scarf 6,3=orchard 7,3=vest 2,5=monk 5,5=merchant 9,5=beggar "
        "7,6=hunter 1,7=green 5,8=baker 3,9=purple",
        (0, 1, 4, False, 2, 0),
    ),
    "f_028": (
        "6,9",
        "3,1 0,3 7,7 6,8 7,8 5,9 8,9",
        "",
        "1,2=smith 6,3=orchard 4,4=scarf 5,5=merchant 7,5=vest 9,5=beggar 2,6=monk "
        "7,6=hunter 1,7=green 5,8=baker 3,9=purple",
        (1, 6, 5, True, 3, 0),
    ),
    "f_037": (
        "5,9",
        "3,1 0,3 7,7 5,8 6,8 6,9",
        "3,9",
        "1,2=smith 6,3=orchard 4,4=scarf 5,5=merchant 7,5=vest 9,5=beggar 2,6=monk "
        "7,6=hunter 1,7=green",
        (1, 6, 5, True, 4, 1),
    ),
    "h_019": (
        "9,9",
        "3,1 0,3 7,5 7,8 8,8 9,8 8,9",
        "",
        "7,1=smith 1,2=orchard 4,3=baker 6,3=green 2,5=merchant 9,5=scarf 5,5=beggar "
        "1,7=vest 5,7=monk 3,8=redhead 5,9=hunter",
        (1, 1, 4, False, 1, 0),
    ),
    # 初めて見る対局(市民の参照も、テンプレートの元も、この対局の画像ではない。向きも逆)
    "x_005": (
        "9,9",
        "3,1 0,3 8,7 7,8 8,8 9,8 8,9",
        "",
        "1,2=baker 7,1=green 4,3=scarf 6,3=smith 2,5=orchard 5,5=hunter 7,5=beggar "
        "9,5=purple 1,7=vest 5,7=merchant 3,8=monk 5,9=redhead",
        (1, 6, 5, True, 1, 0),
    ),
    "probe1/turn_01": (
        "9,9",
        "3,1 0,3 7,5 7,8 8,8 9,8 8,9",
        "",
        "7,1=smith 1,2=orchard 6,3=green 2,5=merchant 4,5=baker 5,6=beggar 9,6=scarf "
        "1,7=vest 5,7=monk 3,8=redhead 5,9=hunter",
        (1, 5, 4, False, 2, 0),
    ),
    "probe1/turn_02": (
        "9,9",
        "3,1 0,3 7,5 7,8 8,8 9,8 8,9",
        "",
        "7,1=smith 1,2=orchard 6,3=green 4,5=baker 5,6=beggar 9,6=scarf 2,7=merchant "
        "1,7=vest 5,7=monk 4,9=redhead 5,9=hunter",
        (1, 6, 5, True, 3, 0),
    ),
    "probe1/turn_03": (
        "9,9",
        "3,1 0,3 7,5 7,8 8,8 9,8 8,9",
        "",
        "7,1=smith 1,4=orchard 7,4=green 4,5=baker 5,6=beggar 9,6=scarf 2,7=merchant "
        "5,7=monk 1,8=vest 4,9=redhead 5,9=hunter",
        (1, 6, 5, True, 4, 0),
    ),
    "probe1/turn_04": (
        "9,9",
        "3,1 0,3 7,5 7,8 8,8 8,9",
        "9,8",
        "1,4=orchard 1,8=vest 2,7=merchant 4,5=baker 4,9=redhead 5,6=beggar 5,7=monk "
        "5,9=hunter 7,1=smith 7,4=green",
        (1, 5, 4, False, 5, 1),
    ),
}


def board_elements(name: str) -> dict[str, Any]:
    king, knights, assassins, citizens, hud = BOARDS[name]
    pieces = {king: "K"}
    pieces |= {cell: "N" for cell in knights.split()}
    pieces |= {cell: "A" for cell in assassins.split()}
    names = dict(word.split("=") for word in citizens.split())
    pieces |= {cell: "C" for cell in names}
    elements: dict[str, Any] = {f"piece[{cell}]": ring for cell, ring in pieces.items()}
    elements |= {f"citizen[{cell}]": citizen for cell, citizen in names.items()}
    keys = ("king_ap", "knight_ap", "assassin_ap", "cuffs", "round", "wounds")
    elements |= dict(zip(keys, hud, strict=True))
    elements["piece_count"] = len(pieces)
    return elements


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    cases: dict[str, dict[str, Any]] = {
        name: {"screen": screen} for screen, names in SCREENS.items() for name in names.split()
    }
    cases |= {name: {"screen": "board", "elements": board_elements(name)} for name in BOARDS}
    for name, label in cases.items():
        case = name.replace("/", "_")
        shutil.copyfile(RAW / f"{name}.png", OUT / f"{case}.png")
        (OUT / f"{case}.json").write_text(json.dumps(label, indent=1) + "\n", encoding="utf-8")
    print(f"cases={len(cases)} boards={len(BOARDS)}")


if __name__ == "__main__":
    main()
