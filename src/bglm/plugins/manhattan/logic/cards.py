"""カードの定義(`data/cards.toml`)の読み込み。"""

import tomllib
from functools import cache
from pathlib import Path
from typing import Any

from bglm.plugins.manhattan.logic.models import (
    BombCard,
    BuildingCard,
    Cost,
    Fuel,
    Gain,
    Role,
    Workers,
)

DATA = Path(__file__).resolve().parents[1] / "data" / "cards.toml"
_WORKERS = ("laborers", "engineers", "scientists")


def _gain(table: dict[str, int]) -> Gain:
    return Gain(
        money=table.get("money", 0),
        yellow=table.get("yellow", 0),
        fighters=table.get("fighters", 0),
        bombers=table.get("bombers", 0),
        uranium=table.get("uranium", 0),
        plutonium=table.get("plutonium", 0),
        workers=Workers(**{k: v for k, v in table.items() if k in _WORKERS}),
    )


def _building(table: dict[str, Any]) -> BuildingCard:
    return BuildingCard(
        kind=table["kind"],
        slots=tuple(None if s == "any" else Role(s) for s in table["slots"]),
        outputs=tuple(_gain(o) for o in table["outputs"]),
        costs=tuple(Cost(**c) for c in table.get("costs", [{}])),
    )


@cache
def building_cards() -> dict[str, BuildingCard]:
    data = tomllib.loads(DATA.read_text(encoding="utf-8"))
    return {name: _building(t) for name, t in data["buildings"].items()}


@cache
def bomb_cards() -> dict[str, BombCard]:
    data = tomllib.loads(DATA.read_text(encoding="utf-8"))
    return {
        name: BombCard(name=name, **{**t, "fuel": Fuel(t["fuel"])})
        for name, t in data["bombs"].items()
    }
