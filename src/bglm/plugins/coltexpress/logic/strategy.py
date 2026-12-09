"""手の選択: 隠れた情報を標本化し、今のラウンドの終わりまで模擬して、平均の評価が最も高い手を返す。

探索木は作らない。標本と相手の乱数は候補の手の間で共通にして、差のばらつきを減らす。
"""

import random
from collections.abc import Sequence

from bglm.core.models import TimeBudget
from bglm.plugins.coltexpress.logic import belief, opponents
from bglm.plugins.coltexpress.logic.evaluation import Settings, evaluate, load_settings
from bglm.plugins.coltexpress.logic.models import ColtMove, ColtState, Phase
from bglm.plugins.coltexpress.logic.rules import ColtRules


class ColtStrategy:
    def __init__(
        self,
        rules: ColtRules | None = None,
        settings: Settings | None = None,
        rng: random.Random | None = None,
    ) -> None:
        self._rules = rules or ColtRules()
        self._settings = settings or load_settings()
        self._rng = rng or random.Random(0)

    def choose(self, state: ColtState, legal: Sequence[ColtMove], budget: TimeBudget) -> ColtMove:
        if not legal:
            raise ValueError("合法手が無い")
        if len(legal) == 1:
            return legal[0]
        if state.actor() != state.me:
            raise ValueError("自分の番ではない")
        totals = [0.0] * len(legal)
        for count in range(self._settings.max_samples):
            if count >= self._settings.min_samples and budget.expired():
                break
            seed = self._rng.getrandbits(32)
            world = belief.sample(state, random.Random(seed))
            for i, move in enumerate(legal):
                end = self._rollout(self._rules.apply(world, move), random.Random(seed + 1))
                totals[i] += evaluate(end, state.me, self._settings.weights)
        return legal[max(range(len(legal)), key=totals.__getitem__)]

    def _rollout(self, state: ColtState, rng: random.Random) -> ColtState:
        while state.phase in (Phase.PLANNING, Phase.EXECUTION):
            legal = self._rules.legal_moves(state)
            if not legal:
                raise ValueError(f"模擬が止まった: {state.phase}")
            state = self._rules.apply(state, opponents.choose(state, legal, rng))
        return state
