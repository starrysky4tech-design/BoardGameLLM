"""実機(2026-12-09、King 側、Calamity Market)で見た手を、ルールがそのまま受け付けることを確かめる。

盤面は取得画像から読んだ値を書き写した(datasets/raw/kna/feasibility/ の h_*、probe1/)。
相手の手は盤面の差から読み取ったもので、費用はそのラウンドの暗殺者の AP とちょうど一致した。
"""

import pytest

from bglm.plugins.kna.logic.board import load_board
from bglm.plugins.kna.logic.models import (
    AttackKing,
    Capture,
    Cell,
    Kill,
    Kind,
    KnaMove,
    KnaState,
    Piece,
    Reveal,
    RoundCard,
    Side,
    Step,
)
from bglm.plugins.kna.logic.rules import KnaRules, draw

BOARD = load_board("calamity_market")
RULES = KnaRules(BOARD)


def position(knights: str, citizens: str) -> KnaState:
    def cells(text: str) -> list[Cell]:
        return [Cell(*map(int, word.split(","))) for word in text.split()]

    pieces = [Piece(0, Kind.KING, Cell(9, 9))]
    pieces += [Piece(i, Kind.KNIGHT, c) for i, c in enumerate(cells(knights), start=1)]
    pieces += [Piece(i, Kind.CITIZEN, c) for i, c in enumerate(cells(citizens), start=8)]
    return KnaState(tuple(pieces))


def at(state: KnaState, col: int, row: int) -> int:
    piece = state.piece_at(Cell(col, row))
    assert piece is not None
    return piece.id


def play(state: KnaState, moves: list[tuple[str, tuple[int, ...]]]) -> KnaState:
    for name, cells in moves:
        source = at(state, cells[0], cells[1])
        move: KnaMove
        if name == "step":
            move = Step(source, Cell(cells[2], cells[3]))
        elif name == "reveal":
            move = Reveal(source)
        elif name == "attack":
            move = AttackKing(source)
        else:
            target = at(state, cells[2], cells[3])
            move = Kill(source, target) if name == "kill" else Capture(source, target)
        assert move in RULES.legal_moves(state), move
        state = RULES.apply(state, move)
    return state


KNIGHTS = "3,1 0,3 8,7 7,8 8,8 9,8 8,9"


def test_move_push_and_capture_as_done_on_the_device() -> None:
    start = position(KNIGHTS, "7,5")
    state = play(
        draw(start, RoundCard(4, 1, 5, True)),
        [
            ("step", (8, 7, 8, 6)),
            ("step", (8, 6, 7, 6)),
            ("step", (7, 6, 7, 5)),  # 市民を (7,4) へ押す
            ("capture", (7, 5, 7, 4)),
        ],
    )
    assert state.knight_ap == 1
    assert not state.cuffs
    assert state.piece_at(Cell(7, 4)) is None


@pytest.mark.parametrize(
    ("citizens", "ap", "moves"),
    [
        (
            "2,5 3,8",
            4,
            [(2, 5, 2, 6), (2, 6, 2, 7), (3, 8, 4, 8), (4, 8, 4, 9)],
        ),
        (
            "1,2 1,7 6,3",
            5,
            [(1, 2, 1, 3), (1, 3, 1, 4), (1, 7, 1, 8), (6, 3, 7, 3), (7, 3, 7, 4)],
        ),
    ],
    ids=["round2", "round3"],
)
def test_observed_citizen_moves_use_exactly_the_points(
    citizens: str, ap: int, moves: list[tuple[int, int, int, int]]
) -> None:
    from dataclasses import replace

    state = draw(position(KNIGHTS, citizens), RoundCard(ap, 1, 6, True))
    state = replace(state, side=Side.ASSASSIN, assassin_ap=ap, assassins=frozenset())
    assert play(state, [("step", m) for m in moves]).assassin_ap == 0


def test_observed_reveal_kill_enter_and_attack() -> None:
    from dataclasses import replace

    start = position("3,1 0,3 7,5 7,8 8,8 9,8 8,9", "9,6")
    state = replace(
        draw(start, RoundCard(5, 1, 6, True)),
        side=Side.ASSASSIN,
        assassin_ap=5,
        assassins=frozenset({8}),
    )
    state = play(
        state,
        [
            ("step", (9, 6, 9, 7)),
            ("reveal", (9, 7)),
            ("kill", (9, 7, 9, 8)),
            ("step", (9, 7, 9, 8)),
            ("attack", (9, 8)),
        ],
    )
    assert (state.assassin_ap, state.wounds) == (0, 1)
