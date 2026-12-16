"""追跡(`logic/tracking.py`): 相手の裏のカードと選択を候補に展開し、画面の観測で絞る(ルールは p.4)。"""

from dataclasses import replace

from tests.plugins.coltexpress.support.states import bandit, state

from bglm.plugins.coltexpress.logic import tracking
from bglm.plugins.coltexpress.logic.models import (
    Card,
    Character,
    ColtState,
    MoveTo,
    Phase,
    PlayedCard,
    Spot,
    Stage,
)
from bglm.plugins.coltexpress.logic.rules import ColtRules
from bglm.plugins.coltexpress.logic.tracking import CarSight, Node, PlayerSight, Sight

RULES = ColtRules()


def _start(*stack: PlayedCard) -> ColtState:
    """ドク(車両 1)とジャンゴ(自分、車両 0 の屋根)の実行フェイズ。保安官は車両 0。"""
    base = state(bandit(Character.DOC, 1), bandit(Character.DJANGO, 0, roof=True), me=1, marshal=0)
    return RULES.advance(replace(base, phase=Phase.EXECUTION, stack=stack))


def _spots(nodes: list[Node]) -> set[tuple[Spot, ...]]:
    return {tuple(b.spot for b in n.state.players) for n in nodes}


def _car(position: int, index: int, inside: tuple[str, ...], **values: object) -> CarSight:
    default = CarSight(position, index, (), inside, None, None)
    return replace(default, **values)  # type: ignore[arg-type]


def test_an_unknown_card_is_expanded_and_narrowed_by_the_cars_on_screen() -> None:
    initial = [Node(_start(PlayedCard(0, None)))]
    # ドクが車両 1 から 2 へ移動した画面
    moved = Sight(cars=(_car(0, 1, ()), _car(1, 2, ("doc",))))

    found = tracking.narrow(RULES, initial, moved)

    assert found is not None
    assert _spots(found) == {(Spot(2), Spot(0, roof=True))}


def test_the_shown_card_removes_the_other_kinds() -> None:
    initial = [Node(_start(PlayedCard(0, None)))]
    sight = Sight(card=(Card.MOVE, "doc"))

    found = tracking.narrow(RULES, initial, sight)

    assert found is not None
    assert all(
        (n.state.pending is not None and n.state.pending.stage is Stage.MOVE)
        or (0, Card.MOVE) in n.resolved
        for n in found
    )
    assert any(n.state.phase is Phase.DEAL for n in found)  # 移動を終えた候補も残る


def test_a_sight_that_fits_nothing_is_not_used() -> None:
    initial = [Node(_start(PlayedCard(0, None)))]

    assert tracking.narrow(RULES, initial, Sight(cars=(_car(0, 0, ("tuco",)),))) is None


def test_a_car_under_a_marker_may_hide_someone_but_never_adds_one() -> None:
    current = _start()  # ドクは車両 1 の車内、ジャンゴは車両 0 の屋根

    assert not tracking.cars_match(current, (_car(0, 1, ()),))
    assert tracking.cars_match(current, (_car(0, 1, (), covered=True),))
    assert not tracking.cars_match(current, (_car(0, 1, ("django",), covered=True),))


def test_players_are_compared_only_where_they_were_read() -> None:
    current = _start()

    assert tracking.players_match(current, (PlayerSight("doc", None, 0, None),))
    assert not tracking.players_match(current, (PlayerSight("doc", None, 1, None),))


def test_my_choice_is_not_expanded() -> None:
    mine = _start(PlayedCard(1, Card.MOVE))

    assert mine.pending is not None and mine.pending.actor == mine.me
    assert tracking.successors(RULES, Node(mine)) == []
    after = tracking.choose(RULES, Node(mine), MoveTo(1))
    assert after.resolved == ((1, Card.MOVE),)
    assert after.state.players[1].spot == Spot(1, roof=True)


def test_candidates_that_can_no_longer_show_my_card_are_not_expanded() -> None:
    current = _start(PlayedCard(0, None), PlayedCard(1, Card.MOVE))

    waiting = tracking.reach(RULES, [Node(current)], awaiting=(1, Card.MOVE))
    gone = tracking.reach(RULES, [Node(current)], awaiting=(1, Card.ROB))

    assert waiting is not None and any(
        n.state.pending and n.state.pending.actor == 1 for n in waiting
    )
    assert gone == [Node(current)]


def test_cards_of_a_later_turn_than_shown_are_not_expanded() -> None:
    later = replace(PlayedCard(0, None), turn=1)
    current = _start(PlayedCard(0, None), later)

    reached = tracking.reach(RULES, [Node(current)], turn=0)

    assert reached is not None
    assert all(later in n.state.stack for n in reached)


def test_a_bandit_missing_while_moving_is_not_evidence() -> None:
    current = _start()  # ドクは車両 1 の車内
    empty = (_car(0, 1, (), marshal=False),)  # 移動の途中で、ドクがどの車両にも映らない

    assert not tracking.cars_match(current, empty)
    assert tracking.cars_match(current, empty, moving=True)
    # 映っている人は、移動中でも根拠にする
    assert not tracking.cars_match(current, (_car(0, 1, ("django",)),), moving=True)


def test_a_card_that_ends_without_a_choice_can_still_be_on_screen() -> None:
    # ドクが移動した後、ジャンゴの殴打は相手がいないので、選択なしで終わる
    initial = [Node(_start(PlayedCard(0, None), PlayedCard(1, Card.PUNCH)))]
    shown = Sight(card=(Card.PUNCH, "django"), cars=(_car(0, 1, ()), _car(1, 2, ("doc",))))

    found = tracking.narrow(RULES, initial, shown)

    assert found is not None
    assert all(n.state.phase is Phase.DEAL for n in found)


def test_someone_may_be_hidden_behind_a_bandit_who_is_shown() -> None:
    # ドクとジャンゴが同じ車内にいて、片方がもう片方の陰に完全に隠れる
    current = state(bandit(Character.DOC, 1), bandit(Character.DJANGO, 1), me=1, marshal=0)

    assert tracking.cars_match(current, (_car(0, 1, ("django",), marshal=False),))
    assert not tracking.cars_match(current, (_car(0, 1, (), marshal=False),))
    assert not tracking.cars_match(current, (_car(0, 1, ("tuco",), marshal=False),))


def test_a_selection_in_progress_is_expanded_even_if_the_next_card_is_of_a_later_turn() -> None:
    # 相手(ドク)の移動を選んでいる最中。解決中のカードは場から外れ、場の先頭は次のターンのカード。
    # 先頭が先のターンでも、いま選んでいるカードは今のターンのものなので、選択の先へ展開する
    current = _start(PlayedCard(0, Card.MOVE), replace(PlayedCard(1, None), turn=1))
    assert current.pending is not None and current.pending.actor == 0
    assert [p.turn for p in current.stack] == [1]

    reached = tracking.reach(RULES, [Node(current)], turn=0)

    assert reached is not None and len(reached) > 1
    assert any(n.state.players[0].spot != current.players[0].spot for n in reached)


def test_a_head_card_of_a_later_turn_still_stops_when_nothing_is_being_selected() -> None:
    later = replace(PlayedCard(0, None), turn=1)
    current = _start(later)
    assert current.pending is None

    assert tracking.reach(RULES, [Node(current)], turn=0) == [Node(current)]


def test_my_draw_turn_shows_only_my_circle() -> None:
    # ドクの移動を解決中の候補。画面は、自分(ジャンゴ)が「3 枚引く」の番で、解決中のカードが無く、
    # 手番の丸だけが自分になっている
    node = Node(_start(PlayedCard(0, Card.MOVE)))

    assert tracking.matches(node, Sight(active="django"))
    # 自分以外の丸は、解決中の持ち主(ドク)と違えば合わない
    assert not tracking.matches(node, Sight(active="tuco"))
    # 解決中のカードが読めているときは、自分の丸でも持ち主と違えば合わない
    assert not tracking.matches(node, Sight(active="django", card=(Card.MOVE, "doc")))
    assert tracking.matches(node, Sight(active="doc", card=(Card.MOVE, "doc")))


def test_board_only_merges_the_candidates_that_differ_only_in_the_resolved_card() -> None:
    # 配り直しへの展開は、直前に解決したカードを区別すると上限を超えた(実機 20261215)
    after = _start()
    nodes = [Node(after), Node(after, ((0, Card.MOVE),))]

    apart = tracking.reach(RULES, nodes)
    merged = tracking.reach(RULES, nodes, board_only=True)

    assert apart is not None and merged is not None
    assert (len(apart), len(merged)) == (2, 1)


def test_unobserved_bullets_ignore_opponents_and_neutral_but_keep_mine() -> None:
    base = _start()
    me = base.me
    shot = replace(
        base,
        neutral_bullets=2,
        players=tuple(
            replace(p, bullets_received=3 if i != me else 1) for i, p in enumerate(base.players)
        ),
    )
    dropped = tracking.unobserved_bullets_dropped(shot)

    assert dropped.neutral_bullets == 0
    for i, p in enumerate(dropped.players):
        assert p.bullets_received == (1 if i == me else 0)  # 自分の弾は区別を残す
    # 撃たれた相手だけが違う盤面は、同じとみなす
    other = replace(
        shot,
        players=tuple(
            replace(p, bullets_received=0 if i != me else 1) for i, p in enumerate(shot.players)
        ),
    )
    assert tracking.unobserved_bullets_dropped(other) == dropped
    # 自分の弾が違えば、別の盤面のまま
    mine_differs = replace(
        shot,
        players=tuple(
            replace(p, bullets_received=2) if i == me else p for i, p in enumerate(shot.players)
        ),
    )
    assert tracking.unobserved_bullets_dropped(mine_differs) != dropped


def test_reach_merges_candidates_that_differ_only_in_bullets_the_opponent_received() -> None:
    base = _start()
    opponent = 1 - base.me
    shot = replace(
        base,
        players=tuple(
            replace(p, bullets_received=2) if i == opponent else p
            for i, p in enumerate(base.players)
        ),
    )
    reached = tracking.reach(RULES, [Node(base), Node(shot)])

    assert reached is not None and len(reached) == 1
