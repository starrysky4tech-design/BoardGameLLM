"""実機の対局で保存した画面を、King & Assassins のプラグインと実行ループに順に通す。

画面は保存した順に 1 枚ずつ返し、入力はどこにも送らない。認識と操作が画面を取る回数が記録と
同じであることが前提なので、取る回数を変えたら、実機で記録を取り直す。
相手の手番を待つ間の画面は保存されないので、ラウンドの数字が読める 10 までを使う。

思考は記録の手をそのまま返す(読み筋を変えても、記録の画面とずれないようにする)。
画面(Git 管理外)が無ければ飛ばす。
"""

import json
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from tests.common.support.fake_game import ArrayEqualDetector
from tests.common.support.recorded import MAX_THINK_SEC, RUN_ID

from bglm.application.game_io import LiveGameIo
from bglm.application.replay import Replayer
from bglm.application.runner import AgentRunner
from bglm.application.safety import AbortFlag, SafetyGuard
from bglm.application.serialization import jsonable
from bglm.core.config import RunnerConfig
from bglm.core.errors import SourceLostError
from bglm.core.models import Frame, InputAction, StopReason, TimeBudget
from bglm.infrastructure.run_logger import FsRunReader, RunLogger, load_steps
from bglm.plugins.kna import KnaPlugin
from bglm.plugins.kna.logic.models import KnaMove, KnaState
from bglm.plugins.kna.vision.executor import KnaExecutor
from bglm.plugins.kna.vision.recognizer import KnaRecognizer
from bglm.toolkit.images import load_image

RECORDED = Path("datasets/raw/kna/runs_archive/20261210-113457-kna")
# 相手の手番を何度もまたぎ、捕らえた市民が 5 人(8 手目)になるまで
STEPS = 10


class RecordedGame:
    """保存した画面を順に返す。画面の取得元と入力先を兼ねる(入力はどこにも送らない)。"""

    def __init__(self, frames: Sequence[Path]) -> None:
        self._frames = list(frames)
        self.taken = 0

    def capture(self) -> Frame:
        if self.taken >= len(self._frames):
            raise SourceLostError("記録の画面を使い切った")
        image = load_image(self._frames[self.taken])
        assert image is not None, self._frames[self.taken]
        self.taken += 1
        return Frame.from_image(image, datetime(2026, 12, 10))

    def perform(self, action: InputAction) -> None:
        pass


class RecordedStrategy:
    """記録の手を、順に返す。合法手に無ければ失敗にする。"""

    def __init__(self, moves: list[Any]) -> None:
        self._moves = iter(moves)

    def choose(self, state: KnaState, legal: Sequence[KnaMove], budget: TimeBudget) -> KnaMove:
        recorded = next(self._moves)
        return next(move for move in legal if jsonable(move) == recorded)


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


def recorded_steps() -> list[dict[str, Any]]:
    paths = [RECORDED / "steps" / f"{n:06d}" / "step.json" for n in range(1, STEPS + 1)]
    if not all(path.exists() for path in paths):
        pytest.skip("実機の記録が無い(Git管理外)")
    return [json.loads(path.read_text(encoding="utf-8")) for path in paths]


def unordered(state: dict[str, Any]) -> dict[str, Any]:
    """記録は、集合を並べ替える前の形で保存されている。"""
    return {**state, "captured": sorted(state["captured"]), "slain": sorted(state["slain"])}


def test_recorded_game_is_followed_and_replayed_at_every_step(tmp_path: Path) -> None:
    recorded = recorded_steps()
    moves = [s["chosen_move"] for s in recorded]
    game = RecordedGame([RECORDED / path for s in recorded for path in s["frame_paths"]])
    flag = AbortFlag()
    # 信頼度の下限と、画面が変わらない回数の上限は、config/kna.toml と同じ
    config = RunnerConfig(
        step_limit=STEPS,
        confidence_threshold=0.5,
        unchanged_limit=50,
        think_budget_sec=MAX_THINK_SEC,
    )
    runner: AgentRunner[Any, Any] = AgentRunner(
        plugin=RecordedPlugin(moves),
        io=LiveGameIo(game, game, flag.is_set),
        detector=ArrayEqualDetector(),
        sink=RunLogger(tmp_path, RUN_ID),
        guard=SafetyGuard(config, flag),
        config=config,
        run_id=RUN_ID,
        mode="auto",
        sleep=lambda _: None,
    )

    summary = runner.run()

    assert summary.stop_reason is StopReason.STEP_LIMIT and summary.steps == STEPS
    for want, got in zip(recorded, load_steps(tmp_path / RUN_ID), strict=True):
        assert got.recognition["state"] == unordered(want["recognition"]["state"]), want["step"]
        assert got.chosen_move == want["chosen_move"], want["step"]
        # 記録の先頭には、手にならない回(視点を戻すタップ)の入力が付くことがある
        assert got.actions and want["actions"][-len(got.actions) :] == got.actions, want["step"]
        assert len(got.frame_paths) == len(want["frame_paths"]), want["step"]

    replayer = Replayer(RecordedPlugin(moves), FsRunReader(tmp_path), MAX_THINK_SEC)
    results = replayer.replay(RUN_ID)

    assert [r.step for r in results] == list(range(1, STEPS + 1))
    assert all(r.consistent for r in results), [r.step for r in results if not r.consistent]
