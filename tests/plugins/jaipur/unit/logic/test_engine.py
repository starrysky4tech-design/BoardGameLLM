"""ルールの進行。期待値は公開ルール(準備、取る、ラクダ、交換、売る、ラウンドの終了、勝者)の記述から手で書いた。"""

import random

import pytest

from bglm.plugins.jaipur.logic.engine import Engine, bonus_size_for
from bglm.plugins.jaipur.logic.models import Action, ActionKind, CardType, Earned
from bglm.plugins.jaipur.logic.ruleset import load_rules
from plugins.jaipur.support.states import CA, CL, DI, GO, SI, SP, L, make_state

R = load_rules()
E = Engine()


def total_cards(s) -> int:  # type: ignore[no-untyped-def]
    return len(s.deck) + len(s.market) + sum(len(h) for h in s.hands) + sum(s.herds) + len(s.sold)


# ---- 準備 ----


def test_setup_market_deck_hands_and_herds() -> None:
    """準備 市場5枚にラクダ3枚以上で 山札は40枚 手札と群れで5枚ずつ"""
    for seed in range(30):
        s = E.new_match(R, seed, first=seed % 2)
        assert len(s.market) == 5
        assert s.market.count(CA) >= 3
        assert len(s.deck) == 40  # 55 - 市場 5 - 配り 10
        for seat in (0, 1):
            assert len(s.hands[seat]) + s.herds[seat] == 5
            assert CA not in s.hands[seat]
        assert total_cards(s) == 55
        assert s.to_move == s.round_first == seed % 2


def test_setup_is_reproducible_from_seed() -> None:
    """準備 同じ種からは同じ配りになる"""
    a, b = E.new_match(R, 5, 0), E.new_match(R, 5, 0)
    assert (a.deck, a.market, a.hands) == (b.deck, b.market, b.hands)
    assert E.new_match(R, 6, 0).deck != a.deck


# ---- 取る ----


def test_take_one_refills_from_deck_top() -> None:
    """商品を1枚取ると手札が増え 山札の一番上が市場に補充される"""
    s = make_state(hand0=[L], market=[CA, CA, CA, SP, GO], deck=[DI, CL])  # 末尾 CL が一番上
    ev = E.apply(s, Action(ActionKind.TAKE_ONE, good=SP))
    assert s.hands[0] == [L, SP]
    assert sorted(s.market) == sorted([CA, CA, CA, GO, CL])
    assert ev.refill == (CL,)
    assert s.deck == [DI]
    assert s.to_move == 1


def test_take_camels_takes_all_and_refills_same_count() -> None:
    """ラクダを取ると市場のラクダが全部群れに入り 同じ枚数が補充される"""
    s = make_state(market=[CA, CA, CA, L, SP], deck=[DI, DI, GO, CL, SI])
    ev = E.apply(s, Action(ActionKind.TAKE_CAMELS))
    assert s.herds[0] == 3
    assert len(s.market) == 5 and CA not in s.market
    assert len(ev.refill) == 3
    assert len(s.deck) == 2


# ---- 交換 ----


def test_exchange_swaps_market_and_hand() -> None:
    """交換で市場と手札の札が入れ替わる"""
    s = make_state(hand0=[CL, CL], market=[L, SP, SI, CA, CA])
    a = Action(ActionKind.EXCHANGE, take=(1, 1, 0, 0, 0, 0), give=(0, 0, 2, 0, 0, 0, 0))
    E.apply(s, a)
    assert sorted(s.hands[0]) == sorted([L, SP])
    assert sorted(s.market) == sorted([SI, CA, CA, CL, CL])


def test_exchange_with_camels_reduces_herd() -> None:
    """ラクダを出す交換で群れが減り 手札が増える"""
    s = make_state(hand0=[CL], market=[L, SP, SI, GO, DI], herds=(2, 0))
    a = Action(ActionKind.EXCHANGE, take=(1, 1, 0, 0, 0, 0), give=(0, 0, 1, 0, 0, 0, 1))
    E.apply(s, a)
    assert s.herds[0] == 1
    assert sorted(s.hands[0]) == sorted([L, SP])
    assert sorted(s.market) == sorted([SI, GO, DI, CL, CA])


# ---- 売る ----


def test_sell_three_leather_tokens_and_bonus() -> None:
    """革3枚を売ると トークンは上から4 3 2で 3枚のボーナスを1枚取る"""
    s = make_state(hand0=[L, L, L, SP])
    ev = E.apply(s, Action(ActionKind.SELL, good=L, count=3))
    assert ev.tokens == (4, 3, 2)
    assert sum(s.earned[0].goods) == 9
    assert ev.bonus_size == 3
    assert ev.bonus_value in (1, 2, 3)
    assert s.hands[0] == [SP]
    assert s.sold == [L, L, L]


def test_bonus_size_by_sold_count() -> None:
    """2枚売りにボーナスは無く 4枚売りは4の区分 5枚以上は5の区分"""
    assert [bonus_size_for(n) for n in (1, 2, 3, 4, 5, 6, 7)] == [None, None, 3, 4, 5, 5, 5]
    s = make_state(hand0=[DI, DI])
    ev = E.apply(s, Action(ActionKind.SELL, good=DI, count=2))
    assert ev.tokens == (7, 7) and ev.bonus_size is None
    s = make_state(hand0=[SP] * 5)
    ev = E.apply(s, Action(ActionKind.SELL, good=SP, count=5))
    assert ev.tokens == (5, 3, 3, 2, 2) and ev.bonus_size == 5
    s = make_state(hand0=[L] * 6)
    ev = E.apply(s, Action(ActionKind.SELL, good=L, count=6))
    assert ev.tokens == (4, 3, 2, 1, 1, 1) and ev.bonus_size == 5


def test_sell_takes_only_remaining_tokens() -> None:
    """山のトークンが足りないときは残りの分だけ取る"""
    s = make_state(hand0=[DI, DI, DI])
    s.goods_piles[DI] = [5]
    ev = E.apply(s, Action(ActionKind.SELL, good=DI, count=3))
    assert ev.tokens == (5,)


def test_no_bonus_when_bonus_pile_empty() -> None:
    """ボーナスの山が空なら ボーナスは取れない"""
    s = make_state(hand0=[L, L, L])
    s.bonus_piles[3] = []
    ev = E.apply(s, Action(ActionKind.SELL, good=L, count=3))
    assert ev.bonus_size is None


# ---- ラウンドの終了 ----


def test_three_empty_piles_end_round() -> None:
    """商品トークンの山が3つ空になるとラウンドが終わる"""
    s = make_state(hand0=[SI, SI])
    s.goods_piles[DI] = []
    s.goods_piles[GO] = []
    s.goods_piles[SI] = [5, 5]
    ev = E.apply(s, Action(ActionKind.SELL, good=SI, count=2))
    assert ev.round_over and s.round_done


def test_two_empty_piles_do_not_end_round() -> None:
    """2つ空なだけではラウンドは続く"""
    s = make_state(hand0=[SI, SI])
    s.goods_piles[DI] = []
    s.goods_piles[SI] = [5, 5]
    ev = E.apply(s, Action(ActionKind.SELL, good=SI, count=2))
    assert not ev.round_over


def test_empty_deck_on_refill_ends_round() -> None:
    """補充が要るのに山札が空ならラウンドが終わる"""
    s = make_state(market=[CA, CA, CA, L, SP], deck=[])
    ev = E.apply(s, Action(ActionKind.TAKE_ONE, good=L))
    assert ev.round_over


def test_last_deck_card_filling_market_continues() -> None:
    """山札の最後の1枚で市場が埋まったときは続く"""
    s = make_state(market=[CA, CA, CA, L, SP], deck=[GO])
    ev = E.apply(s, Action(ActionKind.TAKE_ONE, good=L))
    assert not ev.round_over and s.deck == []
    # 次に補充が要る手でラウンドが終わる
    ev2 = E.apply(s, Action(ActionKind.TAKE_ONE, good=SP))
    assert ev2.round_over


def test_no_move_after_round_end() -> None:
    """終了したラウンドに手は打てない"""
    s = make_state(market=[CA, CA, CA, L, SP], deck=[])
    E.apply(s, Action(ActionKind.TAKE_ONE, good=L))
    with pytest.raises(ValueError):
        E.apply(s, Action(ActionKind.TAKE_CAMELS))


def test_illegal_move_rejected() -> None:
    """不正な手は拒否する"""
    s = make_state(hand0=[SI])
    with pytest.raises(ValueError):
        E.apply(s, Action(ActionKind.SELL, good=SI, count=1))


# ---- 勝者 ----


def finished(herds=(0, 0), e0=None, e1=None):  # type: ignore[no-untyped-def]
    s = make_state(herds=herds)
    s.round_done = True
    s.earned = [e0 or Earned(), e1 or Earned()]
    for e in s.earned:
        e.camel_bonus_value = 5  # ラクダトークンの点(ruleset.json の camel_bonus)
    return s


def test_camel_bonus_goes_to_larger_herd() -> None:
    """ラクダが多い側だけがボーナス5点を得る"""
    s = finished(herds=(5, 3), e0=Earned(goods=[5]), e1=Earned(goods=[9]))
    r = E.settle_round(s)
    assert r.camel_bonus_to == 0
    assert r.scores == (10, 9)
    assert r.winner == 0 and r.decided_by == "score"


def test_equal_herds_give_no_camel_bonus() -> None:
    """ラクダが同数なら誰も得ない"""
    s = finished(herds=(4, 4), e0=Earned(goods=[5]), e1=Earned(goods=[6]))
    r = E.settle_round(s)
    assert r.camel_bonus_to is None
    assert r.scores == (5, 6) and r.winner == 1


def test_tie_broken_by_bonus_token_count() -> None:
    """同点ならボーナストークンの多い側が勝つ"""
    s = finished(e0=Earned(goods=[7], bonus=[(3, 3)]), e1=Earned(goods=[10]))
    r = E.settle_round(s)
    assert r.scores == (10, 10)
    assert r.winner == 0 and r.decided_by == "bonus_count"


def test_tie_broken_by_goods_token_count() -> None:
    """ボーナスも同数なら商品トークンの多い側が勝つ"""
    s = finished(e0=Earned(goods=[5, 5]), e1=Earned(goods=[10]))
    r = E.settle_round(s)
    assert r.winner == 0 and r.decided_by == "goods_count"


def test_camel_token_counts_as_bonus_is_configurable() -> None:
    """ラクダトークンを同点判定のボーナスに数えるかは設定で切り替わる"""

    # 得点 10-10。席 0 はラクダトークン(5 点)+ 商品 1 枚(5 点)、席 1 は商品 2 枚(5 点 + 5 点)。
    def run(counts: bool):  # type: ignore[no-untyped-def]
        s = finished(herds=(2, 0), e0=Earned(goods=[5]), e1=Earned(goods=[5, 5]))
        s.rules = load_rules(camel_token_counts_as_bonus=counts)
        return E.settle_round(s)

    assert run(False).decided_by == "goods_count" and run(False).winner == 1
    assert run(True).decided_by == "bonus_count" and run(True).winner == 0


def test_full_tie_goes_to_seat_one_unverified() -> None:
    """完全な同点は席1の勝ち 未確認の暫定"""
    s = finished(e0=Earned(goods=[5]), e1=Earned(goods=[5]))
    r = E.settle_round(s)
    assert r.winner == 1 and r.decided_by == "tie"


def test_settle_only_once_per_round() -> None:
    """確定は1ラウンドに1回だけ"""
    s = finished()
    E.settle_round(s)
    with pytest.raises(ValueError):
        E.settle_round(s)


# ---- マッチ ----


def test_loser_starts_next_round_and_wins_carry() -> None:
    """負けた側が次のラウンドの先手になり 勝利数は引き継がれる"""
    s = E.new_match(R, 3, first=0)
    s.round_done = True
    s.earned[0].goods = [9]
    s.earned[1].goods = [1]
    E.settle_round(s)  # 席 0 の勝ち
    assert E.match_winner(s) is None
    E.next_round(s)
    assert s.round_no == 2 and s.round_first == 1 and s.to_move == 1
    assert s.round_wins == [1, 0]
    assert total_cards(s) == 55 and not s.round_done


def test_match_decided_at_rounds_to_win() -> None:
    """先取数に届くとマッチが決まり 次のラウンドには進めない"""
    s = E.new_match(load_rules(rounds_to_win=1), 3, first=0)
    s.round_done = True
    s.earned[0].goods = [9]
    E.settle_round(s)
    assert E.match_winner(s) == 0
    with pytest.raises(ValueError):
        E.next_round(s)


def test_random_play_conserves_55_cards_and_ends() -> None:
    """無作為に打っても札の総数は55で ラウンドは必ず終わる"""
    rng = random.Random(11)
    for seed in range(60):
        s = E.new_match(R, seed, seed % 2)
        while not s.round_done:
            E.apply(s, rng.choice(E.legal_actions(s)))
            assert total_cards(s) == 55
            assert all(len(h) <= 7 for h in s.hands)
            assert all(c != CardType.CAMEL for h in s.hands for c in h)
