"""ISMCTS(Single-Observer Information Set MCTS)。ネットなし版。

木は根プレイヤーの情報集合の木を 1 本だけ持つ。値 v は常に根プレイヤー視点で求め、逆伝播では
手を指したプレイヤーの視点に直す(相手の手なら 1 - v)。選択式は UCT
`Q + c_uct * sqrt(ln N_avail / N)`。探索はラウンドをまたがない。ラウンド終了時の値は、
ラウンドの勝利数からマッチの勝率に換算する。
"""

import math
from collections.abc import Callable
from dataclasses import dataclass
from random import Random

from bglm.core.errors import ConfigError
from bglm.plugins.jaipur.logic.determinize import Determinizer
from bglm.plugins.jaipur.logic.engine import Engine
from bglm.plugins.jaipur.logic.models import Action, GameState, PlayerView
from bglm.plugins.jaipur.logic.rollout import heuristic_round_win_probability, playout
from bglm.plugins.jaipur.logic.ruleset import GameRules

ITERATIONS_RANGE = (1, 100_000)  # 下限 1 は「探索なし」を避けるため。上限は時間が現実的な範囲(仮)
C_UCT_MAX = 10.0  # Q は [0, 1] なので、探索項の係数の上限は十分に大きい値(仮)
LEAF_MODES = ("rollout", "heuristic", "mixed")
# 得点差の混ぜ方: 勝敗が同じ手の間に優劣を付け、ラウンドを終わらせる手(売る)へ寄せる。
# 勝ちが確定的な局面で交換を繰り返してラウンドが終わらない、という停滞を防ぐ。
# 勝敗の差(0 と 1)を逆転させないよう、重みは 0.5 未満に限る。
MARGIN_WEIGHT_MAX = 0.4
MARGIN_SCALE = 20.0  # 得点差(点)をロジスティック関数に通すときの尺度(仮)


@dataclass(frozen=True)
class IsmctsConfig:
    c_uct: float = 0.7  # UCB1 相当の sqrt(2) より小さい値から始める(仮)
    rollout_epsilon: float = 0.1  # プレイアウトに混ぜる無作為の割合(仮)
    leaf_eval: str = "rollout"  # "rollout" / "heuristic" / "mixed"(両者の平均)
    margin_weight: float = 0.05  # ラウンド終了時の得点差を値に混ぜる割合(仮)。下の説明を参照

    def __post_init__(self) -> None:
        if not 0 < self.c_uct <= C_UCT_MAX:
            raise ConfigError(f"c_uct は 0 より大きく {C_UCT_MAX} 以下: {self.c_uct}")
        if not 0 <= self.rollout_epsilon <= 1:
            raise ConfigError(f"rollout_epsilon は 0〜1: {self.rollout_epsilon}")
        if not 0 <= self.margin_weight <= MARGIN_WEIGHT_MAX:
            raise ConfigError(f"margin_weight は 0〜{MARGIN_WEIGHT_MAX}: {self.margin_weight}")
        if self.leaf_eval not in LEAF_MODES:
            raise ConfigError(f"leaf_eval は {LEAF_MODES} のどれか: {self.leaf_eval}")


@dataclass(frozen=True)
class SearchResult:
    action: Action
    iterations: int
    value: float  # 根の最多訪問手の Q(根プレイヤー視点の勝率の見積もり)
    policy: dict[Action, float]  # 候補ごとの訪問の割合


class _Node:
    """子ノード。親から見た「その手」の統計を持つ。"""

    __slots__ = ("avail", "children", "n", "w")

    def __init__(self) -> None:
        self.n = 0  # 訪問回数
        self.w = 0.0  # 値の合計(その手を指したプレイヤーの視点)
        self.avail = 0  # その手が候補だった回数
        self.children: dict[Action, _Node] = {}


def round_boundary_value(round_wins: tuple[int, int], rounds_to_win: int) -> float:
    """ラウンド終了後の勝利数(根プレイヤー, 相手)から、マッチの勝率への換算。

    以降の各ラウンドを五分五分とみなし、自分が先に `rounds_to_win` に届く確率を返す
    (2 本先取で 1-0 なら 0.75、1-1 なら 0.5)。先手の有利は無視する。
    """
    mine, theirs = round_wins
    need_me = rounds_to_win - mine
    need_opp = rounds_to_win - theirs
    if need_me <= 0:
        return 1.0
    if need_opp <= 0:
        return 0.0
    n = need_me + need_opp - 1  # この回数だけ打てば、どちらかが必ず届く
    wins: int = sum(math.comb(n, k) for k in range(need_me, n + 1))
    return wins / (1 << n)


class IsmctsSearcher:
    """視点から探索して 1 手を返す。打ち切りは反復の回数か、呼び出し側の関数で決める。"""

    def __init__(self, engine: Engine, rules: GameRules, config: IsmctsConfig) -> None:
        self.engine = engine
        self.rules = rules
        self.config = config
        self.determinizer = Determinizer(rules)

    def search(
        self,
        view: PlayerView,
        rng: Random,
        iterations: int | None = None,
        should_stop: Callable[[], bool] | None = None,
    ) -> SearchResult:
        """`iterations` 回、または `should_stop()` が True になるまで探索する(どちらか必須)。

        `should_stop` のときも最低 1 回は反復する。
        """
        if (iterations is None) == (should_stop is None):
            raise ConfigError("iterations と should_stop はどちらか一方だけを指定する")
        if iterations is not None and not (
            ITERATIONS_RANGE[0] <= iterations <= ITERATIONS_RANGE[1]
        ):
            raise ConfigError(f"iterations は {ITERATIONS_RANGE[0]}〜{ITERATIONS_RANGE[1]}")
        legal = view.legal
        if not legal:
            raise ValueError("合法手が無い")
        if len(legal) == 1:  # 候補が 1 つなら探索しない
            return SearchResult(legal[0], 0, 0.0, {legal[0]: 1.0})
        root = _Node()
        done = 0
        while True:
            self._iterate(root, view, rng)
            done += 1
            if iterations is not None:
                if done >= iterations:
                    break
            elif should_stop is not None and should_stop():
                break
        return self._result(root, legal, done)

    # ---- 1 回の反復 ----

    def _iterate(self, root: _Node, view: PlayerView, rng: Random) -> None:
        engine = self.engine
        me = view.me
        s = self.determinizer.determinize(view, rng)  # 見えない情報を 1 通り仮定
        node = root
        path: list[tuple[_Node, int]] = []  # (子ノード, その手を指した席)
        while True:
            if s.round_done:
                v = self._boundary(s, me)
                break
            actions = engine.legal_actions(s)
            children = node.children
            for a in actions:
                child = children.get(a)
                if child is not None:
                    child.avail += 1
            unexpanded = [a for a in actions if a not in children]
            if unexpanded:
                a = rng.choice(unexpanded)  # 未展開の候補から無作為に展開
                child = _Node()
                child.avail = 1
                children[a] = child
                path.append((child, s.to_move))
                engine.apply(s, a)
                v = self._evaluate(s, me, rng)  # 展開したら降下をやめる
                break
            a = self._select(node, actions)
            child = children[a]
            path.append((child, s.to_move))
            engine.apply(s, a)
            node = child
        for child, mover in path:
            child.n += 1
            child.w += v if mover == me else 1.0 - v

    def _select(self, node: _Node, actions: list[Action]) -> Action:
        """UCT。同点は候補の並びで先のもの。"""
        c = self.config.c_uct
        best = actions[0]
        best_score = -math.inf
        for a in actions:
            child = node.children[a]
            score = child.w / child.n + c * math.sqrt(math.log(child.avail) / child.n)
            if score > best_score:
                best_score = score
                best = a
        return best

    def _evaluate(self, s: GameState, me: int, rng: Random) -> float:
        """葉の評価。`leaf_eval` でプレイアウト・評価による見積もり・両者の平均を選ぶ。"""
        mode = self.config.leaf_eval
        if s.round_done:
            return self._boundary(s, me)
        heuristic = 0.0
        if mode != "rollout":
            p = heuristic_round_win_probability(s, me)
            need = s.rules.rounds_to_win
            win = round_boundary_value((s.round_wins[me] + 1, s.round_wins[1 - me]), need)
            lose = round_boundary_value((s.round_wins[me], s.round_wins[1 - me] + 1), need)
            heuristic = p * win + (1 - p) * lose
            if mode == "heuristic":
                return heuristic
        playout(self.engine, s, rng, self.config.rollout_epsilon)
        rolled = self._boundary(s, me)
        return rolled if mode == "rollout" else 0.5 * (heuristic + rolled)

    def _boundary(self, s: GameState, me: int) -> float:
        if s.last_result is None:
            self.engine.settle_round(s)
        assert s.last_result is not None
        base = round_boundary_value((s.round_wins[me], s.round_wins[1 - me]), s.rules.rounds_to_win)
        w = self.config.margin_weight
        if w == 0:
            return base
        diff = s.last_result.scores[me] - s.last_result.scores[1 - me]
        return (1 - w) * base + w / (1.0 + math.exp(-diff / MARGIN_SCALE))

    # ---- 結果 ----

    @staticmethod
    def _result(root: _Node, legal: tuple[Action, ...], done: int) -> SearchResult:
        total = sum(c.n for c in root.children.values())
        best: Action | None = None
        best_key = (-1, -1.0)
        for a in legal:  # 訪問回数が同じなら Q、それも同じなら先頭の手
            child = root.children.get(a)
            if child is None or child.n == 0:
                continue
            key = (child.n, child.w / child.n)
            if key > best_key:
                best_key = key
                best = a
        assert best is not None
        policy = {a: root.children[a].n / total for a in legal if a in root.children}
        return SearchResult(best, done, best_key[1], policy)
