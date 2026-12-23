"""撮影と視点の操作。認識器と実行器で共有する。送る入力は、表示ボタンと視点の移動だけ。"""

import time
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from bglm.core.models import Drag, Point
from bglm.core.protocols import GameIo
from bglm.plugins.manhattan.vision import layout
from bglm.plugins.manhattan.vision.screens import Screen, classify
from bglm.plugins.manhattan.vision.view import locate_board

VIEW_RETRIES = 2
SETTLE_SEC = 1.5
BANNER_RETRIES = 5  # 手番の始まりの演出が消えるのを待つ回数(1 回 SETTLE_SEC)


@dataclass(frozen=True)
class View:
    image: NDArray[np.uint8]
    screen: Screen
    shift: tuple[int, int] | None  # 盤の目印が見つからなければ None


def tap(io: GameIo, at: Point) -> None:
    io.perform(Drag(at, at, layout.TAP_MS))


class Camera:
    def __init__(
        self,
        screens: dict[str, NDArray[np.uint8]],
        anchor: NDArray[np.uint8],
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._screens = screens
        self._anchor = anchor
        self.sleep = sleep

    def look(self, io: GameIo) -> View:
        image = io.capture().image
        screen = classify(image, self._screens, self._anchor)
        return View(image, screen, locate_board(image, self._anchor))

    def base(self, io: GameIo) -> View:
        """基準の視点に戻して撮る。戻らなければ、戻らないままの画面を返す。"""
        view = self.look(io)
        for _ in range(BANNER_RETRIES):
            if view.screen is not Screen.TURN_BANNER:
                break
            self.sleep(SETTLE_SEC)
            view = self.look(io)
        for _ in range(VIEW_RETRIES):
            away = view.screen is Screen.BOARD_AWAY or (
                view.screen is Screen.BOARD and view.shift != (0, 0)
            )
            if not away:
                break
            tap(io, layout.VIEW_BUTTON)
            self.sleep(SETTLE_SEC)
            view = self.look(io)
        return view

    def up(self, io: GameIo, steps: int) -> View | None:
        """基準の視点から steps 段上げる。期待の位置にならなければ None。"""
        for _ in range(steps):
            io.perform(Drag(layout.PAN_FROM, layout.PAN_TO, layout.PAN_MS))
            self.sleep(SETTLE_SEC)
        view = self.look(io)
        if view.screen is not Screen.BOARD or view.shift is None:
            return None
        if abs(view.shift[1] - steps * layout.PAN_STEP_SHIFT) > layout.VIEW_TOLERANCE:
            return None
        return view
