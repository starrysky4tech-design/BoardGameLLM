"""自己対戦で方針の強さを測る。

例: uv run python -m scripts.kna.selfplay --games 50 --king search --assassin random
"""

import argparse
import time
from collections import Counter
from pathlib import Path
from random import Random

from bglm.plugins.kna.logic.evaluation import Weights, load_weights
from bglm.plugins.kna.logic.rules import KnaRules
from bglm.plugins.kna.logic.simulation import Policy, RandomPolicy, play_game
from bglm.plugins.kna.logic.strategy import KnaStrategy


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=20)
    parser.add_argument("--king", choices=("search", "random"), default="search")
    parser.add_argument("--assassin", choices=("search", "random"), default="search")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument(
        "--rush",
        action="store_true",
        help="暗殺者を、隠れずに王へ迫る重み(実機の AI に近い)にする",
    )
    parser.add_argument("--weights", type=Path, help="King の重みの toml(調整の比較用)")
    args = parser.parse_args()
    if args.games < 1:
        parser.error("--games は1以上")

    rules = KnaRules()
    base = load_weights()
    king_weights = load_weights(args.weights) if args.weights else base
    assassin_weights = (
        Weights(base.king, {**base.assassin, "approach": 60.0, "revealed": 0.0, "exposed": 5.0})
        if args.rush
        else base
    )
    wins: Counter[str] = Counter()
    rounds = actions = king_actions = wounds = 0
    started = time.monotonic()
    for index in range(args.games):
        rng = Random(args.seed + index)

        def make(name: str, rng: Random, weights: Weights) -> Policy:
            return KnaStrategy(rules, weights) if name == "search" else RandomPolicy(rng)

        result = play_game(
            rules,
            make(args.king, rng, king_weights),
            make(args.assassin, rng, assassin_weights),
            rng,
        )
        wins[result.winner.value] += 1
        rounds += result.rounds
        actions += result.actions
        king_actions += result.king_actions
        wounds += result.state.wounds
        reason = (
            "escape"
            if result.state.escaped
            else "wounds"
            if result.state.wounds >= 2
            else "rounds"
            if result.state.expired
            else "assassins"
        )
        wins[f"by:{reason}"] += 1
    elapsed = time.monotonic() - started
    print(
        f"king={args.king} assassin={args.assassin} games={args.games} {dict(wins)} "
        f"avg_rounds={rounds / args.games:.1f} king_actions={king_actions / args.games:.1f} "
        f"wounds={wounds / args.games:.2f} sec/action={elapsed / actions:.3f}"
    )


if __name__ == "__main__":
    main()
