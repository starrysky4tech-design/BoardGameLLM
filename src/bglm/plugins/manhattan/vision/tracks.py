"""目盛り(飛行機、燃料、諜報)を読む。

実画面で確かめた値は、飛行機の 1 と、燃料・諜報の 0 だけ。ほかの値の位置は目盛りの絵から
計算している。目の位置から外れた駒は、読まない(None)。
"""

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.plugins.manhattan.logic.board import MAX_AIRCRAFT
from bglm.plugins.manhattan.vision import layout
from bglm.plugins.manhattan.vision.card_reading import Templates
from bglm.plugins.manhattan.vision.workers_reading import HUES, Token
from bglm.toolkit.matching import best_match

# 盤に文字が重なると 0.79 まで下がる。駒の無い所や別の駒は 0.45 以下(実画面)
MARKER_THRESHOLD = 0.7
OFF_STEP_LIMIT = 0.3  # 目の位置からのずれの上限(目の間隔に対する割合)
# 駒の色の条件。黒い線や暗い地は、色相がばらつくので明るさで除く
DISC_SATURATION = 110
DISC_VALUE = 100
DISC_MIN_AREA = 120  # 同じ値で重なって、端だけ見える駒も 120 画素以上ある
DISC_ROW_PIXELS = 4  # 駒の行とみなす画素数
DISC_ROW_GAP = 2  # 同じ駒とみなす行の切れ目


def _step(position: float, maximum: int) -> int | None:
    value = round(position)
    if not 0 <= value <= maximum or abs(position - value) > OFF_STEP_LIMIT:
        return None
    return value


def _longest_run(rows: NDArray[np.intp]) -> tuple[int, int]:
    """切れ目で分けた行のかたまりのうち、いちばん長いもの(先頭, 末尾)。"""
    runs = np.split(rows, np.flatnonzero(np.diff(rows) > DISC_ROW_GAP) + 1)
    longest = max(runs, key=len)
    return int(longest[0]), int(longest[-1])


def read_aircraft(
    image: NDArray[np.uint8],
    token: Token,
    shift: tuple[int, int],
    markers: Templates,
) -> tuple[int | None, int | None]:
    """(戦闘機の数, 爆撃機の数)。token は盤の持ち主の色(自分は青)。"""
    zero, fighter_y, bomber_y = (
        layout.OWN_AIRCRAFT if token is Token.BLUE else layout.OPPONENT_AIRCRAFT
    )
    w, h = layout.MARKER_SIZE

    def read(kind: str, row: int) -> int | None:
        template = markers[f"{token.value}_{kind}"]
        left = round(zero + shift[0]) - w // 2 - 4
        right = round(zero + shift[0] + MAX_AIRCRAFT * layout.AIRCRAFT_STEP) + w // 2 + 4
        top = row + shift[1] - h // 2 - 4
        if left < 0 or top < 0 or top + h + 8 > image.shape[0]:
            return None
        match = best_match(image[top : top + h + 8, left:right], template)
        if match.score < MARKER_THRESHOLD:
            return None
        center = left + match.x + w / 2
        return _step((center - zero - shift[0]) / layout.AIRCRAFT_STEP, MAX_AIRCRAFT)

    return read("fighter", fighter_y), read("bomber", bomber_y)


def read_disc_track(
    image: NDArray[np.uint8],
    track: tuple[tuple[int, int, int, int], int, float, int],
    shift: tuple[int, int],
) -> dict[Token, int | None]:
    """目盛りの上の丸い駒の値(色ごと)。track は `layout.URANIUM_TRACK` など。"""
    (x0, y0, x1, y1), zero, step, maximum = track
    dx, dy = shift
    if x0 + dx < 0 or y0 + dy < 0 or y1 + dy > image.shape[0] or x1 + dx > image.shape[1]:
        return dict.fromkeys(HUES)
    hsv = cv2.cvtColor(image[y0 + dy : y1 + dy, x0 + dx : x1 + dx], cv2.COLOR_BGR2HSV)
    values: dict[Token, int | None] = {}
    for token, (lo, hi) in HUES.items():
        mask = (
            (hsv[..., 0] >= lo)
            & (hsv[..., 0] <= hi)
            & (hsv[..., 1] > DISC_SATURATION)
            & (hsv[..., 2] > DISC_VALUE)
        )
        rows = np.flatnonzero(mask.sum(axis=1) >= DISC_ROW_PIXELS)
        if int(mask.sum()) < DISC_MIN_AREA or rows.size == 0:
            values[token] = None
            continue
        first, last = _longest_run(rows)
        center = y0 + (first + last) / 2
        values[token] = _step((zero - center) / step, maximum)
    return values
