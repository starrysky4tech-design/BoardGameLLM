"""記録した実画面を、実プラグインと実行ループに通すための補助(ドライラン)。

入力はどこにも送らない。送ったはずの入力は、実行ログから読み戻す。

台本の画面を使う `dry_run`・`scripted_run` と、実機の対局で保存した画面を順に返す `play_recorded` がある。
"""

import json
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from tests.common.support.fake_game import ArrayEqualDetector

from bglm.application.game_io import DryRunDriver, LiveGameIo
from bglm.application.runner import AgentRunner
from bglm.application.safety import AbortFlag, SafetyGuard
from bglm.application.serialization import jsonable
from bglm.core.config import RunnerConfig
from bglm.core.errors import SourceLostError
from bglm.core.models import (
    Frame,
    InputAction,
    RunSummary,
    StepRecord,
    TimeBudget,
    action_from_dict,
)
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


class RecordedGame:
    """実機で保存した画面を順に返す。画面の取得元と入力先を兼ねる(入力はどこにも送らない)。

    認識と操作が画面を取る回数が記録と同じであることが前提。取る回数を変えたら、記録を取り直す。
    待っている間の画面は保存されないので、その間に覚えることがある場面は通せない。
    """

    def __init__(self, frames: Sequence[Path]) -> None:
        self._frames = list(frames)
        self._taken = 0

    def capture(self) -> Frame:
        if self._taken >= len(self._frames):
            raise SourceLostError("記録の画面を使い切った")
        frame = StillScreen(self._frames[self._taken]).capture()
        self._taken += 1
        return frame

    def perform(self, action: InputAction) -> None:
        pass


class RecordedStrategy:
    """記録の手を、順に返す。合法手に無ければ失敗にする。

    読み筋を変えても、記録の画面とずれないようにするための思考。
    """

    def __init__(self, moves: Sequence[Any]) -> None:
        self._moves = iter(moves)

    def choose(self, state: Any, legal: Sequence[Any], budget: TimeBudget) -> Any:
        recorded = next(self._moves)
        for move in legal:
            if jsonable(move) == recorded:
                return move
        raise AssertionError(f"記録の手が合法手に無い: {recorded}")


def recorded_steps(run: Path, count: int) -> list[dict[str, Any]]:
    """保存した対局の、最初の count 手の記録。無ければ飛ばす。"""
    paths = [run / "steps" / f"{n:06d}" / "step.json" for n in range(1, count + 1)]
    if not all(path.exists() for path in paths):
        pytest.skip(f"実機の記録が無い(Git管理外): {run.name}")
    return [json.loads(path.read_text(encoding="utf-8")) for path in paths]


def play_recorded(
    plugin: GamePlugin[Any, Any],
    run: Path,
    recorded: Sequence[dict[str, Any]],
    runs: Path,
    config: RunnerConfig,
) -> tuple[RunSummary, list[StepRecord]]:
    """記録の画面を順に返して `auto` を動かし、結果と、今回の手の記録を返す。"""
    game = RecordedGame([run / path for step in recorded for path in step["frame_paths"]])
    flag = AbortFlag()
    runner: AgentRunner[Any, Any] = AgentRunner(
        plugin=plugin,
        io=LiveGameIo(game, game, flag.is_set),
        detector=ArrayEqualDetector(),
        sink=RunLogger(runs, RUN_ID),
        guard=SafetyGuard(config, flag),
        config=config,
        run_id=RUN_ID,
        mode="auto",
        sleep=lambda _: None,
    )
    summary = runner.run()
    return summary, load_steps(runs / RUN_ID)
