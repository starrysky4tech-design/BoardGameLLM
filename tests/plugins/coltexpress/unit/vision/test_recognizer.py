"""画面と追跡の照合。2 局目の記録画面(p0_113 計画、p0_128 実行)を、手で組んだ状態と突き合わせる。"""

from dataclasses import replace
from pathlib import Path

import pytest

from bglm.plugins.coltexpress.logic.data import round_cards
from bglm.plugins.coltexpress.logic.models import (
    Bandit,
    Card,
    Character,
    ColtState,
    Loot,
    LootKind,
    Pending,
    Phase,
    Spot,
    Stage,
)
from bglm.plugins.coltexpress.vision.recognizer import FrameReading, check, read_frame
from bglm.plugins.coltexpress.vision.screens import ScreenKind
from bglm.toolkit.images import load_image
from plugins.coltexpress.support.states import choosing

RECORDED = Path("datasets/raw/coltexpress/feasibility")
PURSE = Loot(LootKind.PURSE, 250)
JEWEL = Loot(LootKind.JEWEL, 500)
ANGRY = next(card for card in round_cards() if card.id == "angry_marshal")


def _bandit(character: Character, car: int, *loot: Loot, **values: object) -> Bandit:
    return replace(Bandit(character, Spot(car)), loot=loot, **values)  # type: ignore[arg-type]


def _base(phase: Phase) -> ColtState:
    players = (
        _bandit(Character.TUCO, 1, PURSE),
        _bandit(Character.DOC, 2, PURSE, JEWEL),
        _bandit(Character.CHEYENNE, 1, PURSE, JEWEL),
        _bandit(Character.DJANGO, 2, PURSE),
    )
    return ColtState(
        players=players,
        me=3,
        marshal=4,
        floor=(),
        rounds=(ANGRY, None, None, None, None),
        phase=phase,
    )


def _planning() -> ColtState:
    """p0_113: ラウンド 1 の計画、1 ターン目の 2 人目(ドク)の番。トゥーコがスタートプレイヤー。"""
    base = _base(Phase.PLANNING)
    players = (
        base.players[0],
        replace(base.players[1], loot=(PURSE,)),
        replace(base.players[2], loot=(PURSE,)),
        replace(
            base.players[3],
            hand=(Card.FLOOR, Card.ROB, Card.ROB, Card.FIRE, Card.PUNCH, Card.MARSHAL),
            hand_count=6,
        ),
    )
    return replace(base, players=players, turn_index=0, seat=1)


def _execution() -> ColtState:
    """p0_128: ラウンド 1 の実行、1 ターン目。自分(ジャンゴ)の射撃の相手を選ぶ。"""
    return choosing(_base(Phase.EXECUTION), Stage.FIRE, actor=3)


def _read(name: str) -> FrameReading:
    image = load_image(RECORDED / f"{name}.png")
    if image is None:
        pytest.skip("記録画面が無い(Git管理外)")
    return read_frame(image)


def test_planning_screen_matches_the_tracked_state() -> None:
    reading = _read("p0_113_planning")

    assert reading.kind is ScreenKind.TABLE
    assert check(_planning(), reading) == []


def test_execution_screen_matches_the_tracked_state() -> None:
    reading = _read("p0_128_exec1")

    assert check(_execution(), reading) == []


@pytest.mark.parametrize(
    ("mutate", "word"),
    [
        (lambda s: replace(s, round_index=1), "ラウンド"),
        (lambda s: replace(s, turn_index=1), "ターン"),
        (lambda s: replace(s, seat=2), "手番の丸"),
        (lambda s: replace(s, first_player=1), "スタートプレイヤー"),
        (lambda s: s.with_player(0, replace(s.players[0], bullets_left=5)), "弾"),
        (lambda s: s.with_player(1, replace(s.players[1], loot=())), "財布"),
        (lambda s: s.with_player(3, replace(s.players[3], hand=(Card.MOVE,) * 6)), "手札"),
        (lambda s: replace(s, phase=Phase.EXECUTION), "フェイズ"),
    ],
)
def test_planning_mismatch_is_reported(mutate, word: str) -> None:  # type: ignore[no-untyped-def]
    problems = check(mutate(_planning()), _read("p0_113_planning"))

    assert problems
    assert any(word in problem for problem in problems), problems


@pytest.mark.parametrize(
    ("mutate", "word"),
    [
        (lambda s: replace(s, pending=Pending(Stage.ROB, 3)), "解決中のカード"),
        (lambda s: replace(s, pending=Pending(Stage.FIRE, 0)), "持ち主"),
        (lambda s: s.with_player(3, replace(s.players[3], bullets_left=0)), "選択の印の数"),
        (lambda s: s.with_player(3, replace(s.players[3], loot=())), "所持金"),
    ],
)
def test_execution_mismatch_is_reported(mutate, word: str) -> None:  # type: ignore[no-untyped-def]
    problems = check(mutate(_execution()), _read("p0_128_exec1"))

    assert any(word in problem for problem in problems), problems


def test_card_notice_needs_the_tracked_notice_flag() -> None:
    reading = _read("p0_111_round1")

    assert reading.kind is ScreenKind.CARD_PLANNING
    assert check(replace(_planning(), notice=True), reading) == []
    assert check(_planning(), reading)


def test_non_table_screen_is_a_mismatch() -> None:
    assert check(_planning(), _read("p0_102_menu"))
