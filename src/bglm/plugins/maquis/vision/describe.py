"""1 枚の画面から、評価セットの正解と比べる要素を読む(前の状態なし)。

認識(`MaquisRecognizer`)は前の状態との照合まで行うので、評価では、画面種別・盤の読み取り・
巡回カードの読み取りだけを取り出して、要素ごとの値に分解する。
"""

from dataclasses import dataclass, fields
from typing import Any

import numpy as np
from numpy.typing import NDArray

from bglm.plugins.maquis.logic.board import Board, default_board
from bglm.plugins.maquis.vision import cards, layout
from bglm.plugins.maquis.vision.alignment import measure_shift, shifted_back
from bglm.plugins.maquis.vision.board_reading import ReadResult, read_board
from bglm.plugins.maquis.vision.counters import mission_kind
from bglm.plugins.maquis.vision.screens import ScreenKind, classify_screen


@dataclass(frozen=True)
class FrameReading:
    screen: ScreenKind
    board: ReadResult | None  # 盤の画面のときだけ
    missions: tuple[str | None, str | None] | None
    discard_top: tuple[str, str, str] | None
    discard_present: bool | None  # 山札の画面のときだけ
    deck_first: tuple[str, str, str] | None


def read_frame(
    image: NDArray[np.uint8], board: Board | None = None, shift: int | None = None
) -> FrameReading:
    """`shift` は描画の横ずれ(画素)。None なら盤の絵から測る(測れなければ 0)。

    認識器は、盤が写らない画面では最後に測れた値を使う。評価は 1 枚ずつなので、
    盤が写らない画面でずれている場合は、ラベルの `shift` で渡す。
    """
    if shift is None:
        shift = measure_shift(image) or 0
    image = shifted_back(image, shift)
    kind = classify_screen(image)
    result: ReadResult | None = None
    missions: tuple[str | None, str | None] | None = None
    top: tuple[str, str, str] | None = None
    present: bool | None = None
    first: tuple[str, str, str] | None = None
    if kind is ScreenKind.BOARD:
        result = read_board(image, board or default_board())
        missions = (mission_kind(image, "mission_a")[0], mission_kind(image, "mission_b")[0])
    elif kind is ScreenKind.DECK:
        card, _, present = cards.read_discard_top(image)
        top = card
        left = cards.find_left(image, layout.DECK_FIRST_LEFT)
        first = cards.read_card(image, left)[0] if left is not None else None
    return FrameReading(kind, result, missions, top, present, first)


def describe_reading(reading: FrameReading) -> dict[str, Any]:
    """要素名 -> 値。読めなかった要素は含めない。"""
    out: dict[str, Any] = {}
    if reading.board is not None:
        out["problems"] = list(reading.board.problems)
        out["readable"] = reading.board.reading is not None
        r = reading.board.reading
        if r is not None:
            out["phase"] = r.phase.value
            out["unplaced"] = r.unplaced
            out["agents_total"] = r.agents_total
            out["agents"] = list(r.agents)
            out["patrols"] = sorted(r.patrols)
            out["prison"] = r.prison
            out["stars_a"], out["stars_b"] = r.stars
            for f in fields(r.resources):
                out[f"resource[{f.name}]"] = getattr(r.resources, f.name)
    if reading.missions is not None:
        out["mission[a]"], out["mission[b]"] = reading.missions
    if reading.discard_present is not None:
        out["discard_present"] = reading.discard_present
        if reading.discard_top is not None:
            out["discard_top"] = list(reading.discard_top)
        if reading.deck_first is not None:
            out["deck_first"] = list(reading.deck_first)
    return out
