"""今の実機の盤と山札から、再開用の状態(step.json の形)を作る。入力は閲覧だけ(盤には触らない)。

使い方: uv run python -m scripts.maquis.build_resume <出力 JSON> <ターン> [カフェの勧誘の残り(既定 0)]
前提: 盤が配置フェイズの画面であること(行動フェイズは、行動済みの団員が読めないので拒む)。
監獄の人数は、盤の「監獄」の団員の有無から 0/1 とする(定員1人の規則)。カフェの勧誘の残りは、
手で確かめて渡す(団員の増えた数からの見積もりは、捕縛で誤るため使わない)。
"""

import json
import sys
from pathlib import Path

from bglm.application.game_io import LiveGameIo
from bglm.application.safety import AbortFlag
from bglm.cli.wiring import load_config, make_device
from bglm.plugins.maquis.logic.board import default_board
from bglm.plugins.maquis.logic.models import Phase
from bglm.plugins.maquis.vision.alignment import Alignment
from bglm.plugins.maquis.vision.board_reading import read_board
from bglm.plugins.maquis.vision.deck_reader import DeckReader


def main() -> int:
    out, turn = Path(sys.argv[1]), int(sys.argv[2])
    recruits_left = (
        int(sys.argv[3]) if len(sys.argv) > 3 else 0
    )  # 手で確かめて渡す(開始人数からの見積もりは誤るため)
    device = make_device(load_config("maquis"))
    alignment = Alignment()
    io = alignment.wrap(LiveGameIo(device, device, AbortFlag().is_set))
    io.capture()  # 描画の横ずれを測る
    result = read_board(io.capture().image, default_board())
    if result.reading is None:
        print("盤を読めない:", result.problems)
        return 1
    rd = result.reading
    if rd.phase is not Phase.PLACEMENT:
        print("行動フェイズは、行動済みの団員を読めないので拒む")
        return 1
    pile = DeckReader().read_deck_pile(io)
    print("山札:", pile.problem, len(pile.cards), "枚", pile.cards)
    if pile.problem is not None:
        return 1
    state = {
        "turn": turn,
        "phase": rd.phase.value,
        "agents_total": rd.agents_total,
        "unplaced": rd.unplaced,
        "prisoners": 1 if rd.prison else 0,
        "agents": list(rd.agents),
        "acted": [],
        "patrols": sorted(rd.patrols),
        "deck": {"type": "PatrolDeck", "remaining": [[list(c), 1] for c in pile.cards]},
        "resources": {
            "type": "Resources",
            **{k: getattr(rd.resources, k) for k in rd.resources.__dataclass_fields__},
        },
        "stars": list(rd.stars),
        "defeated": False,
        "recruits_left": recruits_left,
    }
    out.write_text(
        json.dumps({"recognition": {"state": state}}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    print("書いた:", out, "勧誘の残り", recruits_left, "監獄", state["prisoners"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
