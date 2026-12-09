"""1手番の行動の列をビーム探索で広げ、最も良い終わり方へ向かう最初の1行動を選ぶ。

King 側は暗殺者を知らない前提で探し、候補の組(`belief`)の全体で評価する。
"""

from collections.abc import Callable, Sequence
from dataclasses import replace

from bglm.core.models import TimeBudget
from bglm.plugins.kna.logic.belief import hypotheses
from bglm.plugins.kna.logic.evaluation import (
    Weights,
    load_weights,
    score_for_assassin,
    score_for_king,
)
from bglm.plugins.kna.logic.models import FinishTurn, KnaMove, KnaState, Side
from bglm.plugins.kna.logic.rules import KnaRules

Key = tuple[object, ...]


def _key(state: KnaState) -> Key:
    """順序だけが違う行動列を、1つにまとめるための値。"""
    return (
        state.pieces,
        state.king_ap,
        state.knight_ap,
        state.assassin_ap,
        state.cuffs,
        state.wounds,
        state.knights_killed,
        state.escaped,
    )


class KnaStrategy:
    def __init__(self, rules: KnaRules | None = None, weights: Weights | None = None) -> None:
        self._rules = rules or KnaRules()
        self._weights = weights or load_weights()

    def choose(self, state: KnaState, legal: Sequence[KnaMove], budget: TimeBudget) -> KnaMove:
        if not legal:
            raise ValueError("合法手が無い")
        if state.side is Side.KING:
            root = replace(state, assassins=None)  # King 側は暗殺者を知らない
            score = self._king_scorer(root)
            width = int(self._weights.king["beam_width"])
        else:
            root = state

            def score(s: KnaState) -> float:
                return score_for_assassin(s, self._rules.board, self._weights)

            width = int(self._weights.assassin["beam_width"])
        move = self._search(root, set(legal), score, width, budget)
        return move

    def _king_scorer(self, root: KnaState) -> Callable[[KnaState], float]:
        if root.card is None:
            raise ValueError("ラウンドカードが無い局面では選べない")
        ap = root.card.assassin_ap
        cache: dict[tuple[frozenset[int], frozenset[int]], list[frozenset[int]]] = {}

        def score(state: KnaState) -> float:
            known = (state.captured, state.slain)
            if known not in cache:
                cache[known] = hypotheses(state)
            return score_for_king(state, self._rules.board, cache[known], ap, self._weights)

        return score

    def _search(
        self,
        root: KnaState,
        allowed: set[KnaMove],
        score: Callable[[KnaState], float],
        width: int,
        budget: TimeBudget,
    ) -> KnaMove:
        best_score = score(root)
        best_move: KnaMove = FinishTurn() if FinishTurn() in allowed else next(iter(allowed))
        frontier: list[tuple[float, KnaState, KnaMove | None]] = [(best_score, root, None)]
        seen = {_key(root)}
        while frontier:
            grown: list[tuple[float, KnaState, KnaMove | None]] = []
            for _, state, first in frontier:
                for move in self._rules.legal_moves(state):
                    if isinstance(move, FinishTurn) or (first is None and move not in allowed):
                        continue
                    after = self._rules.apply(state, move)
                    key = _key(after)
                    if key in seen:
                        continue
                    seen.add(key)
                    value = score(after)
                    head = first if first is not None else move
                    grown.append((value, after, head))
                    if value > best_score:
                        best_score, best_move = value, head
                    if budget.expired():
                        return best_move
            grown.sort(key=lambda item: item[0], reverse=True)
            frontier = grown[:width]
        return best_move
