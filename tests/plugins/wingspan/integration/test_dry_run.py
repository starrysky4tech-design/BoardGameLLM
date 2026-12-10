"""記録した実画面を Wingspan のプラグインと実行ループに通す(入力はどこにも送らない)。

入力のたびに次の記録画面へ進む台本で、新しい対局の初期選択から、自分の手番の盤で行動を
押すところまでを通す。画面か日本語の OCR モデルが無ければ飛ばす。
"""

import itertools
import json
from pathlib import Path

import pytest
from tests.common.support.recorded import MAX_THINK_SEC, RUN_ID, dry_run, scripted_run

from bglm.application.replay import Replayer
from bglm.core.models import HoldDrag, InputAction, Point, StopReason
from bglm.infrastructure.run_logger import FsRunReader, load_steps
from bglm.plugins.wingspan import WingspanPlugin
from bglm.plugins.wingspan.vision import layout
from bglm.plugins.wingspan.vision.executor import TURN_START_AT, WingspanExecutor, press
from bglm.plugins.wingspan.vision.ocr import JAPANESE_REC_MODEL
from bglm.plugins.wingspan.vision.recognizer import Resume

RAW = Path("datasets/raw/wingspan/feasibility")
LABELS = Path("datasets/eval/wingspan")
# この画面からは、どんな入力も送ってはならない
NEVER_TOUCH = {
    "unknown",
    "dialog:unknown",
    "dialog:store",
    "dialog:game_menu",
    "dialog:final",
    "dialog:save_prompt",
    "confirm:skip",
}
# 初期選択は 5 回押して確定、ボーナスは 1 回押して確定。その後、手番開始 → 盤の表示への切り替え → 盤
NEW_GAME = ["203_select"] * 6 + ["205_confirm", "206_bonus", "207_after", "208_start", "231_t2"]

pytestmark = pytest.mark.skipif(not JAPANESE_REC_MODEL.exists(), reason="日本語の OCR モデルが無い")


class NoWaitPlugin(WingspanPlugin):
    """操作の後の待ちを省く(画面を待つ期限は、偽の時計で進める)。環境変数は読まない。"""

    def __init__(self) -> None:
        super().__init__(resume=Resume())
        ticks = itertools.count()
        self._executor = WingspanExecutor(
            self._recognizer,
            tracker=self._recognizer.tracker,
            sleep=lambda _: None,
            clock=lambda: float(next(ticks)),
        )


def screens(*names: str) -> list[Path]:
    paths = [RAW / f"{name}.png" for name in names]
    for path in paths:
        if not path.exists():
            pytest.skip(f"記録画面が無い(Git管理外): {path.name}")
    return paths


def untouchable_screens() -> list[str]:
    if not LABELS.exists():
        return []
    labels = (json.loads(p.read_text(encoding="utf-8")) for p in sorted(LABELS.glob("*.json")))
    return [d["file"] for d in labels if d["screen"] in NEVER_TOUCH]


def point_of(action: InputAction) -> Point:
    assert isinstance(action, HoldDrag) and action.start == action.end
    return action.start


@pytest.mark.parametrize("file", untouchable_screens())
def test_no_input_is_sent_on_a_screen_that_must_not_be_touched(file: str, tmp_path: Path) -> None:
    if not (RAW / file).exists():
        pytest.skip(f"記録画面が無い(Git管理外): {file}")

    summary, actions = dry_run(NoWaitPlugin(), RAW / file, tmp_path)

    assert actions == [] and summary.steps == 0
    assert summary.stop_reason in (StopReason.UNKNOWN_SCREEN, StopReason.FORBIDDEN_SCREEN)


def test_new_game_runs_from_the_setup_screen_to_the_first_action(tmp_path: Path) -> None:
    summary, actions = scripted_run(NoWaitPlugin(), screens(*NEW_GAME), tmp_path)

    records = load_steps(tmp_path / RUN_ID)
    assert [r.recognition["ui"]["screen"] for r in records] == [
        "setup:keep",
        "dialog:turn_start",
        "habitat",
        "my_turn",
    ]
    setup, turn_start, mat_view, first_action = (r.chosen_move["type"] for r in records)
    assert (setup, turn_start, mat_view) == ("KeepSetup", "AckTurnStart", "AckMatView")
    assert first_action in {"GainFood", "LayEggs", "DrawCards", "PlayBird"}

    # 初期選択: 鳥と餌で 5 回、確定、左のボーナス、確定
    move = records[0].chosen_move
    assert len(move["birds"]) + len(move["foods"]) == 5
    picks = [point_of(a) for a in actions[:5]]
    cards, foods = picks[: len(move["birds"])], picks[len(move["birds"]) :]
    assert all(p.y == layout.SETUP_CARD_Y and p.x in layout.SETUP_CARD_X for p in cards)
    assert foods == [
        Point(layout.SETUP_FOOD_X[layout.FOOD_ORDER_ON_SCREEN.index(f)], layout.SETUP_FOOD_Y)
        for f in move["foods"]
    ]
    bonus = press(layout.SETUP_BONUS_X[0], layout.SETUP_BONUS_Y)
    assert actions[5:8] == [press(*layout.CONFIRM), bonus, press(*layout.CONFIRM)]
    assert actions[8:10] == [press(*TURN_START_AT), press(*layout.MAT_BUTTON)]

    # 画面が行動の後に進まないので、確かめられず止まる
    assert summary.steps == 3 and summary.stop_reason is StopReason.UNKNOWN_SCREEN
    assert len(actions) > 10


def test_stops_before_the_bonus_when_the_setup_screen_does_not_advance(tmp_path: Path) -> None:
    plugin = NoWaitPlugin()

    summary, actions = scripted_run(plugin, screens("203_select"), tmp_path)

    # 5 つ選んで確定しても同じ画面なので、再送せず、ボーナスの位置も押さない
    assert len(actions) == 6 and actions[-1] == press(*layout.CONFIRM)
    assert summary.steps == 0 and summary.stop_reason is StopReason.UNKNOWN_SCREEN
    tracked = plugin.recognizer().tracker.state
    assert tracked is not None and tracked.queue  # 初期選択は済んでいないまま


def test_replaying_the_dry_run_gives_the_same_recognition_and_move_at_every_step(
    tmp_path: Path,
) -> None:
    scripted_run(NoWaitPlugin(), screens(*NEW_GAME), tmp_path)

    replayer = Replayer(NoWaitPlugin(), FsRunReader(tmp_path), MAX_THINK_SEC)
    results = replayer.replay(RUN_ID)

    assert [r.step for r in results] == [1, 2, 3, 4]
    assert all(r.consistent for r in results), results
    # 途中の 1 手だけでも、前の手に頼らず再現できる
    (last,) = Replayer(NoWaitPlugin(), FsRunReader(tmp_path), MAX_THINK_SEC).replay(RUN_ID, step=4)
    assert last.consistent and last.move_matches is True
