"""停止後の画面の分類(execute_run と `bglm diagnose`)。VLM は偽物に置き換える。"""

import json
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest
from pydantic import BaseModel
from tests.common.support.fake_game import FakePlugin, distinct_frames, frame, playable, rec
from typer.testing import CliRunner

from bglm.cli import main, wiring
from bglm.core.config import AndroidTarget, GameConfig, RunnerConfig, VlmConfig
from bglm.core.errors import VlmError
from bglm.core.models import Frame, InputAction, RunSummary, StopReason, UiKind
from bglm.infrastructure.run_logger import DIAGNOSIS_FILE, write_png

runner = CliRunner()


class FakeVlm:
    def __init__(self, error: Exception | None = None) -> None:
        self.images: list[np.ndarray] = []
        self._error = error

    def ask(self, image: np.ndarray, prompt: str, schema: type[BaseModel], adapter=None):
        self.images.append(image)
        if self._error is not None:
            raise self._error
        return schema.model_validate({"kind": "dialog"})


class Source:
    def __init__(self, frames: list[Frame]) -> None:
        self._frames = iter(frames)

    def capture(self) -> Frame:
        return next(self._frames)


class Driver:
    def perform(self, action: InputAction) -> None:
        pass


def execute(
    tmp_path: Path,
    script: list,
    vlm: FakeVlm,
    *,
    frames: list[Frame] | None = None,
    enabled: bool = True,
    step_limit: int = 1000,
) -> tuple[RunSummary, list[str]]:
    lines: list[str] = []
    summary = wiring.execute_run(
        plugin=FakePlugin(script),
        config=GameConfig(
            game="fake",
            target=AndroidTarget(serial="test"),
            runner=RunnerConfig(step_limit=step_limit),
            vlm=VlmConfig(enabled=enabled),
        ),
        mode="auto",
        dry_run=False,
        source=Source(frames or distinct_frames(len(script) + 1)),
        driver=Driver(),
        runs_root=tmp_path,
        confirm=None,
        echo=lines.append,
        watch_keyboard=False,
        now=lambda: datetime(2026, 12, 14, 12, 0, 0),
        sleep=lambda _s: None,
        vlm=vlm,
    )
    return summary, lines


@pytest.mark.parametrize(
    ("script", "frames", "reason"),
    [
        ([rec(UiKind.UNKNOWN, None)], None, StopReason.UNKNOWN_SCREEN),
        ([playable(0, confidence=0.1)], None, StopReason.LOW_CONFIDENCE),
        ([playable(0)] * 3, None, StopReason.REPEATED_STATE),
        ([playable(0), playable(1), playable(2)], [frame(10)] * 3, StopReason.NO_SCREEN_CHANGE),
    ],
)
def test_an_unreadable_stop_is_classified_and_recorded(
    tmp_path: Path, script: list, frames: list[Frame] | None, reason: StopReason
) -> None:
    vlm = FakeVlm()

    summary, lines = execute(tmp_path, script, vlm, frames=frames)

    assert summary.stop_reason is reason
    assert len(vlm.images) == 1
    saved = json.loads((tmp_path / summary.run_id / DIAGNOSIS_FILE).read_text(encoding="utf-8"))
    assert saved["kind"] == "dialog"
    assert (tmp_path / summary.run_id / saved["frame"]).is_file()
    assert any("画面の分類: dialog" in line for line in lines)


@pytest.mark.parametrize(
    ("script", "step_limit", "reason"),
    [
        ([rec(UiKind.GAME_OVER, 1)], 1000, StopReason.GAME_OVER),
        ([playable(0)], 1, StopReason.STEP_LIMIT),
    ],
)
def test_a_normal_stop_is_not_classified(
    tmp_path: Path, script: list, step_limit: int, reason: StopReason
) -> None:
    vlm = FakeVlm()

    summary, _ = execute(tmp_path, script, vlm, step_limit=step_limit)

    assert summary.stop_reason is reason
    assert vlm.images == []


def test_disabled_config_never_calls_the_vlm(tmp_path: Path) -> None:
    vlm = FakeVlm()

    execute(tmp_path, [rec(UiKind.UNKNOWN, None)], vlm, enabled=False)

    assert vlm.images == []


def test_a_vlm_failure_does_not_change_the_stop(tmp_path: Path) -> None:
    vlm = FakeVlm(VlmError("接続できない"))

    summary, lines = execute(tmp_path, [rec(UiKind.UNKNOWN, None)], vlm)

    assert summary.stop_reason is StopReason.UNKNOWN_SCREEN
    assert not (tmp_path / summary.run_id / DIAGNOSIS_FILE).exists()
    assert any("VLM を利用できません" in line for line in lines)


def test_diagnose_command_accepts_an_image_and_a_run_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vlm = FakeVlm()
    monkeypatch.setattr(main, "OpenAiVlmClient", lambda config: vlm)
    summary, _ = execute(tmp_path, [rec(UiKind.UNKNOWN, None)], vlm, enabled=False)
    image = tmp_path / "画面.png"
    write_png(image, np.zeros((4, 6, 3), dtype=np.uint8))

    by_image = runner.invoke(main.app, ["diagnose", str(image)])
    by_run = runner.invoke(main.app, ["diagnose", summary.run_id, "--runs-dir", str(tmp_path)])

    assert (by_image.exit_code, by_run.exit_code) == (0, 0)
    assert "dialog" in by_image.output and "dialog" in by_run.output
    assert (tmp_path / summary.run_id / DIAGNOSIS_FILE).is_file()


@pytest.mark.parametrize("args", [["no-such-run"], ["x.png", "--config", "a.toml"]])
def test_diagnose_command_rejects_bad_arguments(tmp_path: Path, args: list[str]) -> None:
    result = runner.invoke(main.app, ["diagnose", *args, "--runs-dir", str(tmp_path)])

    assert result.exit_code == 2
