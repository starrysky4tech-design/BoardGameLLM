"""実行側の確認。記録画面を順に返す窓口で、送る入力と「止まる」場合を調べる。"""

from datetime import datetime
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray

from bglm.core.models import Drag, Frame, InputAction, Point, Tap
from bglm.plugins.coltexpress.logic import actions
from bglm.plugins.coltexpress.logic.data import round_cards
from bglm.plugins.coltexpress.logic.models import (
    Acknowledge,
    Bandit,
    Card,
    Character,
    ColtState,
    DrawCards,
    Loot,
    LootKind,
    Phase,
    PlayCard,
    Rob,
    Shoot,
    Spot,
    Stage,
)
from bglm.plugins.coltexpress.vision import executor as executor_module
from bglm.plugins.coltexpress.vision.executor import ColtExecutor, pick_marker
from bglm.plugins.coltexpress.vision.hand import Stack
from bglm.plugins.coltexpress.vision.prompts import Marker, MarkerKind
from bglm.toolkit.images import load_image
from plugins.coltexpress.support.states import choosing

RECORDED = Path("datasets/raw/coltexpress/feasibility")
ANGRY = next(card for card in round_cards() if card.id == "angry_marshal")


class _Io:
    def __init__(self, names: list[str]) -> None:
        self._images: list[NDArray[np.uint8]] = []
        for name in names:
            image = load_image(RECORDED / f"{name}.png")
            if image is None:
                pytest.skip("記録画面が無い(Git管理外)")
            self._images.append(image)
        self.sent: list[InputAction] = []
        self._i = 0

    def capture(self) -> Frame:
        image = self._images[min(self._i, len(self._images) - 1)]
        self._i += 1
        return Frame.from_image(image, datetime.now())

    def perform(self, action: InputAction) -> None:
        self.sent.append(action)


def _executor() -> ColtExecutor:
    return ColtExecutor(sleep=lambda _s: None, wait_sec=0.0, tries=2)


def _state(phase: Phase) -> ColtState:
    purse = Loot(LootKind.PURSE, 250)
    players = (
        Bandit(Character.TUCO, Spot(1), loot=(purse,)),
        Bandit(Character.DOC, Spot(2), loot=(purse,)),
        Bandit(Character.CHEYENNE, Spot(1), loot=(purse,)),
        Bandit(Character.DJANGO, Spot(2), loot=(purse,)),
    )
    return ColtState(
        players=players,
        me=3,
        marshal=4,
        floor=(),
        rounds=(ANGRY, None, None, None, None),
        phase=phase,
    )


def test_shoot_taps_the_marker_of_that_target() -> None:
    state = choosing(_state(Phase.EXECUTION), Stage.FIRE, actor=3)
    io = _Io(["p0_128_exec1", "p0_129_after_shot"])

    result = _executor().execute(io, state, Shoot(2))  # チェイエン

    assert result.success, result.reason
    (tap,) = io.sent
    assert isinstance(tap, Tap)
    assert (tap.at.x, tap.at.y) == (822, 536)  # 左の印がチェイエン、右(1018)がトゥーコ


def test_choice_stops_when_the_move_is_not_legal() -> None:
    state = choosing(_state(Phase.EXECUTION), Stage.FIRE, actor=3)
    io = _Io(["p0_128_exec1"])

    result = _executor().execute(io, state, Shoot(1))

    assert not result.success
    assert io.sent == []


def test_choice_stops_on_the_wrong_screen() -> None:
    state = choosing(_state(Phase.EXECUTION), Stage.FIRE, actor=3)
    io = _Io(["p0_103_classic"])

    assert not _executor().execute(io, state, Shoot(2)).success
    assert io.sent == []


def test_acknowledge_taps_the_dismiss_point() -> None:
    io = _Io(["p0_111_round1", "p0_113_planning"])

    result = _executor().execute(io, _state(Phase.PLANNING), Acknowledge())

    assert result.success, result.reason
    (tap,) = io.sent
    assert isinstance(tap, Tap)
    assert (tap.at.x, tap.at.y) == (600, 640)


def test_acknowledge_refuses_a_board() -> None:
    io = _Io(["p0_113_planning"])

    assert not _executor().execute(io, _state(Phase.PLANNING), Acknowledge()).success
    assert io.sent == []


def test_play_card_drags_the_stack_up_when_hand_is_collapsed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reads = iter(
        [
            (Stack(Card.MOVE, 1, 1000, 990), Stack(Card.ROB, 1, 1300, 990)),
            (Stack(Card.ROB, 1, 1300, 990),),
        ]
    )
    monkeypatch.setattr(executor_module, "read_hand", lambda _image: next(reads))
    io = _Io(["p0_147_r3_plan"])

    result = _executor().execute(io, _state(Phase.PLANNING), PlayCard(Card.MOVE))

    assert result.success, result.reason
    (drag,) = io.sent
    assert isinstance(drag, Drag)
    assert (drag.start.x, drag.start.y) == (1000, 990)
    assert drag.end.y < drag.start.y


def test_play_card_stops_when_hand_is_expanded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(executor_module, "read_hand", lambda _image: None)
    io = _Io(["p0_120_hand"])

    result = _executor().execute(io, _state(Phase.PLANNING), PlayCard(Card.MOVE))

    assert not result.success
    assert io.sent == []


def test_play_card_stops_when_the_card_is_not_in_hand(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(executor_module, "read_hand", lambda _image: (Stack(Card.ROB, 1, 1, 1),))
    io = _Io(["p0_147_r3_plan"])

    assert not _executor().execute(io, _state(Phase.PLANNING), PlayCard(Card.MOVE)).success
    assert io.sent == []


def test_draw_taps_the_button_and_waits_for_more_cards(monkeypatch: pytest.MonkeyPatch) -> None:
    reads = iter(
        [(Stack(Card.ROB, 1, 1, 1),), (Stack(Card.ROB, 2, 1, 1), Stack(Card.MOVE, 1, 2, 1))]
    )
    monkeypatch.setattr(executor_module, "read_hand", lambda _image: next(reads))
    io = _Io(["p0_147_r3_plan"])

    result = _executor().execute(io, _state(Phase.PLANNING), DrawCards())

    assert result.success, result.reason
    (tap,) = io.sent
    assert isinstance(tap, Tap)
    assert (tap.at.x, tap.at.y) == (1912, 990)


def test_the_last_draw_of_a_round_is_confirmed_by_the_execution_card(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(executor_module, "read_hand", lambda _image: (Stack(Card.ROB, 1, 1, 1),))
    io = _Io(["p0_147_r3_plan", "c3_card_exec_r3"])

    result = _executor().execute(io, _state(Phase.PLANNING), DrawCards())

    assert result.success, result.reason


def test_face_down_play_is_not_supported() -> None:
    result = _executor().execute(
        _Io(["p0_147_r3_plan"]), _state(Phase.PLANNING), PlayCard(Card.MOVE, True)
    )

    assert not result.success


def _marker(kind: MarkerKind | None, x: int, target: str | None = None) -> Marker:
    return Marker(kind, x, 500, 60, target)


def test_unreadable_target_needs_exactly_one_unread_marker() -> None:
    state = choosing(_state(Phase.EXECUTION), Stage.FIRE, actor=0)
    legal = [Shoot(1), Shoot(3)]  # ドク、ジャンゴ(色で読めない)
    markers = (_marker(MarkerKind.SHOOT, 100, "doc"), _marker(MarkerKind.SHOOT, 300))

    assert pick_marker(state, legal, Shoot(3), markers) is markers[1]
    assert pick_marker(state, legal, Shoot(1), markers) is markers[0]
    two_unread = (_marker(MarkerKind.SHOOT, 100), _marker(MarkerKind.SHOOT, 300))
    assert isinstance(pick_marker(state, legal, Shoot(3), two_unread), str)


def test_unknown_loot_marker_is_not_guessed() -> None:
    state = choosing(_state(Phase.EXECUTION), Stage.ROB, actor=0)
    markers = (_marker(None, 100),)

    box = Rob(LootKind.STRONGBOX)
    assert pick_marker(state, [box], box, markers) is markers[0]
    two = (Rob(LootKind.STRONGBOX), Rob(LootKind.STRONGBOX))
    assert isinstance(pick_marker(state, two, two[0], (markers[0], _marker(None, 200))), str)
    jewel = Rob(LootKind.JEWEL)  # 見本のある印は、読めない印で代用しない
    assert isinstance(pick_marker(state, [jewel], jewel, markers), str)


def test_choice_retakes_the_screen_while_a_marker_is_blinking(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 点滅で片方の矢印が読めない瞬間に当たると、止まっていた(実機 20261214)
    left = _marker(MarkerKind.SHOOT, 900, "cheyenne")
    other = _marker(MarkerKind.SHOOT, 1500)
    state = choosing(_state(Phase.EXECUTION), Stage.FIRE, actor=3)
    legal = actions.options(state, state.pending)  # type: ignore[arg-type]
    assert len(legal) == 2
    # 最初、撮り直しの確認、読み直し、押した後
    reads = iter([(left,), (left, other), (left, other), (other,)])
    monkeypatch.setattr(executor_module, "read_markers", lambda _image: next(reads))
    io = _Io(["p0_128_exec1", "p0_128_exec1", "p0_129_after_shot"])

    result = _executor().execute(io, state, Shoot(2))

    assert result.success, result.reason
    (tap,) = io.sent
    assert tap == Tap(Point(900, 500))
