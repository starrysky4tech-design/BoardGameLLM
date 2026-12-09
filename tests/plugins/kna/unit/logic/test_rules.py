"""行動と勝敗。期待値はルールブック(Galakta 2013)の記述から手で作った。盤の文字列は左上が (0, 0)。"""

import pytest

from bglm.plugins.kna.logic.models import (
    AttackKing,
    Capture,
    Cell,
    FinishTurn,
    Kill,
    Reveal,
    RoundCard,
    Side,
    Step,
)
from bglm.plugins.kna.logic.rules import KnaRules, draw, winner
from plugins.kna.support.positions import (
    CARD,
    assassin_turn,
    board,
    citizen,
    king,
    king_turn,
    knight,
)

FLAT = KnaRules(board(".....", ".....", "....."))
ROOFED = KnaRules(board(".R...", ".R...", "....."))


# --- 王と騎士 (p.5) ---


def test_king_moves_only_to_adjacent_empty_streets() -> None:
    state = king_turn(king(0, 0), knight(1, 0, 1))
    moves = [m for m in ROOFED.legal_moves(state) if isinstance(m, Step) and m.piece == 0]
    assert moves == []  # 右は屋根、下は騎士、斜めは不可(p.4)


def test_king_and_knight_action_points_are_separate() -> None:
    state = king_turn(king(0, 0), knight(1, 4, 0), card=RoundCard(5, 0, 7, False))
    assert not [m for m in FLAT.legal_moves(state) if isinstance(m, Step) and m.piece == 0]


@pytest.mark.parametrize(
    ("start", "to", "cost"),
    [((0, 0), (0, 1), 1), ((0, 0), (1, 0), 2), ((1, 0), (1, 1), 1), ((1, 0), (0, 0), 1)],
    ids=["walk", "climb", "along-roof", "descend"],
)
def test_knight_movement_costs(start: tuple[int, int], to: tuple[int, int], cost: int) -> None:
    state = king_turn(king(4, 2), knight(1, *start))
    after = ROOFED.apply(state, Step(1, Cell(*to)))
    assert after.knight_ap == CARD.knight_ap - cost


def test_knight_on_street_cannot_act_on_a_rooftop_marker() -> None:
    state = king_turn(king(4, 2), knight(1, 0, 0), citizen(8, 1, 0, revealed=True))
    assert Kill(1, 8) not in ROOFED.legal_moves(state)


def test_knight_on_rooftop_acts_on_the_street_below() -> None:
    state = king_turn(king(4, 2), knight(1, 1, 0), citizen(8, 0, 0), citizen(9, 2, 0, True))
    moves = ROOFED.legal_moves(state)
    assert Capture(1, 8) in moves
    assert Kill(1, 9) in moves


def test_only_one_capture_per_round_and_only_with_fetters() -> None:
    state = king_turn(king(4, 2), knight(1, 1, 1), citizen(8, 0, 1), citizen(9, 2, 1))
    after = FLAT.apply(state, Capture(1, 8))
    assert not [m for m in FLAT.legal_moves(after) if isinstance(m, Capture)]
    no_icon = king_turn(
        king(4, 2), knight(1, 1, 1), citizen(8, 0, 1), card=RoundCard(5, 2, 7, False)
    )
    assert not [m for m in FLAT.legal_moves(no_icon) if isinstance(m, Capture)]


def test_knight_movement_is_illegal_when_the_shove_is_illegal() -> None:
    state = king_turn(king(2, 0), knight(1, 0, 0), citizen(8, 1, 0))
    assert Step(1, Cell(1, 0)) not in FLAT.legal_moves(state)


def test_shove_costs_no_extra_action_point() -> None:
    state = king_turn(king(4, 2), knight(1, 0, 0), citizen(8, 1, 0))
    after = FLAT.apply(state, Step(1, Cell(1, 0)))
    assert after.knight_ap == CARD.knight_ap - 1
    assert after.piece(8).cell == Cell(2, 0)  # type: ignore[union-attr]


# --- 市民と暗殺者 (p.7) ---


def test_citizens_move_into_empty_spaces_only() -> None:
    state = assassin_turn(king(4, 2), citizen(11, 0, 0), citizen(12, 1, 0))
    assert Step(11, Cell(1, 0)) not in FLAT.legal_moves(state)
    assert Step(11, Cell(0, 1)) in FLAT.legal_moves(state)


@pytest.mark.parametrize(
    ("revealed", "start", "to", "cost"),
    [
        (False, (0, 0), (1, 0), 2),
        (False, (1, 0), (0, 0), 1),
        (True, (0, 0), (1, 0), 1),
        (True, (1, 0), (0, 0), 0),
    ],
    ids=["citizen-climb", "citizen-descend", "assassin-climb", "assassin-descend"],
)
def test_climb_and_descend_costs(
    revealed: bool, start: tuple[int, int], to: tuple[int, int], cost: int
) -> None:
    state = assassin_turn(king(4, 2), citizen(8, *start, revealed=revealed))
    after = ROOFED.apply(state, Step(8, Cell(*to)))
    assert after.assassin_ap == CARD.assassin_ap - cost


def test_only_the_hidden_assassins_can_be_revealed_for_free() -> None:
    state = assassin_turn(king(4, 2), citizen(8, 0, 0), citizen(11, 2, 0))
    moves = FLAT.legal_moves(state)
    assert Reveal(8) in moves
    assert Reveal(11) not in moves
    assert FLAT.apply(state, Reveal(8)).assassin_ap == CARD.assassin_ap


def test_knight_eliminations_cost_1_then_2_and_stop_at_two() -> None:
    state = assassin_turn(
        king(4, 2),
        knight(1, 0, 0),
        knight(2, 2, 0),
        knight(3, 1, 1),
        citizen(8, 1, 0, revealed=True),
    )
    first = FLAT.apply(state, Kill(8, 1))
    assert first.assassin_ap == 4
    second = FLAT.apply(first, Kill(8, 2))
    assert second.assassin_ap == 2
    assert Kill(8, 3) not in FLAT.legal_moves(second)


def test_two_wounds_in_one_turn_win_for_the_assassins() -> None:
    state = assassin_turn(king(0, 0), citizen(8, 1, 0, revealed=True))
    state = FLAT.apply(FLAT.apply(state, AttackKing(8)), AttackKing(8))
    assert state.assassin_ap == 1
    assert winner(state) is Side.ASSASSIN
    assert FLAT.legal_moves(state) == []


def test_rooftop_assassin_attacks_the_king_but_not_the_other_way_round() -> None:
    from_roof = assassin_turn(king(0, 0), citizen(8, 1, 0, revealed=True))
    assert AttackKing(8) in ROOFED.legal_moves(from_roof)
    to_roof = assassin_turn(king(4, 2), knight(1, 1, 0), citizen(8, 0, 0, revealed=True))
    assert Kill(8, 1) not in ROOFED.legal_moves(to_roof)


# --- 勝敗とラウンド (p.7、p.8) ---


def test_king_must_leave_from_the_gate_not_just_reach_it() -> None:
    rules = KnaRules(board(".G.", "..."))
    state = king_turn(king(0, 0))
    assert Step(0, None) not in rules.legal_moves(state)
    at_gate = rules.apply(state, Step(0, Cell(1, 0)))
    assert winner(at_gate) is None
    assert winner(rules.apply(at_gate, Step(0, None))) is Side.KING


def test_capturing_the_third_hidden_assassin_ends_the_game() -> None:
    state = king_turn(
        king(4, 2),
        knight(1, 1, 1),
        citizen(10, 0, 1),
        assassins=frozenset({8, 9, 10}),
        captured=frozenset({8}),
        slain=frozenset({9}),
    )
    assert winner(FLAT.apply(state, Capture(1, 10))) is Side.KING


def test_assassins_win_when_the_last_round_ends_with_the_king_on_the_board() -> None:
    state = king_turn(king(0, 0), round_no=15)
    state = FLAT.apply(FLAT.apply(state, FinishTurn()), FinishTurn())
    assert winner(state) is Side.ASSASSIN
    assert FLAT.outcome(state) == "lose"  # my_side は King


def test_a_new_round_waits_for_the_card_and_resets_the_points() -> None:
    state = king_turn(king(0, 0))
    state = FLAT.apply(FLAT.apply(state, FinishTurn()), FinishTurn())
    assert (state.round_no, state.card) == (2, None)
    assert FLAT.legal_moves(state) == []
    state = draw(state, RoundCard(4, 1, 5, True))
    assert (state.side, state.king_ap, state.knight_ap, state.cuffs) == (Side.KING, 1, 5, True)


def test_diff_reports_wrong_cells_but_ignores_the_opponents_turn() -> None:
    state = king_turn(king(0, 0))
    expected = FLAT.apply(state, Step(0, Cell(0, 1)))
    assert FLAT.diff(expected, expected) == {}
    assert "cell[0,0]" in FLAT.diff(expected, state)
    assert FLAT.diff(FLAT.apply(state, FinishTurn()), state) == {}


def test_an_empty_set_of_assassins_is_not_a_king_victory() -> None:
    assert winner(king_turn(king(0, 0), assassins=frozenset())) is None
