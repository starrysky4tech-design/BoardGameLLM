"""手ラベルの評価セット(datasets/eval/coltexpress)での、要素ごとの正答率。

ラベルは記録画面を目で見て付けた(読み取り結果から作っていない)。無ければ飛ばす。
"""

from pathlib import Path

import pytest
from scripts.coltexpress.eval_recognition import evaluate

from bglm.plugins.coltexpress.vision.describe import describe_reading
from bglm.plugins.coltexpress.vision.recognizer import FrameReading
from bglm.plugins.coltexpress.vision.screens import ScreenKind

RAW = Path("datasets/raw/coltexpress/feasibility")
LABELS = Path("datasets/eval/coltexpress")
TARGET = 0.95  # docs/01 の要素単位の正答率(暫定)


def test_describe_of_unread_screen_has_only_marker_count() -> None:
    assert describe_reading(FrameReading(ScreenKind.MENU, 1.0)) == {"markers": 0}


@pytest.mark.skipif(not RAW.exists() or not LABELS.exists(), reason="記録画面か評価セットが無い")
def test_every_element_meets_target() -> None:
    stats, misses, cases = evaluate(RAW, LABELS)
    assert cases >= 30
    low = {g: f"{h}/{t}" for g, (h, t) in stats.items() if h / t < TARGET}
    assert not low, (low, misses)
