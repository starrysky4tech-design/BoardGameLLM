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

from bglm.core.models import Drag, Frame, Point, Tap
from bglm.core.protocols import GameIo
from bglm.plugins.maquis.logic.patrol import PatrolCard
from bglm.plugins.maquis.vision import layout
from bglm.plugins.maquis.vision.cards import (
    deck_visible_cards,
    read_discard_top,
    visible_cards,
)
from bglm.plugins.maquis.vision.screens import ScreenKind, classify_screen
from bglm.toolkit.waiting import poll

OPEN_TRIES = 4
CLOSE_TRIES = 4
WAIT_SEC = 0.7
SCROLL_WAIT_SEC = 1.0  # スクロールの慣性が止まるまでの待ち
MAX_SWIPES_PER_CARD = 4  # 1枚読むのに、スワイプを何回まで許すか
STALL_LIMIT = 5  # 新しいカードが見つからないスワイプが続いたら、端とみなす(端では何も見えないので、待つ回数を増やしても誤読しない)
MAX_REWINDS = 14  # 先頭へ戻すスワイプの上限
OPEN_SETTLE_SEC = 1.5  # 画面を閉じた後、描画が収まるまでの待ち(山札を開く前)
MAX_DECK_SWIPES = 30
DECK_READ_TRIES = (
    3  # 山札の読み取りを繰り返す上限(2回続けて一致したものを採る)  # 山札を読むスワイプの上限
)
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
        frame, opened = self._open(io)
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

    def read_discards_stable(self, io: GameIo, count: int) -> DiscardsRead:
        """捨札を、先頭へ戻し直して読むのを2回続けて繰り返し、同じ一覧になったものだけ採る。
        戻しが足りず途中から読んだ回は、一覧が変わるので採らない。最大 DECK_READ_TRIES 回。"""
        last: DiscardsRead | None = None
        for _ in range(DECK_READ_TRIES):
            current = self.read_discards(io, count)
            if current.problem not in (None, "too_few_cards"):
                return current
            if last is not None and last.cards == current.cards:
                return current
            last = current
        return DiscardsRead((), 0.0, problem="discards_unstable")

    def read_discards(self, io: GameIo, count: int) -> DiscardsRead:
        """捨札の先頭から `count` 枚を、新しい順に読む(山札の画面を開き、左へスクロールしながら読み、閉じる)。

        まとめて出た巡回で、何枚も引かれたときに使う。足りない(切り直しで捨札が少ない)、スクロールが
        進まない(同じカードを2回読んだ)、読めないときは、理由を返す(呼び出し側が止まる)。
        """
        if count < 1:
            raise ValueError(f"count は1以上: {count}")
        frame, opened = self._open(io)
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
        """捨札のスクロールを先頭へ戻す。画面を閉じても位置が残る(実機で確認)。右へ速くスワイプを固定回数
        繰り返す(端で止まるので、回数は多めでよい)。画面の差で止めると、背景が同じクリーム色のため、動いて
        いても早く止まってしまう(実機で、戻りきらず2枚しか読めなかった、2026-11-16)。"""
        start, end, ms = layout.DISCARD_REWIND
        for _ in range(MAX_REWINDS):
            io.perform(Drag(Point(*start), Point(*end), ms))
            self._sleep(SCROLL_WAIT_SEC)

    def read_deck_pile(self, io: GameIo) -> DiscardsRead:
        """山札の残りを読む。1回の読み取りが揺れる(実機: 3・1・1 枚)ので、2回続けて同じ結果になったものだけ採る。
        最大 DECK_READ_TRIES 回まで読み直す。一致しなければ `deck_unstable` で止める(推測で採らない)。"""
        last: DiscardsRead | None = None
        for _ in range(DECK_READ_TRIES):
            current = self._read_deck_once(io)
            if current.problem is not None:
                return current
            if last is not None and last.cards == current.cards:
                return current
            last = current
        return DiscardsRead((), 0.0, problem="deck_unstable")

    def _read_deck_once(self, io: GameIo) -> DiscardsRead:
        """山札の残り(左のパネル)を、左から順に全部読む(閲覧のみ)。画面を閉じても位置が残るので、まず左へ戻してから読む。"""
        frame, opened = self._open(io)
        if not opened:
            return DiscardsRead((), 0.0, problem="deck_not_open")
        self._sleep(OPEN_SETTLE_SEC)  # 開いた直後は描画が落ち着かないので、待ってから先頭を確かめる
        if not self._rewind_deck(io):
            self._close_deck(
                io
            )  # 先頭が確かめられないときも、画面を閉じてから返す(開いたままにしない)
            return DiscardsRead((), 0.0, problem="deck_not_at_start")
        cards: list[PatrolCard] = []
        confidence = 1.0
        problem: str | None = None
        previous = io.capture().image
        stalled = 0
        for _ in range(MAX_DECK_SWIPES):
            image = io.capture().image
            added = 0
            for card, score in deck_visible_cards(image):
                if card not in cards:
                    cards.append(card)
                    confidence = min(confidence, score)
                    added += 1
            diff = float(np.mean(np.abs(image.astype(int) - previous.astype(int))))
            previous = image
            stalled = stalled + 1 if (added == 0 and diff < SAME_SCREEN_DIFF) else 0
            if stalled >= STALL_LIMIT:
                break  # 端に着いた(新しいカードも動きも無い)
            io.perform(
                Drag(Point(*layout.DECK_STEP[0]), Point(*layout.DECK_STEP[1]), layout.DECK_STEP[2])
            )
            self._sleep(SCROLL_WAIT_SEC)
        else:
            problem = "too_many_swipes"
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

    def _open(self, io: GameIo) -> tuple[Frame, bool]:
        """山札の画面を開く。直前に画面を閉じた描画の途中でタップされると開かないことがあるので、待ってから
        タップし、開かなければもう一度だけ試す(実機で、続けて読むときに一度だけ失敗した)。"""
        frame: Frame = io.capture()
        for attempt in range(2):
            self._sleep(OPEN_SETTLE_SEC if attempt == 0 else 0.0)
            io.perform(Tap(Point(*layout.DECK_BUTTON)))
            frame, opened = poll(
                io.capture,
                lambda f: classify_screen(f.image) is ScreenKind.DECK,
                tries=OPEN_TRIES,
                wait_sec=WAIT_SEC,
                sleep=self._sleep,
                wait_first=True,
            )
            if opened:
                return frame, True
        return frame, False

    def _close_deck(self, io: GameIo) -> None:
        io.perform(Tap(Point(*layout.DECK_BACK)))
        self._sleep(WAIT_SEC)

    def _rewind_deck(self, io: GameIo) -> bool:
        """山札のパネルを左端へ戻す。右へ強くスワイプし、続けて1回動かしても画面が変わらなければ端(先頭)とみなす。

        枠の位置による判定は使わない: 途中の位置でも、切れたカードの枠が基準の位置に見えるため(実機で誤判定した)。
        """
        start, end, ms = layout.DECK_REWIND
        previous = io.capture().image
        for _ in range(MAX_REWINDS):
            io.perform(Drag(Point(*start), Point(*end), ms))
            self._sleep(SCROLL_WAIT_SEC)
            current = io.capture().image
            if (
                float(np.mean(np.abs(current.astype(int) - previous.astype(int))))
                < SAME_SCREEN_DIFF
            ):
                return True
            previous = current
        return False
