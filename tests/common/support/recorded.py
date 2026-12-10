"""記録した実画面を、実プラグインと実行ループに通すための補助(ドライラン)。

入力はどこにも送らない。送ったはずの入力は、実行ログから読み戻す。
"""

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from tests.common.support.fake_game import ArrayEqualDetector

from bglm.application.game_io import DryRunDriver, LiveGameIo
from bglm.application.runner import AgentRunner
from bglm.application.safety import AbortFlag, SafetyGuard
from bglm.core.config import RunnerConfig
from bglm.core.models import Frame, InputAction, RunSummary, action_from_dict
from bglm.core.protocols import GamePlugin, InputDriver, ScreenSource
from bglm.infrastructure.run_logger import RunLogger, load_steps
from bglm.toolkit.images import load_image

RUN_ID = "dry-run"
MAX_THINK_SEC = 10.0  # RunnerConfig の上限


class StillScreen:
    """同じ画面を返し続ける(入力を送らないので、画面は変わらない)。"""

    def __init__(self, path: Path) -> None:
        image = load_image(path)
        assert image is not None, path
        self._frame = Frame.from_image(image, datetime(2026, 12, 10))

    def capture(self) -> Frame:
        return self._frame


class ScriptedScreens:
    """入力を送るたびに、次の画面へ進む。画面の取得元と入力先を兼ねる(入力はどこにも送らない)。

    `screens[n]` は、n 回の入力を送った後の画面。使い切った後は、最後の画面のまま。
    """

    def __init__(self, screens: Sequence[Path]) -> None:
        loaded = {path: StillScreen(path) for path in dict.fromkeys(screens)}
        self._screens = [loaded[path] for path in screens]
        self._sent = 0

    def capture(self) -> Frame:
        return self._screens[min(self._sent, len(self._screens) - 1)].capture()

    def perform(self, action: InputAction) -> None:
        self._sent += 1


def dry_run(
    plugin: GamePlugin[Any, Any], screen: Path, runs: Path
) -> tuple[RunSummary, list[InputAction]]:
    """1 枚の画面で `auto` を動かし、結果と、送ったはずの入力を返す。待ちは 1 回だけ。"""
    return _auto(plugin, StillScreen(screen), DryRunDriver(), runs)


def scripted_run(
    plugin: GamePlugin[Any, Any], screens: Sequence[Path], runs: Path
) -> tuple[RunSummary, list[InputAction]]:
    """入力に応じて画面が進む台本で `auto` を動かす。結果と、送ったはずの入力を返す。

    思考は持ち時間で打ち切るので、選ぶ手が実行環境の速さで変わらないように、持ち時間を上限にする。
    """
    script = ScriptedScreens(screens)
    return _auto(plugin, script, script, runs, think_sec=MAX_THINK_SEC)


def _auto(
    plugin: GamePlugin[Any, Any],
    source: ScreenSource,
    driver: InputDriver,
    runs: Path,
    think_sec: float = 1.0,
) -> tuple[RunSummary, list[InputAction]]:
    flag = AbortFlag()
    config = RunnerConfig(wait_limit_sec=1.0, wait_poll_sec=1.0, think_budget_sec=think_sec)
    runner: AgentRunner[Any, Any] = AgentRunner(
        plugin=plugin,
        io=LiveGameIo(source, driver, flag.is_set),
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
