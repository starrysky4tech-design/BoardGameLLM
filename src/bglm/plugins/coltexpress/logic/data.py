"""静的データ(data/*.json)の読み込み。出典は各ファイルに書く。"""

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from bglm.plugins.coltexpress.logic.models import Card, Event, RoundCard, Turn

DATA = Path(__file__).resolve().parents[1] / "data"
ROUNDS = 5  # ルールブック p.3


@dataclass(frozen=True)
class LootData:
    jewel: int
    strongbox: int
    start_purse: int
    neutral_bullets: int
    bullets_per_player: int
    floor_purse_values: tuple[int, ...]

    @property
    def expected_purse(self) -> int:
        return round(sum(self.floor_purse_values) / len(self.floor_purse_values))


@dataclass(frozen=True)
class CarType:
    id: str
    purses: int
    jewels: int


def _load(name: str) -> Any:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


@cache
def action_cards() -> tuple[Card, ...]:
    counts = _load("action_cards.json")["cards"]
    return tuple(Card(name) for name, n in counts.items() for _ in range(n))


@cache
def loot_data() -> LootData:
    d = _load("loot.json")
    return LootData(
        jewel=d["jewel"],
        strongbox=d["strongbox"],
        start_purse=d["start_purse"],
        neutral_bullets=d["neutral_bullets"],
        bullets_per_player=d["bullets_per_player"],
        floor_purse_values=tuple(d["floor_purse_values"]),
    )


@cache
def car_types() -> tuple[CarType, ...]:
    return tuple(CarType(c["id"], c["purses"], c["jewels"]) for c in _load("cars.json")["cars"])


@cache
def round_cards() -> tuple[RoundCard, ...]:
    return tuple(
        RoundCard(
            id=c["id"],
            turns=tuple(Turn(t) for t in c["turns"]),
            event=Event(c["event"]) if c["event"] else None,
            station=c["station"],
        )
        for c in _load("round_cards.json")["cards"]
    )
