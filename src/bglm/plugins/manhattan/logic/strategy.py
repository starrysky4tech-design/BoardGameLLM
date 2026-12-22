"""手の選択(最初の版)。手を打った後の局面の価値が、最も大きく増える手を選ぶ(貪欲法)。

重みは、爆弾(唯一の得点源。p.14)に必要な順に大きくした初期値。対局の結果で調整する。
"""

from collections.abc import Sequence

from bglm.core.models import TimeBudget
from bglm.plugins.manhattan.logic.models import (
    BuildingCard,
    EndTurn,
    Fuel,
    Move,
    PickBomb,
    Player,
    Retrieve,
    Role,
    State,
)
from bglm.plugins.manhattan.logic.rules import ManhattanRules

SCORE = 10.0
FUEL = 6.0
HAND_BOMB = 8.0
BUILDING = 1.5
# 持っている量が多いほど、1 つ増える価値は小さい。(価値, 数える上限)
YELLOW = (1.0, 8)
MONEY = (0.6, 15)
BOMBER = (1.0, 3)
FIGHTER = (0.4, 3)
ROLE_VALUE = {Role.LABORER: 1.0, Role.ENGINEER: 2.5, Role.SCIENTIST: 3.0}
BUILDING_LIMIT = 8  # これより多くは建てても使い切れない
RETRIEVE_WHEN = 1  # 手元の労働者がこの人数以下なら、回収を考える
_KIND_VALUE = {"mine": 2.0, "factory": 2.0, "university": 2.0, "reactor": 4.0, "enrichment": 4.0}


def _capped(amount: int, weight: tuple[float, int]) -> float:
    value, limit = weight
    return value * min(amount, limit) + 0.05 * max(0, amount - limit)


def _building_value(card: BuildingCard | None) -> float:
    return BUILDING + (_KIND_VALUE.get(card.kind, 0.0) if card else 0.0)


def value(player: Player) -> float:
    total = SCORE * player.score
    total += FUEL * (player.plutonium + player.uranium)
    total += _capped(player.yellow, YELLOW) + _capped(player.money, MONEY)
    total += _capped(player.bombers, BOMBER) + _capped(player.fighters, FIGHTER)
    total += sum(
        ROLE_VALUE[r] * (player.supply.count(r) + 0.5 * player.contractors.count(r)) for r in Role
    )
    total += sum(_building_value(b.card) for b in player.buildings[:BUILDING_LIMIT])
    total += HAND_BOMB * min(len(player.hand), 2)
    return total


class ManhattanStrategy:
    def __init__(self, rules: ManhattanRules) -> None:
        self._rules = rules

    def choose(self, state: State, legal: Sequence[Move], budget: TimeBudget) -> Move:
        if state.picking:
            return max(
                (m for m in legal if isinstance(m, PickBomb)),
                key=lambda m: self._bomb_rank(state, m.index),
            )
        before = value(state.players[state.me])
        rival = 1 - state.me if len(state.players) == 2 else None

        def gain(move: Move) -> float:
            after = self._rules.apply(state, move)
            delta = value(after.players[state.me]) - before
            if rival is not None:  # 相手にも配るマスは、少し下げる
                delta -= 0.3 * (value(after.players[rival]) - value(state.players[rival]))
            return delta

        work = [m for m in legal if not isinstance(m, (EndTurn, Retrieve))]
        best = max(work, key=gain, default=None)
        retrieve = next((m for m in legal if isinstance(m, Retrieve)), None)
        player = state.players[state.me]
        short = player.supply.total + player.contractors.total <= RETRIEVE_WHEN
        if retrieve is not None and (short or best is None or gain(best) <= 0):
            return retrieve
        if best is None:
            return legal[0]
        # 置かなければ手番を終えられないので、価値が下がる手でも置く(p.5)
        if gain(best) <= 0 and EndTurn() in legal:
            return EndTurn()
        return best

    def _bomb_rank(self, state: State, index: int) -> float:
        card = state.picking[index]
        points = card.tested_points if card.fuel == Fuel.PLUTONIUM else card.points
        return points / (card.fuel_amount + card.scientists + card.engineers)
