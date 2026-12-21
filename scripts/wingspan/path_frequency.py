"""自己対戦で、実機で未確認の場面が 1 局に何回出るかを数える(フェーズ B の確認の優先順位を決める)。

使い方: uv run python -m scripts.wingspan.path_frequency [--games 30] [--policy strategy|random] [--samples 1]

数える場面(自分 = 席 0 の決定だけ):
- 手札 6 枚以上のときの決定(手札の読み取りと札の選択)
- 2 つ以上の生息地に置ける鳥のプレイ(生息地の選択)
- 能力の決定の種類(蓄える・差し込みなど。札の表の `power.kind`)
- 差し込み(`TuckCard`)
画面は使わない。札の表の鳥(83 種)だけが対象で、実機の頻度は札の表が増えると変わる。
"""

import argparse
import collections
import random
from collections.abc import Sequence

from bglm.plugins.wingspan.logic.cards import default_table
from bglm.plugins.wingspan.logic.powers import pending_power
from bglm.plugins.wingspan.logic.rules import WingspanRules
from bglm.plugins.wingspan.logic.setup import initial_state
from bglm.plugins.wingspan.logic.simulation import Policy, random_policy
from bglm.plugins.wingspan.logic.state import PlayBird, TuckCard, TuckTask, WingspanState
from bglm.plugins.wingspan.logic.strategy import strategy_policy

ME = 0
BIG_HAND = 6


def _one_game(seed: int, make_policy: str, samples: int) -> collections.Counter[str]:
    table = default_table()
    rules = WingspanRules(table)
    mine: Policy = (
        strategy_policy(seed, samples=samples)
        if make_policy == "strategy"
        else random_policy(random.Random(seed * 10))
    )
    other: Policy = random_policy(random.Random(seed * 10 + 1))
    state: WingspanState = initial_state(table, seed, 2)
    counts: collections.Counter[str] = collections.Counter()
    while not rules.is_terminal(state):
        legal = rules.legal_moves(state)
        who = state.to_move
        if who == ME:
            counts["decisions"] += 1
            if len(state.players[ME].hand) >= BIG_HAND:
                counts["hand>=6 decision"] += 1
            power = pending_power(state, table)
            if power is not None:
                counts[f"power decision: {power.kind}"] += 1
            if state.queue and isinstance(state.queue[0], TuckTask):
                counts["tuck task"] += 1
        move = (mine if who == ME else other)(state, legal, rules)
        if who == ME:
            if isinstance(move, PlayBird):
                counts["PlayBird"] += 1
                habitats = len(table.bird(move.card).habitats)
                if habitats >= 2:
                    counts[f"PlayBird of {habitats}-habitat bird"] += 1
            if isinstance(move, TuckCard):
                counts["TuckCard"] += 1
        state = rules.apply(state, move)
    return counts


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=30)
    parser.add_argument("--policy", choices=["strategy", "random"], default="strategy")
    parser.add_argument("--samples", type=int, default=1)
    args = parser.parse_args(argv)

    total: collections.Counter[str] = collections.Counter()
    games_with: collections.Counter[str] = collections.Counter()
    for seed in range(1, args.games + 1):
        counts = _one_game(seed, args.policy, args.samples)
        total.update(counts)
        games_with.update(k for k, v in counts.items() if v > 0)
    n = args.games
    print(f"{n} 局({args.policy}。自分の決定だけ)")
    print(f"{'場面':<52}{'1局あたり':>10}{'出た局':>10}")
    for key in sorted(total):
        print(f"{key:<52}{total[key] / n:>10.2f}{games_with[key]:>7}/{n}")


if __name__ == "__main__":
    main()
