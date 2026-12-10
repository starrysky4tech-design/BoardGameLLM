"""次の盤面からの推定。期待値は、公開ルールの手の効果(data/ruleset.json の source)から手で作る。"""

import random

from bglm.plugins.jaipur.logic.engine import Engine
from bglm.plugins.jaipur.logic.inference import Explanation, Observation, explain
from bglm.plugins.jaipur.logic.knowledge import KnowledgeTracker, event_for_opponent
from bglm.plugins.jaipur.logic.models import (
    BONUS_SIZES,
    GOODS,
    Action,
    ActionKind,
    CardType,
    GameState,
    PublicEvent,
)
from bglm.plugins.jaipur.logic.ruleset import load_rules
from plugins.jaipur.support.states import CA, CL, DI, GO, SI, SP, L

R = load_rules()
FULL = (9, 7, 7, 5, 5, 5)  # トークンの山の初めの枚数(革、香辛料、布、銀、金、ダイヤ)
BONUS = (7, 6, 5)


def tracker(market: list[CardType], opp_herd: int = 0) -> KnowledgeTracker:
    t = KnowledgeTracker(R, 0)
    hand = [L, SP, CL, SI, SI]
    # 配った直後: 手札 + 群れ = 5 枚ずつ、市場 5 枚、山札は 55 - 15 = 40 枚
    t.start_round(hand, 0, 5 - opp_herd, opp_herd, market, 40, 1)
    return t


def seen(
    market: list[CardType],
    hand: int = 5,
    herd: int = 0,
    deck: int = 40,
    goods: tuple[int, ...] = FULL,
    bonus: tuple[int, int, int] = BONUS,
) -> Observation:
    return Observation(tuple(market), hand, herd, deck, goods, bonus)


def opp_actions(found: tuple[Explanation, ...]) -> list[Action]:
    return [e.opp_event.action for e in found]


def test_taking_one_card_is_determined_by_the_market() -> None:
    # 金が 1 枚減り、補充で香辛料が出た。相手の手札は 5 → 6、山札は 40 → 39
    t = tracker([GO, DI, L, L, CL])
    found = explain(t, None, seen([SP, DI, L, L, CL], hand=6, deck=39))
    assert opp_actions(found) == [Action(ActionKind.TAKE_ONE, good=GO)]
    assert found[0].opp_event.refill == (SP,)
    assert found[0].tracker.opp_known[GO] == 1


def test_same_card_refilled_leaves_several_candidates() -> None:
    # 市場が変わらない: 取った種類と同じ札が補充された。どれを取ったかは分からない
    t = tracker([GO, DI, L, L, CL])
    found = explain(t, None, seen([GO, DI, L, L, CL], hand=6, deck=39))
    taken = {e.opp_event.action.good for e in found}
    assert taken == {GO, DI, L, CL}


def test_taking_camels() -> None:
    # ラクダ 2 枚をすべて取り、2 枚補充される。群れ 0 → 2、手札は変わらない
    t = tracker([CA, CA, L, SP, CL])
    found = explain(t, None, seen([GO, DI, L, SP, CL], herd=2, deck=38))
    assert opp_actions(found) == [Action(ActionKind.TAKE_CAMELS)]


def test_selling_is_read_from_the_token_pile() -> None:
    # 革の山が 2 枚減り、手札が 5 → 3。市場と山札は変わらない
    t = tracker([GO, DI, L, L, CL])
    found = explain(t, None, seen([GO, DI, L, L, CL], hand=3, goods=(7, 7, 7, 5, 5, 5)))
    assert opp_actions(found) == [Action(ActionKind.SELL, good=L, count=2)]
    assert found[0].opp_event.tokens == (4, 3)


def test_exchange_with_camels() -> None:
    # 相手がラクダ 2 枚を出して、金とダイヤを取る。手札 3 → 5、群れ 2 → 0、山札は変わらない
    t = tracker([GO, DI, L, L, CL], opp_herd=2)
    found = explain(t, None, seen([CA, CA, L, L, CL], hand=5))
    want = Action(ActionKind.EXCHANGE, take=(0, 0, 0, 0, 1, 1), give=(0, 0, 0, 0, 0, 0, 2))
    assert opp_actions(found) == [want]


def test_observation_that_no_move_explains_is_empty() -> None:
    # 相手の手札が増えたのに、山札も群れも市場も変わらない
    t = tracker([GO, DI, L, L, CL])
    assert explain(t, None, seen([GO, DI, L, L, CL], hand=6)) == ()


def test_my_unseen_refill_is_inferred_from_the_market() -> None:
    # 自分が金を取り(補充は見ていない)、相手がラクダでない札を取らずに、ラクダ 1 枚を取った。
    # 市場: 金が消え、香辛料(自分の補充)が入り、ラクダ → 布(相手の補充)
    t = tracker([GO, CA, L, L, CL])
    mine = PublicEvent(0, Action(ActionKind.TAKE_ONE, good=GO), (), (), None, None, False)
    found = explain(t, mine, seen([SP, CL, L, L, CL], herd=1, deck=38))
    assert opp_actions(found) == [Action(ActionKind.TAKE_CAMELS)]
    # 自分の補充と相手の補充の分け方は 2 通りあるが、知識は同じになる
    assert found[0].my_event is not None and found[0].my_event.refill in ((SP,), (CL,))


def observation_of(s: GameState) -> Observation:
    return Observation(
        market=tuple(s.market),
        opp_hand_size=len(s.hands[1]),
        opp_herd=s.herds[1],
        deck_size=len(s.deck),
        goods_left=tuple(len(s.goods_piles[t]) for t in GOODS),
        bonus_left=(len(s.bonus_piles[3]), len(s.bonus_piles[4]), len(s.bonus_piles[5])),
    )


def test_true_move_is_always_among_the_candidates() -> None:
    """無作為の対局で、実際に起きた手の知識が、候補に必ず含まれる。"""
    assert BONUS_SIZES == (3, 4, 5)
    engine = Engine()
    rng = random.Random(0)
    checked = unique = 0
    for seed in range(40):
        s = engine.new_match(R, seed, 0)
        t = KnowledgeTracker(R, 0)
        t.start_round(s.hands[0], s.herds[0], len(s.hands[1]), s.herds[1], s.market, len(s.deck), 0)
        while not s.round_done:
            mine = engine.apply(s, rng.choice(engine.legal_actions(s)))
            if s.round_done:
                break
            theirs = engine.apply(s, rng.choice(engine.legal_actions(s)))
            if s.round_done:
                break
            found = explain(t, mine, observation_of(s))
            t.observe(mine)
            t.observe(event_for_opponent(theirs))
            truth = [e for e in found if _same(e.tracker, t)]
            assert truth, (seed, mine, theirs)
            checked += 1
            unique += len(found) == 1
    assert checked > 100 and unique > checked / 3


def _same(a: KnowledgeTracker, b: KnowledgeTracker) -> bool:
    return (
        sorted(a.market) == sorted(b.market)
        and a.unseen == b.unseen
        and a.opp_known == b.opp_known
        and a.my_known_to_opp == b.my_known_to_opp
        and sorted(a.my_hand) == sorted(b.my_hand)
    )
