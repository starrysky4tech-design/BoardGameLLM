"""隠れた情報の標本化: 相手の手札と山札、裏向きのカード、伏せた財布の額、自分の山札の順。

`sample` は最初に `hide` を通すので、全部が分かる状態(自己対戦)を渡しても、見えないはずの情報は使わない。
次のラウンドカードは扱わない(思考は今のラウンドの終わりまでしか模擬しない)。
"""

import random
from collections import Counter
from dataclasses import replace

from bglm.plugins.coltexpress.logic import cards
from bglm.plugins.coltexpress.logic.data import loot_data
from bglm.plugins.coltexpress.logic.models import (
    Bandit,
    Card,
    ColtState,
    Loot,
    LootKind,
    PlayedCard,
)


def hide(state: ColtState, viewer: int) -> ColtState:
    """`viewer` に見えない情報を消す。"""
    players = tuple(
        replace(b, deck=None)
        if i == viewer
        else replace(b, hand=None, deck=None, loot=tuple(map(_face_down, b.loot)))
        for i, b in enumerate(state.players)
    )
    stack = tuple(
        replace(p, card=None) if p.face_down and p.owner != viewer else p for p in state.stack
    )
    floor = tuple((at, _face_down(loot)) for at, loot in state.floor)
    return replace(state, players=players, stack=stack, floor=floor)


def sample(state: ColtState, rng: random.Random) -> ColtState:
    """`state.me` の知っていることに合う、全部が分かる状態を 1 つ作る。"""
    state = hide(state, state.me)
    players: list[Bandit] = []
    stack = list(state.stack)
    for index, bandit in enumerate(state.players):
        pool = cards.unseen(state, index)
        rng.shuffle(pool)
        for i, played in enumerate(stack):
            if played.owner == index and played.card is None:
                stack[i] = PlayedCard(index, _pop_action(pool), played.face_down)
        if bandit.hand is None:
            hand, rest = tuple(pool[: bandit.hand_count]), pool[bandit.hand_count :]
        else:
            hand = bandit.hand
            left = Counter(pool) - Counter(hand)
            rest = sorted(left.elements(), key=lambda c: c.value)
            rng.shuffle(rest)
        loot = tuple(_priced(item, rng) for item in bandit.loot)
        players.append(replace(bandit, hand=hand, deck=tuple(rest), loot=loot))
    floor = tuple((at, _priced(loot, rng)) for at, loot in state.floor)
    return replace(state, players=tuple(players), stack=tuple(stack), floor=floor)


def _face_down(loot: Loot) -> Loot:
    return Loot(loot.kind) if loot.kind is LootKind.PURSE else loot


def _priced(loot: Loot, rng: random.Random) -> Loot:
    if loot.value is not None:
        return loot
    return Loot(loot.kind, rng.choice(loot_data().floor_purse_values))


def _pop_action(pool: list[Card]) -> Card:
    """場に出せるのは行動カードだけ。"""
    for i, card in enumerate(pool):
        if card is not Card.BULLET:
            return pool.pop(i)
    raise ValueError("裏向きのカードに当てられる行動カードが残っていない")
