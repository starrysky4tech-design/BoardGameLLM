"""King & Assassins のプラグイン。`create_plugin()` を registry が動的に読み込む。

画面の認識と操作は King 側の対局に対応する。
"""

from typing import Any

from bglm.core.models import Recognition, VlmProfile
from bglm.plugins.kna.logic.models import KnaState
from bglm.plugins.kna.logic.rules import KnaRules
from bglm.plugins.kna.logic.strategy import KnaStrategy
from bglm.plugins.kna.vision.describe import describe_recognition
from bglm.plugins.kna.vision.executor import KnaExecutor
from bglm.plugins.kna.vision.memo import Memo
from bglm.plugins.kna.vision.recognizer import KnaRecognizer


class KnaPlugin:
    name = "kna"

    def __init__(self) -> None:
        self._rules = KnaRules()
        self._memo = Memo()

    def recognizer(self) -> KnaRecognizer:
        return KnaRecognizer(self._rules, self._memo)

    def rules(self) -> KnaRules:
        return self._rules

    def strategy(self) -> KnaStrategy:
        return KnaStrategy(self._rules)

    def executor(self) -> KnaExecutor:
        return KnaExecutor(self._rules, self._memo)

    def snapshot_memory(self) -> object:
        return {
            "exhausted": self._memo.exhausted,
            "saw_opponent": self._memo.saw_opponent,
            "turned": self._memo.turned,
        }

    def restore_memory(self, memory: Any) -> None:
        self._memo.exhausted = memory["exhausted"]
        self._memo.saw_opponent = memory["saw_opponent"]
        self._memo.turned = memory["turned"]

    def describe_recognition(self, recognition: Recognition[KnaState]) -> dict[str, Any]:
        return describe_recognition(recognition)

    def vlm_profile(self) -> VlmProfile | None:
        return None


def create_plugin() -> KnaPlugin:
    return KnaPlugin()


__all__ = ["KnaPlugin", "create_plugin"]
