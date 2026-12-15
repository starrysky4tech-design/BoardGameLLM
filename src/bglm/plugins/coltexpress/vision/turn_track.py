"""画面下の左側の読み取り: ターンの枠の並びと、その上の「ラウンド N : 計画/実行フェイズ!」。

今のターンの枠だけが大きい。並びの右にはイベントの絵(純黒)が付くことがある。
読めないところは None を返し、近いもので埋めない。
"""

from collections.abc import Callable
from dataclasses import dataclass

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.plugins.coltexpress.logic.data import round_cards
from bglm.plugins.coltexpress.logic.models import Event, Phase, RoundCard, Turn
from bglm.plugins.coltexpress.vision import layout
from bglm.plugins.coltexpress.vision.templates import black_mask, kind_of, load_group, white_mask
from bglm.toolkit.images import Box, crop, gray
from bglm.toolkit.matching import best_match, correlation, find_peaks, match_score

TURN_MIN = 0.8
BOX_SPACING_MIN = 55  # 隣り合う枠の中心の間隔(画素)
BOX_SPACING_MAX = 95
EVENT_MIN = 0.8
ICON_PIXELS_MIN = 300  # 枠の右に黒がこれ以上あれば、イベントの絵がある
BANNER_MIN = 0.7
BANNER_MARGIN = 8
BANNER_PLAIN_MIN = 0.5  # 背景の白が混ざった文字でも、そのままの一致はこれ以上ある
BANNER_SHAPE = 3  # 文字の形の周りとみなす幅(画素)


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
    slots: list[Turn | None] = [boxes[0].turn]
    current = 0
    for before, box in zip(boxes, boxes[1:], strict=False):
        gap = box.center - before.center
        if gap > 2 * BOX_SPACING_MAX:
            return None
        if gap > BOX_SPACING_MAX:
            slots.append(None)  # 絵が描かれていない枠
        if box.large:
            current = len(slots)
        slots.append(box.turn)
    card = _identify(tuple(slots), strip[:, boxes[-1].right + 3 :])
    return None if card is None else TurnTrack(card, current)


def _fits(card: RoundCard, slots: tuple[Turn | None, ...]) -> bool:
    return len(card.turns) == len(slots) and all(
        seen == turn or (seen is None and turn is Turn.TUNNEL)
        for seen, turn in zip(slots, card.turns, strict=True)
    )


def _identify(slots: tuple[Turn | None, ...], right_side: NDArray[np.uint8]) -> RoundCard | None:
    """枠の並びとイベントの絵に合うカード。`slots` の None は、絵が描かれていない枠。

    アプリがトンネルの枠の絵を描かないことがある(実機 20261214)。空白は 1 か所までで、
    イベントの絵でカードが決まるときだけ、トンネルとみなす。
    """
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
    holes = slots.count(None)
    if holes > 1 or (holes and event is None):
        return None
    found = [card for card in round_cards() if _fits(card, slots) and card.event == event]
    return found[0] if len(found) == 1 else None


def _banner_score(mask: NDArray[np.uint8], template: NDArray[np.uint8]) -> float:
    """見出しの文字の一致。背景の白が混ざるときは、文字の形の周りだけで測り直す。

    白一色に近い範囲は、測り直すと高く出るので、そのままの一致が低ければ測り直さない。
    """
    hit = best_match(mask, template)
    if hit.score < BANNER_PLAIN_MIN or hit.score >= BANNER_MIN:
        return hit.score
    height, width = template.shape[:2]
    patch = mask[hit.y : hit.y + height, hit.x : hit.x + width]
    keep = cv2.dilate(template, np.ones((BANNER_SHAPE, BANNER_SHAPE), np.uint8))
    return match_score(np.minimum(patch, keep).astype(np.uint8), template)


def _banner_part(
    image: NDArray[np.uint8],
    box: Box,
    group: str,
    offset: int,
    measure: Callable[[NDArray[np.uint8], NDArray[np.uint8]], float] = match_score,
) -> str | None:
    x0, y0, x1, y1 = layout.shifted(box, offset)
    wide = (x0 - BANNER_MARGIN, y0 - BANNER_MARGIN, x1 + BANNER_MARGIN, y1 + BANNER_MARGIN)
    mask = white_mask(crop(image, wide))
    scores = {name: measure(mask, template) for name, template in load_group(group).items()}
    best = max(scores, key=scores.__getitem__)
    return kind_of(best) if scores[best] >= BANNER_MIN else None


def read_banner(image: NDArray[np.uint8]) -> Banner | None:
    offset = layout.content_offset(image)
    if offset is None:
        return None
    number = _banner_part(image, layout.BANNER_ROUND_BOX, "banner_round", offset)
    phase = _banner_part(
        image, layout.BANNER_PHASE_BOX, "banner_phase", offset, measure=_banner_score
    )
    if phase is None:
        return None
    return Banner(None if number is None else int(number), Phase(phase))
