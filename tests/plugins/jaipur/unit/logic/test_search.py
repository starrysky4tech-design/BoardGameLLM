"""隠れた情報の標本化、探索、自己対戦。"""

import random

import pytest

from bglm.core.errors import ConfigError
from bglm.core.models import TimeBudget
from bglm.plugins.jaipur.logic.determinize import Determinizer
from bglm.plugins.jaipur.logic.engine import Engine
from bglm.plugins.jaipur.logic.ismcts import IsmctsConfig, IsmctsSearcher, round_boundary_value
from bglm.plugins.jaipur.logic.knowledge import KnowledgeTracker, view_from_game_state
from bglm.plugins.jaipur.logic.ruleset import load_rules
from bglm.plugins.jaipur.logic.simulation import greedy_policy, play_match, random_policy
from bglm.plugins.jaipur.logic.strategy import JaipurSearchStrategy, load_settings
from plugins.jaipur.support.states import CA

R = load_rules()
E = Engine()


def a_view(seed: int = 4, moves: int = 12):  # type: ignore[no-untyped-def]
    """途中まで進めた局面の、手番側の追跡経由の視点。"""
    rng = random.Random(seed)
    s = E.new_match(R, seed, 0)
    trackers = (KnowledgeTracker(R, 0), KnowledgeTracker(R, 1))
    from bglm.plugins.jaipur.logic.knowledge import event_for_opponent

    for t in trackers:
        me = t.me
        t.start_round(
            s.hands[me],
            s.herds[me],
            len(s.hands[1 - me]),
            s.herds[1 - me],
            s.market,
            len(s.deck),
            0,
        )
    for _ in range(moves):
        if s.round_done:
            break
        p = s.to_move
        ev = E.apply(s, rng.choice(E.legal_actions(s)))
        trackers[p].observe(ev)
        trackers[1 - p].observe(event_for_opponent(ev))
    p = s.to_move
    return s, trackers[p].view(tuple(E.legal_actions(s)))


def test_samples_consistent_with_view() -> None:
    """標本は見えている情報と矛盾しない"""
    for seed in range(15):
        truth, view = a_view(seed)
        if truth.round_done:
            continue
        det = Determinizer(R)
        rng = random.Random(seed)
        for _ in range(20):
            s = det.determinize(view, rng)
            assert len(s.deck) == view.deck_size
            assert len(s.hands[1 - view.me]) == view.opp_hand_size
            assert CA not in s.hands[1 - view.me]
            assert s.hands[view.me] == list(view.my_hand)
            assert s.market == list(view.market)
            # 標本から視点を作り直すと、元の視点と(合法手を除いて)一致する
            again = view_from_game_state(s, view.me)
            assert again.unseen == view.unseen
            assert again.opp_known == view.opp_known
            assert again.unseen_bonus_values == view.unseen_bonus_values
            assert again.my_score == view.my_score
            assert again.opp_score_visible == view.opp_score_visible
            total = len(s.deck) + len(s.market) + sum(map(len, s.hands)) + sum(s.herds)
            assert total + len(s.sold) == 55


def test_samples_vary_in_opponent_hand() -> None:
    """標本は無作為で 相手の手札の中身が標本ごとに変わる"""
    _, view = a_view(2, moves=2)
    det = Determinizer(R)
    rng = random.Random(1)
    hands = {tuple(sorted(det.determinize(view, rng).hands[1 - view.me])) for _ in range(30)}
    assert len(hands) > 1


def test_boundary_value_for_round_wins() -> None:
    """決着後の換算値は2本先取で1 0なら0 75 1 1なら0 5"""
    assert round_boundary_value((1, 0), 2) == 0.75
    assert round_boundary_value((0, 1), 2) == 0.25
    assert round_boundary_value((1, 1), 2) == 0.5
    assert round_boundary_value((2, 0), 2) == 1.0
    assert round_boundary_value((0, 2), 2) == 0.0
    assert round_boundary_value((0, 0), 1) == 0.5
    assert round_boundary_value((0, 0), 3) == 0.5


def test_search_config_rejects_out_of_range() -> None:
    """探索の設定は範囲外を拒否する"""
    for bad in (
        {"c_uct": 0.0},
        {"c_uct": 11.0},
        {"rollout_epsilon": -0.1},
        {"rollout_epsilon": 1.1},
        {"margin_weight": 0.5},
        {"leaf_eval": "x"},
    ):
        with pytest.raises(ConfigError):
            IsmctsConfig(**bad)  # type: ignore[arg-type]
    searcher = IsmctsSearcher(E, R, IsmctsConfig())
    _, view = a_view()
    with pytest.raises(ConfigError):
        searcher.search(view, random.Random(0), iterations=0)
    with pytest.raises(ConfigError):
        searcher.search(view, random.Random(0))


def test_search_returns_legal_move_reproducibly() -> None:
    """探索は合法手を返し 同じ種なら同じ結果"""
    _, view = a_view(6)
    searcher = IsmctsSearcher(E, R, IsmctsConfig())
    r1 = searcher.search(view, random.Random(3), iterations=40)
    r2 = searcher.search(view, random.Random(3), iterations=40)
    assert r1.action in view.legal and r1.action == r2.action
    assert r1.iterations == 40
    assert abs(sum(r1.policy.values()) - 1.0) < 1e-9


def test_single_legal_move_skips_search() -> None:
    """合法手が1つなら探索しない"""
    from dataclasses import replace

    _, view = a_view()
    only = replace(view, legal=(view.legal[0],))
    r = IsmctsSearcher(E, R, IsmctsConfig()).search(only, random.Random(0), iterations=10)
    assert r.iterations == 0 and r.action == only.legal[0]


def test_no_legal_move_rejected() -> None:
    """合法手が無ければ拒否する"""
    from dataclasses import replace

    _, view = a_view()
    with pytest.raises(ValueError):
        IsmctsSearcher(E, R, IsmctsConfig()).search(
            replace(view, legal=()), random.Random(0), iterations=1
        )


def test_time_budget_stops_search_after_at_least_one_iteration() -> None:
    """持ち時間が尽きると探索を打ち切る 最低1回は回す"""
    _, view = a_view()
    ticks = iter(range(10_000))
    budget = TimeBudget(0.05, clock=lambda: next(ticks) * 0.01)
    r = JaipurSearchStrategy(R).choose(view, budget, random.Random(0))
    assert 1 <= r.iterations <= 10
    assert r.action in view.legal


def test_default_settings_load() -> None:
    """既定の設定を読める"""
    st = load_settings()
    assert st.think_sec == 5.0 and st.ismcts.leaf_eval == "rollout"


def test_playout_policy_beats_random() -> None:
    """プレイアウト方策は無作為の方針に勝ち越す"""
    g = greedy_policy(R)
    wins = sum(
        play_match(R, (g, random_policy), seed, first=seed % 2).winner == 0 for seed in range(30)
    )
    assert wins >= 27


def test_search_beats_random() -> None:
    """探索は無作為の方針に勝ち越す"""
    strat = JaipurSearchStrategy(R)

    def ismcts(view, rng):  # type: ignore[no-untyped-def]
        return strat.choose_with_iterations(view, rng, 30).action

    wins = sum(
        play_match(R, (ismcts, random_policy), seed, first=seed % 2).winner == 0
        for seed in range(4)
    )
    assert wins >= 3  # 実測: 30 反復で 20 マッチ中 20 勝(2026-12-09)


def test_self_play_reproducible_and_completes() -> None:
    """自己対戦は固定の種で再現し 1マッチを完走する"""
    g = greedy_policy(R)
    r1 = play_match(R, (g, g), 9)
    r2 = play_match(R, (g, g), 9)
    assert r1 == r2
    assert max(sum(x.winner == s for x in r1.rounds) for s in (0, 1)) == 2
    assert r1.moves > 0
