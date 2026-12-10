"""全プラグインで、局面と記憶がログに保存して読み戻せることを確かめる(リプレイ用)。

読み込みは bglm のクラスしか作れないので、状態の型にそれ以外が混ざると、ここで失敗する。
"""

from typing import Any

import pytest
from tests.plugins.coltexpress.support.recorded_states import execution

from bglm.application.snapshot import Snapshot, dump, load
from bglm.core.protocols import ReplayablePlugin
from bglm.plugins.coltexpress import ColtPlugin
from bglm.plugins.coltexpress.logic.models import DrawCards
from bglm.plugins.hive import HivePlugin
from bglm.plugins.hive.logic.models import initial_state as hive_state
from bglm.plugins.kahuna.logic.models import KahunaState
from bglm.plugins.kna import KnaPlugin
from bglm.plugins.kna.logic.board import load_board
from bglm.plugins.kna.logic.rules import initial_state as kna_state
from bglm.plugins.maquis import MaquisPlugin
from bglm.plugins.maquis.logic.rules import initial_state as maquis_state
from bglm.plugins.wingspan import WingspanPlugin
from bglm.plugins.wingspan.logic.cards import default_table
from bglm.plugins.wingspan.logic.setup import initial_state as wingspan_state
from bglm.plugins.wingspan.vision.recognizer import Resume


def _round_trip(previous: Any, memory: Any = None) -> Snapshot:
    return load(dump(Snapshot(previous, memory)))


def _colt() -> tuple[ColtPlugin, Any]:
    plugin = ColtPlugin()
    plugin._memo.move = DrawCards()
    plugin._rng.random()
    return plugin, execution()


def _wingspan() -> tuple[WingspanPlugin, Any]:
    plugin = WingspanPlugin(resume=Resume())
    state = wingspan_state(default_table(), seed=1)
    plugin._tracker.state, plugin._tracker.round_hint = state, 3
    plugin._rng.random()
    return plugin, state


def _kna() -> tuple[KnaPlugin, Any]:
    plugin = KnaPlugin()
    state = kna_state(load_board())
    plugin._memo.exhausted = state
    plugin._memo.saw_opponent = plugin._memo.turned = True
    return plugin, state


def _maquis() -> tuple[MaquisPlugin, Any]:
    plugin = MaquisPlugin()
    plugin._alignment.shift = -72
    plugin._rng.random()
    return plugin, maquis_state()


def _hive() -> tuple[HivePlugin, Any]:
    plugin = HivePlugin()
    plugin._rng.random()
    return plugin, hive_state()


@pytest.mark.parametrize("build", [_colt, _wingspan, _kna, _maquis, _hive])
def test_memory_and_state_are_restored_into_a_new_plugin(build: Any) -> None:
    plugin, state = build()
    assert isinstance(plugin, ReplayablePlugin)
    fresh = type(plugin)()
    assert fresh.snapshot_memory() != plugin.snapshot_memory()

    snapshot = _round_trip(state, plugin.snapshot_memory())
    fresh.restore_memory(snapshot.memory)

    assert snapshot.previous == state
    assert fresh.snapshot_memory() == plugin.snapshot_memory()


def test_kahuna_keeps_only_the_previous_state() -> None:
    state = KahunaState(
        sticks=(None,),
        stones=(None,),
        hand=(0,),
        market=(1,),
        deck_count=10,
        round=1,
        scores=(0, 0),
    )

    assert _round_trip(state).previous == state


@pytest.mark.parametrize("plugin", [ColtPlugin(), HivePlugin(), MaquisPlugin()])
def test_the_strategy_keeps_its_random_position(plugin: Any) -> None:
    # 実行ループとリプレイが同じ乱数の位置を使えるように、思考は 1 つを持ち続ける
    assert plugin.strategy() is plugin.strategy()
