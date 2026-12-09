"""実機の取得画像での操作。画像は Git 管理外なので、無ければ飛ばす。

x_005〜x_010 は、騎士を1マス上へ動かす操作を1タップずつ実機で行った記録(2026-12-09)。
画面全体が72px左にずれる向きで取得している。
"""

from datetime import datetime
from pathlib import Path

import pytest

from bglm.core.models import Frame, InputAction, Tap, UiKind
from bglm.plugins.kna import create_plugin
from bglm.plugins.kna.logic.board import load_board
from bglm.plugins.kna.logic.models import Cell, FinishTurn, KnaState, Step
from bglm.plugins.kna.vision import buttons, layout
from bglm.plugins.kna.vision.executor import KnaExecutor, _Session
from bglm.plugins.kna.vision.memo import Memo
from bglm.plugins.kna.vision.recognizer import KnaRecognizer
from bglm.toolkit.images import load_image

RAW = Path(__file__).resolve().parents[5] / "datasets" / "raw" / "kna" / "feasibility"

pytestmark = pytest.mark.skipif(not (RAW / "x_005.png").is_file(), reason="実機の取得画像が無い")


def frame(name: str) -> Frame:
    image = load_image(RAW / f"{name}.png")
    assert image is not None
    return Frame.from_image(image, datetime(2026, 1, 1))


class Recorded:
    """タップのたびに次の画面へ進む GameIo。"""

    def __init__(self, *names: str) -> None:
        self._frames = [frame(n) for n in names]
        self.actions: list[InputAction] = []

    def capture(self) -> Frame:
        return self._frames[min(len(self.actions), len(self._frames) - 1)]

    def perform(self, action: InputAction) -> None:
        self.actions.append(action)

    @property
    def points(self) -> list[tuple[int, int]]:
        return [(a.at.x, a.at.y) for a in self.actions if isinstance(a, Tap)]


def executor(memo: Memo | None = None) -> KnaExecutor:
    return KnaExecutor(create_plugin().rules(), memo, sleep=lambda _: None)


def state_of(name: str) -> KnaState:
    reader = KnaRecognizer(create_plugin().rules(), sleep=lambda _: None)
    result = reader.observe(Recorded(name), None)
    assert result.state is not None, result.ui
    return result.state


def knight_step(state: KnaState) -> Step:
    knight = state.piece_at(Cell(8, 7))
    assert knight is not None
    return Step(knight.id, Cell(8, 6))


def test_move_taps_piece_destination_button_check_then_deselects() -> None:
    state = state_of("x_005")
    io = Recorded("x_005", "x_006", "x_007", "x_008", "x_009", "x_010")
    result = executor().execute(io, state, knight_step(state))
    assert result.success, result.reason
    assert len(result.actions) == 5
    # 実機で手で押した位置との差。ボタンは絵の中心なので、少しずれる
    manual = [(1505, 806), (1505, 713), (1505, 628), (1505, 628), (1505, 713)]
    for (x, y), (mx, my) in zip(io.points, manual, strict=True):
        assert abs(x - mx) <= 15 and abs(y - my) <= 15


def test_move_stops_when_the_button_does_not_appear() -> None:
    state = state_of("x_005")
    io = Recorded("x_005", "x_006", "x_006")
    result = executor().execute(io, state, knight_step(state))
    assert not result.success
    assert len(io.actions) == 2  # 選択と行き先だけ


def test_move_sends_nothing_on_another_screen() -> None:
    state = state_of("x_005")
    io = Recorded("x_001")  # タイトル
    assert not executor().execute(io, state, knight_step(state)).success
    assert not executor().execute(io, state, FinishTurn()).success
    assert io.actions == []


def test_leaving_by_the_gate_is_not_attempted() -> None:
    state = state_of("x_005")
    io = Recorded("x_005")
    assert not executor().execute(io, state, Step(0, None)).success
    assert io.actions == []


@pytest.mark.parametrize(
    ("name", "icon"),
    [
        ("g_006", "icon_move"),
        ("x_011", "icon_climb"),
        ("h_012", "icon_push"),
        ("h_012", "icon_cuffs"),
        ("f_038", "icon_sword"),
        ("f_039", "check"),
    ],
)
def test_each_button_is_found_once(name: str, icon: str) -> None:
    image = layout.normalize(frame(name).image)[0]
    assert len(buttons.find(image, icon)) == 1


@pytest.mark.parametrize(
    ("name", "cells"),
    [
        ("x_005", []),
        ("x_006", [(8, 7)]),
        ("x_009", [(8, 6)]),
        ("f_038", [(4, 9)]),
        ("h_019", [(7, 5)]),
    ],
)
def test_selected_cell(name: str, cells: list[tuple[int, int]]) -> None:
    image = layout.normalize(frame(name).image)[0]
    assert buttons.selected_cells(image, load_board()) == cells


def test_both_landscape_directions_are_aligned() -> None:
    assert layout.shift(frame("h_006").image) == 0
    assert layout.shift(frame("x_005").image) == -72


def test_end_turn_prompt_uses_the_state_left_by_the_executor() -> None:
    plugin = create_plugin()
    memo = Memo()
    previous = state_of("x_005")
    exhausted = KnaState(previous.pieces, card=previous.card)
    reader = KnaRecognizer(plugin.rules(), memo, sleep=lambda _: None)
    assert reader.observe(Recorded("h_020"), previous).ui.kind is UiKind.UNKNOWN
    memo.exhausted = exhausted
    result = reader.observe(Recorded("h_020"), previous)
    assert result.ui.kind is UiKind.PLAYABLE
    assert result.state == exhausted
    assert plugin.rules().legal_moves(exhausted) == [FinishTurn()]


@pytest.mark.skipif(not (RAW / "y_won.png").is_file(), reason="実機の取得画像が無い")
def test_a_move_that_ends_the_game_is_not_an_error() -> None:
    """最後の捕縛で勝つと、盤でなく「YOU WON」が出る(2026-12-09 の実機で、止まりの誤判定になった)。"""
    state = state_of("y_prekill")
    session = _Session(Recorded("y_won"), lambda _: None)
    executor()._confirm_result(session, state)  # 例外にならない


@pytest.mark.skipif(not (RAW / "y_cuffs.png").is_file(), reason="実機の取得画像が無い")
def test_cuffs_button_with_a_weaker_match_is_found_near_the_target() -> None:
    """手かせの絵の一致度が0.75だった(2026-12-09、R3)。対象のマスの近くなら、緩い閾値でも1つに決まる。"""
    image = layout.normalize(load_image(RAW / "y_cuffs.png"))[0]
    board = load_board("calamity_market")
    found = executor()._near_target(image, ("icon_cuffs",), Cell(2, 5))
    assert abs(found[0] - 1011) <= 15 and abs(found[1] - 607) <= 15
    assert board is not None


@pytest.mark.skipif(not (RAW / "y_sel2.png").is_file(), reason="実機の取得画像が無い")
def test_blinking_selection_frame_is_waited_out() -> None:
    """選択の枠は明滅する。見えない瞬間があっても、数回見て1度でも見えれば選択中とする(2026-12-09、R3)。"""
    hidden, shown = (
        "y_pre2",
        "y_cuffs",
    )  # y_pre2 は何も選ばれていない盤。y_cuffs は (2,4) の枠が見える
    session = _Session(Recorded(hidden), lambda _: None)
    assert not executor()._is_selected(session, Cell(2, 6))
    # 枠がボタンに隠れて読めなくても、ボタンが出ていれば選択中(2026-12-09、R3。枠の読みは0回だった)
    assert executor()._is_selected(_Session(Recorded("y_sel2"), lambda _: None), Cell(2, 6))

    class Blink(Recorded):
        def __init__(self) -> None:
            super().__init__(hidden, shown)
            self.looks = 0

        def capture(self) -> Frame:
            self.looks += 1
            return self._frames[0 if self.looks == 1 else 1]

    assert executor()._is_selected(_Session(Blink(), lambda _: None), Cell(2, 4))


@pytest.mark.skipif(not (RAW / "y_sel2.png").is_file(), reason="実機の取得画像が無い")
def test_deselect_does_not_tap_the_cell_covered_by_action_buttons() -> None:
    """ボタンが出ている間は選択中の駒のマスを押さず、別の自駒へ選択を移す(2026-12-09。押すが2回確定した)。"""
    state = state_of("y_pre2")
    session = _Session(Recorded("y_sel2", "y_pre2"), lambda _: None)  # 1タップで、選択の無い盤へ
    executor()._deselect(session, state)
    assert len(session.actions) == 1
    tap = session.actions[0]
    assert isinstance(tap, Tap)
    assert max(abs(tap.at.x - 935), abs(tap.at.y - 716)) > 150  # 騎士(2,6)とボタンから離れた駒


@pytest.mark.skipif(not (RAW / "y_sel2.png").is_file(), reason="実機の取得画像が無い")
def test_parking_tries_knights_first_and_skips_pieces_already_tried() -> None:
    """AP の無い王は押しても選択が移らない(2026-12-09、R12)。騎士を先に試し、試した駒は飛ばす。"""
    state = state_of("y_pre2")
    king = state.piece(0)
    assert king is not None
    first = Recorded("y_sel2")
    session = _Session(first, lambda _: None)
    tried: set[Cell] = set()
    ex = executor()
    ex._park(session, state, None, tried)
    ex._park(session, state, None, tried)
    assert len(tried) == 2 and king.cell not in tried
