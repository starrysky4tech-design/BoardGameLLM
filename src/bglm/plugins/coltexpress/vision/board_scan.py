"""盤を横ドラッグで撮り、最初の盤面(ColtState)を作る。座標は `RESULT.md` §3.6 の実機の値。

横ドラッグは視点を動かすだけで、手にならない。ラウンド 1 の最初のターン(まだ誰も盤を動かしていない)の
自分の番でだけ使う。読めない・ルールの開始時の配置と合わないときは、推測せず理由を返す。
"""

import time
from collections.abc import Callable
from dataclasses import replace

import numpy as np
from numpy.typing import NDArray

from bglm.core.models import Drag, Point
from bglm.core.protocols import GameIo
from bglm.plugins.coltexpress.logic.cards import DOC_HAND_SIZE, HAND_SIZE
from bglm.plugins.coltexpress.logic.data import loot_data
from bglm.plugins.coltexpress.logic.models import (
    Bandit,
    Card,
    Character,
    ColtState,
    Loot,
    LootKind,
    Phase,
    PlayedCard,
    Spot,
)
from bglm.plugins.coltexpress.vision.recognizer import FrameReading
from bglm.plugins.coltexpress.vision.tokens import Board, read_board
from bglm.plugins.coltexpress.vision.train_view import find_train

DRAG_ROW = 450  # 盤の何も無い高さ。手札(y>=650)に掛からない
DRAG_RIGHT, DRAG_LEFT = 1900, 500
SHORT_FROM, SHORT_TO = 1400, 1000  # 1 回で 1 両分ほど先を映す
MAX_STEPS = 8  # 6 人戦(7 両)でも足りる回数。超えて見えなければ read_board が理由を返す
DRAG_MS = 1000
SETTLE_SEC = 1.5


def scan(
    io: GameIo, offset: int, total: int, sleep: Callable[[float], None] = time.sleep
) -> list[NDArray[np.uint8]]:
    """最後尾の端から、少しずつ機関車が映るまで撮る。ドラッグの移動量は一定でないので、回数で決めない。"""

    def drag(start: int, end: int) -> None:
        points = Point(start + offset, DRAG_ROW), Point(end + offset, DRAG_ROW)
        io.perform(Drag(*points, DRAG_MS))
        sleep(SETTLE_SEC)

    for _ in range(2):
        drag(DRAG_LEFT, DRAG_RIGHT)
    frames = [io.capture().image]
    for _ in range(MAX_STEPS):
        if _shows_locomotive(frames[-1], total):
            break
        drag(SHORT_FROM, SHORT_TO)
        frames.append(io.capture().image)
    return frames


def _shows_locomotive(image: NDArray[np.uint8], total: int) -> bool:
    train = find_train(image, total)
    return train is not None and any(car.locomotive and car.whole for car in train.cars)


def first_turn_problem(reading: FrameReading, me: str) -> str | None:
    """最初の盤面を作れる画面か。作れなければ理由。"""
    banner, track, hud, hand = reading.banner, reading.track, reading.hud, reading.hand
    if banner is None or track is None or hud is None or hand is None:
        return "読めない表示がある"
    if banner.round_number != 1 or banner.phase is not Phase.PLANNING or track.current != 0:
        return "ラウンド 1 の最初のターンではない"
    if hud.start_slot is None:
        return "スタートプレイヤーが分からない"
    if not any(panel.active and panel.character == me for panel in hud.panels):
        return "自分の番ではない"
    if reading.markers:
        return "選択の印がある"
    return None


def initial_state(
    frames: list[NDArray[np.uint8]], reading: FrameReading, me: str
) -> ColtState | str:
    """`first_turn_problem` が None の画面の読み取りと、`scan` の画面から作る。"""
    assert reading.hud is not None and reading.track is not None and reading.hand is not None
    hud = reading.hud
    names = [panel.character for panel in hud.panels]
    count, first = len(names), hud.start_slot
    assert first is not None
    board = read_board(frames, count + 1, names)
    if isinstance(board, str):
        return board
    if problem := _setup_problem(board, names, first):
        return problem
    hand = tuple(stack.card for stack in reading.hand for _ in range(stack.count))
    size = DOC_HAND_SIZE if me == Character.DOC.value else HAND_SIZE
    if len(hand) != size or Card.BULLET in hand:
        return f"最初の手札が {size} 枚ではない: {len(hand)}"
    values = loot_data()
    start = Loot(LootKind.PURSE, values.start_purse)
    players = tuple(
        Bandit(
            Character(name),
            Spot(board.bandits[name][0]),
            (start,),
            bullets_left=values.bullets_per_player,
            hand=hand if name == me else None,
            hand_count=DOC_HAND_SIZE if name == Character.DOC.value else HAND_SIZE,
        )
        for name in names
    )
    floor: list[tuple[Spot, Loot]] = []
    for car, found in enumerate(board.floor):
        floor += [(Spot(car), Loot(LootKind.PURSE))] * found.purses
        floor += [(Spot(car), Loot(LootKind.JEWEL, values.jewel))] * found.gems
        if found.strongbox:
            floor.append((Spot(car), Loot(LootKind.STRONGBOX, values.strongbox)))
    state = ColtState(
        players=players,
        me=names.index(me),
        marshal=board.marshal,
        floor=tuple(floor),
        rounds=(reading.track.card, None, None, None, None),
        first_player=first,
        phase=Phase.PLANNING,
        neutral_bullets=values.neutral_bullets,
    )
    seated = _seated(state)
    if isinstance(seated, str):
        return seated
    before = tuple(PlayedCard(seated.players.index(player), None) for player in _earlier(seated))
    return replace(seated, stack=before)


def _earlier(state: ColtState) -> list[Bandit]:
    """このターンで自分より先に打った人(順に)。"""
    order = [replace(state, seat=seat).actor() for seat in range(state.seat)]
    return [state.players[i] for i in order if i is not None]


def _setup_problem(board: Board, names: list[str], first: int) -> str | None:
    """開始時の配置(p.2): 手番の順に最後尾とその隣へ交互に置き、保安官は機関車。"""
    for seat in range(len(names)):
        name = names[(first + seat) % len(names)]
        if board.bandits[name] != (seat % 2, False):
            return f"{name} の位置が開始時の配置と違う: {board.bandits[name]}"
    if board.marshal != len(names) or not board.floor[-1].strongbox:
        return "保安官と金庫が機関車にない"
    return None


def _seated(state: ColtState) -> ColtState | str:
    """このターンで自分が何人目か。"""
    for seat in range(len(state.players)):
        candidate = replace(state, seat=seat)
        if candidate.actor() == state.me:
            return candidate
    return "自分の手番の順が決まらない"
