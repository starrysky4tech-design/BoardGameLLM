"""記録した実画面を Colt Express のプラグインと実行ループに通す(入力はどこにも送らない)。

初期の盤面を与えないと、盤は追跡できない(`vision/observer.py`)。そのため、どの画面でも
入力を送らずに止まるのが正しい。初期の盤面を手で与えると、操作を 1 つ出して、次の画面で
追跡できなくなって止まる。画面が無ければ飛ばす。
"""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from tests.common.support.recorded import MAX_THINK_SEC, RUN_ID, dry_run, scripted_run
from tests.plugins.coltexpress.support.recorded_states import execution, planning

from bglm.application.replay import Replayer
from bglm.core.models import Point, StopReason, Tap
from bglm.infrastructure.run_logger import FsRunReader, load_steps
from bglm.plugins.coltexpress import ColtPlugin
from bglm.plugins.coltexpress.logic.models import ColtState
from bglm.plugins.coltexpress.vision.executor import ColtExecutor
from bglm.plugins.coltexpress.vision.observer import RecordingExecutor

RAW = Path("datasets/raw/coltexpress/feasibility")
LABELS = Path("datasets/eval/coltexpress")
STOPS = {
    "menu": StopReason.FORBIDDEN_SCREEN,
    "classic": StopReason.FORBIDDEN_SCREEN,
    "create": StopReason.FORBIDDEN_SCREEN,
    "winner": StopReason.GAME_OVER,
    "result": StopReason.GAME_OVER,
}
# p0_128 の印: 左(822)がチェイエン、右(1018)がトゥーコ
SHOOT_MARKERS = {2: Tap(Point(822, 536)), 0: Tap(Point(1018, 536))}


class NoWaitPlugin(ColtPlugin):
    """操作の後の待ちを省く。"""

    def executor(self) -> RecordingExecutor:
        return RecordingExecutor(ColtExecutor(sleep=lambda _: None), self._memo)


def screens(*names: str) -> list[Path]:
    paths = [RAW / f"{name}.png" for name in names]
    for path in paths:
        if not path.exists():
            pytest.skip(f"記録画面が無い(Git管理外): {path.name}")
    return paths


def labelled_screens() -> list[tuple[str, str]]:
    if not LABELS.exists():
        return []
    labels = (json.loads(p.read_text(encoding="utf-8")) for p in sorted(LABELS.glob("*.json")))
    return [(d["file"], d["screen"]) for d in labels]


@pytest.mark.parametrize(("file", "kind"), labelled_screens())
def test_no_input_is_sent_without_a_tracked_board(file: str, kind: str, tmp_path: Path) -> None:
    if not (RAW / file).exists():
        pytest.skip(f"記録画面が無い(Git管理外): {file}")

    summary, actions = dry_run(ColtPlugin(), RAW / file, tmp_path)

    assert actions == [] and summary.steps == 0
    assert summary.stop_reason is STOPS.get(kind, StopReason.UNKNOWN_SCREEN)


def test_shot_taps_one_marker_then_stops_when_the_next_turn_cannot_be_tracked(
    tmp_path: Path,
) -> None:
    summary, actions = scripted_run(
        NoWaitPlugin(execution()), screens("p0_128_exec1", "p0_129_after_shot"), tmp_path
    )

    first, last = load_steps(tmp_path / RUN_ID)
    assert actions == [SHOOT_MARKERS[first.chosen_move["target"]]]
    assert summary.steps == 1 and summary.stop_reason is StopReason.UNKNOWN_SCREEN
    assert last.recognition["low_confidence"] == ["deal_not_tracked"]


def test_round_card_is_dismissed_then_the_mismatch_with_the_screen_stops(tmp_path: Path) -> None:
    # ラウンドカードの表示の時点(誰もまだ選んでいない)。次の画面は 1 人分進んでいるので、合わない
    initial = replace(planning(), notice=True, seat=0)

    summary, actions = scripted_run(
        NoWaitPlugin(initial), screens("p0_111_round1", "p0_113_planning"), tmp_path
    )

    assert actions == [Tap(Point(1216, 540))]
    assert summary.steps == 1 and summary.stop_reason is StopReason.UNKNOWN_SCREEN
    problems = load_steps(tmp_path / RUN_ID)[-1].recognition["low_confidence"]
    assert any("手番の丸" in p for p in problems), problems


def test_tap_that_leaves_the_marker_is_not_repeated(tmp_path: Path) -> None:
    summary, actions = scripted_run(NoWaitPlugin(execution()), screens("p0_128_exec1"), tmp_path)

    assert len(actions) == 1 and actions[0] in SHOOT_MARKERS.values()
    assert summary.steps == 0 and summary.stop_reason is StopReason.UNKNOWN_SCREEN


@pytest.mark.parametrize(
    ("initial", "names"),
    [
        (execution(), ("p0_128_exec1", "p0_129_after_shot")),
        (replace(planning(), notice=True, seat=0), ("p0_111_round1", "p0_113_planning")),
    ],
)
def test_replaying_the_first_step_gives_the_same_recognition_and_move(
    initial: ColtState, names: tuple[str, str], tmp_path: Path
) -> None:
    scripted_run(NoWaitPlugin(initial), screens(*names), tmp_path)

    # 2 手目からは追跡の状態が要るので、1 枚の画面からは再現できない
    replayer = Replayer(NoWaitPlugin(initial), FsRunReader(tmp_path), MAX_THINK_SEC)
    (result,) = replayer.replay(RUN_ID, step=1)

    assert result.consistent and result.move_matches is True
