"""プレイアウト方策と葉の評価。ルールだけで決まり、画面に依存しない。

数値は経験的な目安で未調整(自己対戦の勝率で決める。tasklist の強さの項)。
プレイアウト方策は、確率 `epsilon` で合法手から無作為に選び、それ以外は次の順で最初に
当てはまる手を打つ。
1. 売る手のうち即時得点(商品トークンの合計 + ボーナス区分の残り山の平均)が最大で、しきい値以上なら売る
2. 手札が上限未満なら、一番上のトークンの値が最大の商品を 1 枚取る
3. 市場にラクダがあれば全部取る
4. それ以外は合法手から無作為に選ぶ
"""

import math
from random import Random

from bglm.plugins.jaipur.logic.engine import Engine, bonus_size_for
from bglm.plugins.jaipur.logic.models import (
    GOODS,
    MAX_ROUND_MOVES,
    Action,
    ActionKind,
    CardType,
    GameState,
)

SELL_THRESHOLD = (
    6.0  # 売る手を選ぶ最低の即時得点(商品トークンの平均が 3〜5 点なので 2 枚分を目安)(仮)
)
HEURISTIC_SCALE = 8.0  # 点差をラウンドの勝率に直す勾配の目安(点)(仮)


def _bonus_average(s: GameState, size: int) -> float:
    """ボーナス区分の、残り山の値の平均。山が空なら 0。"""
    pile = s.bonus_piles[size]
    return sum(pile) / len(pile) if pile else 0.0


def choose_move(engine: Engine, s: GameState, rng: Random, epsilon: float) -> Action:
    """プレイアウト方策が打つ手。"""
    if epsilon > 0 and rng.random() < epsilon:
        return rng.choice(engine.legal_actions(s))
    rules = s.rules
    p = s.to_move
    hand = s.hands[p]

    counts = [0] * 6
    for c in hand:
        counts[c] += 1
    best_sell: Action | None = None
    best_value = -1.0
    for t in GOODS:
        n = counts[t]
        if n < rules.min_sell[t] or n == 0:
            continue
        pile = s.goods_piles[t]
        value = float(sum(pile[-n:])) if pile else 0.0
        size = bonus_size_for(n)
        if size is not None:
            value += _bonus_average(s, size)
        if value > best_value:
            best_value = value
            best_sell = Action(ActionKind.SELL, good=t, count=n)
    if best_sell is not None and best_value >= SELL_THRESHOLD:
        return best_sell

    if len(hand) < rules.hand_max:
        pick: CardType | None = None
        pick_value = -1
        for c in s.market:
            if c == CardType.CAMEL:
                continue
            pile = s.goods_piles[c]
            value = pile[-1] if pile else 0
            if value > pick_value:
                pick_value = value
                pick = c
        if pick is not None:
            return Action(ActionKind.TAKE_ONE, good=pick)

    if CardType.CAMEL in s.market:
        return Action(ActionKind.TAKE_CAMELS)

    return rng.choice(engine.legal_actions(s))


def _hand_potential(s: GameState, seat: int) -> float:
    """手札を今すぐ売ったときの見込み点(種類ごとに上から n 枚のトークン + ボーナス区分の平均)。

    最低売却枚数に届かない種類は見込みに入れない。
    """
    rules = s.rules
    counts = [0] * 6
    for c in s.hands[seat]:
        counts[c] += 1
    total = 0.0
    for t in GOODS:
        n = counts[t]
        if n == 0 or n < rules.min_sell[t]:
            continue
        pile = s.goods_piles[t]
        total += sum(pile[-n:]) if pile else 0
        size = bonus_size_for(n)
        if size is not None:
            total += _bonus_average(s, size)
    return total


def heuristic_round_win_probability(s: GameState, me: int, scale: float = HEURISTIC_SCALE) -> float:
    """プレイアウトをせずに、いまの局面で自分がこのラウンドに勝つ確率を見積もる。

    評価 = 獲得済みの得点 + 手札の売却見込み + ラクダ最多ボーナスの見込み(群れが多い側に加点)。
    自分と相手の評価の差を、ロジスティック関数でラウンドの勝率にする。
    """
    opp = 1 - me
    mine = s.earned[me].score() + _hand_potential(s, me)
    theirs = s.earned[opp].score() + _hand_potential(s, opp)
    if s.herds[me] > s.herds[opp]:
        mine += s.rules.camel_bonus
    elif s.herds[opp] > s.herds[me]:
        theirs += s.rules.camel_bonus
    return 1.0 / (1.0 + math.exp(-(mine - theirs) / scale))


def playout(engine: Engine, s: GameState, rng: Random, epsilon: float) -> None:
    """ラウンドが終わるまで打つ(`s` を更新する)。手数の上限に達したら、その時点で打ち切る。"""
    while not s.round_done:
        if s.round_moves >= MAX_ROUND_MOVES:
            s.round_done = True  # その時点の得点で評価する
            return
        engine.apply(s, choose_move(engine, s, rng, epsilon))
