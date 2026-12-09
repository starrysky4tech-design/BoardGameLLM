"""公開情報の追跡。追跡経由の視点が、全情報から作った視点と毎手一致することを確かめる。"""

import random

import pytest

from bglm.plugins.jaipur.logic.engine import Engine
from bglm.plugins.jaipur.logic.knowledge import KnowledgeTracker, event_for_opponent
from bglm.plugins.jaipur.logic.models import Action, ActionKind, PublicEvent
from bglm.plugins.jaipur.logic.ruleset import load_rules
from bglm.plugins.jaipur.logic.simulation import play_match, random_policy
from plugins.jaipur.support.states import CA, CL, DI, GO, SP, L

R = load_rules()


def test_tracker_matches_full_info_view_300_matches() -> None:
    """無作為の300マッチで 追跡の視点が全情報の視点と毎手一致する"""
    # 1000 マッチでも確認済み(2026-12-09)。単体テストの時間のため 300 にしている
    for seed in range(300):
        play_match(R, (random_policy, random_policy), seed, verify_views=True, first=seed % 2)


def test_tracker_matches_for_rounds_to_win_1_and_3() -> None:
    """先取数が1と3でも追跡は一致する"""
    for rounds in (1, 3):
        rules = load_rules(rounds_to_win=rounds)
        for seed in range(20):
            play_match(rules, (random_policy, random_policy), seed, verify_views=True)


def started() -> tuple[KnowledgeTracker, Engine]:
    eng = Engine()
    s = eng.new_match(R, 1, 0)
    t = KnowledgeTracker(R, 0)
    t.start_round(
        s.hands[0], s.herds[0], len(s.hands[1]), s.herds[1], s.market, len(s.deck), 0, (0, 0)
    )
    return t, eng


def test_tracker_start_unseen_sum_equals_deck_plus_opp_hand() -> None:
    """開始時の不明札の内訳の合計は 山札と相手の手札の枚数に等しい"""
    t, _ = started()
    assert sum(t.unseen) == t.deck_size + t.opp_hand_size


def test_event_before_start_rejected() -> None:
    """開始前のイベントは拒否する"""
    t = KnowledgeTracker(R, 0)
    ev = PublicEvent(1, Action(ActionKind.TAKE_CAMELS), (), (), None, None, False)
    with pytest.raises(ValueError):
        t.observe(ev)


def test_taking_card_not_in_market_rejected() -> None:
    """市場に無い札を取ったイベントは拒否する"""
    t, _ = started()
    t.market = [CA, CA, CA, L, L]
    ev = PublicEvent(1, Action(ActionKind.TAKE_ONE, good=DI), (CL,), (), None, None, False)
    with pytest.raises(ValueError):
        t.observe(ev)


def test_wrong_top_token_value_rejected() -> None:
    """山の一番上と違うトークンの値は拒否する"""
    t, _ = started()
    t.my_hand = [DI, DI, GO]
    t.unseen = list(t.unseen)  # 内訳は触らない。トークンの照合で止まることだけ見る
    ev = PublicEvent(0, Action(ActionKind.SELL, good=DI, count=2), (), (5, 5), None, None, False)
    with pytest.raises(ValueError):
        t.observe(ev)


def test_refill_of_card_not_unseen_rejected() -> None:
    """補充の札が不明札に残っていないイベントは拒否する"""
    t, _ = started()
    t.market = [CA, L, L, L, L]
    t.unseen = list(t.unseen)
    t.unseen[DI] = 0  # ダイヤは山札にも相手の手札にも残っていない、という知識
    t.unseen[CA] += 0
    ev = PublicEvent(1, Action(ActionKind.TAKE_CAMELS), (DI,), (), None, None, False)
    with pytest.raises(ValueError):
        t.observe(ev)  # 補充されたはずの無いダイヤが出た → 負の枚数


def test_opponent_bonus_value_hidden() -> None:
    """相手のボーナスの値は追跡に渡さない"""
    ev = PublicEvent(0, Action(ActionKind.SELL, good=L, count=3), (), (4, 3, 2), 3, 2, False)
    assert event_for_opponent(ev).bonus_value is None
    assert ev.bonus_value == 2


def test_hidden_take_only_for_opponent() -> None:
    """何を取ったか分からない取り方は相手の手でだけ受ける"""
    t, _ = started()
    # 市場の 5 枚のうち 1 枚が減り、補充 1 枚が山札から来た、という相手の手(内訳は不明のまま)
    refill = next(c for c in (L, SP, CL, GO, DI) if t.unseen[c] > 0)
    hidden = PublicEvent(
        1, Action(ActionKind.TAKE_ONE), (refill,), (), None, None, False, hidden_take=True
    )
    opp_hand, deck = t.opp_hand_size, t.deck_size
    t.observe(hidden)
    assert (t.opp_hand_size, t.deck_size) == (opp_hand + 1, deck - 1)
    mine = PublicEvent(
        0, Action(ActionKind.TAKE_ONE), (L,), (), None, None, False, hidden_take=True
    )
    with pytest.raises(ValueError):
        t.observe(mine)


def test_tracker_invariants_hold_in_random_play() -> None:
    """ランダムに打つ間 不変条件は破れない"""
    rng = random.Random(5)
    t, eng = started()
    s = eng.new_match(R, 1, 0)
    for _ in range(30):
        if s.round_done:
            break
        ev = eng.apply(s, rng.choice(eng.legal_actions(s)))
        t.observe(ev if ev.player == 0 else event_for_opponent(ev))
