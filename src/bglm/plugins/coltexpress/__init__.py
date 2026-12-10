"""Colt Express のプラグイン。`create_plugin()` を registry が動的に読み込む。

認識は、実行フェイズの相手の選択をまたぐ追跡ができないので、そこで止まる(`vision/observer.py`)。
"""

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

    def recognizer(self) -> ColtRecognizer:
        return ColtRecognizer(self._rules, self._memo, self._initial, scan_board=self._scan_board)

    def rules(self) -> ColtRules:
        return self._rules

    def strategy(self) -> ColtStrategy:
        return ColtStrategy(self._rules)

    def executor(self) -> RecordingExecutor:
        return RecordingExecutor(ColtExecutor(), self._memo)

    def vlm_profile(self) -> VlmProfile | None:
        return None


def create_plugin() -> ColtPlugin:
    return ColtPlugin(scan_board=True)


__all__ = ["ColtPlugin", "create_plugin"]
