"""実行中の 1 行表示(step_line)。接続が切れて画面を読めなかった手でも落ちない。"""

from bglm.cli.wiring import step_line
from bglm.core.models import StepRecord


def record(recognition: dict[str, object], move: dict[str, object] | None) -> StepRecord:
    return StepRecord(
        run_id="r",
        step=13,
        frame_paths=[],
        recognition=recognition,
        legal_move_count=0,
        chosen_move=move,
        actions=[],
        predicted_diff=None,
        screen_changed=False,
        elapsed_ms={"act": 2000},
    )


def test_line_shows_screen_confidence_and_move() -> None:
    line = step_line(record({"ui": {"screen": "my_turn"}, "confidence": 1.0}, {"type": "GainFood"}))
    assert "my_turn" in line and "1.00" in line and "GainFood" in line


def test_line_survives_an_empty_recognition() -> None:
    # 接続が切れると、停止の記録は認識結果が空になる(実機で KeyError: 'ui' で落ちた)
    line = step_line(record({}, None))
    assert "読めなかった" in line and "13" in line
