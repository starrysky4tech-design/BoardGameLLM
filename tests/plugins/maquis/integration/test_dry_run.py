"""記録した実画面で、Maquis の認識 → 思考 → 操作を通す(入力は送らない)。画面が無ければ飛ばす。"""

import json
from pathlib import Path

import pytest
from tests.common.support.recorded import RUN_ID, dry_run
from tests.plugins.maquis.support.helpers import frame_path

from bglm.application.replay import Replayer
from bglm.core.models import Point, StopReason, Tap
from bglm.infrastructure.run_logger import FsRunReader, load_steps
from bglm.plugins.maquis import MaquisPlugin
from bglm.plugins.maquis.vision import layout
from bglm.plugins.maquis.vision.executor import MaquisExecutor

LABELS = Path("datasets/eval/maquis")


class NoWaitPlugin(MaquisPlugin):
    """操作の後の演出の待ちを省く。"""

    def executor(self) -> MaquisExecutor:
        return MaquisExecutor(self.rules(), alignment=self._alignment, sleep=lambda _: None)


def screen(name: str) -> Path:
    path = frame_path(name)
    if not path.exists():
        pytest.skip(f"記録画面が無い(Git管理外): {name}")
    return path


def unreadable_screens() -> list[str]:
    """目視で「読めないのが正しい」とした画面(パネルが盤を覆っている)。"""
    if not LABELS.exists():
        return []
    labels = (json.loads(p.read_text(encoding="utf-8")) for p in sorted(LABELS.glob("*.json")))
    return [
        d["file"].removesuffix(".png")
        for d in labels
        if d.get("elements", {}).get("readable") is False
    ]


def test_first_turn_places_an_agent_then_stops_when_the_screen_does_not_change(
    tmp_path: Path,
) -> None:
    summary, actions = dry_run(NoWaitPlugin(), screen("game_001"), tmp_path)

    # 地点(または任務)を選ぶ → 右列の1枠目。画面が変わらないので、結果を確かめられず止まる
    assert summary.stop_reason is StopReason.UNKNOWN_SCREEN and summary.steps == 0
    targets = {*layout.NODE_CENTER.values(), *layout.MISSION_BUTTON.values()}
    assert len(actions) == 2
    assert isinstance(actions[0], Tap) and (actions[0].at.x, actions[0].at.y) in targets
    assert actions[1] == Tap(Point(*layout.PLACE_BTN))


def test_replaying_the_dry_run_gives_the_same_recognition_and_move(tmp_path: Path) -> None:
    dry_run(NoWaitPlugin(), screen("game_001"), tmp_path)

    results = Replayer(NoWaitPlugin(), FsRunReader(tmp_path)).replay(RUN_ID)

    assert results and all(r.consistent for r in results)


@pytest.mark.parametrize("name", unreadable_screens())
def test_no_input_is_sent_while_a_panel_hides_the_board(name: str, tmp_path: Path) -> None:
    summary, actions = dry_run(NoWaitPlugin(), screen(name), tmp_path)

    assert actions == [] and summary.steps == 0
    assert summary.stop_reason is StopReason.NO_SCREEN_CHANGE
    # 前の状態と合わずに止まるのではなく、盤を読まずに止まる(隠れた地点を読ませない)
    assert load_steps(tmp_path / RUN_ID)[-1].recognition["low_confidence"] == ["panel_open"]
