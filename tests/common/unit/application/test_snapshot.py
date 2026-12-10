"""認識の直前の状態の保存と読み戻し、実行ループでの記録、リプレイでの利用。"""

import os
import pickle
from pathlib import Path
from typing import Any

import pytest
from tests.common.support.fake_game import (
    FakeExecutor,
    FakeRules,
    FakeStrategy,
    build,
    distinct_frames,
    playable,
)

from bglm.application.game_io import ReplayGameIo
from bglm.application.replay import Replayer, ReplayError
from bglm.application.snapshot import Snapshot, SnapshotError, dump, load
from bglm.core.models import Frame, Point, Recognition, UiKind, UiState, VlmProfile
from bglm.core.protocols import GameIo, ReplayablePlugin
from bglm.infrastructure.run_logger import FsRunReader, RunLogger


def test_state_survives_a_round_trip() -> None:
    snapshot = Snapshot(Point(1, 2), {"seen": (Point(3, 4),), "kinds": frozenset({UiKind.WAITING})})

    assert load(dump(snapshot)) == snapshot


class _Evil:
    def __reduce__(self) -> tuple[Any, ...]:
        return (os.system, ("echo broken",))


@pytest.mark.parametrize(
    "data",
    [
        pickle.dumps((_Evil(), None)),
        pickle.dumps((Path("x"), None)),  # 標準ライブラリのクラスも作らない
        b"not a pickle",
        # bglm のモジュールが import した別のモジュールを、名前を辿って呼ぶ
        b"\x80\x04\x8c\x18bglm.application.snapshot\x8c\x0cpickle.loads\x93.",
        # bglm の関数(クラスではない)
        b"\x80\x04\x8c\x18bglm.application.snapshot\x8c\x04load\x93.",
    ],
)
def test_only_bglm_classes_can_be_loaded(data: bytes) -> None:
    with pytest.raises(SnapshotError):
        load(data)


class _Memory:
    """偽の記憶。認識のたびに増える。"""

    def __init__(self) -> None:
        self.seen = 0


class _CountingRecognizer:
    """記憶と直前の局面の両方が無いと、同じ結果にならない認識。"""

    def __init__(self, memory: _Memory) -> None:
        self._memory = memory

    def observe(self, io: GameIo, previous: int | None) -> Recognition[int]:
        io.capture()
        self._memory.seen += 1
        state = (previous or 0) * 10 + self._memory.seen
        return Recognition(UiState(UiKind.PLAYABLE, "main"), state, 1.0)

    def debug_overlay(self, frame: Frame, result: Recognition[int]) -> Any:
        return frame.image


class _MemoryPlugin:
    name = "memory"

    def __init__(self) -> None:
        self.memory = _Memory()

    def recognizer(self) -> _CountingRecognizer:
        return _CountingRecognizer(self.memory)

    def rules(self) -> FakeRules:
        return FakeRules()

    def strategy(self) -> FakeStrategy:
        return FakeStrategy()

    def executor(self) -> FakeExecutor:
        return FakeExecutor()

    def vlm_profile(self) -> VlmProfile | None:
        return None

    def snapshot_memory(self) -> object:
        return {"seen": self.memory.seen}

    def restore_memory(self, memory: Any) -> None:
        self.memory.seen = memory["seen"]


def _record(tmp_path: Path) -> None:
    """記憶を持つプラグインで 3 手実行して、ログを残す。"""
    from tests.common.support.fake_game import ArrayEqualDetector

    from bglm.application.runner import AgentRunner
    from bglm.application.safety import AbortFlag, SafetyGuard
    from bglm.core.config import RunnerConfig

    flag = AbortFlag()
    config = RunnerConfig(step_limit=3)
    runner: AgentRunner[int, Any] = AgentRunner(
        plugin=_MemoryPlugin(),
        io=ReplayGameIo(distinct_frames(10)),
        detector=ArrayEqualDetector(),
        sink=RunLogger(tmp_path, "run-1"),
        guard=SafetyGuard(config, flag),
        config=config,
        run_id="run-1",
        mode="auto",
        sleep=lambda _: None,
    )
    runner.run()


def test_memory_plugin_is_recognized_as_replayable() -> None:
    assert isinstance(_MemoryPlugin(), ReplayablePlugin)


def test_every_step_is_replayed_with_the_previous_state_and_memory(tmp_path: Path) -> None:
    _record(tmp_path)

    results = Replayer(_MemoryPlugin(), FsRunReader(tmp_path)).replay("run-1")

    assert [r.recognition.state for r in results] == [1, 12, 123]
    assert all(r.consistent for r in results)
    (third,) = Replayer(_MemoryPlugin(), FsRunReader(tmp_path)).replay("run-1", step=3)
    assert third.consistent and third.recognition.state == 123


def test_a_log_without_memory_is_replayed_from_nothing(tmp_path: Path) -> None:
    _record(tmp_path)
    for path in tmp_path.glob("run-1/steps/*/memory.pkl"):
        path.unlink()

    first, second, _ = Replayer(_MemoryPlugin(), FsRunReader(tmp_path)).replay("run-1")

    assert first.consistent
    assert not second.recognition_matches  # 直前の局面が無いので、2 手目からは合わない


def test_an_unreadable_memory_is_reported(tmp_path: Path) -> None:
    _record(tmp_path)
    (tmp_path / "run-1/steps/000002/memory.pkl").write_bytes(b"broken")

    with pytest.raises(ReplayError, match="手 2"):
        Replayer(_MemoryPlugin(), FsRunReader(tmp_path)).replay("run-1", step=2)


def test_stop_record_keeps_the_state_before_its_recognition() -> None:
    harness = build([playable(1), Recognition(UiState(UiKind.UNKNOWN, "x"), None, 0.0)])

    harness.run()

    assert sorted(harness.sink.memories) == [1, 2]
    assert [load(harness.sink.memories[i]).previous for i in (1, 2)] == [None, 1]
