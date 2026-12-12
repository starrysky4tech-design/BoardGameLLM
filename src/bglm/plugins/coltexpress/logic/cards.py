"""各自の山札・手札・弾。山札の中身は「行動 10 枚 + 受けた弾 − 手札 − 場の自分のカード」で求める。"""

import random
from collections import Counter
from dataclasses import replace

from bglm.plugins.coltexpress.logic.data import action_cards
from bglm.plugins.coltexpress.logic.models import Bandit, Card, Character, ColtState

HAND_SIZE = 6  # p.3
DOC_HAND_SIZE = 7  # p.5
DRAW_SIZE = 3  # p.3


def owned(bandit: Bandit) -> Counter[Card]:
    cards = Counter(action_cards())
    cards[Card.BULLET] += bandit.bullets_received
    return cards


def deck_count(state: ColtState, index: int) -> int:
    bandit = state.players[index]
    on_stack = sum(1 for p in state.stack if p.owner == index)
    return max(0, owned(bandit).total() - bandit.hand_count - on_stack)


def unseen(state: ColtState, index: int) -> list[Card]:
    """その人の、場に表向きで出ていないカード(手札・山札・裏向きの分)。順は固定。"""
    cards = owned(state.players[index])
    cards.subtract(p.card for p in state.stack if p.owner == index and p.card is not None)
    return sorted(cards.elements(), key=lambda c: c.value)


def hand_size(bandit: Bandit) -> int:
    return DOC_HAND_SIZE if bandit.character is Character.DOC else HAND_SIZE


def deal(bandit: Bandit, rng: random.Random) -> Bandit:
    """ラウンドの開始: 全カードを切り直して 6 枚(ドクは 7 枚)引く(p.3、p.5)。"""
    deck = sorted(owned(bandit).elements(), key=lambda c: c.value)
    rng.shuffle(deck)
    size = hand_size(bandit)
    hand, rest = deck[:size], deck[size:]
    return replace(bandit, hand=tuple(hand), hand_count=len(hand), deck=tuple(rest))


def draw(bandit: Bandit, available: int) -> Bandit:
    """山札から 3 枚(足りなければ残り全部)引く。順が分からなければ、手札の中身は不明になる。"""
    count = min(DRAW_SIZE, available)
    if bandit.deck is None or bandit.hand is None:
        return replace(bandit, hand=None, deck=None, hand_count=bandit.hand_count + count)
    return replace(
        bandit,
        hand=bandit.hand + bandit.deck[:count],
        deck=bandit.deck[count:],
        hand_count=bandit.hand_count + count,
    )


def discard_from_hand(bandit: Bandit, card: Card) -> Bandit:
    """手札から 1 枚減らす。中身が分からなければ枚数だけ減らす(相手の手の追跡)。"""
    hand = bandit.hand
    if hand is not None:
        i = hand.index(card)
        hand = hand[:i] + hand[i + 1 :]
    return replace(bandit, hand=hand, hand_count=bandit.hand_count - 1)
