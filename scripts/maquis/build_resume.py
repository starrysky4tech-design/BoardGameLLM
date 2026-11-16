"""今の実機の盤と山札から、再開用の状態(step.json の形)を作る。入力は山札の閲覧だけ(盤には触らない)。

使い方: uv run python -m scripts.maquis.build_resume <出力 JSON> <ターン> <行動済みの団員(カンマ区切り、無ければ空)> <監獄の人数>
前提: 実機が盤(行動フェイズなど)の画面であること。ターン数・行動済み・監獄の人数は、画面とログから人が確かめて渡す。
"""

import json
import sys
from pathlib import Path

from bglm.application.game_io import LiveGameIo
from bglm.application.safety import AbortFlag
from bglm.cli.wiring import load_config, make_device
from bglm.plugins.maquis.logic.board import default_board
from bglm.plugins.maquis.vision.alignment import Alignment
from bglm.plugins.maquis.vision.board_reading import read_board
from bglm.plugins.maquis.vision.deck_reader import DeckReader


def main() -> int:
    out, turn, acted, prisoners = Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3], int(sys.argv[4])
    device = make_device(load_config("maquis"))
    alignment = Alignment()
    io = alignment.wrap(LiveGameIo(device, device, AbortFlag().is_set))
    frame = io.capture()
    result = read_board(frame.image, default_board())
    if result.reading is None:
        print("盤を読めない:", result.problems)
        return 1
    rd = result.reading
    pile = DeckReader().read_deck_pile(io)
    print("山札:", pile.problem, len(pile.cards), "枚", pile.cards)
    if pile.problem is not None:
        return 1
    state = {
        "turn": turn,
        "phase": rd.phase.value,
        "agents_total": rd.agents_total,
        "unplaced": rd.unplaced,
        "prisoners": prisoners,
        "agents": list(rd.agents),
        "acted": [a for a in acted.split(",") if a],
        "patrols": sorted(rd.patrols),
        "deck": {"type": "PatrolDeck", "remaining": [[list(c), 1] for c in pile.cards]},
        "resources": {
            "type": "Resources",
            **{k: getattr(rd.resources, k) for k in rd.resources.__dataclass_fields__},
        },
        "stars": list(rd.stars),
        "defeated": False,
        "recruits_left": 0,
    }
    out.write_text(
        json.dumps({"recognition": {"state": state}}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    print("書いた:", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
