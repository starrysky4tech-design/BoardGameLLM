"""実機の対局で保存した画面を、Wingspan のプラグインと実行ループに順に通す。

初期選択から、手番の開始、盤の表示、餌を取るまでの 8 手。画面か日本語の OCR モデルが
無ければ飛ばす。記録の後で鳥の表を増やしたので、記録で読めていない札名(?)は読めてよい。
"""

import itertools
from pathlib import Path
from typing import Any

import pytest
from tests.common.support.recorded import (
    MAX_THINK_SEC,
    RUN_ID,
    RecordedStrategy,
    play_recorded,
    recorded_steps,
)

from bglm.application.replay import Replayer
from bglm.core.config import RunnerConfig
from bglm.core.models import StopReason
from bglm.infrastructure.run_logger import FsRunReader
from bglm.plugins.wingspan import WingspanPlugin
from bglm.plugins.wingspan.vision.executor import WingspanExecutor
from bglm.plugins.wingspan.vision.ocr import JAPANESE_REC_MODEL
from bglm.plugins.wingspan.vision.recognizer import Resume

RECORDED = Path("datasets/raw/wingspan/runs_archive/20261209-064936-wingspan")
STEPS = 8

pytestmark = pytest.mark.skipif(not JAPANESE_REC_MODEL.exists(), reason="日本語の OCR モデルが無い")


class RecordedPlugin(WingspanPlugin):
    """操作の後の待ちを省き、記録の手を指す。環境変数は読まない。"""

    def __init__(self, moves: list[Any]) -> None:
        super().__init__(resume=Resume())
        ticks = itertools.count()
        self._executor = WingspanExecutor(
            self._recognizer,
            tracker=self._recognizer.tracker,
            sleep=lambda _: None,
            clock=lambda: float(next(ticks)),
        )
        self._recorded = RecordedStrategy(moves)

    def strategy(self) -> RecordedStrategy:  # type: ignore[override]
        return self._recorded


def matches_recorded(recorded: Any, got: Any) -> bool:
    """記録と同じか。記録の「?」(読めなかった札名)だけは、違ってよい。"""
    if isinstance(recorded, list) and isinstance(got, list):
        return len(recorded) == len(got) and all(map(matches_recorded, recorded, got))
    if isinstance(recorded, dict) and isinstance(got, dict):
        return recorded.keys() == got.keys() and all(
            matches_recorded(value, got[key]) for key, value in recorded.items()
        )
    return bool(recorded == got or recorded == "?")


def test_recorded_game_is_followed_and_replayed_at_every_step(tmp_path: Path) -> None:
    recorded = recorded_steps(RECORDED, STEPS)
    moves = [s["chosen_move"] for s in recorded]
    config = RunnerConfig(
        step_limit=STEPS,
        confidence_threshold=0.5,
        unchanged_limit=50,
        repeated_state_limit=50,
        think_budget_sec=MAX_THINK_SEC,
    )

    summary, steps = play_recorded(RecordedPlugin(moves), RECORDED, recorded, tmp_path, config)

    assert summary.stop_reason is StopReason.STEP_LIMIT and summary.steps == STEPS
    for want, got in zip(recorded, steps, strict=True):
        assert got.recognition["ui"] == want["recognition"]["ui"], want["step"]
        assert matches_recorded(want["recognition"]["state"], got.recognition["state"]), want[
            "step"
        ]
        assert got.chosen_move == want["chosen_move"], want["step"]
        if want["chosen_move"]["type"] not in ("KeepSetup", "AckTurnStart"):
            # 初期選択の餌の位置は、2026-12-16 に実機で測り直した。手番開始のダイアログを押す位置は、2026-12-22 に
            # 手札の拡大に重ならない右寄りへ変えた(記録の対局は、どちらも旧い位置で押している)
            assert got.actions == want["actions"], want["step"]
        assert len(got.frame_paths) == len(want["frame_paths"]), want["step"]

    replayer = Replayer(RecordedPlugin(moves), FsRunReader(tmp_path), MAX_THINK_SEC)
    results = replayer.replay(RUN_ID)

    assert [r.step for r in results] == list(range(1, STEPS + 1))
    assert all(r.consistent for r in results), [r.step for r in results if not r.consistent]
