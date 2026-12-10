"""実機の取得画像での認識。画像は Git 管理外なので、無ければ飛ばす。

期待値は、画像を目で見て決めた(`scripts/kna/build_eval_set.py` の正解)。
"""

from datetime import datetime
from pathlib import Path

import pytest
from scripts.kna.build_eval_set import board_elements

from bglm.core.models import Frame, InputAction, Recognition, UiKind
from bglm.plugins.kna import create_plugin
from bglm.plugins.kna.logic.board import load_board
from bglm.plugins.kna.logic.models import Cell, KnaState
from bglm.plugins.kna.vision import appearance, layout
from bglm.plugins.kna.vision.appearance import citizen_name, references
from bglm.plugins.kna.vision.recognizer import KnaRecognizer
from bglm.toolkit.images import load_image

RAW = Path(__file__).resolve().parents[5] / "datasets" / "raw" / "kna" / "feasibility"

needs_images = pytest.mark.skipif(not RAW.is_dir(), reason="実機の取得画像が無い")


class Screens:
    """同じ画像を返す GameIo。送られた入力を記録する。"""

    def __init__(self, name: str) -> None:
        image = load_image(RAW / f"{name}.png")
        assert image is not None
        self._frame = Frame.from_image(image, datetime(2026, 1, 1))
        self.actions: list[InputAction] = []

    def capture(self) -> Frame:
        return self._frame

    def perform(self, action: InputAction) -> None:
        self.actions.append(action)


def recognizer() -> KnaRecognizer:
    return KnaRecognizer(create_plugin().rules(), sleep=lambda _: None)


def observe(
    reader: KnaRecognizer, name: str, previous: KnaState | None = None
) -> Recognition[KnaState]:
    return reader.observe(Screens(name), previous)


def citizens_of(result: Recognition[KnaState]) -> dict[str, str]:
    described = create_plugin().describe_recognition(result)
    return {k: v for k, v in described.items() if k.startswith("citizen[")}


def expected_citizens(name: str) -> dict[str, str]:
    return {k: v for k, v in board_elements(name).items() if k.startswith("citizen[")}


def test_references_cover_twelve_distinct_citizens() -> None:
    assert len(references()) == 12
    assert len({citizen_name(n) for n in references()}) == 12


@needs_images
def test_tracks_citizens_across_four_opponent_turns() -> None:
    """何も動かさずに手番を送った対局。4回の相手の手番の後も、個体の対応が正しい。"""
    reader = recognizer()
    state = observe(reader, "probe1/turn_01").state
    assert state is not None
    for turn in range(2, 5):
        assert observe(reader, f"probe1/ai_{turn - 1:02d}_01", state).ui.kind is UiKind.WAITING
        result = observe(reader, f"probe1/turn_{turn:02d}", state)
        assert result.ui.kind is UiKind.PLAYABLE, result.low_confidence
        assert citizens_of(result) == expected_citizens(f"probe1/turn_{turn:02d}")
        state = result.state
        assert state is not None
        assert state.round_no == turn + 1
    assert state.wounds == 1
    ended = observe(reader, "probe1/ai_04_05", state)
    assert ended.ui.kind is UiKind.GAME_OVER
    assert ended.state is not None
    assert create_plugin().rules().outcome(ended.state) == "lose"


@needs_images
def test_same_screen_gives_the_same_state() -> None:
    reader = recognizer()
    first = observe(reader, "probe1/turn_01").state
    assert observe(reader, "probe1/turn_01", first).state == first


@needs_images
def test_screen_that_no_move_explains_is_not_guessed() -> None:
    reader = recognizer()
    first = observe(reader, "probe1/turn_01").state
    # 相手の手番を見ていないのに、別の対局の盤になった
    result = observe(reader, "f_021", first)
    assert result.ui.kind is UiKind.WAITING
    assert result.state is None


@needs_images
@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("h_015", UiKind.WAITING),  # 自分の手の演出中
        ("h_011", UiKind.WAITING),  # 行動の確認ボタン
        ("f_041", UiKind.FORBIDDEN),  # 終局後の評価のダイアログ
        ("g_003", UiKind.FORBIDDEN),  # 投了のある設定画面
        ("h_002", UiKind.UNKNOWN),  # タイトル
    ],
)
def test_screens_other_than_my_turn(name: str, kind: UiKind) -> None:
    result = observe(recognizer(), name)
    assert result.ui.kind is kind
    assert result.state is None


@needs_images
def test_oblique_view_is_switched_only_once() -> None:
    reader = recognizer()
    screens = Screens("g_002")
    assert reader.observe(screens, None).ui.kind is UiKind.UNKNOWN
    assert reader.observe(screens, None).ui.kind is UiKind.UNKNOWN
    assert len(screens.actions) == 1


@needs_images
def test_win_screen_is_game_over_with_a_win() -> None:
    reader = recognizer()
    previous = observe(reader, "x_005").state
    result = observe(reader, "x_018", previous)
    assert result.ui.kind is UiKind.GAME_OVER
    assert result.state is not None
    assert create_plugin().rules().outcome(result.state) == "win"


def test_orchard_on_the_roof_is_not_taken_for_redhead() -> None:
    """果物の赤で redhead に似た向き。信頼度が0.49になり、対局が止まった(2026-12-10)。"""
    path = Path(__file__).resolve().parents[5] / "datasets/raw/kna/feasibility/y_orchard.png"
    image = load_image(path)
    if image is None:
        pytest.skip("実機の取得画像が無い")
    board = load_board("calamity_market")
    found = appearance.feature(layout.normalize(image)[0], *layout.cell_center(board, Cell(1, 9)))
    scores = appearance.similarities(found)
    best = max(scores, key=lambda number: scores[number])
    assert appearance.citizen_name(best) == "orchard"
