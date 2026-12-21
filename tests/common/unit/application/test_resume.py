"""停止の理由の記録と、止まった実行の続きからの再開。"""

from pathlib import Path
from typing import Any

import pytest
from tests.common.support.fake_game import FakePlugin, build, distinct_frames, playable, rec

from bglm.application.resume import ResumeError, restore_for_resume
from bglm.core.models import RunSummary, StepRecord, StopReason, UiKind
from bglm.infrastructure.run_logger import FsRunReader, RunLogger, load_summary


class MemoryPlugin(FakePlugin):
    """記憶(実行した手の数)を持つ偽のプラグイン。再開で記憶が戻るかを見る。"""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.memory = 0

    def snapshot_memory(self) -> object:
        return {"count": self.memory}

    def restore_memory(self, memory: Any) -> None:
        self.memory = memory["count"]


class TestStopDetail:
    def test_executor_failure_records_its_reason_in_step_and_summary(self) -> None:
        h = build([playable(0)])
        h.plugin.executor().fails = True

        summary = h.run()

        assert summary.stop_reason is StopReason.UNKNOWN_SCREEN
        assert summary.detail == "想定外の画面"
        assert h.sink.steps[-1].detail == "想定外の画面"

    def test_untrusted_recognition_records_screen_and_confidence(self) -> None:
        h = build([rec(UiKind.UNKNOWN, state=None, confidence=0.3, screen="my_turn")])

        summary = h.run()

        assert summary.detail == "unknown:my_turn:conf=0.30"
        assert h.sink.steps[-1].detail == summary.detail

    def test_game_over_has_no_detail(self) -> None:
        summary = build([rec(UiKind.GAME_OVER, state=1)]).run()

        assert summary.detail is None

    def test_old_logs_without_detail_still_load(self) -> None:
        old = StepRecord(
            run_id="r", step=1, frame_paths=[], recognition={}, legal_move_count=0,
            chosen_move=None, actions=[], predicted_diff=None, screen_changed=False,
        ).to_jsonable()  # fmt: skip
        del old["detail"]

        assert StepRecord.from_jsonable(old).detail is None

    def test_summary_round_trips_detail_and_resumed_from(self) -> None:
        summary = build([rec(UiKind.GAME_OVER, state=1)], resumed_from="run-0").run()

        loaded = RunSummary.from_jsonable(summary.to_jsonable())

        assert loaded == summary
        assert loaded.resumed_from == "run-0"


class TestResume:
    def _stopped_run(self, tmp_path: Path) -> tuple[MemoryPlugin, FsRunReader]:
        plugin = MemoryPlugin([playable(0), playable(1), rec(UiKind.UNKNOWN, state=None)])
        plugin.memory = 7
        sink = RunLogger(tmp_path, "run-1")
        build([], plugin=plugin, frames=distinct_frames(4), sink=sink).run()
        assert load_summary(tmp_path / "run-1").stop_reason is StopReason.UNKNOWN_SCREEN
        return plugin, FsRunReader(tmp_path)

    def test_restores_the_memory_and_previous_state_of_the_stopped_step(
        self, tmp_path: Path
    ) -> None:
        _, reader = self._stopped_run(tmp_path)
        fresh = MemoryPlugin([])
        assert fresh.memory == 0

        point = restore_for_resume(fresh, reader, "run-1")

        assert point.step == 3  # 止まった手(2 手実行して、3 手目の観測で止まった)
        assert point.previous == 1  # 止まる直前に観測した局面
        assert fresh.memory == 7

    def test_resumed_run_starts_from_the_saved_previous_state(self, tmp_path: Path) -> None:
        _, reader = self._stopped_run(tmp_path)
        plugin = MemoryPlugin([playable(1), rec(UiKind.GAME_OVER, state=2)])
        point = restore_for_resume(plugin, reader, "run-1")

        h = build(
            [],
            plugin=plugin,
            frames=distinct_frames(3),
            initial_previous=point.previous,
            resumed_from=point.run_id,
        )
        summary = h.run()

        assert plugin.recognizer().previous_seen[0] == 1
        assert summary.stop_reason is StopReason.GAME_OVER
        assert summary.resumed_from == "run-1"

    def test_unknown_run_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(ResumeError, match="実行ログが無い"):
            restore_for_resume(MemoryPlugin([]), FsRunReader(tmp_path), "nope")

    def test_plugin_without_memory_is_refused(self, tmp_path: Path) -> None:
        self._stopped_run(tmp_path)

        with pytest.raises(ResumeError, match="途中再開できない"):
            restore_for_resume(FakePlugin([]), FsRunReader(tmp_path), "run-1")

    def test_run_without_saved_state_is_refused(self, tmp_path: Path) -> None:
        run = tmp_path / "old"
        (run / "steps").mkdir(parents=True)

        with pytest.raises(ResumeError, match="保存した状態が無い"):
            restore_for_resume(MemoryPlugin([]), FsRunReader(tmp_path), "old")
