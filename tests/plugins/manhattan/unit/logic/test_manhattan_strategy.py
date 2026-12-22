import random
from dataclasses import replace

from bglm.core.models import TimeBudget
from bglm.plugins.manhattan.logic.models import (
    BombCard,
    BuildBomb,
    BuildingCard,
    EndTurn,
    Fuel,
    Gain,
    PickBomb,
    Player,
    Retrieve,
    State,
    Workers,
)
from bglm.plugins.manhattan.logic.rules import ManhattanRules
from bglm.plugins.manhattan.logic.strategy import ManhattanStrategy

RULES = ManhattanRules()
STRATEGY = ManhattanStrategy(RULES)
BOMB = BombCard("p", Fuel.PLUTONIUM, 4, 1, 1, 2, 8, 13)
BIG = BombCard("q", Fuel.PLUTONIUM, 4, 1, 1, 3, 12, 24)


def choose(state: State) -> object:
    return STRATEGY.choose(state, RULES.legal_moves(state), TimeBudget(1.0))


def state(**me: object) -> State:
    mine = replace(Player(money=10, supply=Workers(laborers=4)), **me)
    other = Player(money=12, supply=Workers(laborers=4))
    return State(players=(mine, other), me=0, current=0)


def test_builds_a_bomb_when_possible() -> None:
    s = state(supply=Workers(engineers=1, scientists=1), plutonium=4, hand=(BOMB,))
    assert isinstance(choose(s), BuildBomb)


def test_picks_the_stronger_bomb() -> None:
    s = replace(state(), picking=(BOMB, BIG))
    assert choose(s) == PickBomb(1)


def test_never_stalls_over_many_turns() -> None:
    """自分 2 人分を交互に回しても、合法手が尽きず、手番が進む。"""
    mine = BuildingCard("mine", (None,), (Gain(yellow=1),))
    university = BuildingCard("university", (None,), (Gain(workers=Workers(scientists=1)),))
    s = replace(
        state(),
        market=(mine, university, mine, university, mine, mine, mine),
        offered=(BOMB, BIG, BOMB),
    )
    rng = random.Random(1)
    turns = 0
    for _ in range(400):
        if s.picking:
            s = RULES.apply(s, PickBomb(rng.randrange(len(s.picking))))
            continue
        s = replace(s, me=s.current)
        legal = RULES.legal_moves(s)
        if not legal:
            break
        move = STRATEGY.choose(s, legal, TimeBudget(1.0))
        assert move in legal
        s = RULES.apply(s, move)
        turns += isinstance(move, EndTurn)
    assert turns > 30


def test_retrieves_when_out_of_workers() -> None:
    s = state()
    for _ in range(12):
        move = choose(s)
        if isinstance(move, Retrieve):
            break
        s = RULES.apply(s, move)  # type: ignore[arg-type]
        if isinstance(move, EndTurn):
            s = replace(s, current=0)
    assert isinstance(move, Retrieve)
