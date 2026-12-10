"""実機の対局で保存した画面を、King & Assassins のプラグインと実行ループに順に通す。

画面は保存した順に 1 枚ずつ返し、入力はどこにも送らない。認識と操作が画面を取る回数が記録と
同じであることが前提なので、取る回数を変えたら、実機で記録を取り直す。
相手の手番を待つ間の画面は保存されないので、ラウンドの数字が読める 10 までを使う。

思考は記録の手をそのまま返す(読み筋を変えても、記録の画面とずれないようにする)。
画面(Git 管理外)が無ければ飛ばす。
"""

from pathlib import Path
from typing import Any

from tests.common.support.recorded import (
    MAX_THINK_SEC,
    RUN_ID,
    RecordedStrategy,
    play_recorded,
    recorded_steps,
)

from bglm.application.replay import Replayer
from bglm.core.config import RunnerConfig
from bglm.core.models import StopReason
from bglm.infrastructure.run_logger import FsRunReader
from bglm.plugins.kna import KnaPlugin
from bglm.plugins.kna.vision.executor import KnaExecutor
from bglm.plugins.kna.vision.recognizer import KnaRecognizer

RECORDED = Path("datasets/raw/kna/runs_archive/20261210-113457-kna")
# 相手の手番を何度もまたぎ、捕らえた市民が 5 人(8 手目)になるまで
STEPS = 10


class RecordedPlugin(KnaPlugin):
    """操作の後の待ちを省き、記録の手を指す。"""

    def __init__(self, moves: list[Any]) -> None:
        super().__init__()
        self._strategy = RecordedStrategy(moves)

    def recognizer(self) -> KnaRecognizer:
        return KnaRecognizer(self._rules, self._memo, sleep=lambda _: None)

    def strategy(self) -> RecordedStrategy:  # type: ignore[override]
        return self._strategy

    def executor(self) -> KnaExecutor:
        return KnaExecutor(self._rules, self._memo, sleep=lambda _: None)


def unordered(state: dict[str, Any]) -> dict[str, Any]:
    """記録は、集合を並べ替える前の形で保存されている。"""
    return {**state, "captured": sorted(state["captured"]), "slain": sorted(state["slain"])}


def test_recorded_game_is_followed_and_replayed_at_every_step(tmp_path: Path) -> None:
    recorded = recorded_steps(RECORDED, STEPS)
    moves = [s["chosen_move"] for s in recorded]
    # 信頼度の下限と、画面が変わらない回数の上限は、config/kna.toml と同じ
    config = RunnerConfig(
        step_limit=STEPS,
        confidence_threshold=0.5,
        unchanged_limit=50,
        think_budget_sec=MAX_THINK_SEC,
    )

    summary, steps = play_recorded(RecordedPlugin(moves), RECORDED, recorded, tmp_path, config)

    assert summary.stop_reason is StopReason.STEP_LIMIT and summary.steps == STEPS
    for want, got in zip(recorded, steps, strict=True):
        assert got.recognition["state"] == unordered(want["recognition"]["state"]), want["step"]
        assert got.chosen_move == want["chosen_move"], want["step"]
        # 記録の先頭には、手にならない回(視点を戻すタップ)の入力が付くことがある
        assert got.actions and want["actions"][-len(got.actions) :] == got.actions, want["step"]
        assert len(got.frame_paths) == len(want["frame_paths"]), want["step"]

    replayer = Replayer(RecordedPlugin(moves), FsRunReader(tmp_path), MAX_THINK_SEC)
    results = replayer.replay(RUN_ID)

    assert [r.step for r in results] == list(range(1, STEPS + 1))
    assert all(r.consistent for r in results), [r.step for r in results if not r.consistent]
