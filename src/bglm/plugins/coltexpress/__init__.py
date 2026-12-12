"""Colt Express のプラグイン。`create_plugin()` を registry が動的に読み込む。

相手の手番は、あり得る盤面の候補を持って追跡する(`vision/observer.py`、`logic/tracking.py`)。
"""

import random
from typing import Any

from bglm.core.models import VlmProfile
from bglm.plugins.coltexpress.logic.models import ColtState
from bglm.plugins.coltexpress.logic.rules import ColtRules
from bglm.plugins.coltexpress.logic.strategy import ColtStrategy
from bglm.plugins.coltexpress.vision.executor import ColtExecutor
from bglm.plugins.coltexpress.vision.observer import ColtRecognizer, Memo, RecordingExecutor


class ColtPlugin:
    name = "coltexpress"

    def __init__(self, initial: ColtState | None = None, *, scan_board: bool = False) -> None:
        self._rules = ColtRules()
        self._memo = Memo()
        self._initial = initial
        self._scan_board = scan_board
        self._rng = random.Random(0)
        self._strategy = ColtStrategy(self._rules, rng=self._rng)

    def recognizer(self) -> ColtRecognizer:
        return ColtRecognizer(self._rules, self._memo, self._initial, scan_board=self._scan_board)

    def rules(self) -> ColtRules:
        return self._rules

    def strategy(self) -> ColtStrategy:
        return self._strategy

    def executor(self) -> RecordingExecutor:
        return RecordingExecutor(ColtExecutor(), self._memo)

    def snapshot_memory(self) -> object:
        return {
            "move": self._memo.move,
            "nodes": self._memo.nodes,
            "rng": self._rng.getstate(),
        }

    def restore_memory(self, memory: Any) -> None:
        self._memo.move = memory["move"]
        self._memo.nodes = memory["nodes"]
        self._rng.setstate(memory["rng"])

    def vlm_profile(self) -> VlmProfile | None:
        return None


def create_plugin() -> ColtPlugin:
    return ColtPlugin(scan_board=True)


__all__ = ["ColtPlugin", "create_plugin"]
