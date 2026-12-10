"""画面と追跡の照合。2 局目の記録画面(p0_113 計画、p0_128 実行)を、手で組んだ状態と突き合わせる。"""

from dataclasses import replace
from pathlib import Path

import pytest

from bglm.plugins.coltexpress.logic.models import Card, Pending, Phase, Stage
from bglm.plugins.coltexpress.vision.recognizer import FrameReading, check, read_frame
from bglm.plugins.coltexpress.vision.screens import ScreenKind
from bglm.toolkit.images import load_image
from plugins.coltexpress.support.recorded_states import execution, planning

RECORDED = Path("datasets/raw/coltexpress/feasibility")


def _read(name: str) -> FrameReading:
    image = load_image(RECORDED / f"{name}.png")
    if image is None:
        pytest.skip("記録画面が無い(Git管理外)")
    return read_frame(image)


def test_planning_screen_matches_the_tracked_state() -> None:
    reading = _read("p0_113_planning")

    assert reading.kind is ScreenKind.TABLE
    assert check(planning(), reading) == []


def test_execution_screen_matches_the_tracked_state() -> None:
    reading = _read("p0_128_exec1")

    assert check(execution(), reading) == []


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
    problems = check(mutate(planning()), _read("p0_113_planning"))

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
    problems = check(mutate(execution()), _read("p0_128_exec1"))

    assert any(word in problem for problem in problems), problems


def test_card_notice_needs_the_tracked_notice_flag() -> None:
    reading = _read("p0_111_round1")

    assert reading.kind is ScreenKind.CARD_PLANNING
    assert check(replace(planning(), notice=True), reading) == []
    assert check(planning(), reading)


def test_non_table_screen_is_a_mismatch() -> None:
    assert check(planning(), _read("p0_102_menu"))
