"""得点と順位(p.3)。"""

from bglm.plugins.coltexpress.logic.data import loot_data
from bglm.plugins.coltexpress.logic.models import ColtState

GUNSLINGER = 1000


def loot_value(state: ColtState, index: int) -> int:
    """持っている略奪品と身代金の合計。伏せた財布は期待値で数える。"""
    bandit = state.players[index]
    expected = loot_data().expected_purse
    return bandit.cash + sum(
        item.value if item.value is not None else expected for item in bandit.loot
    )


def gunslingers(state: ColtState) -> list[int]:
    """最も多く撃った人。同数なら全員(p.3)。"""
    fewest = min(b.bullets_left for b in state.players)
    return [i for i, b in enumerate(state.players) if b.bullets_left == fewest]


def final_money(state: ColtState) -> list[int]:
    winners = set(gunslingers(state))
    return [
        loot_value(state, i) + (GUNSLINGER if i in winners else 0)
        for i in range(len(state.players))
    ]


def result_of(state: ColtState, index: int) -> str:
    """金額が最も多い人が勝ち。同額なら、受けた弾の少ない方(p.3)。"""
    money = final_money(state)
    keys = [(money[i], -b.bullets_received) for i, b in enumerate(state.players)]
    best = max(key for i, key in enumerate(keys) if i != index)
    if keys[index] > best:
        return "win"
    return "draw" if keys[index] == best else "lose"
