"""手札の札名の読み取りのテスト。偽の入出力で、タップの列(開く → 読む → 同じ札をもう一度タップして閉じる)と、
閉じ損ねたときの止まり方を確かめる。実画面の拡大表示(325_zoom_*)は、あれば行ごとの照合を確かめる。
"""

from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
import pytest

from bglm.core.models import Frame, InputAction, Point, Tap
from bglm.plugins.wingspan.logic.models import UNKNOWN_CARD
from bglm.plugins.wingspan.vision.hand import card_point
from bglm.plugins.wingspan.vision.hand_reader import (
    close_stray_zoom,
    read_hand_names,
    read_zoom_name,
    stray_zoom_x,
)
from bglm.plugins.wingspan.vision.ocr import JAPANESE_REC_MODEL, japanese_reader

DATA = Path("datasets/raw/wingspan/feasibility")
NAMES = ["コマツグミ", "ハシグロアビ", "野鳥調査員"]


class ToggleIo:
    """札のタップで拡大が開閉する偽の端末。拡大中は、画面が変わる(明るさが違う)。"""

    def __init__(self, stuck_closing: bool = False) -> None:
        self.opened_for: Point | None = None
        self.actions: list[InputAction] = []
        self.stuck_closing = stuck_closing

    def capture(self) -> Frame:
        image = np.zeros((1080, 2432, 3), dtype=np.uint8)
        if self.opened_for is not None:
            image[250:800, 300:1250] = 200  # 拡大した札が覆う
        return Frame.from_image(image, datetime(2026, 11, 14))

    def perform(self, action: InputAction) -> None:
        self.actions.append(action)
        assert isinstance(action, Tap)
        if self.opened_for is None:
            self.opened_for = action.at
        elif action.at == self.opened_for and not self.stuck_closing:
            self.opened_for = None


def test_reads_each_card_by_opening_and_closing_with_the_same_tap() -> None:
    io = ToggleIo()
    spoken = iter([["野鳥調査員"], ["コマツグミ", "効果の文"], ["見知らぬ鳥"]])
    names = read_hand_names(io, 3, lambda *_: next(spoken), NAMES, sleep=lambda _s: None)
    assert names == ["野鳥調査員", "コマツグミ", UNKNOWN_CARD]
    taps = [a.at for a in io.actions if isinstance(a, Tap)]
    expected = [Point(*card_point(3, i)) for i in range(3) for _ in range(2)]
    assert taps == expected  # 各札を 2 回(開く、閉じる)。他の場所は押さない


def test_stops_when_the_zoom_cannot_be_closed() -> None:
    io = ToggleIo(stuck_closing=True)
    result = read_hand_names(io, 3, lambda *_: ["コマツグミ"], NAMES, sleep=lambda _s: None)
    assert result is None
    # 開く 1 回 + 閉じる試行 3 回で止まる。2 枚目へは進まない
    assert len(io.actions) == 4


def test_zoom_name_is_matched_per_line_not_only_on_the_joined_text() -> None:
    lines = ["ハシグロアビ", "起動時:", "湿地の鳥が最も少ない各プレイヤーは"]
    assert read_zoom_name(np.zeros((1080, 2432, 3), dtype=np.uint8), lambda *_: lines, NAMES) == (
        "ハシグロアビ"
    )
    assert read_zoom_name(np.zeros((1080, 2432, 3), dtype=np.uint8), lambda *_: [], NAMES) == (
        UNKNOWN_CARD
    )


def test_zoom_name_ignores_the_board_bird_name_that_did_not_change() -> None:
    """盤の鳥の名前(拡大前から変わらない)は読まず、拡大した札の名前だけを読む。"""
    baseline = np.full((1080, 2432, 3), 100, dtype=np.uint8)
    baseline[350:390, 480:670] = 0  # 盤の鳥の名前(領域の中)
    zoom = baseline.copy()
    zoom[330:560, 800:1200] = 230  # 拡大した札(盤の名前とは別の場所)

    def reader(image: np.ndarray, region: tuple[int, int, int, int]) -> list[str]:
        x0, y0, x1, y1 = region
        crop = image[y0:y1, x0:x1]
        board_visible = bool((crop[350 - y0 : 390 - y0, 480 - x0 : 670 - x0] == 0).any())
        card_visible = bool((crop[400 - y0 : 500 - y0, 900 - x0 : 1100 - x0] == 230).any())
        return ["オウゴンヒワ"] * board_visible + ["コマツグミ"] * card_visible

    assert read_zoom_name(zoom, reader, [*NAMES, "オウゴンヒワ"], baseline) == "コマツグミ"
    # 拡大が開かず画面が変わらないなら、盤の名前を手札と取り違えず、読めない扱いにする
    assert read_zoom_name(baseline, reader, [*NAMES, "オウゴンヒワ"], baseline) == UNKNOWN_CARD


needs_real = pytest.mark.skipif(
    not JAPANESE_REC_MODEL.exists() or not (DATA / "325_zoom_0.png").exists(),
    reason="日本語の認識モデルまたは実画面が無い(Git 管理外)",
)


@needs_real
@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("325_zoom_0", "野鳥調査員"),  # ボーナスカード
        ("325_zoom_2", "シロハラミソサザイ"),
        ("325_zoom_4", "ハシグロアビ"),
    ],
)
def test_real_zoom_screens(name: str, expected: str) -> None:
    from bglm.plugins.wingspan.logic.cards import default_table

    image = cv2.imread(str(DATA / f"{name}.png"))
    pool = [*default_table().birds, "野鳥調査員"]
    assert read_zoom_name(image, japanese_reader(scale=2), pool) == expected


@needs_real
def test_real_zoom_screens_read_with_the_screen_before_zoom() -> None:
    from bglm.plugins.wingspan.logic.cards import default_table

    baseline = cv2.imread(str(DATA / "320_now.png"))
    pool = [*default_table().birds, "野鳥調査員"]
    zoom = cv2.imread(str(DATA / "325_zoom_4.png"))
    assert read_zoom_name(zoom, japanese_reader(scale=2), pool, baseline) == "ハシグロアビ"


@needs_real
def test_real_board_bird_name_is_not_read_as_a_hand_card_when_the_zoom_did_not_open() -> None:
    """実機(463 の対局): 盤の「オウゴンヒワ」が読む範囲に入り、手札が全て「オウゴンヒワ」と読まれた。"""
    from bglm.plugins.wingspan.logic.cards import default_table

    board = cv2.imread(str(DATA / "465_board_goldfinch.png"))
    pool = [*default_table().birds, "野鳥調査員"]
    assert (
        read_zoom_name(board, japanese_reader(scale=2), pool) == "オウゴンヒワ"
    )  # 基準が無いと取り違える
    assert read_zoom_name(board, japanese_reader(scale=2), pool, board) == UNKNOWN_CARD


def _real(name: str) -> np.ndarray | None:
    path = DATA / f"{name}.png"
    return cv2.imread(str(path)) if path.exists() else None


def test_a_stray_hand_zoom_is_found_by_its_center() -> None:
    # 486: 手札 8 枚で拡大が残ったまま手番になった(実機 2026-12-22)。483: 最後の札を押して拡大した。485: 閉じた後
    zoom, last, closed = (
        _real("486_hand_zoom_left_stuck"),
        _real("483_tap_hand_card"),
        _real("485_closed"),
    )
    if zoom is None or last is None or closed is None:
        pytest.skip("実画面が無い")
    assert stray_zoom_x(zoom) == pytest.approx(636, abs=15)
    assert stray_zoom_x(last) == pytest.approx(1052, abs=15)
    assert stray_zoom_x(closed) is None


class StrayZoomIo:
    """拡大が残った盤の偽の端末。拡大の中心に最も近い札を押すと閉じる。"""

    def __init__(self, zoom: np.ndarray, closed: np.ndarray, closes_at: int) -> None:
        self.zoom, self.closed, self.closes_at = zoom, closed, closes_at
        self.open = True
        self.taps: list[Point] = []

    def capture(self) -> Frame:
        return Frame.from_image(self.zoom if self.open else self.closed, datetime(2026, 12, 22))

    def perform(self, action: InputAction) -> None:
        assert isinstance(action, Tap)
        self.taps.append(action.at)
        if action.at.x == self.closes_at:
            self.open = False


def test_closing_a_stray_zoom_taps_the_card_nearest_to_its_center() -> None:
    zoom, closed = _real("486_hand_zoom_left_stuck"), _real("485_closed")
    if zoom is None or closed is None:
        pytest.skip("実画面が無い")
    near = card_point(8, 3)  # 中心 636 に最も近い札(666)
    io = StrayZoomIo(zoom, closed, closes_at=near[0])
    image = close_stray_zoom(io, 8, lambda _image: True, zoom, sleep=lambda _s: None)
    assert io.taps == [Point(*near)]
    assert stray_zoom_x(image) is None  # 返した画面は、閉じた後のもの


def test_a_zoom_on_a_prompt_board_is_left_alone() -> None:
    zoom, closed = _real("486_hand_zoom_left_stuck"), _real("485_closed")
    if zoom is None or closed is None:
        pytest.skip("実画面が無い")
    io = StrayZoomIo(zoom, closed, closes_at=-1)
    close_stray_zoom(io, 8, lambda _image: False, zoom, sleep=lambda _s: None)
    assert io.taps == []  # 案内の盤では、拡大は正規に出る。押さない
