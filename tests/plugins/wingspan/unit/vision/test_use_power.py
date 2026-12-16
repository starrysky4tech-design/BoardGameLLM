"""能力の決定を実機で実行する流れ(差し込み、餌箱から得て蓄える)のテスト。

画面の文言と画素の位置は、実画面(`datasets/raw/wingspan/feasibility/` の 158〜163、286)で確かめた値。
画素の判定は合成画像で確かめ、実画面があれば同じ判定をそちらでも確かめる。
"""

import itertools
import random
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
import pytest

from bglm.core.models import Drag, Frame, HoldDrag, InputAction, Point, TimeBudget, UiKind
from bglm.plugins.wingspan import SupportedStrategy
from bglm.plugins.wingspan.logic.cards import default_table
from bglm.plugins.wingspan.logic.goals import all_goal_tiles
from bglm.plugins.wingspan.logic.models import Habitat, PlacedBird, PlayerBoard
from bglm.plugins.wingspan.logic.rules import WingspanRules
from bglm.plugins.wingspan.logic.state import (
    PowersTask,
    SkipPower,
    TuckCard,
    TuckTask,
    UsePower,
    WingspanState,
)
from bglm.plugins.wingspan.logic.strategy import WingspanStrategy
from bglm.plugins.wingspan.vision import layout, power_panel
from bglm.plugins.wingspan.vision.executor import WingspanExecutor
from bglm.plugins.wingspan.vision.hand import card_point
from bglm.plugins.wingspan.vision.recognizer import WingspanRecognizer
from bglm.plugins.wingspan.vision.tracker import Tracker

TABLE = default_table()
F, G, W = Habitat.FOREST, Habitat.GRASSLAND, Habitat.WETLAND
DATA = Path("datasets/raw/wingspan/feasibility")
needs_real = pytest.mark.skipif(not (DATA / "163a.png").exists(), reason="実画面が無い(Git 管理外)")
ROBIN, PECKER, TITMOUSE, DUCK = (
    "コマツグミ",
    "ドングリキツツキ",
    "ヒガシハイエボシガラ",
    "アカハシリュウキュウガモ",
)
HAND = ("ヤブガラ", "ミサゴ")
FEEDER_PROMPT = "あなたは餌箱から種を1個獲得する。それをこの鳥の上に蓄えてもよい。"
CACHE_PROMPT = "1を共通在庫から獲得してこのカードに蓄える。"
TUCK_PROMPT = "手札からカードを差し込む。"


def state_of(*forest: str, task: object = None, hand: tuple[str, ...] = HAND) -> WingspanState:
    mine = PlayerBoard(rows=(tuple(PlacedBird(n) for n in forest), (), ()), hand=hand, cubes=5)
    queue = (task or PowersTask(F, 0),)
    return WingspanState(
        players=(mine, PlayerBoard()),
        to_move=0,
        first_player=0,
        round_index=0,
        feeder=("fish", "seed"),
        tray=("", "", ""),
        deck=(),
        discard=(),
        goals=all_goal_tiles()[:4],
        queue=queue,  # type: ignore[arg-type]
    )


def read_prompt_as(text: str, state: WingspanState):  # type: ignore[no-untyped-def]
    rec = WingspanRecognizer(me=0, table=TABLE, read_lines=lambda *_: [text])
    return rec._prompt(np.zeros((1080, 2432, 3), dtype=np.uint8), state)


# ---- 認識: 決定の案内と、その間に出る確認の案内 ----


@pytest.mark.parametrize(("bird", "text"), [(PECKER, FEEDER_PROMPT), (ROBIN, TUCK_PROMPT)])
def test_own_prompt_of_the_waiting_bird_is_a_decision(bird: str, text: str) -> None:
    result = read_prompt_as(text, state_of(bird))
    assert result.ui.kind is UiKind.PLAYABLE and result.state is not None
    assert result.state.ack == "" and result.state.queue == (PowersTask(F, 0),)


def test_confirm_prompt_of_another_bird_keeps_the_waiting_decision() -> None:
    # 右のエボシガラ(自動)の確認が出ている間も、左のキツツキの決定は残す
    result = read_prompt_as(CACHE_PROMPT, state_of(PECKER, TITMOUSE))
    assert result.state is not None and result.state.ack == "confirm"
    assert result.state.queue == (PowersTask(F, 0),)


def test_unsupported_power_keeps_the_old_behaviour() -> None:
    # 実機で実行しない能力は、従来どおり、どの能力の案内もその決定とする(スキップで進める)
    result = read_prompt_as(CACHE_PROMPT, state_of(DUCK))
    assert result.state is not None and result.state.ack == ""


# ---- executor ----


class Screens:
    def __init__(self, name: str) -> None:
        self.name = name

    def screen_name(self, _image: object) -> str:
        return self.name


class Io:
    """チェックの欄を押すと、そこに緑の印が付く画面(`checkable` のとき)。"""

    def __init__(
        self,
        die_x: int | None = 1990,
        checked: bool = True,
        checkable: bool = True,
        selected: bool = True,
    ):
        self.image = np.full((1080, 2432, 3), 150, dtype=np.uint8)  # 紙の色より暗い(横ずれは 0)
        self.actions: list[InputAction] = []
        self.checkable = checkable
        if die_x is not None:
            self.image[860:885, die_x - 20 : die_x + 20] = 40
        if checked:
            self._check()
        self.die_x = die_x
        if selected and die_x is not None:
            self._select()

    def _select(self) -> None:
        x = self.die_x + 30  # 選んだダイスの右上の緑の印
        self.image[845:865, x - 10 : x + 10] = (30, 140, 30)

    def _check(self) -> None:
        x, y = power_panel.KEEP_BOX
        self.image[y - 10 : y + 10, x - 10 : x + 10] = (30, 140, 30)

    def capture(self) -> Frame:
        return Frame.from_image(self.image, datetime(2026, 12, 15))

    def perform(self, action: InputAction) -> None:
        self.actions.append(action)
        if isinstance(action, HoldDrag) and action.start.y == power_panel.DIE_Y:
            self._select()
        if isinstance(action, HoldDrag) and action.start == Point(*power_panel.KEEP_BOX):
            if self.checkable:
                self._check()


def executor(screen: str, state: WingspanState, slot: str = "") -> tuple[WingspanExecutor, Tracker]:
    ticks = itertools.count()
    tracker = Tracker(state)
    return (
        WingspanExecutor(
            recognizer=Screens(screen),  # type: ignore[arg-type]
            table=TABLE,
            tracker=tracker,
            sleep=lambda _s: None,
            clock=lambda: float(next(ticks)),
            slot_reader=lambda _image, _names: slot,
        ),
        tracker,
    )


def presses(io: Io) -> list[tuple[int, int]]:
    return [(a.start.x, a.start.y) for a in io.actions if isinstance(a, HoldDrag)]


def test_supports_only_the_powers_observed_on_the_device() -> None:
    run, _ = executor("prompt:tuck", state_of(ROBIN))
    for bird in (ROBIN, PECKER, "シマセゲラ", "ノドジロハリオアマツバメ", "クロワカモメ"):
        assert run.supports(state_of(bird), UsePower()), bird
    for bird in (DUCK, "ヤブガラ"):  # 後続の画面を観測していない
        assert not run.supports(state_of(bird), UsePower()), bird
        assert run.supports(state_of(bird), SkipPower())


def test_supports_tucking_only_a_held_card_of_an_observed_power() -> None:
    run, _ = executor("prompt:tuck", tuck_state())
    assert run.supports(tuck_state(), TuckCard("ミサゴ"))
    assert not run.supports(tuck_state(), TuckCard("イヌワシ"))  # 手札に無い
    lay = state_of(ROBIN, task=TuckTask(at=layout_at(), then_lay=1))
    assert not run.supports(lay, TuckCard("ミサゴ"))


def test_use_tuck_power_sends_no_input_and_waits_for_the_card() -> None:
    state = state_of(ROBIN)
    run, tracker = executor("prompt:tuck", state)
    io = Io()
    assert run.execute(io, state, UsePower()).success and io.actions == []
    assert isinstance(tracker.state.queue[0], TuckTask)


def test_use_tuck_power_stops_on_another_prompt() -> None:
    state = state_of(ROBIN)
    run, tracker = executor("prompt:power_gain", state)
    assert not run.execute(Io(), state, UsePower()).success
    assert tracker.state.queue == (PowersTask(F, 0),)


def tuck_state() -> WingspanState:
    return state_of(ROBIN, task=TuckTask(at=layout_at()))


def layout_at():  # type: ignore[no-untyped-def]
    from bglm.plugins.wingspan.logic.models import Placement

    return Placement(F, 0)


def test_tuck_drags_the_card_into_the_slot_and_confirms() -> None:
    state = tuck_state()
    run, tracker = executor("prompt:tuck", state, slot="ミサゴ")
    io = Io()
    assert run.execute(io, state, TuckCard("ミサゴ")).success
    drag, confirm = io.actions
    assert isinstance(drag, Drag)
    assert drag.start == Point(*card_point(2, 1)) and drag.end == Point(*power_panel.TUCK_SLOT)
    assert presses(io) == [layout.CONFIRM] and isinstance(confirm, HoldDrag)
    assert tracker.state.players[0].hand == ("ヤブガラ",)


def test_tuck_tracks_the_card_that_is_actually_in_the_slot() -> None:
    # 手札の実際の並びが追跡と違い、別の札が入った。入った札を差し込んだものとする
    state = tuck_state()
    run, tracker = executor("prompt:tuck", state, slot="ヤブガラ")
    assert run.execute(Io(), state, TuckCard("ミサゴ")).success
    assert tracker.state.players[0].hand == ("ミサゴ",)


@pytest.mark.parametrize("slot", ["", "?", "イヌワシ"])
def test_tuck_does_not_confirm_an_unreadable_or_unknown_card(slot: str) -> None:
    state = tuck_state()
    run, tracker = executor("prompt:tuck", state, slot=slot)
    io = Io()
    assert not run.execute(io, state, TuckCard("ミサゴ")).success
    assert layout.CONFIRM not in presses(io)
    assert tracker.state.players[0].hand == HAND


def test_feeder_cache_only_confirms_what_the_app_has_already_chosen() -> None:
    # 実機(20261209 の記録): 条件に合うダイスと「蓄える」は、最初から選ばれている。押すと外れうるので確定だけ送る
    state = state_of(PECKER)
    run, tracker = executor("prompt:power_feeder_cache", state)
    io = Io()
    assert run.execute(io, state, UsePower()).success
    assert presses(io) == [layout.CONFIRM]
    assert tracker.state.players[0].birds()[0].cached == 1


def test_feeder_cache_taps_the_bright_die_when_none_is_chosen() -> None:
    state = state_of(PECKER)
    run, _ = executor("prompt:power_feeder_cache", state)
    io = Io(die_x=1990, selected=False)
    assert run.execute(io, state, UsePower()).success
    die, confirm = presses(io)
    assert abs(die[0] - 1990) <= 2 and die[1] == power_panel.DIE_Y and confirm == layout.CONFIRM


def test_feeder_cache_checks_keep_when_it_is_not_checked() -> None:
    state = state_of(PECKER)
    run, _ = executor("prompt:power_feeder_cache", state)
    io = Io(checked=False)
    assert run.execute(io, state, UsePower()).success
    assert presses(io) == [power_panel.KEEP_BOX, layout.CONFIRM]


def test_feeder_cache_does_not_press_on_another_screen() -> None:
    state = state_of(PECKER)
    run, _ = executor("prompt:power_gain_cache", state)
    io = Io()
    assert not run.execute(io, state, UsePower()).success and io.actions == []


def test_feeder_cache_does_not_confirm_without_the_check() -> None:
    state = state_of(PECKER)
    run, _ = executor("prompt:power_feeder_cache", state)
    io = Io(checked=False, checkable=False)
    assert not run.execute(io, state, UsePower()).success
    assert layout.CONFIRM not in presses(io)


def test_feeder_cache_without_a_bright_die_only_confirms() -> None:
    state = state_of(PECKER)
    run, _ = executor("prompt:power_feeder_cache", state)
    io = Io(die_x=None)
    run.execute(io, state, UsePower())
    # 使える餌が無い案内。ダイスは押さず、確定だけで進む
    assert presses(io) == [layout.CONFIRM]


# ---- 実画面 ----


def real(name: str):  # type: ignore[no-untyped-def]
    return cv2.imread(str(DATA / f"{name}.png"))


@needs_real
def test_real_feeder_panel() -> None:
    die = power_panel.offered_die(real("163a"))
    assert die is not None and abs(die.x - 1990) <= 8
    assert power_panel.offered_die(real("161_next")) is None  # 餌箱が空(振り直しだけ)
    assert power_panel.offered_die(real("512_feeder_cache_empty_feeder")) is None  # 実機 2026-12-15
    assert power_panel.die_selected(real("163a"))
    assert power_panel.die_selected(real("162_reroll"))
    assert not power_panel.die_selected(real("161_next"))
    assert power_panel.keep_checked(real("163a"))
    assert not power_panel.keep_checked(real("162_reroll"))  # 「取る」に印
    assert not power_panel.keep_checked(real("161_next"))


@needs_real
def test_real_tuck_slot_name() -> None:
    from bglm.plugins.wingspan.vision.ocr import japanese_reader

    name = power_panel.read_slot_name(real("159_tuck"), japanese_reader(), TABLE.birds)
    assert name == "キガシラムクドリモドキ"


# ---- 思考 ----


@pytest.mark.parametrize("bird", [ROBIN, PECKER])
def test_strategy_chooses_to_use_a_supported_power(bird: str) -> None:
    rules = WingspanRules(TABLE)
    state = state_of(bird)
    run, _ = executor("prompt:tuck", state)
    strategy = SupportedStrategy(WingspanStrategy(random.Random(0), rules), run)
    assert strategy.choose(state, rules.legal_moves(state), TimeBudget(5.0)) == UsePower()


@needs_real
def test_draw_spread_visible_on_real_screens() -> None:
    """札を引く画面の大きい札が出ているか。出ていない画面(目的ボードの説明が重なる)では押さない(実機 2026-12-15)。"""
    import cv2

    from bglm.plugins.wingspan.vision.screens import draw_spread_visible

    shown = cv2.imread(str(DATA / "511_draw_spread.png"))
    hidden = cv2.imread(str(DATA / "510_draw_spread_hidden.png"))
    if shown is None or hidden is None:
        pytest.skip("実画面が無い(Git 管理外)")
    assert draw_spread_visible(shown)
    assert not draw_spread_visible(hidden)
    power = cv2.imread(str(DATA / "513_draw_deck_power_prompt.png"))  # 能力の案内(札は出ない)
    assert power is not None and not draw_spread_visible(power)
