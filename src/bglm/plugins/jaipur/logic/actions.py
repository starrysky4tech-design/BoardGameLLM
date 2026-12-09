"""合法手の列挙と検査(交換の組み合わせ生成を含む)。並びは `Action` の順序で決定的。"""

from collections.abc import Iterator, Sequence
from itertools import product

from bglm.plugins.jaipur.logic.models import GOODS, NUM_GOODS, Action, ActionKind, CardType
from bglm.plugins.jaipur.logic.ruleset import GameRules


def count_goods(cards: Sequence[CardType]) -> list[int]:
    """商品 6 種の枚数(ラクダは数えない)。"""
    counts = [0] * NUM_GOODS
    for c in cards:
        if c != CardType.CAMEL:
            counts[c] += 1
    return counts


def _vectors(limits: Sequence[int], total: int) -> Iterator[tuple[int, ...]]:
    """各要素が 0..limits[i] で、合計が total になる組を列挙する。"""
    n = len(limits)

    def rec(i: int, remaining: int) -> Iterator[tuple[int, ...]]:
        if i == n:
            if remaining == 0:
                yield ()
            return
        capacity = sum(limits[i + 1 :])
        low = max(0, remaining - capacity)
        for v in range(low, min(limits[i], remaining) + 1):
            for rest in rec(i + 1, remaining - v):
                yield (v, *rest)

    yield from rec(0, total)


def legal_actions(
    rules: GameRules, market: Sequence[CardType], hand: Sequence[CardType], herd: int
) -> list[Action]:
    hand_counts = count_goods(hand)
    market_counts = count_goods(market)
    market_camels = len(market) - sum(market_counts)
    hand_size = len(hand)
    out: list[Action] = []

    if hand_size < rules.hand_max:
        for t in GOODS:
            if market_counts[t]:
                out.append(Action(ActionKind.TAKE_ONE, good=t))
    if market_camels:
        out.append(Action(ActionKind.TAKE_CAMELS))

    # 売る: 1 種類だけ。最低売却枚数以上、手札の枚数以下
    for t in GOODS:
        for c in range(rules.min_sell[t], hand_counts[t] + 1):
            out.append(Action(ActionKind.SELL, good=t, count=c))

    # 交換: 取る枚数 = 出す枚数 >= 2。同じ種類は取りながら出せない。交換後の手札が上限以下
    max_camels = min(herd, rules.hand_max - hand_size)
    for take in product(*(range(m + 1) for m in market_counts)):
        k = sum(take)
        if k < 2:
            continue
        give_limits = [0 if take[i] else hand_counts[i] for i in range(NUM_GOODS)]
        for camels in range(0, min(max_camels, k) + 1):
            need = k - camels
            if need > sum(give_limits):
                continue
            for goods_give in _vectors(give_limits, need):
                out.append(Action(ActionKind.EXCHANGE, take=take, give=(*goods_give, camels)))
    out.sort()
    return out


def is_legal(
    rules: GameRules,
    market: Sequence[CardType],
    hand: Sequence[CardType],
    herd: int,
    a: Action,
) -> bool:
    """列挙とは別に、手の条件を直接検査する(`apply` の入口検査用)。"""
    hand_counts = count_goods(hand)
    market_counts = count_goods(market)
    hand_size = len(hand)

    if a.kind == ActionKind.TAKE_ONE:
        return (
            a.good is not None
            and a.good != CardType.CAMEL
            and a.count == 0
            and not a.take
            and not a.give
            and hand_size < rules.hand_max
            and market_counts[a.good] > 0
        )
    if a.kind == ActionKind.TAKE_CAMELS:
        return (
            a.good is None
            and a.count == 0
            and not a.take
            and not a.give
            and len(market) - sum(market_counts) > 0
        )
    if a.kind == ActionKind.SELL:
        return (
            a.good is not None
            and a.good != CardType.CAMEL
            and not a.take
            and not a.give
            and rules.min_sell[a.good] <= a.count <= hand_counts[a.good]
        )
    # EXCHANGE
    if a.good is not None or a.count != 0:
        return False
    if len(a.take) != NUM_GOODS or len(a.give) != NUM_GOODS + 1:
        return False
    if any(v < 0 for v in a.take) or any(v < 0 for v in a.give):
        return False
    k = sum(a.take)
    if k < 2 or k != sum(a.give):
        return False
    for i in range(NUM_GOODS):
        if a.take[i] > market_counts[i] or a.give[i] > hand_counts[i]:
            return False
        if a.take[i] and a.give[i]:
            return False
    camels = a.give[NUM_GOODS]
    return camels <= herd and camels <= rules.hand_max - hand_size
