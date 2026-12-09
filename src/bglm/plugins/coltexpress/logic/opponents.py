"""規則ベースの方針。模擬の相手と、模擬の中の自分の残りの手に使う。

公開の情報と、選ぶ人自身の手札だけを見る(伏せた財布の額は期待値で数える)。アプリの AI を観測して直す。
"""

import random

from bglm.plugins.coltexpress.logic import actions, train
from bglm.plugins.coltexpress.logic.data import loot_data
from bglm.plugins.coltexpress.logic.models import (
    Card,
    ColtMove,
    ColtState,
    DrawCards,
    Loot,
    LootKind,
    Phase,
    PlayCard,
)

EXPLORE = 0.15  # この割合で無作為に選び、模擬の相手を読み切れないものにする
DRAW_WEIGHT = 0.6
BULLET_COST = 150.0
VALUABLE_PULL = 40.0  # 略奪品へ 1 両近づく価値


def worth(loot: Loot) -> int:
    data = loot_data()
    if loot.kind is LootKind.PURSE:
        return data.expected_purse
    return data.jewel if loot.kind is LootKind.JEWEL else data.strongbox


def choose(state: ColtState, legal: list[ColtMove], rng: random.Random) -> ColtMove:
    if len(legal) == 1:
        return legal[0]
    if rng.random() < EXPLORE:
        return rng.choice(legal)
    if state.phase is Phase.PLANNING:
        weights = [_planning_weight(state, move) for move in legal]
        return rng.choices(legal, weights=weights)[0]
    actor = state.actor()
    assert actor is not None
    return max(legal, key=lambda m: (position_score(_after(state, m), actor), rng.random()))


def _planning_weight(state: ColtState, move: ColtMove) -> float:
    if isinstance(move, DrawCards):
        return DRAW_WEIGHT
    assert isinstance(move, PlayCard)
    actor = state.actor()
    assert actor is not None
    spot = state.players[actor].spot
    # 今の盤面で効果がありそうなカードほど出しやすい
    match move.card:
        case Card.ROB:
            return 3.0 if state.loot_at(spot) else 1.0
        case Card.PUNCH:
            return 2.0 if train.punch_targets(state, actor) else 0.5
        case Card.FIRE:
            return 2.0 if train.fire_targets(state, actor) else 0.7
        case Card.MOVE | Card.FLOOR:
            return 1.0 if state.loot_at(spot) else 2.0
        case _:
            return 0.8


def _after(state: ColtState, move: ColtMove) -> ColtState:
    return actions.apply_choice(state, move)  # 後続のカードは解決せず、この選択の結果だけを見る


def position_score(state: ColtState, index: int) -> float:
    """選んだ直後の良さ: 自分の持ち物 − 相手の持ち物の平均 − 受けた弾 + 略奪品への近さ。"""
    held = [sum(map(worth, b.loot)) + b.cash for b in state.players]
    others = (sum(held) - held[index]) / (len(held) - 1)
    me = state.players[index]
    nearby = max(
        (worth(loot) / (1 + abs(at.car - me.spot.car) + (at.roof != me.spot.roof))
         for at, loot in state.floor),
        default=0.0,
    )  # fmt: skip
    pending = state.pending
    # 殴打の途中は、相手の落とした物の価値がそのまま効くように、持ち物の差で比べる
    pull = 0.0 if pending is not None else nearby * VALUABLE_PULL / 100
    return held[index] - others - BULLET_COST * me.bullets_received + pull
