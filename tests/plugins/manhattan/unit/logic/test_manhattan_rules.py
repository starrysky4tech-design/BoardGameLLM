"""Manhattan Project のルール。期待値はアプリ内ルールブックの記述から手で作る(ページを併記)。"""

from dataclasses import replace

from bglm.plugins.manhattan.logic.models import (
    BombCard,
    BuildBomb,
    Building,
    BuildingCard,
    EndTurn,
    Fuel,
    Gain,
    LoadBomb,
    PickBomb,
    PlaceBuilding,
    Placed,
    PlaceMain,
    Player,
    Retrieve,
    Role,
    Space,
    State,
    TestBomb,
    Worker,
    Workers,
)
from bglm.plugins.manhattan.logic.rules import ManhattanRules

RULES = ManhattanRules()
LABORER = Worker(Role.LABORER)
ENGINEER = Worker(Role.ENGINEER)
SCIENTIST = Worker(Role.SCIENTIST)
MINE = BuildingCard("mine", (None,), (Gain(yellow=1),))
PLUTONIUM = BombCard("p", Fuel.PLUTONIUM, 4, 1, 1, 2, 8, 13)
PLUTONIUM_2 = BombCard("q", Fuel.PLUTONIUM, 4, 1, 1, 3, 12, 24)


def start(money: int = 10, **me: object) -> State:
    mine = replace(Player(money=money, supply=Workers(laborers=4)), **me)
    other = Player(money=12, supply=Workers(laborers=4))
    return State(players=(mine, other), me=0, current=0, market=(MINE,) * 7)


def play(state: State, *moves: object) -> State:
    for move in moves:
        assert move in RULES.legal_moves(state), move
        state = RULES.apply(state, move)  # type: ignore[arg-type]
    return state


def test_shared_mine_gives_the_opponent_one() -> None:
    state = play(start(), PlaceMain(Space.MINE_SHARED, (LABORER,)))
    assert [p.yellow for p in state.players] == [3, 1]  # p.8 の例


def test_one_main_board_worker_per_turn() -> None:
    state = play(start(), PlaceMain(Space.MINE_SHARED, (LABORER,)))
    assert not [m for m in RULES.legal_moves(state) if isinstance(m, PlaceMain)]  # p.5
    assert EndTurn() in RULES.legal_moves(state)


def test_cannot_end_without_placing_and_cannot_retrieve_nothing() -> None:
    moves = RULES.legal_moves(start())
    assert EndTurn() not in moves  # p.5: 1 人は置く
    assert Retrieve() not in moves  # p.5: 常用が 1 人も戻らない


def test_engineer_space_needs_an_engineer() -> None:
    assert PlaceMain(Space.MINE_ENGINEER, (LABORER,)) not in RULES.legal_moves(start())


def test_laborers_from_university_are_contractors() -> None:
    state = play(start(), PlaceMain(Space.UNIVERSITY_LABORERS, (LABORER,)))
    assert state.players[0].contractors.laborers == 3  # 常用は 4 人とも持っている(p.9)


def test_engineer_builds_cheapest_for_free_and_takes_the_bribe() -> None:
    state = replace(start(money=0, supply=Workers(engineers=1)), bribe=3)
    state = play(state, PlaceMain(Space.CONSTRUCTION, (ENGINEER,), building=0))
    assert state.players[0].money == 3  # p.8
    assert state.bribe == 0
    assert state.market[-1] is None


def test_expensive_building_adds_to_bribe() -> None:
    state = play(start(), PlaceMain(Space.CONSTRUCTION, (LABORER,), building=4))
    assert state.bribe == 1 and state.players[0].money == 0  # p.8


def test_building_after_main_board() -> None:
    state = start(buildings=(Building(MINE),))
    state = play(state, PlaceMain(Space.MINE_SHARED, (LABORER,)), PlaceBuilding(0, (LABORER,)))
    assert state.players[0].yellow == 4
    assert not [m for m in RULES.legal_moves(state) if isinstance(m, PlaceBuilding)]  # p.6


def test_damaged_building_is_not_usable() -> None:
    state = start(buildings=(Building(MINE, damage=1),))
    assert not [m for m in RULES.legal_moves(state) if isinstance(m, PlaceBuilding)]  # p.10


def test_retrieve_returns_permanent_and_drops_contractors() -> None:
    state = start(supply=Workers(laborers=2), contractors=Workers(engineers=1))
    state = replace(
        state,
        main=(
            (Space.MINE_SHARED, Placed(0, LABORER)),
            (Space.MINE_PAY, Placed(1, LABORER)),
            (Space.UNIVERSITY_PAY, Placed(1, Worker(Role.LABORER, contractor=True))),
        ),
        players=(
            replace(state.players[0], buildings=(Building(MINE, (Placed(0, LABORER),)),)),
            state.players[1],
        ),
    )
    state = play(state, Retrieve())
    assert state.players[0].supply.laborers == 4  # p.5
    assert state.players[0].contractors.total == 0
    assert [space for space, _ in state.main] == [Space.MINE_PAY]
    assert RULES.legal_moves(state) == [EndTurn()]


def test_design_bomb_then_pick() -> None:
    state = start(supply=Workers(engineers=1, scientists=1))
    state = replace(state, offered=(PLUTONIUM, PLUTONIUM_2))
    state = play(state, PlaceMain(Space.DESIGN_BOMB, (ENGINEER, SCIENTIST)), PickBomb(1))
    assert state.players[0].hand == (PLUTONIUM_2,)  # p.11


def test_test_bomb_scores() -> None:
    state = start(
        supply=Workers(engineers=2, scientists=2),
        plutonium=8,
        hand=(PLUTONIUM, PLUTONIUM_2),
    )
    state = play(state, BuildBomb(0, (ENGINEER, SCIENTIST)), BuildBomb(0, (ENGINEER, SCIENTIST)))
    assert state.players[0].score == 20 and state.players[0].plutonium == 0
    state = play(state, TestBomb(0))
    # 8 点の爆弾を失い、2 人戦の札は 6、残りは 12 → 24(p.4, p.15)
    assert state.players[0].score == 6 + 24


def test_load_bomb() -> None:
    state = start(
        supply=Workers(engineers=1, scientists=1), plutonium=4, hand=(PLUTONIUM,), bombers=1
    )
    state = play(state, BuildBomb(0, (ENGINEER, SCIENTIST)), LoadBomb(0))
    player = state.players[0]
    assert (player.score, player.money, player.bombers) == (13, 8, 0)  # p.15, p.16


def test_game_ends_at_goal() -> None:
    state = start(score=70)
    assert RULES.is_terminal(state) and RULES.outcome(state) == "win"  # p.16
    assert RULES.legal_moves(state) == []
