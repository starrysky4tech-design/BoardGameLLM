"""ラウンドの終わりの局面の評価値。重みは data/strategy.toml。単位は $。"""

import tomllib
from dataclasses import dataclass
from functools import cache

from bglm.plugins.coltexpress.logic import scoring
from bglm.plugins.coltexpress.logic.data import DATA, ROUNDS, loot_data
from bglm.plugins.coltexpress.logic.models import ColtState, LootKind, Phase


@dataclass(frozen=True)
class Weights:
    rival: float
    gunslinger: float
    bullet_received: float
    roof_distance: float
    final_rank: float


@dataclass(frozen=True)
class Settings:
    max_samples: int
    min_samples: int
    weights: Weights


@cache
def load_settings() -> Settings:
    data = tomllib.loads((DATA / "strategy.toml").read_text(encoding="utf-8"))
    low, high = int(data["min_samples"]), int(data["max_samples"])
    if not 1 <= low <= high:
        raise ValueError(f"試行回数は 1 <= min_samples <= max_samples: {low}, {high}")
    return Settings(
        max_samples=high,
        min_samples=low,
        weights=Weights(**{k: float(v) for k, v in data["weights"].items()}),
    )


def evaluate(state: ColtState, me: int, weights: Weights) -> float:
    others = [i for i in range(len(state.players)) if i != me]
    if state.phase is Phase.FINISHED:
        money = scoring.final_money(state)
        score = money[me] - weights.rival * max(money[i] for i in others)
        return score + (weights.final_rank if scoring.result_of(state, me) == "win" else 0.0)
    money = [scoring.loot_value(state, i) for i in range(len(state.players))]
    score = money[me] - weights.rival * max(money[i] for i in others)
    bandit = state.players[me]
    progress = state.round_index / ROUNDS
    # ガンスリンガー: 撃った数の先行(同数で半分)を、終盤ほど重く見る
    lead = min(state.players[i].bullets_left for i in others) - bandit.bullets_left
    chance = min(1.0, max(0.0, 0.5 + 0.25 * lead))
    shots = loot_data().bullets_per_player - bandit.bullets_left
    score += weights.gunslinger * chance * (progress + 0.1 * shots)
    score -= weights.bullet_received * bandit.bullets_received * (1.0 - progress)
    distances = [
        abs(at.car - bandit.spot.car) for at, loot in state.floor if loot.kind is not LootKind.PURSE
    ]
    return score - weights.roof_distance * min(distances, default=0)
