"""実機の山札の画面を開いて、捨札の先頭から N 枚を新しい順に読む(閲覧のみ。盤の操作はしない)。

使い方: uv run python -m scripts.maquis.read_discards [枚数]
山札のボタンを押し、左へスクロールし、戻るボタンで閉じる。描画の横ずれは補正する(vision/alignment.py)。
"""

import sys

from bglm.application.game_io import LiveGameIo
from bglm.application.safety import AbortFlag
from bglm.cli.wiring import load_config, make_device
from bglm.plugins.maquis.vision.alignment import Alignment
from bglm.plugins.maquis.vision.deck_reader import DeckReader


def main() -> int:
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    device = make_device(load_config("maquis"))
    io = Alignment().wrap(LiveGameIo(device, device, AbortFlag().is_set))
    io.capture()  # 横ずれを測る
    read = DeckReader().read_discards(io, count)
    print(f"問題: {read.problem}  確信度 {read.confidence:.2f}  {len(read.cards)} 枚(新しい順)")
    for card in read.cards:
        print(" ", card)
    return 0 if read.problem is None else 1


if __name__ == "__main__":
    raise SystemExit(main())
