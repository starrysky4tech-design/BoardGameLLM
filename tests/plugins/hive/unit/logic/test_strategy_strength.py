"""Hive の思考の強さ。1手の詰みを指す・防ぐことと、ランダムな相手に勝つことを確かめる。

局面と期待する手は、ルール(囲まれた女王の側が負け。バッタは直線上の駒を越えて最初の空きへ、
アリはハイブの縁を滑ってどこへでも)から手で作る。持ち時間では打ち切らず、結果は毎回同じ。
"""

import random

import pytest
from tests.plugins.hive.support.helpers import B, W, at, state

from bglm.core.models import TimeBudget
from bglm.plugins.hive.logic.models import Color, HiveMove, HiveState, Kind, Move, initial_state
from bglm.plugins.hive.logic.rules import HiveRules
from bglm.plugins.hive.logic.strategy import HiveStrategy

RULES = HiveRules()


def choose(s: HiveState, max_depth: int, seed: int = 0) -> HiveMove:
    strategy = HiveStrategy(RULES, rng=random.Random(seed), max_depth=max_depth)
    return strategy.choose(s, RULES.legal_moves(s), TimeBudget(1e9))


def winning_moves(s: HiveState) -> list[HiveMove]:
    """指した直後に、相手の負けで終わる手。"""
    return [m for m in RULES.legal_moves(s) if RULES.outcome(RULES.apply(s, m)) == "lose"]


def surrounded_but_one(queen: Color, hunter: Kind, to_move: Color) -> HiveState:
    """(0,0) の女王の周りが (1,0) だけ空いていて、相手の hunter が (-2,0) にいる局面。"""
    other = B if queen is W else W
    return state(
        [
            (0, 0, queen, Kind.QUEEN),
            (1, -1, queen, Kind.ANT),
            (0, -1, queen, Kind.SPIDER),
            (-1, 0, other, Kind.BEETLE),
            (-1, 1, other, Kind.QUEEN),
            (0, 1, queen, Kind.ANT),
            (-2, 0, other, hunter),
        ],
        to_move=to_move,
        turn=12 if to_move is W else 13,
    )


@pytest.mark.parametrize("max_depth", [1, 2])
@pytest.mark.parametrize("hunter", [Kind.GRASSHOPPER, Kind.ANT])
def test_takes_the_mate_in_one(hunter: Kind, max_depth: int) -> None:
    s = surrounded_but_one(queen=B, hunter=hunter, to_move=W)
    mate = Move(at(-2, 0), at(1, 0))
    assert winning_moves(s) == [mate]

    for seed in range(3):
        assert choose(s, max_depth, seed) == mate


def test_pins_the_piece_that_threatens_to_mate() -> None:
    # 白の女王の周りは黒の 5 駒(白には動かせない)。黒のアリが (1,0) に入ると白の負け。
    # 白のアリを、黒のアリだけに触れるマスへ動かすと、ワンハイブの規則で黒のアリは動けない
    ring = [(1, -1), (0, -1), (-1, 0), (-1, 1), (0, 1)]
    kinds = [Kind.SPIDER, Kind.SPIDER, Kind.GRASSHOPPER, Kind.QUEEN, Kind.GRASSHOPPER]
    s = state(
        [
            (0, 0, W, Kind.QUEEN),
            *[(q, r, B, kind) for (q, r), kind in zip(ring, kinds, strict=True)],
            (-2, 0, B, Kind.ANT),
            (0, 2, W, Kind.ANT),
        ],
        turn=12,
    )
    # 黒のアリ (-2,0) の隣のうち、他の駒に触れないのは次の 3 マス
    pins = [Move(at(0, 2), at(*cell)) for cell in ((-3, 0), (-3, 1), (-2, -1))]
    safe = [m for m in RULES.legal_moves(s) if not winning_moves(RULES.apply(s, m))]
    safe = [m for m in safe if RULES.outcome(RULES.apply(s, m)) != "win"]
    assert sorted(safe, key=repr) == sorted(pins, key=repr)
    assert len(RULES.legal_moves(s)) >= 4 * len(safe)  # 当てずっぽうでは、たいてい防げない

    for seed in range(3):
        assert choose(s, max_depth=2, seed=seed) in pins


def test_beats_a_random_opponent() -> None:
    """深さ1で、色を交互に10局。2026-12-10 の計測は20局で20勝(深さ2は6局で5勝1打ち切り)。"""
    results = []
    for seed in range(10):
        me, rng = Color(seed % 2), random.Random(seed)
        strategy = HiveStrategy(RULES, rng=random.Random(seed), max_depth=1)
        s = initial_state()
        while not RULES.is_terminal(s) and s.turn < 150:
            legal = RULES.legal_moves(s)
            if s.to_move is me:
                move = strategy.choose(s, legal, TimeBudget(1e9))
            else:
                move = rng.choice(legal)
            s = RULES.apply(s, move)
        outcome = RULES.outcome(s)
        won = outcome == ("win" if s.to_move is me else "lose")
        results.append("win" if won else outcome or "cap")

    assert results.count("win") >= 9 and "lose" not in results, results
