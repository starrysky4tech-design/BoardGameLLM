"""共通基盤の `Recognizer` の実装。画面 1 枚の読み取り(`recognizer.py`)を、追跡中の状態と照合して返す。

読めないもの・追跡できないものは、既定値で埋めず、止める(UNKNOWN)か待つ(WAITING)。
- 最初の盤面: `scan_board` を指定すると、ラウンド 1 の最初の自分の番で盤を横ドラッグして撮り、作る
  (認識が入力を送るのは、この視点の移動だけ)
- 相手の計画の番: 中身の分からないカードが出たとして進める(`rules.pass_unseen`)
- 現時点で止まる所: 実行フェイズの相手の選択(移動先など)をまたぐ追跡
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, replace

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.core.models import ExecutionResult, Frame, Recognition, UiKind, UiState
from bglm.core.protocols import GameIo
from bglm.plugins.coltexpress.logic.models import ColtMove, ColtState, Phase
from bglm.plugins.coltexpress.logic.rules import ColtRules
from bglm.plugins.coltexpress.vision import board_scan, layout, recognizer
from bglm.plugins.coltexpress.vision.executor import ColtExecutor
from bglm.plugins.coltexpress.vision.recognizer import FrameReading
from bglm.plugins.coltexpress.vision.screens import ScreenKind

FORBIDDEN_SCREENS = {ScreenKind.MENU, ScreenKind.CLASSIC, ScreenKind.CREATE}
STOPPING_SCREENS = {ScreenKind.SELECT, ScreenKind.PAUSE, ScreenKind.ERROR, ScreenKind.UNKNOWN}
OVER_SCREENS = {ScreenKind.WINNER, ScreenKind.RESULT}


@dataclass
class Memo:
    """executor が直前に送った手。認識が、前の状態へ適用して追跡を進めるために使う。"""

    move: ColtMove | None = None


class RecordingExecutor:
    """成功した手を `Memo` に残す。"""

    def __init__(self, inner: ColtExecutor, memo: Memo) -> None:
        self._inner = inner
        self._memo = memo

    def execute(self, io: GameIo, state: ColtState, move: ColtMove) -> ExecutionResult:
        self._memo.move = None
        result = self._inner.execute(io, state, move)
        if result.success:
            self._memo.move = move
        return result


def _result(
    kind: UiKind,
    screen: str,
    state: ColtState | None = None,
    confidence: float = 1.0,
    low: tuple[str, ...] = (),
) -> Recognition[ColtState]:
    return Recognition(UiState(kind, screen), state, confidence, low)


class ColtRecognizer:
    def __init__(
        self,
        rules: ColtRules,
        memo: Memo | None = None,
        initial: ColtState | None = None,
        *,
        scan_board: bool = False,
        me: str = "django",
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._rules = rules
        self._memo = memo or Memo()
        self._initial = initial
        self._scan_board = scan_board
        self._me = me
        self._sleep = sleep

    def observe(self, io: GameIo, previous: ColtState | None) -> Recognition[ColtState]:
        image = io.capture().image
        reading = recognizer.read_frame(image)
        kind = reading.kind
        screen = kind.value
        if kind in FORBIDDEN_SCREENS:
            return _result(UiKind.FORBIDDEN, screen)
        if kind in STOPPING_SCREENS:
            return _result(UiKind.UNKNOWN, screen)
        if kind in OVER_SCREENS:
            over = None if previous is None else replace(previous, phase=Phase.FINISHED)
            return _result(UiKind.GAME_OVER, screen, over)
        base = self._base(previous)
        if base is None:
            return self._first(io, image, reading)
        return self._table(self._catch_up(base, reading), reading)

    def _first(
        self, io: GameIo, image: NDArray[np.uint8], reading: FrameReading
    ) -> Recognition[ColtState]:
        screen = reading.kind.value
        offset = layout.content_offset(image)
        problem: str | None = "initial_board"
        if self._scan_board and reading.kind is ScreenKind.TABLE and offset is not None:
            problem = board_scan.first_turn_problem(reading, self._me)
        if problem is None and offset is not None:
            cars = len(reading.hud.panels) + 1 if reading.hud else 0
            frames = board_scan.scan(io, offset, cars, self._sleep)
            state = board_scan.initial_state(frames, reading, self._me)
            if not isinstance(state, str):
                return _result(UiKind.PLAYABLE, screen, state, reading.confidence)
            problem = state
        return _result(UiKind.UNKNOWN, screen, confidence=0.0, low=(str(problem),))

    def _catch_up(self, base: ColtState, reading: FrameReading) -> ColtState:
        """画面が自分の番なら、追跡の相手の計画の番を進める。自分が引いた後の手札は画面から入れる。"""
        mine = base.players[base.me]
        panels = () if reading.hud is None else reading.hud.panels
        if not any(p.active and p.character == mine.character.value for p in panels):
            return base
        for _ in range(len(base.players) * 2):
            if base.phase is not Phase.PLANNING or _actor(base) in (None, base.me):
                break
            base = self._rules.pass_unseen(base)
        mine = base.players[base.me]
        if base.phase is Phase.PLANNING and mine.hand is None and reading.hand:
            hand = tuple(s.card for s in reading.hand for _ in range(s.count))
            if len(hand) == mine.hand_count:
                base = base.with_player(base.me, replace(mine, hand=hand))
        return base

    def debug_overlay(self, frame: Frame, result: Recognition[ColtState]) -> NDArray[np.uint8]:
        image = frame.image.copy()
        cv2.putText(image, result.ui.screen, (20, 40), 0, 1.0, (0, 255, 255), 2)
        for row, name in enumerate(result.low_confidence[:6]):
            cv2.putText(image, name[:60], (20, 80 + 36 * row), 0, 0.8, (0, 0, 255), 2)
        return image

    def _base(self, previous: ColtState | None) -> ColtState | None:
        """前の状態に、直前に送った手を適用したもの。前の状態が無ければ与えられた初期の盤面。"""
        if previous is None:
            return self._initial
        move, self._memo.move = self._memo.move, None
        return previous if move is None else self._rules.apply(previous, move)

    def _table(self, base: ColtState, reading: FrameReading) -> Recognition[ColtState]:
        screen = reading.kind.value
        if reading.kind in (ScreenKind.CARD_PLANNING, ScreenKind.CARD_EXECUTION):
            if base.notice:
                return _result(UiKind.PLAYABLE, screen, base, reading.confidence)
            return _result(UiKind.UNKNOWN, screen, confidence=0.0, low=("round_card",))
        problems = recognizer.check(base, reading)
        if problems:
            return _result(UiKind.UNKNOWN, screen, confidence=0.0, low=tuple(problems))
        actor = _actor(base)
        if actor is None:
            return _result(UiKind.UNKNOWN, screen, confidence=0.0, low=("deal_not_tracked",))
        if actor != base.me:
            return self._opponent(base, reading)
        return _result(UiKind.PLAYABLE, screen, base, reading.confidence)

    def _opponent(self, base: ColtState, reading: FrameReading) -> Recognition[ColtState]:
        """追跡では相手の番。画面でも相手の番なら待つ。自分の番に戻っていれば、追跡できないので止める。"""
        screen = reading.kind.value
        panels = () if reading.hud is None else reading.hud.panels
        mine = base.players[base.me].character.value
        if any(p.active and p.character == mine for p in panels):
            return _result(UiKind.UNKNOWN, screen, confidence=0.0, low=("opponent_not_tracked",))
        return _result(UiKind.WAITING, screen)


def _actor(state: ColtState) -> int | None:
    try:
        return state.actor()
    except ValueError:
        return None
