"""プラグインの組み立てと、認識の止まり方(画面は記録から。無ければ飛ばす)。"""

from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
import pytest
from tests.plugins.coltexpress.support.states import bandit, state

from bglm.core.models import ExecutionResult, Frame, UiKind
from bglm.core.protocols import GamePlugin
from bglm.plugins.coltexpress import create_plugin
from bglm.plugins.coltexpress.logic.models import Character, DrawCards
from bglm.plugins.coltexpress.vision.observer import Memo, RecordingExecutor

RAW = Path("datasets/raw/coltexpress/feasibility")


class _Io:
    def __init__(self, path: Path) -> None:
        image = cv2.imread(str(path))
        assert image is not None
        self._frame = Frame.from_image(image.astype(np.uint8), datetime(2026, 1, 1))

    def capture(self) -> Frame:
        return self._frame

    def perform(self, action: object) -> None:
        raise AssertionError("認識は入力を送らない")


def test_plugin_satisfies_protocol() -> None:
    plugin = create_plugin()
    assert isinstance(plugin, GamePlugin)
    assert plugin.name == "coltexpress"


@pytest.mark.skipif(not RAW.exists(), reason="記録画面が無い")
def test_stops_without_initial_board() -> None:
    first = sorted(RAW.glob("p0_1[0-9][0-9]*.png"))[0]
    result = create_plugin().recognizer().observe(_Io(first), None)
    assert result.ui.kind in (UiKind.UNKNOWN, UiKind.FORBIDDEN)
    assert result.state is None


def test_recording_executor_keeps_only_successful_moves() -> None:
    memo = Memo()

    class Inner:
        def __init__(self, ok: bool) -> None:
            self.ok = ok

        def execute(self, io: object, state: object, move: object) -> ExecutionResult:
            return ExecutionResult(self.ok, None if self.ok else "失敗")

    s = state(bandit(Character.DJANGO, 0), bandit(Character.DOC, 1))
    RecordingExecutor(Inner(True), memo).execute(None, s, DrawCards())  # type: ignore[arg-type]
    assert memo.move == DrawCards()
    RecordingExecutor(Inner(False), memo).execute(None, s, DrawCards())  # type: ignore[arg-type]
    assert memo.move is None
