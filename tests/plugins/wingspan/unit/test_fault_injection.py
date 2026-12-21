"""模擬の端末で、実行ループと回復処理を 1 局ぶん回す(故障注入)。実機の前に、回復の効きを確かめる。

故障の割合は、実機の停止の記録(2026-12-15 以降の 18 回・700 手で、39 手に 1 回止まった)に近い値にした。
実測は `uv run python -m scripts.wingspan.fault_injection`(2026-12-21、60 局: 回復なし 1〜14 局、回復あり 59〜60 局が完走)。
"""

import pytest
from scripts.wingspan.fault_injection import Faults, GameRun, run_game, summarize

from bglm.core.models import StopReason

SEEDS = range(24)
REAL = Faults(unknown=0.01, pre=0.01, mid=0.005)


def games(faults: Faults, limit: int) -> list[GameRun]:
    return [run_game(seed, faults, limit) for seed in SEEDS]


def test_games_complete_without_faults() -> None:
    runs = games(Faults(), 0)

    assert all(r.completed for r in runs)
    assert all(r.summary.recoveries == [] for r in runs)


def test_without_recovery_most_games_stop_under_realistic_faults() -> None:
    done = sum(r.completed for r in games(REAL, 0))

    assert done <= len(SEEDS) // 2  # 1 局に 60 回前後の判断があり、故障は 1〜2 回は入る


def test_with_recovery_games_complete_under_realistic_faults() -> None:
    runs = games(REAL, 3)

    assert sum(r.completed for r in runs) >= len(SEEDS) - 1
    assert summarize(runs)["recoveries"]  # 回復が実際に使われた


def test_a_move_kind_that_always_fails_is_routed_around() -> None:
    runs = games(Faults(bad_moves=frozenset({"PlayBird"})), 3)

    assert all(r.completed for r in runs)


def test_failures_beyond_the_limit_still_stop_with_a_reason() -> None:
    runs = games(Faults(pre=1.0), 3)  # 全ての手が、入力の前に失敗する

    assert not any(r.completed for r in runs)
    assert all(r.summary.stop_reason is StopReason.UNKNOWN_SCREEN for r in runs)
    assert all((r.summary.detail or "").startswith("hand_mismatch") for r in runs)
    assert all(r.summary.steps == 0 for r in runs)  # 無限に試さず、入力も送らず止まる


@pytest.mark.parametrize("burst", [1, 3])
def test_a_screen_that_never_becomes_readable_stops_after_the_limit(burst: int) -> None:
    runs = [run_game(seed, Faults(unknown=1.0, burst=burst), 3) for seed in range(4)]

    for r in runs:
        assert r.summary.stop_reason is StopReason.UNKNOWN_SCREEN
        assert r.summary.steps == 0  # 読めない画面では、1 度も入力を送らない
        assert [x["kind"] for x in r.summary.recoveries] == ["re-observe"] * 3
