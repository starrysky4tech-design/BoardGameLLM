"""1 局の準備(p.2)。自己対戦とテストで使う。"""

import random
from collections.abc import Sequence

from bglm.plugins.coltexpress.logic.data import ROUNDS, car_types, loot_data, round_cards
from bglm.plugins.coltexpress.logic.models import (
    Bandit,
    Character,
    ColtState,
    Loot,
    LootKind,
    Spot,
)

# 5〜6 人は、専用のラウンドカードと 6 種類目の客車が未観測なので準備できない(data/*.json)
PLAYER_COUNTS = (3, 4)


def new_game(characters: Sequence[Character], rng: random.Random, me: int = 0) -> ColtState:
    """`characters` は席順。席 0 が最初のスタートプレイヤー。"""
    count = len(characters)
    if count not in PLAYER_COUNTS:
        raise ValueError(f"人数は {PLAYER_COUNTS} のいずれか: {count}")
    if len(set(characters)) != count:
        raise ValueError(f"キャラクターが重複している: {characters}")
    values = loot_data()
    start = Loot(LootKind.PURSE, values.start_purse)
    # 奇数番の席は最後尾、偶数番はその隣の車内(p.2)
    players = tuple(
        Bandit(c, Spot(i % 2), (start,), bullets_left=values.bullets_per_player)
        for i, c in enumerate(characters)
    )
    floor: list[tuple[Spot, Loot]] = []
    for car, kind in enumerate(rng.sample(car_types(), count)):
        for _ in range(kind.purses):
            value = rng.choice(values.floor_purse_values)
            floor.append((Spot(car), Loot(LootKind.PURSE, value)))
        floor += [(Spot(car), Loot(LootKind.JEWEL, values.jewel))] * kind.jewels
    locomotive = count
    floor.append((Spot(locomotive), Loot(LootKind.STRONGBOX, values.strongbox)))
    plain = rng.sample([c for c in round_cards() if not c.station], ROUNDS - 1)
    station = rng.choice([c for c in round_cards() if c.station])
    return ColtState(
        players=players,
        me=me,
        marshal=locomotive,
        floor=tuple(floor),
        rounds=(*plain, station),  # 駅が最後(p.2)
        neutral_bullets=values.neutral_bullets,
    )
