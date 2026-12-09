"""自己対戦で方針の 1 位の割合を測る。相手は規則ベース 3 人、自分はジャンゴ。席は局ごとに回す。

使い方: uv run python -m scripts.coltexpress.selfplay [--games 200] [--samples 24] [--workers 8]
"""

import argparse
import random
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import partial

from bglm.plugins.coltexpress.logic.evaluation import load_settings
from bglm.plugins.coltexpress.logic.models import Character
from bglm.plugins.coltexpress.logic.simulation import (
    play_game,
    random_policy,
    rule_policy,
    strategy_policy,
)
from bglm.plugins.coltexpress.logic.strategy import ColtStrategy

KINDS = ("random", "rule", "strategy")
SEATS = 4


def play(kind: str, seed: int, samples: int) -> tuple[str, int]:
    """1 局を打ち、自分の (勝敗, 所持金) を返す。"""
    rng = random.Random(seed)
    seat = seed % SEATS
    others: list[Character] = [c for c in Character if c is not Character.DJANGO]
    characters = rng.sample(others, SEATS - 1)
    characters.insert(seat, Character.DJANGO)
    if kind == "strategy":
        settings = replace(load_settings(), max_samples=samples, min_samples=1)
        mine = strategy_policy(
            ColtStrategy(settings=settings, rng=random.Random(seed)), limit_sec=600.0
        )
    elif kind == "rule":
        mine = rule_policy(random.Random(seed + 1))
    else:
        mine = random_policy(random.Random(seed + 1))
    opponent = rule_policy(rng)
    policies = [mine if i == seat else opponent for i in range(SEATS)]
    result = play_game(characters, policies, rng)
    return result.results[seat], result.money[seat]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--games", type=int, default=200)
    parser.add_argument("--samples", type=int, default=24)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    if min(args.games, args.samples, args.workers) < 1:
        raise SystemExit("--games、--samples、--workers は 1 以上")
    for kind in KINDS:
        start = time.monotonic()
        game = partial(play, kind, samples=args.samples)
        with ProcessPoolExecutor(args.workers) as pool:
            results = list(pool.map(game, range(args.games)))
        wins = sum(1 for result, _ in results if result == "win")
        money = sum(m for _, m in results) / len(results)
        elapsed = time.monotonic() - start
        print(
            f"{kind:8s} 1 位 {wins}/{args.games} ({wins / args.games:.1%})  "
            f"平均 {money:.0f}$  経過 {elapsed:.0f}s",
            flush=True,
        )


if __name__ == "__main__":
    main()
