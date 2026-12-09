"""共通基盤の `Recognizer` の実装。画面 1 枚の読み取り(`recognizer.py`)を、追跡中の状態と照合して返す。

読めないもの・追跡できないものは、既定値で埋めず、止める(UNKNOWN)か待つ(WAITING)。現時点で止まる所:
- 最初の盤面: 床の略奪品と客車の並びは画面から読めない(`train_view` / `tokens` は保留)。`initial` が必要
- 相手の手番をまたぐ追跡: 相手の選択(移動先など)の効果は画面から読めない。自分の手番に戻ったことを
  画面で見ても、追跡の盤面を進められないので止める
"""

from dataclasses import dataclass, replace

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.core.models import ExecutionResult, Frame, Recognition, UiKind, UiState
from bglm.core.protocols import GameIo
from bglm.plugins.coltexpress.logic.models import ColtMove, ColtState, Phase
from bglm.plugins.coltexpress.logic.rules import ColtRules
from bglm.plugins.coltexpress.vision import recognizer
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
    ) -> None:
        self._rules = rules
        self._memo = memo or Memo()
        self._initial = initial

    def observe(self, io: GameIo, previous: ColtState | None) -> Recognition[ColtState]:
        reading = recognizer.read_frame(io.capture().image)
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
            return _result(UiKind.UNKNOWN, screen, confidence=0.0, low=("initial_board",))
        return self._table(base, reading)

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
