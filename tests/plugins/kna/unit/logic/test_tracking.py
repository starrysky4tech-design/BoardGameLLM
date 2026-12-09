"""市民の追跡。期待値は、暗殺者の手番の規則(移動の費用、倒す費用、攻撃の費用)から決めている。"""

from bglm.plugins.kna.logic import tracking
from bglm.plugins.kna.logic.board import Board
from bglm.plugins.kna.logic.models import Cell, KnaState, RoundCard
from plugins.kna.support.positions import assassin_turn, board, citizen, king, knight

OPEN = board("......", "......", "......")


def card(assassin_ap: int) -> RoundCard:
    return RoundCard(assassin_ap=assassin_ap, king_ap=1, knight_ap=5, cuffs=False)


def observe(
    state: KnaState,
    citizens: dict[tuple[int, int], int | None],
    assassins: tuple[tuple[int, int], ...] = (),
    knights: tuple[tuple[int, int], ...] | None = None,
    wounds: int = 0,
) -> tracking.Observation:
    """citizens は マス → 見えている市民の番号(None は見分けの付かない見た目)。"""
    assert state.king is not None
    numbers = [p.id for p in state.pieces if p.id >= 8]
    scores = {
        Cell(*cell): {n: 0.5 if seen is None else (0.9 if n == seen else 0.4) for n in numbers}
        for cell, seen in citizens.items()
    }
    kept = [tuple(p.cell) for p in state.pieces if 1 <= p.id <= 7]
    return tracking.Observation(
        king=state.king.cell,
        knights=frozenset(Cell(*c) for c in (kept if knights is None else knights)),
        citizens=frozenset(scores),
        assassins=frozenset(Cell(*c) for c in assassins),
        scores=scores,
        wounds=wounds,
    )


def cells(result: tracking.Tracking) -> dict[int, tuple[int, int]]:
    assert result.state is not None, result.reason
    return {p.id: tuple(p.cell) for p in result.state.pieces if p.id >= 8}


def run(state: KnaState, seen: tracking.Observation, where: Board = OPEN) -> tracking.Tracking:
    return tracking.track(state, seen, where)


def test_appearance_follows_a_moved_citizen() -> None:
    state = assassin_turn(king(5, 2), citizen(8, 0, 0), citizen(9, 0, 2), card=card(5))
    result = run(state, observe(state, {(2, 0): 8, (0, 2): 9}))
    assert cells(result) == {8: (2, 0), 9: (0, 2)}


def test_two_citizens_may_swap_places_when_ap_allows() -> None:
    state = assassin_turn(king(5, 2), citizen(8, 0, 0), citizen(9, 1, 0), card=card(5))
    result = run(state, observe(state, {(0, 0): 9, (1, 0): 8}))
    assert cells(result) == {8: (1, 0), 9: (0, 0)}


def test_movement_beyond_ap_is_not_matched_by_appearance() -> None:
    # 見た目は入れ替わりを示すが、4マスずつ(計8)は AP 5 を超える
    state = assassin_turn(king(5, 2), citizen(8, 0, 0), citizen(9, 4, 0), card=card(5))
    result = run(state, observe(state, {(0, 0): 9, (4, 0): 8}))
    assert cells(result) == {8: (0, 0), 9: (4, 0)}


def test_ambiguous_appearance_is_resolved_by_ap_only_when_unique() -> None:
    state = assassin_turn(king(5, 2), citizen(8, 0, 0), citizen(9, 2, 0), card=card(2))
    # 見分けが付かず、どちらの対応も AP 2 に収まる(1+1 と、3+1 は超える)ので一意
    assert cells(run(state, observe(state, {(1, 0): None, (3, 0): None}))) == {8: (1, 0), 9: (3, 0)}


def test_ambiguous_appearance_and_equal_cost_is_not_guessed() -> None:
    state = assassin_turn(king(5, 2), citizen(8, 0, 0), citizen(9, 2, 0), card=card(5))
    # 中央の2マスへ寄った: どちらがどちらでも費用の合計は 2
    result = run(state, observe(state, {(1, 0): None, (1, 1): None}))
    assert result.state is None


def test_climbing_costs_two_for_a_hidden_citizen() -> None:
    where = board(".R....", "......", "......")
    state = assassin_turn(king(5, 2), citizen(8, 0, 0), card=card(1))
    assert run(state, observe(state, {(1, 0): 8}), where).state is None


def test_revealed_assassin_is_followed_without_appearance() -> None:
    state = assassin_turn(king(5, 2), citizen(8, 0, 0), citizen(9, 0, 2), card=card(3))
    result = run(state, observe(state, {(0, 2): 9}, assassins=((2, 0),)))
    assert cells(result) == {8: (2, 0), 9: (0, 2)}
    assert result.state is not None
    assert [p.revealed for p in result.state.pieces if p.id >= 8] == [True, False]


def test_revealed_assassin_cannot_hide_again() -> None:
    state = assassin_turn(king(5, 2), citizen(8, 0, 0, revealed=True), card=card(5))
    assert run(state, observe(state, {(0, 0): 8})).state is None


def test_killed_knight_and_wound_consume_ap() -> None:
    state = assassin_turn(king(5, 2), knight(1, 1, 0), citizen(8, 0, 0), card=card(3))
    result = run(state, observe(state, {}, assassins=((0, 0),), knights=(), wounds=1))
    assert result.state is not None, result.reason  # 倒す1 + 攻撃2
    assert result.state.wounds == 1
    assert result.state.knights_killed == 1
    assert result.state.piece(1) is None


def test_damage_beyond_ap_is_rejected() -> None:
    state = assassin_turn(king(5, 2), knight(1, 1, 0), citizen(8, 0, 0), card=card(2))
    assert run(state, observe(state, {}, assassins=((0, 0),), knights=(), wounds=1)).state is None


def test_moved_knight_or_missing_citizen_is_rejected() -> None:
    state = assassin_turn(king(5, 2), knight(1, 3, 0), citizen(8, 0, 0), card=card(5))
    assert run(state, observe(state, {(0, 0): 8}, knights=((3, 1),))).state is None
    assert run(state, observe(state, {})).state is None


def test_identify_gives_each_cell_a_different_citizen() -> None:
    scores = {
        Cell(0, 0): {8: 0.9, 9: 0.8},
        Cell(1, 0): {8: 0.95, 9: 0.2},  # 8 はこちらのほうが近い
    }
    assert tracking.identify(sorted(scores), scores) == {Cell(0, 0): 9, Cell(1, 0): 8}
