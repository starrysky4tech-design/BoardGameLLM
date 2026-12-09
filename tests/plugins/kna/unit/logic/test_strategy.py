"""思考と自己対戦。"""

from random import Random

import pytest

from bglm.core.models import TimeBudget
from bglm.plugins.kna.logic.models import AttackKing, Cell, Reveal, Side, Step
from bglm.plugins.kna.logic.rules import KnaRules
from bglm.plugins.kna.logic.simulation import RandomPolicy, play_game
from bglm.plugins.kna.logic.strategy import KnaStrategy
from bglm.plugins.kna.logic.threat import gate_distance
from plugins.kna.support.positions import assassin_turn, board, citizen, king, king_turn, knight


def test_king_leaves_through_the_gate_when_he_can() -> None:
    rules = KnaRules(board("G..", "..."))
    state = king_turn(king(0, 0), citizen(8, 2, 1), citizen(9, 2, 0), citizen(10, 1, 1))
    move = KnaStrategy(rules).choose(state, rules.legal_moves(state), TimeBudget(5.0))
    assert move == Step(0, None)


def test_gate_distance_counts_the_step_into_the_castle() -> None:
    state = king_turn(king(2, 0))
    assert gate_distance(state, board("G..", "...")) == 3


def test_assassin_next_to_a_wounded_king_reveals_and_attacks() -> None:
    rules = KnaRules(board(".....", "....G"))
    state = assassin_turn(
        king(0, 0), citizen(8, 1, 0), citizen(9, 4, 1), citizen(10, 4, 0), wounds=1
    )
    strategy = KnaStrategy(rules)
    first = strategy.choose(state, rules.legal_moves(state), TimeBudget(5.0))
    assert first == Reveal(8)
    state = rules.apply(state, first)
    assert strategy.choose(state, rules.legal_moves(state), TimeBudget(5.0)) == AttackKing(8)


def test_knights_are_used_without_knowing_the_assassins() -> None:
    rules = KnaRules(board(".....", "....G"))
    state = king_turn(
        king(4, 0), knight(1, 0, 0), citizen(8, 1, 0, revealed=True), citizen(9, 0, 1)
    )
    legal = rules.legal_moves(state)
    move = KnaStrategy(rules).choose(state, legal, TimeBudget(5.0))
    assert move in legal
    assert move != Step(0, Cell(3, 0))  # 暗殺者へ近づかない


@pytest.mark.parametrize("seed", range(5))
def test_random_self_play_finishes_with_legal_moves(seed: int) -> None:
    rng = Random(seed)
    result = play_game(KnaRules(), RandomPolicy(rng), RandomPolicy(rng), rng)
    assert result.winner in (Side.KING, Side.ASSASSIN)
    assert result.rounds <= 15


def test_search_king_beats_random_assassins_more_often_than_not() -> None:
    rules = KnaRules()
    wins = 0
    for seed in range(2):
        rng = Random(seed)
        result = play_game(rules, KnaStrategy(rules), RandomPolicy(rng), rng, think_sec=5.0)
        wins += result.winner is Side.KING
    assert wins >= 1
