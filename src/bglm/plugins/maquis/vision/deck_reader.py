"""山札の画面を開いて、捨札の先頭(最も新しく引かれた)カードを読み、閉じる。

巡回は配置のたびに出るが、どのカードが引かれたかは盤だけでは決まらない(複数のカードが同じ地点に出うる)。
そこで、巡回が増えたときに、山札ボタンで画面を開いて捨札の先頭を読む(実機: 捨札は新しい順に左から並ぶ)。
画面を開く・閉じるは入力を送るので、盤を確認できた後にだけ呼ぶ。開けなかった・閉じられなかったときは、
それ以上入力を送らず、理由を返す(呼び出し側が止まる)。
"""

import time
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from bglm.core.models import Drag, Point, Tap
from bglm.core.protocols import GameIo
from bglm.plugins.maquis.logic.patrol import PatrolCard
from bglm.plugins.maquis.vision import layout
from bglm.plugins.maquis.vision.cards import read_discard_top, visible_cards
from bglm.plugins.maquis.vision.screens import ScreenKind, classify_screen
from bglm.toolkit.waiting import poll

OPEN_TRIES = 4
CLOSE_TRIES = 4
WAIT_SEC = 0.7
SCROLL_WAIT_SEC = 1.0  # スクロールの慣性が止まるまでの待ち
MAX_SWIPES_PER_CARD = 4  # 1枚読むのに、スワイプを何回まで許すか
STALL_LIMIT = 3  # 新しいカードが見つからないスワイプが続いたら、端とみなす
MAX_REWINDS = 8  # 先頭へ戻すスワイプの上限
SAME_SCREEN_DIFF = 0.5  # 画面が変わらない(スクロールの端に着いた)とみなす、画素の平均の差


@dataclass(frozen=True)
class DiscardRead:
    card: PatrolCard | None  # 先頭のカード。読めなければ、または捨札が空なら None
    confidence: float
    empty: bool = False  # 捨札にカードが無い
    problem: str | None = None  # deck_not_open / deck_not_closed / unreadable_card


@dataclass(frozen=True)
class DiscardsRead:
    cards: tuple[PatrolCard, ...]  # 新しい順(先頭が最後に引かれたカード)
    confidence: float
    problem: str | None = (
        None  # deck_not_open / deck_not_closed / unreadable_card / too_few_cards / scroll_end
    )


class DeckReader:
    def __init__(self, sleep: Callable[[float], None] = time.sleep) -> None:
        self._sleep = sleep

    def read_discard_top(self, io: GameIo) -> DiscardRead:
        io.perform(Tap(Point(*layout.DECK_BUTTON)))
        frame, opened = poll(
            io.capture,
            lambda f: classify_screen(f.image) is ScreenKind.DECK,
            tries=OPEN_TRIES,
            wait_sec=WAIT_SEC,
            sleep=self._sleep,
            wait_first=True,
        )
        if not opened:
            return DiscardRead(None, 0.0, problem="deck_not_open")
        card, confidence, present = read_discard_top(frame.image)
        io.perform(Tap(Point(*layout.DECK_BACK)))
        _, closed = poll(
            io.capture,
            lambda f: classify_screen(f.image) is ScreenKind.BOARD,
            tries=CLOSE_TRIES,
            wait_sec=WAIT_SEC,
            sleep=self._sleep,
            wait_first=True,
        )
        if not closed:
            return DiscardRead(None, confidence, problem="deck_not_closed")
        if not present:
            return DiscardRead(None, confidence, empty=True)
        if card is None:
            return DiscardRead(None, confidence, problem="unreadable_card")
        return DiscardRead(card, confidence)

    def read_discards(self, io: GameIo, count: int) -> DiscardsRead:
        """捨札の先頭から `count` 枚を、新しい順に読む(山札の画面を開き、左へスクロールしながら読み、閉じる)。

        まとめて出た巡回で、何枚も引かれたときに使う。足りない(切り直しで捨札が少ない)、スクロールが
        進まない(同じカードを2回読んだ)、読めないときは、理由を返す(呼び出し側が止まる)。
        """
        if count < 1:
            raise ValueError(f"count は1以上: {count}")
        io.perform(Tap(Point(*layout.DECK_BUTTON)))
        frame, opened = poll(
            io.capture,
            lambda f: classify_screen(f.image) is ScreenKind.DECK,
            tries=OPEN_TRIES,
            wait_sec=WAIT_SEC,
            sleep=self._sleep,
            wait_first=True,
        )
        if not opened:
            return DiscardsRead((), 0.0, problem="deck_not_open")
        self._scroll_to_start(io)  # 前に開いたときの位置が残っているので、先頭へ戻す
        cards: list[PatrolCard] = []
        confidence = 1.0
        problem: str | None = None
        stalled = 0
        for _ in range(count * MAX_SWIPES_PER_CARD + 2):
            frame = io.capture()
            added = 0
            for card, score in visible_cards(frame.image):
                if card not in cards and len(cards) < count:
                    cards.append(card)
                    confidence = min(confidence, score)
                    added += 1
            if len(cards) >= count:
                break
            stalled = 0 if added else stalled + 1
            if stalled >= STALL_LIMIT:
                problem = "too_few_cards"  # スクロールが端に着いた、または読めないカードがある
                break
            io.perform(
                Drag(
                    Point(*layout.DISCARD_STEP[0]),
                    Point(*layout.DISCARD_STEP[1]),
                    layout.DISCARD_STEP[2],
                )
            )
            self._sleep(SCROLL_WAIT_SEC)
        else:
            problem = "too_few_cards"
        self._scroll_to_start(io)
        io.perform(Tap(Point(*layout.DECK_BACK)))
        _, closed = poll(
            io.capture,
            lambda f: classify_screen(f.image) is ScreenKind.BOARD,
            tries=CLOSE_TRIES,
            wait_sec=WAIT_SEC,
            sleep=self._sleep,
            wait_first=True,
        )
        if not closed:
            return DiscardsRead(tuple(cards), confidence, problem="deck_not_closed")
        return DiscardsRead(tuple(cards), confidence, problem)

    def _scroll_to_start(self, io: GameIo) -> None:
        """捨札のスクロールを先頭へ戻す。画面を閉じても位置が残る(実機で確認)。右へ速くスワイプし、
        画面が変わらなくなったら止める(慣性で大きく動くので、数回で端に着く)。"""
        start, end, ms = layout.DISCARD_REWIND
        previous = io.capture().image
        for _ in range(MAX_REWINDS):
            io.perform(Drag(Point(*start), Point(*end), ms))
            self._sleep(SCROLL_WAIT_SEC)
            current = io.capture().image
            diff = float(np.mean(np.abs(current.astype(int) - previous.astype(int))))
            if diff < SAME_SCREEN_DIFF:
                return
            previous = current
