"""画面下の左側の読み取り: ターンの枠の並びと、その上の「ラウンド N : 計画/実行フェイズ!」。

今のターンの枠だけが大きい。並びの右にはイベントの絵(純黒)が付くことがある。
読めないところは None を返し、近いもので埋めない。
"""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from bglm.plugins.coltexpress.logic.data import round_cards
from bglm.plugins.coltexpress.logic.models import Event, Phase, RoundCard, Turn
from bglm.plugins.coltexpress.vision import layout
from bglm.plugins.coltexpress.vision.templates import black_mask, kind_of, load_group, white_mask
from bglm.toolkit.images import Box, crop, gray
from bglm.toolkit.matching import correlation, find_peaks, match_score

TURN_MIN = 0.8
BOX_SPACING_MIN = 55  # 隣り合う枠の中心の間隔(画素)
BOX_SPACING_MAX = 95
EVENT_MIN = 0.8
ICON_PIXELS_MIN = 300  # 枠の右に黒がこれ以上あれば、イベントの絵がある
BANNER_MIN = 0.7
BANNER_MARGIN = 8


@dataclass(frozen=True)
class TurnTrack:
    card: RoundCard
    current: int  # 今のターンの番号(0 始まり)。実行フェイズでは解決中のターン


@dataclass(frozen=True)
class Banner:
    round_number: int | None  # 1〜5。略奪品の数字が重なって読めないときは None
    phase: Phase  # PLANNING か EXECUTION


@dataclass(frozen=True)
class _Box:
    turn: Turn
    large: bool
    score: float
    center: int
    right: int


def _find_boxes(region: NDArray[np.uint8]) -> list[_Box]:
    candidates: list[_Box] = []
    for name, template in load_group("turns").items():
        height, width = template.shape
        for peak in find_peaks(correlation(region, template), TURN_MIN, width // 2, height):
            candidates.append(
                _Box(
                    turn=Turn(kind_of(name)),
                    large=name.endswith("large"),
                    score=peak.score,
                    center=peak.x + width // 2,
                    right=peak.x + width,
                )
            )
    kept: list[_Box] = []
    for box in sorted(candidates, key=lambda b: b.score, reverse=True):
        if all(abs(box.center - other.center) >= BOX_SPACING_MIN for other in kept):
            kept.append(box)
    return sorted(kept, key=lambda b: b.center)


def read_turn_track(image: NDArray[np.uint8]) -> TurnTrack | None:
    """枠の並びとイベントの絵に一致するラウンドカードが、1 枚に定まらなければ None。

    手札を拡大すると並びの一部が隠れる。切れた並びを返さないために、カードまで定まることを条件にする。
    """
    offset = layout.content_offset(image)
    if offset is None:
        return None
    strip = crop(image, layout.shifted(layout.TURN_TRACK_BOX, offset))
    boxes = _find_boxes(gray(strip))
    large = [index for index, box in enumerate(boxes) if box.large]
    if len(large) != 1:
        return None
    gaps = [b.center - a.center for a, b in zip(boxes, boxes[1:], strict=False)]
    if any(gap > BOX_SPACING_MAX for gap in gaps):
        return None
    card = _identify(tuple(box.turn for box in boxes), strip[:, boxes[-1].right + 3 :])
    return None if card is None else TurnTrack(card, large[0])


def _identify(turns: tuple[Turn, ...], right_side: NDArray[np.uint8]) -> RoundCard | None:
    mask = black_mask(right_side)
    event: Event | None = None
    if np.count_nonzero(mask) >= ICON_PIXELS_MIN:
        scores = {
            kind_of(name): match_score(mask, template)
            for name, template in load_group("events").items()
        }
        best = max(scores, key=scores.__getitem__)
        if scores[best] < EVENT_MIN:
            return None  # 知らない絵
        event = Event(best)
    found = [card for card in round_cards() if card.turns == turns and card.event == event]
    return found[0] if len(found) == 1 else None


def _banner_part(image: NDArray[np.uint8], box: Box, group: str, offset: int) -> str | None:
    x0, y0, x1, y1 = layout.shifted(box, offset)
    wide = (x0 - BANNER_MARGIN, y0 - BANNER_MARGIN, x1 + BANNER_MARGIN, y1 + BANNER_MARGIN)
    mask = white_mask(crop(image, wide))
    scores = {name: match_score(mask, template) for name, template in load_group(group).items()}
    best = max(scores, key=scores.__getitem__)
    return kind_of(best) if scores[best] >= BANNER_MIN else None


def read_banner(image: NDArray[np.uint8]) -> Banner | None:
    offset = layout.content_offset(image)
    if offset is None:
        return None
    number = _banner_part(image, layout.BANNER_ROUND_BOX, "banner_round", offset)
    phase = _banner_part(image, layout.BANNER_PHASE_BOX, "banner_phase", offset)
    if phase is None:
        return None
    return Banner(None if number is None else int(number), Phase(phase))
