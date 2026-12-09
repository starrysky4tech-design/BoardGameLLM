"""自己対戦(固定シードで再現できる)。不正な手が出ないことの確認と、方針の比較に使う。"""

import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

from bglm.core.models import TimeBudget
from bglm.plugins.coltexpress.logic import opponents, scoring
from bglm.plugins.coltexpress.logic.models import Character, ColtMove, ColtState, Phase
from bglm.plugins.coltexpress.logic.rules import ColtRules
from bglm.plugins.coltexpress.logic.setup import new_game
from bglm.plugins.coltexpress.logic.strategy import ColtStrategy

Policy = Callable[[ColtState, list[ColtMove]], ColtMove]
STEP_LIMIT = 1000  # 無限ループの保険


@dataclass(frozen=True)
class GameResult:
    money: tuple[int, ...]
    results: tuple[str, ...]  # 席ごとの "win" / "lose" / "draw"
    moves: int


def random_policy(rng: random.Random) -> Policy:
    return lambda state, legal: rng.choice(legal)


def rule_policy(rng: random.Random) -> Policy:
    return lambda state, legal: opponents.choose(state, legal, rng)


def strategy_policy(strategy: ColtStrategy, limit_sec: float = 60.0) -> Policy:
    def choose(state: ColtState, legal: list[ColtMove]) -> ColtMove:
        actor = state.actor()
        assert actor is not None
        # 思考は選ぶ人の視点で行う(見えない情報は belief.sample が消す)
        return strategy.choose(replace(state, me=actor), legal, TimeBudget(limit_sec))

    return choose


def play_game(
    characters: Sequence[Character],
    policies: Sequence[Policy],
    rng: random.Random,
    rules: ColtRules | None = None,
) -> GameResult:
    """`policies` は席順。"""
    rules = rules or ColtRules()
    state = new_game(characters, rng)
    moves = 0
    while state.phase is not Phase.FINISHED:
        if state.phase is Phase.DEAL:
            state = rules.deal(state, rng)
            continue
        actor = state.actor()
        legal = rules.legal_moves(state)
        if actor is None or not legal:
            raise RuntimeError(f"進めない状態: {state.phase}")
        move = policies[actor](state, legal)
        if move not in legal:
            raise ValueError(f"不正な手: {move}")
        state = rules.apply(state, move)
        moves += 1
        if moves > STEP_LIMIT:
            raise RuntimeError("手数の上限を超えた(終わらない)")
    return GameResult(
        money=tuple(scoring.final_money(state)),
        results=tuple(scoring.result_of(state, i) for i in range(len(characters))),
        moves=moves,
    )
