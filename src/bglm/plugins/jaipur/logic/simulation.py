"""自己対戦(1 マッチを完走させる)。両者とも追跡(`KnowledgeTracker`)の視点だけで判断する。

実機と同じ経路(公開イベントだけで視点を作る)で動かすので、追跡の不具合も自己対戦で見つかる。
`verify_views=True` のときは、追跡の視点が全情報の視点と一致することを毎手確かめる。
"""

from collections.abc import Callable
from dataclasses import dataclass
from random import Random

from bglm.plugins.jaipur.logic.determinize import Determinizer
from bglm.plugins.jaipur.logic.engine import Engine
from bglm.plugins.jaipur.logic.knowledge import (
    KnowledgeTracker,
    event_for_opponent,
    view_from_game_state,
)
from bglm.plugins.jaipur.logic.models import Action, GameState, PlayerView, RoundResult
from bglm.plugins.jaipur.logic.rollout import choose_move
from bglm.plugins.jaipur.logic.ruleset import GameRules

Policy = Callable[[PlayerView, Random], Action]


@dataclass(frozen=True)
class MatchResult:
    winner: int
    rounds: tuple[RoundResult, ...]
    moves: int  # マッチ全体の手数


def random_policy(view: PlayerView, rng: Random) -> Action:
    return rng.choice(view.legal)


def greedy_policy(rules: GameRules, epsilon: float = 0.0) -> Policy:
    """プレイアウト方策そのものを打つ方策。見えない部分は仮定の状態で補う(方策は見える情報しか使わない)。"""
    engine = Engine()
    determinizer = Determinizer(rules)

    def policy(view: PlayerView, rng: Random) -> Action:
        return choose_move(engine, determinizer.determinize(view, rng), rng, epsilon)

    return policy


def _start_tracker(t: KnowledgeTracker, s: GameState) -> None:
    me, opp = t.me, 1 - t.me
    t.start_round(
        my_hand=s.hands[me],
        my_herd=s.herds[me],
        opp_hand_size=len(s.hands[opp]),
        opp_herd=s.herds[opp],
        market=s.market,
        deck_size=len(s.deck),
        round_first=s.round_first,
        round_wins=(s.round_wins[0], s.round_wins[1]),
    )


def play_match(
    rules: GameRules,
    players: tuple[Policy, Policy],
    seed: int,
    verify_views: bool = False,
    first: int = 0,
) -> MatchResult:
    """席 0・席 1 に `players` を割り当てて 1 マッチ打つ。

    乱数は配り用(seed から)と、席ごとのプレイヤー用(seed から派生)に分ける。
    """
    engine = Engine()
    s = engine.new_match(rules, deal_seed=seed, first=first)
    rngs = (Random(seed * 2 + 1_000_003), Random(seed * 2 + 1_000_004))
    trackers = (KnowledgeTracker(rules, 0), KnowledgeTracker(rules, 1))
    results: list[RoundResult] = []
    moves = 0
    while True:
        for t in trackers:
            _start_tracker(t, s)
        while not s.round_done:
            p = s.to_move
            legal = tuple(engine.legal_actions(s))
            view = trackers[p].view(legal)
            if verify_views:
                truth = view_from_game_state(s, p, legal)
                if view != truth:
                    raise AssertionError(f"追跡の視点が全情報の視点と違う(seat={p}, 手数={moves})")
            action = players[p](view, rngs[p])
            if action not in legal:
                raise ValueError(f"方策が合法でない手を返した: seat={p} {action}")
            ev = engine.apply(s, action)
            trackers[p].observe(ev)
            trackers[1 - p].observe(event_for_opponent(ev))
            moves += 1
        results.append(engine.settle_round(s))
        winner = engine.match_winner(s)
        if winner is not None:
            return MatchResult(winner, tuple(results), moves)
        engine.next_round(s)
