"""実機の盤を、実行ログの step.json の状態(直前)から認識し直し、まとめて出た巡回の照合を確かめる(入力は山札の閲覧だけ)。

使い方: uv run python -m scripts.maquis.debug_burst runs/<run>/steps/<n>/step.json <手: Place の地点>
"""

import sys
from pathlib import Path

from bglm.application.game_io import LiveGameIo
from bglm.application.safety import AbortFlag
from bglm.cli.wiring import load_config, make_device
from bglm.plugins.maquis.logic.models import Place
from bglm.plugins.maquis.logic.resume import state_from_step_file
from bglm.plugins.maquis.logic.rules import MaquisRules
from bglm.plugins.maquis.vision.alignment import Alignment
from bglm.plugins.maquis.vision.deck_reader import DeckReader
from bglm.plugins.maquis.vision.recognizer import MaquisRecognizer


def main() -> int:
    previous = state_from_step_file(Path(sys.argv[1]))
    device = make_device(load_config("maquis"))
    alignment = Alignment()
    io = alignment.wrap(LiveGameIo(device, device, AbortFlag().is_set))
    io.capture()  # 描画の横ずれを測る(測る前のタップは補正されない)
    print(
        "前の状態: 団員",
        previous.agents,
        "巡回",
        sorted(previous.patrols),
        "未配置",
        previous.unplaced,
    )
    expected = MaquisRules().apply(previous, Place(sys.argv[2]))
    reader = DeckReader()
    recognizer = MaquisRecognizer(deck_reader=reader, alignment=alignment)
    draws = expected.agents_total - len(previous.patrols)
    print("引かれた枚数(推定):", draws)
    read = reader.read_discards(io, draws)
    print("捨札:", read.problem, read.cards)
    # 捨札は上で読み済みなので、認識の照合にはその結果を使う(山札を2回開かない)
    result = recognizer.observe(io, previous)
    print("認識:", result.ui, result.low_confidence)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
