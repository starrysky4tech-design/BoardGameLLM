"""画面の認識。King 側の対局だけに対応する。

認識が送る入力は、斜めの視点を真上へ戻す1回だけ。読めない・食い違う場合は、値を推測せず、
待つ(演出の途中かもしれない)か、止める。
"""

import time
from collections.abc import Callable
from dataclasses import replace

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.core.models import Frame, Point, Recognition, Tap, UiKind, UiState
from bglm.core.protocols import GameIo
from bglm.plugins.kna.logic import tracking
from bglm.plugins.kna.logic.models import FinishTurn, Kind, KnaState, Side
from bglm.plugins.kna.logic.rules import KnaRules, draw
from bglm.plugins.kna.vision import layout, screens
from bglm.plugins.kna.vision.memo import Memo
from bglm.plugins.kna.vision.reading import BoardReading, first_state, matches, read_board
from bglm.plugins.kna.vision.screens import Screen

SETTLE_SEC = 0.7  # 2回目の取得までの間。動いている駒を読まないため

STOPPING = {
    Screen.GOOD_GAME: UiKind.FORBIDDEN,
    Screen.OPTIONS: UiKind.FORBIDDEN,
    Screen.TITLE: UiKind.UNKNOWN,
    Screen.SETUP: UiKind.UNKNOWN,
    Screen.END_TURN: UiKind.UNKNOWN,  # 直前の行動で AP を使い切った場合は、別に扱う
    Screen.UNKNOWN: UiKind.UNKNOWN,
}


def _result(
    kind: UiKind,
    screen: str,
    state: KnaState | None = None,
    confidence: float = 1.0,
    low: tuple[str, ...] = (),
) -> Recognition[KnaState]:
    return Recognition(UiState(kind, screen), state, confidence, low)


class KnaRecognizer:
    def __init__(
        self,
        rules: KnaRules,
        memo: Memo | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._rules = rules
        self._memo = memo or Memo()
        self._board = rules.board
        self._sleep = sleep
        self._saw_opponent = False  # 前の局面の後に、相手の手番(または開始の帯)を見た
        self._turned = False  # 視点を戻す入力を送った

    def observe(self, io: GameIo, previous: KnaState | None) -> Recognition[KnaState]:
        image, dx = layout.normalize(io.capture().image)
        screen = screens.classify(image)
        if screen is Screen.OBLIQUE and not self._turned:
            self._turned = True
            x, y = layout.EYE_BUTTON
            io.perform(Tap(Point(x + dx, y)))
            self._sleep(SETTLE_SEC)
            image = layout.normalize(io.capture().image)[0]
            screen = screens.classify(image)
        if screen is not Screen.OBLIQUE:
            self._turned = False

        if screen is Screen.OPPONENT:
            self._saw_opponent = True
            return _result(UiKind.WAITING, screen.value)
        if screen is Screen.BANNER:  # 「KING'S TURN」。前の局面があれば、相手の手番が終わった合図
            self._saw_opponent = self._saw_opponent or previous is not None
            return _result(UiKind.WAITING, screen.value)
        if screen is Screen.ANIMATING:
            return _result(UiKind.WAITING, screen.value)
        if screen is Screen.LOST:
            lost = None if previous is None else replace(previous, expired=True)
            return _result(UiKind.GAME_OVER, screen.value, lost)
        if screen is Screen.END_TURN and previous is not None and self._memo.exhausted:
            state, self._memo.exhausted = self._memo.exhausted, None
            return _result(UiKind.PLAYABLE, screen.value, state)
        if screen is Screen.WON:  # 理由は問わず outcome を win にするための印(escaped)
            won = None if previous is None else replace(previous, escaped=True)
            return _result(UiKind.GAME_OVER, screen.value, won)
        if screen is not Screen.BOARD:
            return _result(STOPPING.get(screen, UiKind.UNKNOWN), screen.value)
        if screens.has_action_buttons(image):
            return _result(UiKind.WAITING, "buttons")

        reading = read_board(image, self._board)
        self._sleep(SETTLE_SEC)
        again = layout.normalize(io.capture().image)[0]
        if read_board(again, self._board).signature != reading.signature:
            return _result(UiKind.WAITING, "moving")
        if problem := reading.problem():
            return _result(UiKind.UNKNOWN, screen.value, confidence=0.0, low=(problem,))
        if previous is None:
            return self._first(reading)
        return self._follow(previous, reading)

    def _first(self, reading: BoardReading) -> Recognition[KnaState]:
        self._saw_opponent = False  # 前の局面が無ければ、追跡の対象も無い
        state = first_state(reading, self._board)
        if state is None:
            return _result(UiKind.UNKNOWN, Screen.BOARD.value, confidence=0.0, low=("hud",))
        return self._playable(state, reading)

    def _follow(self, previous: KnaState, reading: BoardReading) -> Recognition[KnaState]:
        read_round = reading.hud.round_no
        # ラウンドの数は11以降の見本が無いので、相手の手番の画面を見たことも合図にする
        if self._saw_opponent or (read_round is not None and read_round > previous.round_no):
            return self._new_round(previous, reading)
        candidates = [previous] + [
            self._rules.apply(previous, move)
            for move in self._rules.legal_moves(previous)
            if not isinstance(move, FinishTurn)
        ]
        for state in candidates:
            if state.king is not None and matches(state, reading):
                return self._playable(state, reading)
        return _result(UiKind.WAITING, "mismatch")

    def _new_round(self, previous: KnaState, reading: BoardReading) -> Recognition[KnaState]:
        if previous.side is not Side.KING or previous.card is None:
            raise ValueError("前の局面が King の手番ではない")
        before = self._rules.apply(previous, FinishTurn())
        found = tracking.track(before, reading.observation(), self._board)
        if found.state is None:
            return _result(UiKind.UNKNOWN, Screen.BOARD.value, confidence=0.0, low=(found.reason,))
        ended = self._rules.apply(found.state, FinishTurn())
        card = reading.hud.card()
        if card is None or ended.card is not None or ended.expired:
            return _result(UiKind.UNKNOWN, Screen.BOARD.value, confidence=0.0, low=("round",))
        self._saw_opponent = False
        return self._playable(draw(ended, card), reading)

    def _playable(self, state: KnaState, reading: BoardReading) -> Recognition[KnaState]:
        """信頼度は、割り当てた市民の似かたの最小値。"""
        scores = {
            f"citizen[{p.cell.col},{p.cell.row}]": reading.pieces.scores[p.cell][p.id]
            for p in state.pieces
            if p.kind is Kind.CITIZEN and not p.revealed
        }
        lowest = min(scores.values(), default=1.0)
        low = tuple(name for name, value in scores.items() if value == lowest and value < 0.5)
        return _result(UiKind.PLAYABLE, Screen.BOARD.value, state, min(1.0, lowest), low)

    def debug_overlay(self, frame: Frame, result: Recognition[KnaState]) -> NDArray[np.uint8]:
        image = frame.image.copy()
        dx = layout.shift(frame.image)
        state = result.state
        for piece in state.pieces if state is not None else ():
            x, y = layout.cell_center(self._board, piece.cell)
            cv2.putText(image, str(piece.id), (x + dx - 10, y), 0, 0.8, (0, 0, 0), 4)
            cv2.putText(image, str(piece.id), (x + dx - 10, y), 0, 0.8, (255, 255, 255), 2)
        cv2.putText(image, result.ui.screen, (20, 40), 0, 1.0, (0, 255, 255), 2)
        return np.asarray(image, dtype=np.uint8)
