"""終局の画面の得点の読み取り(総得点と、「詳細」を押したときの内訳 6 項目)。

事実(RESULT.md §10、§22):
- 2 人戦は 2 行。**行の並びは対局ごとに入れ替わる**ので、アイコンの色で自分の行を決める(自分は水色の鳥)
- 内訳は左から 鳥、ボーナス、目的、卵、蓄えた餌、差し込んだ札。合計は総得点と一致する
- 隣り合う 0 の札は、OCR が「00」「02」のように次の札とまとめて返すことがある(先頭の 0 は 1 枚ずつの 0 点)
- 総得点の右の羽根の飾りは、OCR が「》」として後ろに付けることがある
読めないとき、内訳の合計が総得点と合わないときは None(推測で埋めない)。
"""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import cv2
import numpy as np

from bglm.plugins.wingspan.vision.mat import Image
from bglm.toolkit.ocr_reader import RawLine, recognize

ITEMS = ("birds", "bonus", "goals", "eggs", "cached", "tucked")
ROW_CENTERS = (447, 691)  # 棒の中心の y(上段、下段)
BAR_X = (640, 1900)
TOTAL_BAND = (-35, 35)  # 総得点を読む切り出し(棒の中心から)。狭いと「63」が「6.3」になる
DETAIL_BAND = (8, 45)  # 内訳の札の y の範囲(棒の中心から)
ICON_BAND = 28
OCR_SCALE = 2
MINE_HUE = (85, 105)  # 水色(OpenCV の HSV)。棒の色はどれも彩度が低い
MINE_MIN_SAT = 100
MINE_MIN_VAL = 150
MINE_MIN_PIXELS = 400
OTHER_MAX_RATIO = 0.2

_TOTAL = re.compile(
    r"(\d+)\D{0,2}"
)  # 数字の後ろの飾りの記号は無視する。先頭が数字でない「+13」は対象外

Box = tuple[int, int, int, int]
Reader = Callable[[Image, Box], list[RawLine]]


@dataclass(frozen=True)
class ScoreRow:
    total: int
    items: tuple[int, ...] | None  # ITEMS の順。内訳が出ていない・読めないときは None


@dataclass(frozen=True)
class FinalScore:
    mine: ScoreRow
    opponent: ScoreRow

    @property
    def outcome(self) -> str:
        """得点だけで決まる勝敗。同点は餌の残りで決まるので、ここでは "tie" とする。"""
        if self.mine.total == self.opponent.total:
            return "tie"
        return "win" if self.mine.total > self.opponent.total else "loss"


def _ocr(image: Image, box: Box) -> list[RawLine]:
    return recognize(image, box, OCR_SCALE)


def my_row(image: Image) -> int | None:
    """自分の行(0=上段、1=下段)。水色のアイコンが片方の行だけにあるときに決まる。"""
    counts = []
    for center in ROW_CENTERS:
        band = image[center - ICON_BAND : center + ICON_BAND, BAR_X[0] : BAR_X[1]]
        hsv = cv2.cvtColor(band, cv2.COLOR_BGR2HSV)
        low = np.array((MINE_HUE[0], MINE_MIN_SAT, MINE_MIN_VAL), dtype=np.uint8)
        high = np.array((MINE_HUE[1], 255, 255), dtype=np.uint8)
        counts.append(int(np.count_nonzero(cv2.inRange(hsv, low, high))))
    mine = int(np.argmax(counts))
    if counts[mine] < MINE_MIN_PIXELS or counts[1 - mine] > counts[mine] * OTHER_MAX_RATIO:
        return None
    return mine


def parse_total(lines: Sequence[RawLine]) -> int | None:
    """行の中で、いちばん右の数字が総得点。演出中の「+13」は読まない。"""
    numbers = [(line, _TOTAL.fullmatch(line.text)) for line in lines]
    found = [(line, match) for line, match in numbers if match is not None]
    if not found:
        return None
    line, match = max(found, key=lambda pair: pair[0].x)
    return int(match.group(1))


def _splits(text: str) -> list[tuple[int, ...]]:
    """数字の列を、点の並びに分ける全ての方法。先頭が 0 の 2 桁以上の点は無い(0 の札が並んだもの)。"""
    if not text:
        return [()]
    found: list[tuple[int, ...]] = []
    for cut in range(1, len(text) + 1):
        head = text[:cut]
        if len(head) > 1 and head[0] == "0":
            continue
        found += [(int(head), *rest) for rest in _splits(text[cut:])]
    return found


def parse_items(lines: Sequence[RawLine], total: int) -> tuple[int, ...] | None:
    """内訳 6 項目。隣り合う札を OCR がまとめて返す(「00」「02」「200」)ので、個数が 6 で合計が総得点になる分け方を探す。

    分け方が 1 通りに決まらないとき、0 の無い数字をまとめた読みのときは None(推測しない)。
    """
    tokens = [line.text for line in sorted(lines, key=lambda line: line.x)]
    if not tokens or not all(token.isdecimal() for token in tokens):
        return None
    # 札がまとまって読まれるのは、0 の札が隣に並ぶとき(実機: 「00」「02」「20」「200」)。0 の無い数字は分けない
    options = [_splits(token) if "0" in token else [(int(token),)] for token in tokens]
    solutions: set[tuple[int, ...]] = set()
    partial: list[tuple[int, ...]] = [()]
    for choices in options:
        partial = [
            done + choice
            for done in partial
            for choice in choices
            if len(done + choice) <= len(ITEMS)
        ]
    for values in partial:
        if len(values) == len(ITEMS) and sum(values) == total:
            solutions.add(values)
    return next(iter(solutions)) if len(solutions) == 1 else None


def _read_row(image: Image, center: int, read: Reader) -> ScoreRow | None:
    x0, x1 = BAR_X
    wide = read(image, (x0, center + TOTAL_BAND[0], x1, center + TOTAL_BAND[1]))
    # 切り出しに内訳の札も入るので、上端が棒の中心より上の文字だけを総得点の候補にする
    total = parse_total([line for line in wide if line.y < center])
    if total is None:
        return None
    detail = read(image, (x0, center + DETAIL_BAND[0], x1, center + DETAIL_BAND[1]))
    return ScoreRow(total, parse_items(detail, total))


def read_final_score(image: Image, read: Reader = _ocr) -> FinalScore | None:
    """終局の画面の得点。呼ぶ側で、演出が終わった終局の画面(下にボタンがある)と確かめること。"""
    mine = my_row(image)
    if mine is None:
        return None
    rows = [_read_row(image, center, read) for center in ROW_CENTERS]
    own, other = rows[mine], rows[1 - mine]
    if own is None or other is None:
        return None
    return FinalScore(own, other)
