"""合法手。期待値はルール(取る・ラクダ・交換・売る)の記述から手で書いた。"""

import random

from bglm.plugins.jaipur.logic.actions import is_legal, legal_actions
from bglm.plugins.jaipur.logic.engine import Engine
from bglm.plugins.jaipur.logic.models import Action, ActionKind
from bglm.plugins.jaipur.logic.ruleset import load_rules
from plugins.jaipur.support.states import CA, CL, DI, GO, SI, SP, L, make_state

R = load_rules()
TAKE_ONE, TAKE_CAMELS, EXCHANGE, SELL = (
    ActionKind.TAKE_ONE,
    ActionKind.TAKE_CAMELS,
    ActionKind.EXCHANGE,
    ActionKind.SELL,
)


def kinds(actions: list[Action], kind: ActionKind) -> list[Action]:
    return [a for a in actions if a.kind == kind]


def test_no_goods_take_when_hand_full_but_camels_ok() -> None:
    """手札が7枚なら商品は取れないがラクダは取れる"""
    hand = [L, L, L, SP, SP, CL, CL]
    acts = legal_actions(R, [CA, CA, CA, L, SP], hand, 0)
    assert not kinds(acts, TAKE_ONE)
    assert Action(TAKE_CAMELS) in acts


def test_no_camel_take_without_camels_in_market() -> None:
    """市場にラクダが無ければラクダは取れない"""
    acts = legal_actions(R, [L, SP, CL, SI, GO], [L], 0)
    assert not kinds(acts, TAKE_CAMELS)
    assert {a.good for a in kinds(acts, TAKE_ONE)} == {L, SP, CL, SI, GO}


def test_silver_needs_two_leather_needs_one() -> None:
    """銀は1枚では売れず 革は1枚から売れる"""
    acts = legal_actions(R, [L, SP, CL, SI, GO], [SI, L], 0)
    sells = {(a.good, a.count) for a in kinds(acts, SELL)}
    assert sells == {(L, 1)}


def test_sell_counts_from_minimum_to_held() -> None:
    """売る枚数は最低枚数から手持ちまで"""
    acts = legal_actions(R, [L, SP, CL, SI, GO], [DI, DI, DI], 0)
    assert {a.count for a in kinds(acts, SELL)} == {2, 3}


def test_exchange_min_two_and_no_same_type() -> None:
    """交換は2枚以上で 同じ種類は取りながら出せない"""
    market = [L, L, SP, CA, CA]
    hand = [L, CL, CL]
    acts = legal_actions(R, market, hand, 0)
    ex = kinds(acts, EXCHANGE)
    assert ex  # 例: 市場の香辛料 1 + 革 1 と、手札の布 2
    for a in ex:
        assert sum(a.take) >= 2
        assert sum(a.take) == sum(a.give)
        assert not any(t and g for t, g in zip(a.take, a.give[:6], strict=True))
    # 革は手札にあるので、市場の革を取りながら手札の革は出せない
    assert not any(a.take[L] and a.give[L] for a in ex)


def test_exchange_cannot_take_camels() -> None:
    """交換でラクダは取れない"""
    acts = legal_actions(R, [CA, CA, CA, L, SP], [CL, CL], 0)
    for a in kinds(acts, EXCHANGE):
        assert len(a.take) == 6  # 取る側はラクダの添字を持たない


def test_camel_exchange_limited_by_hand_size() -> None:
    """ラクダを出す交換は交換後の手札が7枚以下の範囲だけ"""
    market = [L, SP, CL, SI, GO]
    hand = [DI, DI, DI, DI, DI, DI]  # 6 枚。ラクダを出すと 1 枚増えるので 1 頭まで
    acts = legal_actions(R, market, hand, 5)
    camel_counts = {a.give[6] for a in kinds(acts, EXCHANGE)}
    assert camel_counts <= {0, 1}
    assert 1 in camel_counts


def test_enumerated_moves_pass_is_legal_and_others_fail() -> None:
    """列挙された手はすべてis legalで通り 列挙に無い手は通らない"""
    eng = Engine()
    rng = random.Random(7)
    for seed in range(40):
        s = eng.new_match(R, seed, 0)
        for _ in range(25):
            if s.round_done:
                break
            p = s.to_move
            acts = eng.legal_actions(s)
            for a in acts:
                assert is_legal(R, s.market, s.hands[p], s.herds[p], a)
            assert not is_legal(R, s.market, s.hands[p], s.herds[p], Action(SELL, good=SI, count=1))
            eng.apply(s, rng.choice(acts))


def test_legal_moves_have_deterministic_order() -> None:
    """make stateで作った局面の合法手は決定的な並び"""
    s = make_state(hand0=[DI, DI, L], market=[L, SP, CL, SI, GO])
    a1 = legal_actions(R, s.market, s.hands[0], 0)
    a2 = legal_actions(R, s.market, s.hands[0], 0)
    assert a1 == a2 == sorted(a1)
