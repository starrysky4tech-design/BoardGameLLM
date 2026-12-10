"""次に読めた盤面から、見ていない間の出来事(自分の補充の札と、相手の手)を推定する。

自分の確定から次の自分の手番までに起きるのは「自分の手の補充 → 相手の手 1 つ → その補充」
(02_DESIGN.md 論点 3)。公開される情報を合法な手で説明し、追跡の知識への効果が違う候補を
すべて返す。1 つなら確定。2 つ以上なら再生で確かめる。0 なら説明できないので、呼び出し側は止まる。
ラウンドが終わる手は、次の盤面が対局の画面にならないので候補にしない。
"""

import copy
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, replace
from itertools import combinations_with_replacement

from bglm.plugins.jaipur.logic.engine import bonus_size_for
from bglm.plugins.jaipur.logic.knowledge import KnowledgeTracker
from bglm.plugins.jaipur.logic.models import (
    BONUS_SIZES,
    GOODS,
    NUM_GOODS,
    Action,
    ActionKind,
    CardType,
    PublicEvent,
)


@dataclass(frozen=True)
class Observation:
    """対局の画面から読む公開情報。"""

    market: tuple[CardType, ...]  # 並びは使わない
    opp_hand_size: int
    opp_herd: int
    deck_size: int
    goods_left: tuple[int, ...]  # 商品 6 種のトークンの残り枚数
    bonus_left: tuple[int, int, int]  # ボーナストークン(3・4・5 枚)の残り枚数


@dataclass(frozen=True)
class Explanation:
    my_event: PublicEvent | None  # 補充の札を埋めた自分の手。相手が先手のラウンドの開始では None
    opp_event: PublicEvent
    tracker: KnowledgeTracker  # 2 つの出来事を反映した知識


def explain(
    tracker: KnowledgeTracker, my_event: PublicEvent | None, seen: Observation
) -> tuple[Explanation, ...]:
    """`tracker` は自分の手を反映する前の知識。`my_event` の補充の札は使わず、推定する。"""
    found: dict[tuple[object, ...], Explanation] = {}
    for mine, after_mine in _my_events(tracker, my_event):
        for opp in _opp_events(after_mine, seen):
            after = copy.deepcopy(after_mine)
            try:
                after.observe(opp)
            except ValueError:
                continue
            if _matches(after, seen):
                found.setdefault(_knowledge_key(after), Explanation(mine, opp, after))
    return tuple(found.values())


def _my_events(
    tracker: KnowledgeTracker, my_event: PublicEvent | None
) -> Iterator[tuple[PublicEvent | None, KnowledgeTracker]]:
    """自分の手の補充の札の組を、すべて試す。"""
    if my_event is None:
        yield None, tracker
        return
    count = _refill_count(my_event.action, tracker.market)
    if count > tracker.deck_size:
        return  # 補充が足りなければラウンドが終わる
    for cards in _draws(tracker.unseen, count):
        event = replace(my_event, refill=cards)
        after = copy.deepcopy(tracker)
        try:
            after.observe(event)
        except ValueError:
            continue
        yield event, after


def _refill_count(action: Action, market: Sequence[CardType]) -> int:
    if action.kind == ActionKind.TAKE_ONE:
        return 1
    if action.kind == ActionKind.TAKE_CAMELS:
        return market.count(CardType.CAMEL)
    return 0


def _draws(unseen: Sequence[int], count: int) -> Iterator[tuple[CardType, ...]]:
    """見えていない札から count 枚を引く組(順序は区別しない)。"""
    for cards in combinations_with_replacement(CardType, count):
        if all(n <= unseen[t] for t, n in Counter(cards).items()):
            yield cards


def _opp_events(k: KnowledgeTracker, seen: Observation) -> Iterator[PublicEvent]:
    """観測と枚数が合う相手の手。札の内訳の矛盾は、呼び出し側が追跡で確かめる。"""
    opp = 1 - k.me
    hand_delta = seen.opp_hand_size - k.opp_hand_size
    herd_delta = seen.opp_herd - k.opp_herd
    sold = [len(k.goods_piles[t]) - seen.goods_left[t] for t in GOODS]
    market = Counter(k.market)

    def event(
        action: Action,
        left: Counter[CardType],
        draw: int,
        tokens: tuple[int, ...] = (),
        bonus_size: int | None = None,
    ) -> Iterator[PublicEvent]:
        """`left` は補充の前の市場。観測の市場との差が、補充の札になる。"""
        refill = Counter(seen.market) - left
        if left - Counter(seen.market) or sum(refill.values()) != draw:
            return
        if k.deck_size - draw != seen.deck_size:
            return
        yield PublicEvent(
            opp, action, tuple(refill.elements()), tokens, bonus_size, None, round_over=False
        )

    # 売る: 手札が減り、群れは変わらない
    if hand_delta < 0 and herd_delta == 0:
        count = -hand_delta
        for t in GOODS:
            pile = k.goods_piles[t]
            if count < k.rules.min_sell[t] or sold[t] != min(count, len(pile)):
                continue
            if any(sold[u] for u in GOODS if u != t):
                continue
            tokens = tuple(pile[::-1][: sold[t]])
            size = bonus_size_for(count)
            if size is not None and not k.bonus_left[size]:
                size = None
            yield from event(Action(ActionKind.SELL, good=t, count=count), market, 0, tokens, size)
        return
    if any(sold):
        return

    # 1 枚取る
    if hand_delta == 1 and herd_delta == 0 and k.opp_hand_size < k.rules.hand_max:
        for t in GOODS:
            if market[t]:
                action = Action(ActionKind.TAKE_ONE, good=t)
                yield from event(action, market - Counter({t: 1}), 1)

    # ラクダを全部取る
    camels = market[CardType.CAMEL]
    if hand_delta == 0 and camels and herd_delta == camels:
        left = market - Counter({CardType.CAMEL: camels})
        yield from event(Action(ActionKind.TAKE_CAMELS), left, camels)

    # 交換: 出したラクダの枚数だけ、手札が増えて群れが減る
    given_camels = hand_delta
    if given_camels >= 0 and herd_delta == -given_camels and seen.opp_hand_size <= k.rules.hand_max:
        yield from _exchanges(market, given_camels, event)


def _exchanges(
    market: Counter[CardType],
    camels: int,
    event: Callable[[Action, Counter[CardType], int], Iterator[PublicEvent]],
) -> Iterator[PublicEvent]:
    goods = [t for t in GOODS if market[t]]
    for size in range(max(2, camels), sum(market[t] for t in goods) + 1):
        for take in combinations_with_replacement(goods, size):
            if any(take.count(t) > market[t] for t in goods):
                continue
            others = [t for t in GOODS if t not in take]
            for give in combinations_with_replacement(others, size - camels):
                take_n = tuple(take.count(t) for t in GOODS)
                give_n = tuple(give.count(t) for t in GOODS)
                action = Action(ActionKind.EXCHANGE, take=take_n, give=(*give_n, camels))
                left = market - Counter(take)
                left.update(give)
                if camels:
                    left[CardType.CAMEL] += camels
                yield from event(action, left, 0)


def _matches(k: KnowledgeTracker, seen: Observation) -> bool:
    return (
        sorted(k.market) == sorted(seen.market)
        and k.opp_hand_size == seen.opp_hand_size
        and k.opp_hand_size >= sum(k.opp_known)
        and k.opp_herd == seen.opp_herd >= 0
        and k.deck_size == seen.deck_size
        and tuple(len(k.goods_piles[t]) for t in GOODS) == seen.goods_left
        and tuple(k.bonus_left[s] for s in BONUS_SIZES) == seen.bonus_left
        and sum(1 for t in GOODS if not k.goods_piles[t]) < k.rules.depleted_piles_for_end
    )


def _knowledge_key(k: KnowledgeTracker) -> tuple[object, ...]:
    """知識への効果。同じなら、どちらの説明を採っても、以後の判断は変わらない。"""
    return (
        tuple(sorted(k.market)),
        tuple(sorted(k.my_hand)),
        k.my_herd,
        tuple(k.my_known_to_opp[:NUM_GOODS]),
        tuple(k.unseen),
        tuple(k.opp_known),
        k.opp_hand_size,
        k.opp_herd,
        k.deck_size,
        tuple(tuple(k.goods_piles[t]) for t in GOODS),
        tuple(k.bonus_left[s] for s in BONUS_SIZES),
        tuple(k.opp_goods),
        tuple(k.opp_bonus_counts[s] for s in BONUS_SIZES),
    )
