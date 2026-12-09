"""探索の設定(data/strategy.toml)と、持ち時間で ISMCTS を回す窓口。

`Strategy` プロトコルの実装(状態 `JaipurState` を受ける形)は、状態の型が決まる vision の段階で
この窓口を包んで作る。ここは視点(`PlayerView`)を受ける。
"""

import tomllib
from dataclasses import dataclass
from pathlib import Path
from random import Random

from bglm.core.errors import ConfigError
from bglm.core.models import TimeBudget
from bglm.plugins.jaipur.logic.engine import Engine
from bglm.plugins.jaipur.logic.ismcts import IsmctsConfig, IsmctsSearcher, SearchResult
from bglm.plugins.jaipur.logic.models import PlayerView
from bglm.plugins.jaipur.logic.ruleset import GameRules

STRATEGY_TOML = Path(__file__).resolve().parents[1] / "data" / "strategy.toml"
THINK_SEC_RANGE = (0.1, 60.0)  # 下限は 1 反復が終わる時間、上限は KPI の 1 手 30 秒の 2 倍(仮)


@dataclass(frozen=True)
class StrategySettings:
    think_sec: float
    ismcts: IsmctsConfig

    def __post_init__(self) -> None:
        low, high = THINK_SEC_RANGE
        if not low <= self.think_sec <= high:
            raise ConfigError(f"think_sec は {low}〜{high}: {self.think_sec}")


def load_settings(path: Path = STRATEGY_TOML) -> StrategySettings:
    d = tomllib.loads(path.read_text(encoding="utf-8"))
    try:
        return StrategySettings(
            think_sec=float(d["think_sec"]),
            ismcts=IsmctsConfig(
                c_uct=float(d["c_uct"]),
                rollout_epsilon=float(d["rollout_epsilon"]),
                leaf_eval=str(d["leaf_eval"]),
                margin_weight=float(d["margin_weight"]),
            ),
        )
    except KeyError as e:
        raise ConfigError(f"strategy.toml に項目が無い: {e}") from e


class JaipurSearchStrategy:
    """持ち時間で ISMCTS を回し、訪問回数が最大の手を返す。合法手が 1 つなら探索しない。"""

    def __init__(self, rules: GameRules, settings: StrategySettings | None = None) -> None:
        self.settings = settings or load_settings()
        self._searcher = IsmctsSearcher(Engine(), rules, self.settings.ismcts)

    def choose(self, view: PlayerView, budget: TimeBudget, rng: Random) -> SearchResult:
        return self._searcher.search(view, rng, should_stop=budget.expired)

    def choose_with_iterations(
        self, view: PlayerView, rng: Random, iterations: int
    ) -> SearchResult:
        """反復の回数で打ち切る(テストと自己対戦の比較用。時間に依存しない)。"""
        return self._searcher.search(view, rng, iterations=iterations)
