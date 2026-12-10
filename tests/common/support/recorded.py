"""記録した実画面を、実プラグインと実行ループに通すための補助(ドライラン)。

入力はどこにも送らない。送ったはずの入力は、実行ログから読み戻す。
"""

from datetime import datetime
from pathlib import Path
from typing import Any

from tests.common.support.fake_game import ArrayEqualDetector

from bglm.application.game_io import DryRunDriver, LiveGameIo
from bglm.application.runner import AgentRunner
from bglm.application.safety import AbortFlag, SafetyGuard
from bglm.core.config import RunnerConfig
from bglm.core.models import Frame, InputAction, RunSummary, action_from_dict
from bglm.core.protocols import GamePlugin
from bglm.infrastructure.run_logger import RunLogger, load_steps
from bglm.toolkit.images import load_image

RUN_ID = "dry-run"


class StillScreen:
    """同じ画面を返し続ける(入力を送らないので、画面は変わらない)。"""

    def __init__(self, path: Path) -> None:
        image = load_image(path)
        assert image is not None, path
        self._frame = Frame.from_image(image, datetime(2026, 12, 10))

    def capture(self) -> Frame:
        return self._frame


def dry_run(
    plugin: GamePlugin[Any, Any], screen: Path, runs: Path
) -> tuple[RunSummary, list[InputAction]]:
    """1 枚の画面で `auto` を動かし、結果と、送ったはずの入力を返す。待ちは 1 回だけ。"""
    flag = AbortFlag()
    config = RunnerConfig(wait_limit_sec=1.0, wait_poll_sec=1.0, think_budget_sec=1.0)
    runner: AgentRunner[Any, Any] = AgentRunner(
        plugin=plugin,
        io=LiveGameIo(StillScreen(screen), DryRunDriver(), flag.is_set),
        detector=ArrayEqualDetector(),
        sink=RunLogger(runs, RUN_ID),
        guard=SafetyGuard(config, flag),
        config=config,
        run_id=RUN_ID,
        mode="auto",
        sleep=lambda _: None,
    )
    summary = runner.run()
    actions = [action_from_dict(a) for s in load_steps(runs / RUN_ID) for a in s.actions]
    return summary, actions
