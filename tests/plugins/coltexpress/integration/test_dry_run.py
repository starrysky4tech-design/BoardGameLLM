"""記録した実画面を Colt Express のプラグインと実行ループに通し、入力を送らないことを確かめる。

初期の盤面を与えないと、盤は追跡できない(`vision/observer.py`)。そのため、どの画面でも
入力を送らずに止まるのが正しい。画面が無ければ飛ばす。
"""

import json
from pathlib import Path

import pytest
from tests.common.support.recorded import dry_run

from bglm.core.models import StopReason
from bglm.plugins.coltexpress import ColtPlugin

RAW = Path("datasets/raw/coltexpress/feasibility")
LABELS = Path("datasets/eval/coltexpress")
STOPS = {
    "menu": StopReason.FORBIDDEN_SCREEN,
    "classic": StopReason.FORBIDDEN_SCREEN,
    "create": StopReason.FORBIDDEN_SCREEN,
    "winner": StopReason.GAME_OVER,
    "result": StopReason.GAME_OVER,
}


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
