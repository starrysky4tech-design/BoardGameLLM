"""静的データ(`data/*.json`)が、ルールブック p.2 の部品の総数と合うこと。"""

from collections import Counter

from bglm.plugins.coltexpress.logic.data import action_cards, car_types, loot_data, round_cards
from bglm.plugins.coltexpress.logic.models import Card

# p.2: 財布 18(各自の最初の財布 250$ が 6 つ含まれる)、宝石 6。客車 6 枚
PURSES_TOTAL, START_PURSES, JEWELS_TOTAL, CARS = 18, 6, 6, 6


def test_the_six_car_types_use_up_the_floor_loot() -> None:
    cars = car_types()

    assert len(cars) == CARS
    assert len({c.id for c in cars}) == CARS
    assert sum(c.purses for c in cars) == PURSES_TOTAL - START_PURSES
    assert sum(c.jewels for c in cars) == JEWELS_TOTAL


def test_action_cards_are_ten_per_player() -> None:
    counts = Counter(action_cards())

    assert counts.total() == 10 and Card.BULLET not in counts


def test_round_cards_of_two_to_four_players() -> None:
    cards = round_cards()

    assert sum(not c.station for c in cards) == 7  # 4 人用は 7 枚すべて観測済み
    assert sum(c.station for c in cards) == 3  # 駅も 3 枚すべて観測済み(p.2)
    assert all(len(c.turns) >= 3 for c in cards)
    assert loot_data().bullets_per_player == 6
