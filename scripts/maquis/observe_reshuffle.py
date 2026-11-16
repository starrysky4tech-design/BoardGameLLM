"""切り直し(捨札が山札へ戻る)の観測。盤を読み、配置とターン終了を押し、捨札の枚数の変化を記録する。

判定: 捨札の枚数が、前より大きく減ったら切り直しとみなす(捨札は、切り直しで山札へ戻る)。
山札は画面に枚数が出ないので、山札の読み取りは使わない(読み取りは不安定)。
使い方: uv run python -m scripts.maquis.observe_reshuffle <最大の手数>
安全: 押すのは配置の地点、右列の配置ボタン、ターン終了。「完全版を入手」の領域は押さない。
"""

import sys
import time
from pathlib import Path

from bglm.application.game_io import LiveGameIo
from bglm.application.safety import AbortFlag
from bglm.cli.wiring import load_config, make_device
from bglm.core.models import Point, Tap
from bglm.plugins.maquis.logic.board import Board, default_board
from bglm.plugins.maquis.logic.models import Phase
from bglm.plugins.maquis.vision import layout
from bglm.plugins.maquis.vision.alignment import Alignment
from bglm.plugins.maquis.vision.board_reading import BoardReading, read_board
from bglm.plugins.maquis.vision.deck_reader import DeckReader
from bglm.plugins.maquis.vision.screens import ScreenKind, classify_screen

LOG = Path("runs/reshuffle_observation.log")


def log(msg: str) -> None:
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    print(line, flush=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def main() -> int:
    steps = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    device = make_device(load_config("maquis"))
    alignment = Alignment()
    io = alignment.wrap(LiveGameIo(device, device, AbortFlag().is_set))
    board = default_board()
    reader = DeckReader(sleep=time.sleep)
    last_discards: int | None = None
    for step in range(steps):
        image = io.capture().image
        if classify_screen(image) is not ScreenKind.BOARD:
            log(f"手数 {step}: 盤ではない画面 {classify_screen(image).value}。止める")
            return 1
        rd = read_board(image, board).reading
        if rd is None:
            log(f"手数 {step}: 盤を読めない。止める")
            return 1
        if rd.phase is Phase.PLACEMENT and rd.unplaced > 0:
            spot = _safe_spot(board, rd)
            if spot is None:
                log(f"手数 {step}: 置ける安全な地点が無い。止める")
                return 1
            io.perform(Tap(Point(*_target(spot))))
            time.sleep(1.5)
            io.perform(Tap(Point(*layout.PLACE_BTN)))
            time.sleep(4.0)
            log(f"手数 {step}: 配置 {spot} (未配置 {rd.unplaced}, 使える {rd.agents_total})")
        else:
            io.perform(Tap(Point(*layout.END_BTN)))
            time.sleep(3.0)
            if classify_screen(io.capture().image) is ScreenKind.CONFIRM:
                io.perform(Tap(Point(*layout.END_BTN)))
            time.sleep(6.0)
            log(f"手数 {step}: ターン終了 (フェイズ {rd.phase.value})")
        read = reader.read_discards(io, 12)
        count = len(read.cards)
        if last_discards is not None and count < last_discards - 1:
            log(f"★ 切り直しの疑い: 捨札 {last_discards} → {count} 枚 (問題 {read.problem})")
        else:
            log(f"  捨札 {count} 枚 (問題 {read.problem})")
        last_discards = count
    return 0


def _safe_spot(board: Board, rd: BoardReading) -> str | None:
    stranded = board.stranded(rd.patrols)
    taken = set(rd.agents) | set(rd.patrols)
    for loc in board.locations():
        if loc in taken or loc in stranded:
            continue
        if loc in board.missions:
            continue
        return loc
    return None


def _target(loc: str) -> tuple[int, int]:
    if loc in layout.MISSION_BUTTON:
        return layout.MISSION_BUTTON[loc]
    return layout.NODE_CENTER[loc]


if __name__ == "__main__":
    raise SystemExit(main())
