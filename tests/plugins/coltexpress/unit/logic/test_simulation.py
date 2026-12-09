"""隠れた情報の標本化、思考、自己対戦。"""

import random
from collections import Counter
from dataclasses import replace

import pytest

from bglm.core.models import TimeBudget
from bglm.plugins.coltexpress.logic import belief, cards, simulation
from bglm.plugins.coltexpress.logic.evaluation import load_settings
from bglm.plugins.coltexpress.logic.models import (
    Card,
    Character,
    LootKind,
    Phase,
    PlayedCard,
)
from bglm.plugins.coltexpress.logic.rules import ColtRules
from bglm.plugins.coltexpress.logic.setup import new_game
from bglm.plugins.coltexpress.logic.strategy import ColtStrategy

C = Character
RULES = ColtRules()
CHARS = (C.DJANGO, C.DOC, C.TUCO, C.BELLE)
QUICK = replace(load_settings(), max_samples=6, min_samples=1)


def started(seed: int = 3):
    return RULES.deal(new_game(CHARS, random.Random(seed)), random.Random(seed))


def test_sample_keeps_own_hand_and_hand_counts():
    state = started()
    world = belief.sample(state, random.Random(0))
    assert world.players[0].hand == state.players[0].hand
    for index, (before, after) in enumerate(zip(state.players, world.players, strict=True)):
        assert len(after.hand or ()) == before.hand_count
        assert Counter((after.hand or ()) + (after.deck or ())) == cards.owned(after), index
    assert all(loot.value is not None for _, loot in world.floor)


def test_sample_does_not_depend_on_hidden_information():
    # 相手の手札と伏せた財布の額を変えても、同じ乱数なら同じ標本になる
    state = started()
    other = state.with_player(1, replace(state.players[1], hand=(Card.ROB,) * 7, deck=()))
    floor = tuple(
        (at, replace(loot, value=500) if loot.kind is LootKind.PURSE else loot)
        for at, loot in other.floor
    )
    other = replace(other, floor=floor)
    assert belief.sample(state, random.Random(5)) == belief.sample(other, random.Random(5))


def test_sample_fills_a_face_down_card_with_an_action():
    state = started()
    state = replace(state, stack=(PlayedCard(1, Card.ROB, face_down=True),))
    seen = {belief.sample(state, random.Random(i)).stack[0].card for i in range(40)}
    assert len(seen) > 1 and Card.BULLET not in seen


@pytest.mark.parametrize("seed", range(20))
def test_random_games_finish_without_illegal_moves(seed):
    rng = random.Random(seed)
    chars = rng.sample(list(Character), 3 + seed % 2)
    policy = simulation.random_policy if seed % 4 < 2 else simulation.rule_policy
    result = simulation.play_game(chars, [policy(rng)] * len(chars), rng)
    assert result.results.count("win") <= 1
    assert all(money >= 0 for money in result.money)


def test_same_seed_gives_same_game():
    def run():
        rng = random.Random(11)
        return simulation.play_game(CHARS, [simulation.rule_policy(rng)] * 4, rng)

    assert run() == run()


def test_strategy_returns_a_legal_move_even_when_time_is_up():
    state = started()
    legal = RULES.legal_moves(state)
    clock = iter([0.0] + [10.0] * 100)
    budget = TimeBudget(1.0, clock=lambda: next(clock))
    assert ColtStrategy(settings=QUICK).choose(state, legal, budget) in legal


def test_strategy_plays_a_whole_game():
    rng = random.Random(2)
    mine = simulation.strategy_policy(ColtStrategy(settings=QUICK, rng=random.Random(1)))
    others = simulation.rule_policy(rng)
    result = simulation.play_game(CHARS, [mine, others, others, others], rng)
    assert result.moves > 20


def test_finished_state_has_an_outcome():
    state = replace(started(), phase=Phase.FINISHED)
    assert RULES.outcome(state) in ("win", "lose", "draw")
