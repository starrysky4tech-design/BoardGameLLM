"""最初の盤面の組み立て。期待値は記録画面を目で見て付けた。無ければ飛ばす。"""

from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
import pytest
from numpy.typing import NDArray

from bglm.core.models import Drag, Frame, InputAction, UiKind
from bglm.plugins.coltexpress.logic.models import (
    Card,
    Character,
    DrawCards,
    LootKind,
    Phase,
    PlayCard,
    Spot,
)
from bglm.plugins.coltexpress.logic.rules import ColtRules
from bglm.plugins.coltexpress.vision.observer import ColtRecognizer

RAW = Path("datasets/raw/coltexpress/feasibility")
pytestmark = pytest.mark.skipif(not RAW.exists(), reason="記録画面が無い")


def load(name: str) -> NDArray[np.uint8]:
    path = RAW / f"{name}.png"
    if not path.exists():
        pytest.skip(f"記録画面が無い: {name}")
    image = cv2.imread(str(path))
    assert image is not None
    return image.astype(np.uint8)


class ScriptedIo:
    """capture の順に画面を返し、入力を記録する。"""

    def __init__(self, *names: str) -> None:
        self._images = [load(name) for name in names]
        self.actions: list[InputAction] = []

    def capture(self) -> Frame:
        image = self._images.pop(0) if len(self._images) > 1 else self._images[0]
        return Frame.from_image(image, datetime(2026, 1, 1))

    def perform(self, action: InputAction) -> None:
        self.actions.append(action)


def recognizer(scan: bool = True) -> ColtRecognizer:
    return ColtRecognizer(ColtRules(), scan_board=scan, sleep=lambda _: None)


def test_first_turn_builds_the_board_with_drags_only() -> None:
    io = ScriptedIo("c0_012_myturn", "c0_015_drag_rear", "c0_012_myturn", "c0_013_drag_front")

    result = recognizer().observe(io, None)

    assert result.low_confidence == ()
    state = result.state
    assert state is not None and result.ui.kind is UiKind.PLAYABLE
    assert all(isinstance(action, Drag) for action in io.actions) and io.actions
    assert [p.character for p in state.players] == [
        Character.GHOST,
        Character.CHEYENNE,
        Character.BELLE,
        Character.DJANGO,
    ]
    assert [p.spot for p in state.players] == [Spot(0), Spot(1), Spot(0), Spot(1)]
    assert (state.me, state.marshal, state.phase, state.seat) == (3, 4, Phase.PLANNING, 3)
    assert [p.owner for p in state.stack] == [0, 1, 2]
    counts = [
        (
            sum(1 for at, loot in state.floor if at.car == car and loot.kind is LootKind.JEWEL),
            sum(1 for at, loot in state.floor if at.car == car and loot.kind is LootKind.PURSE),
        )
        for car in range(5)
    ]
    assert counts == [(1, 4), (1, 3), (0, 3), (3, 0), (0, 0)]
    assert state.players[3].hand is not None
    assert sorted(c.value for c in state.players[3].hand) == sorted(
        c.value for c in (Card.FLOOR, Card.ROB, Card.ROB, Card.FIRE, Card.PUNCH, Card.MARSHAL)
    )
    moves = ColtRules().legal_moves(state)
    assert PlayCard(Card.ROB) in moves and DrawCards() in moves


def test_scan_is_off_by_default_and_sends_nothing() -> None:
    io = ScriptedIo("c0_012_myturn")

    result = recognizer(scan=False).observe(io, None)

    assert result.state is None and io.actions == []


def test_waiting_for_opponents_sends_nothing() -> None:
    io = ScriptedIo("c0_009_planning")

    result = recognizer().observe(io, None)

    assert result.state is None and io.actions == []


def test_one_missed_bandit_does_not_discard_the_other_frames() -> None:
    # 2 枚目の画面だけ、ベルの立ち絵が動いていてしきい値に届かない
    io = ScriptedIo("c2_scan_1", "c2_scan_1", "c2_scan_2", "c2_scan_3", "c2_scan_4", "c2_scan_5")

    result = recognizer().observe(io, None)

    assert result.low_confidence == ()
    state = result.state
    assert state is not None
    assert [(p.character, p.spot) for p in state.players] == [
        (Character.CHEYENNE, Spot(0)),
        (Character.BELLE, Spot(1)),
        (Character.DOC, Spot(0)),
        (Character.DJANGO, Spot(1)),
    ]
    counts = [
        (
            sum(1 for at, loot in state.floor if at.car == car and loot.kind is LootKind.JEWEL),
            sum(1 for at, loot in state.floor if at.car == car and loot.kind is LootKind.PURSE),
        )
        for car in range(5)
    ]
    assert counts == [(3, 0), (1, 3), (0, 1), (1, 1), (0, 0)]
    assert state.marshal == 4


def test_unknown_screen_is_captured_again_before_stopping() -> None:
    # 札が出てくる途中などは分からない画面になる。入力は送らずに撮り直す
    io = ScriptedIo("c0_009_planning")
    io._images.insert(0, np.zeros((1080, 2432, 3), np.uint8))

    result = recognizer().observe(io, None)

    assert result.ui.screen == "card_planning"
    assert io.actions == []


def test_rescan_drops_candidates_that_disagree_with_cars_out_of_view() -> None:
    from dataclasses import replace

    from bglm.plugins.coltexpress.logic.tracking import Node
    from bglm.plugins.coltexpress.vision import recognizer as reader

    watcher = recognizer()
    truth = watcher.observe(
        ScriptedIo("c0_012_myturn", "c0_015_drag_rear", "c0_012_myturn", "c0_013_drag_front"), None
    ).state
    assert truth is not None
    # ゴースト(0 番)が、画面に映らない端の車両にいたとする候補
    moved = truth.with_player(0, replace(truth.players[0], spot=Spot(4)))
    watcher._memo.nodes = (Node(moved), Node(truth))
    watcher._scanned = -1
    image = load("c0_012_myturn")
    io = ScriptedIo("c0_015_drag_rear", "c0_013_drag_front")

    watcher._rescan(io, image, reader.read_frame(image))

    assert [n.state for n in watcher._memo.nodes] == [truth]
    assert io.actions and all(isinstance(a, Drag) for a in io.actions)


def test_watching_only_keeps_the_screens_until_the_next_decision() -> None:
    from dataclasses import replace

    from tests.plugins.coltexpress.unit.logic.test_tracking import _car, _spots, _start

    from bglm.plugins.coltexpress.logic.models import PlayedCard
    from bglm.plugins.coltexpress.logic.tracking import Node, Sight
    from bglm.plugins.coltexpress.vision.recognizer import FrameReading, ScreenKind
    from bglm.plugins.coltexpress.vision.turn_track import Banner

    watcher = recognizer(scan=False)
    watcher._memo.nodes = (Node(_start(PlayedCard(0, None))),)
    before = watcher._memo.nodes
    moved = Sight(cars=(_car(0, 1, ()), _car(1, 2, ("doc",))))
    banner = Banner(1, Phase.EXECUTION)
    reading = replace(FrameReading(ScreenKind.TABLE, 1.0), banner=banner)

    for _ in range(2):  # 同じ画面は 1 枚にまとめる
        assert watcher._watch(reading, moved).ui.kind is UiKind.WAITING

    assert watcher._memo.nodes == before and watcher._backlog == [moved]
    watcher._catch_up()
    assert _spots(list(watcher._memo.nodes)) == {(Spot(2), Spot(0, roof=True))}
    assert watcher._backlog == []
