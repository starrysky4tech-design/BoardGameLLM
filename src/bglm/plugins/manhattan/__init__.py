"""The Manhattan Project のプラグイン(2 人戦のオフライン対局、自分は P1)。`create_plugin()` を registry が読み込む。"""

from typing import Any

from bglm.core.models import VlmProfile
from bglm.plugins.manhattan.logic.models import Move, State
from bglm.plugins.manhattan.logic.rules import ManhattanRules
from bglm.plugins.manhattan.logic.strategy import ManhattanStrategy
from bglm.plugins.manhattan.vision.executor import ManhattanExecutor, supports
from bglm.plugins.manhattan.vision.recognizer import Assets, ManhattanRecognizer, Memory


class PlayableRules(ManhattanRules):
    """合法手のうち、画面の操作を確かめた手だけを返す。"""

    def legal_moves(self, state: State) -> list[Move]:
        return [m for m in super().legal_moves(state) if supports(state, m)]


class ManhattanPlugin:
    name = "manhattan"

    def __init__(self, assets: Assets | None = None) -> None:
        self._assets = assets or Assets.load()
        self._memory = Memory()
        self._rules = PlayableRules()

    def recognizer(self) -> ManhattanRecognizer:
        return ManhattanRecognizer(self._assets, self._memory)

    def rules(self) -> PlayableRules:
        return self._rules

    def strategy(self) -> ManhattanStrategy:
        return ManhattanStrategy(self._rules)

    def executor(self) -> ManhattanExecutor:
        return ManhattanExecutor(self._assets, self._memory)

    def vlm_profile(self) -> VlmProfile | None:
        return None

    def snapshot_memory(self) -> object:
        return (self._memory.baseline, self._memory.building_slots, self._memory.choices)

    def restore_memory(self, memory: Any) -> None:
        self._memory.baseline, self._memory.building_slots, self._memory.choices = memory


def create_plugin() -> ManhattanPlugin:
    return ManhattanPlugin()
