"""Colt Express のプラグイン。`create_plugin()` を registry が動的に読み込む。

認識は、最初の盤面(床の略奪品)と相手の手番をまたぐ追跡ができないので、そこで止まる
(`vision/observer.py`。`train_view` / `tokens` が保留のため)。
"""

from bglm.core.models import VlmProfile
from bglm.plugins.coltexpress.logic.models import ColtState
from bglm.plugins.coltexpress.logic.rules import ColtRules
from bglm.plugins.coltexpress.logic.strategy import ColtStrategy
from bglm.plugins.coltexpress.vision.executor import ColtExecutor
from bglm.plugins.coltexpress.vision.observer import ColtRecognizer, Memo, RecordingExecutor


class ColtPlugin:
    name = "coltexpress"

    def __init__(self, initial: ColtState | None = None) -> None:
        self._rules = ColtRules()
        self._memo = Memo()
        self._initial = initial

    def recognizer(self) -> ColtRecognizer:
        return ColtRecognizer(self._rules, self._memo, self._initial)

    def rules(self) -> ColtRules:
        return self._rules

    def strategy(self) -> ColtStrategy:
        return ColtStrategy(self._rules)

    def executor(self) -> RecordingExecutor:
        return RecordingExecutor(ColtExecutor(), self._memo)

    def vlm_profile(self) -> VlmProfile | None:
        return None


def create_plugin() -> ColtPlugin:
    return ColtPlugin()


__all__ = ["ColtPlugin", "create_plugin"]
