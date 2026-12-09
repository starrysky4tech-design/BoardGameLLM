"""見えている情報と矛盾しない全情報の状態を 1 つ作る(探索の各反復の入口)。

1. 相手の手札 = `opp_known` + (`unseen` のうち商品だけから無作為に、未公開の枚数)
2. 山札 = `unseen` の残り(ラクダを含む)を無作為に並べたもの
3. ボーナスの値は、区分ごとに `unseen_bonus_values` から無作為に割り当てる
1 は「全体を無作為に並べ、相手の手札にラクダが来ない並びに限る」のと同じ分布になる
(山札のラクダは相手の手札には入らない、というルールから)。
"""

from collections.abc import Mapping, Sequence
from random import Random

from bglm.plugins.jaipur.logic.models import (
    BONUS_SIZES,
    GOODS,
    NUM_CARD_TYPES,
    NUM_GOODS,
    CardType,
    Earned,
    GameState,
    PlayerView,
)
from bglm.plugins.jaipur.logic.ruleset import GameRules


def _bonus_size_of(rules: GameRules, value: int) -> int:
    """ボーナスの値から区分を求める。標準ルールでは区分ごとの値が重ならない(3:1〜3、4:4〜6、5:8〜10)。"""
    for size in BONUS_SIZES:
        if value in rules.bonus_tokens[size - 3]:
            return size
    raise ValueError(f"ボーナスの値 {value} はどの区分にも無い")


def _dummy_goods(count: int, total: int) -> list[int]:
    """枚数と合計点が合う商品トークンの値の列。探索は得点とトークンの枚数しか使わない。"""
    if count <= 0:
        return []
    return [total] + [0] * (count - 1)


def make_search_state(
    rules: GameRules,
    view: PlayerView,
    opp_hand: Sequence[CardType],
    deck: Sequence[CardType],
    opp_bonus: Mapping[int, Sequence[int]],
    bonus_piles: Mapping[int, Sequence[int]],
) -> GameState:
    """視点と、仮定した見えない部分から状態を組み立てる。手番は視点の持ち主。"""
    me, opp = view.me, 1 - view.me

    market_counts = [0] * NUM_CARD_TYPES
    for c in view.market:
        market_counts[c] += 1
    hand_counts = [0] * NUM_CARD_TYPES
    for c in view.my_hand:
        hand_counts[c] += 1
    sold: list[CardType] = []
    for t in CardType:
        n = (
            rules.deck_per_type[t]
            - market_counts[t]
            - hand_counts[t]
            - view.unseen[t]
            - (view.my_herd + view.opp_herd if t == CardType.CAMEL else view.opp_known[t])
        )
        if n < 0:
            raise ValueError("視点の札の数が合わない")
        sold.extend([t] * n)

    my_bonus = [(_bonus_size_of(rules, v), v) for v in view.my_bonus_values]
    my_goods_total = view.my_score - sum(v for _, v in my_bonus)
    opp_bonus_list = [(size, v) for size in BONUS_SIZES for v in opp_bonus.get(size, ())]

    earned = [Earned(camel_bonus_value=rules.camel_bonus) for _ in range(2)]
    earned[me].goods = _dummy_goods(view.my_goods_count, my_goods_total)
    earned[me].bonus = my_bonus
    earned[opp].goods = _dummy_goods(view.opp_goods_count, view.opp_score_visible)
    earned[opp].bonus = opp_bonus_list

    hands: list[list[CardType]] = [[], []]
    hands[me] = list(view.my_hand)
    hands[opp] = list(opp_hand)
    herds = [0, 0]
    herds[me], herds[opp] = view.my_herd, view.opp_herd
    public_hand = [[0] * NUM_GOODS, [0] * NUM_GOODS]
    public_hand[me] = list(view.my_known_to_opp)
    public_hand[opp] = list(view.opp_known)

    return GameState(
        rules=rules,
        deck=list(deck),
        market=list(view.market),
        hands=hands,
        public_hand=public_hand,
        herds=herds,
        goods_piles={t: list(view.goods_piles[t]) for t in GOODS},
        bonus_piles={size: list(bonus_piles[size]) for size in BONUS_SIZES},
        earned=earned,
        sold=sold,
        to_move=me,
        round_first=view.round_first,
        round_wins=[view.round_wins[0], view.round_wins[1]],
        round_no=sum(view.round_wins) + 1,
        round_moves=0,
        deal_seed=0,
    )


class Determinizer:
    def __init__(self, rules: GameRules) -> None:
        self.rules = rules

    def determinize(self, view: PlayerView, rng: Random) -> GameState:
        unknown = view.opp_hand_size - sum(view.opp_known)
        goods_pool = [t for t in GOODS for _ in range(view.unseen[t])]
        if unknown < 0 or len(goods_pool) < unknown:
            raise ValueError(
                f"不明札の商品が足りない(必要 {unknown} 枚、商品の不明札 {len(goods_pool)} 枚)"
            )
        rng.shuffle(goods_pool)
        opp_hand: list[CardType] = [t for t in GOODS for _ in range(view.opp_known[t])]
        opp_hand.extend(goods_pool[:unknown])  # 相手の未公開の手札(ラクダは入らない)

        deck = goods_pool[unknown:] + [CardType.CAMEL] * view.unseen[CardType.CAMEL]
        if len(deck) != view.deck_size:
            raise ValueError(f"山札の枚数が合わない(山札 {view.deck_size}、仮定 {len(deck)})")
        rng.shuffle(deck)

        opp_bonus: dict[int, list[int]] = {}
        bonus_piles: dict[int, list[int]] = {}
        for size in BONUS_SIZES:
            pool = list(view.unseen_bonus_values[size])
            taken = view.opp_bonus_counts[size]
            if len(pool) != view.bonus_left[size] + taken:
                raise ValueError(f"ボーナス(区分 {size})の値の数が残数と合わない")
            rng.shuffle(pool)
            opp_bonus[size] = pool[:taken]
            bonus_piles[size] = pool[taken:]

        return make_search_state(self.rules, view, opp_hand, deck, opp_bonus, bonus_piles)
