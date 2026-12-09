"""手をタップに変えて実行する(King 側)。

操作は「駒を選ぶ → (移動なら行き先を押す)→ 行動のボタン → 同じ場所のチェック」(RESULT.md §2b)。
各段で画面に想定したものが無ければ、それ以上タップせずに失敗を返す。行動の後は、盤が予測と
一致することを確かめ、選択を解除する(選択が残ると、ボタンが駒を隠して盤を読めない)。
"""

import time
from collections.abc import Callable

import numpy as np
from numpy.typing import NDArray

from bglm.core.models import ExecutionResult, InputAction, Point, Tap
from bglm.core.protocols import GameIo
from bglm.plugins.kna.logic.models import (
    Capture,
    Cell,
    FinishTurn,
    Kill,
    Kind,
    KnaMove,
    KnaState,
    Step,
)
from bglm.plugins.kna.logic.rules import KnaRules
from bglm.plugins.kna.vision import buttons, layout, screens
from bglm.plugins.kna.vision.memo import Memo
from bglm.plugins.kna.vision.reading import matches, read_board
from bglm.plugins.kna.vision.screens import Screen

TAP_WAIT_SEC = 1.2  # タップの後、画面が落ち着くまで
RESULT_TRIES = 8  # 駒の移動の演出を待つ回数
FINISH_BUTTON = (2000, 982)
CONFIRM_BUTTON = (2095, 960)  # 「END TURN?」のチェック
PARK_TRIES = 4
SELECTION_LOOKS = 8  # タップした駒の選択が画面に出るのを待つ回数
IDLE_LOOKS = 2  # 「何も選ばれていない」と判断するまでに見る回数
LOOSE_THRESHOLD = (
    0.7  # 対象のマスの近くに限るので、通常(0.8)より緩くてよい。手かせが0.75だった例がある
)
BUTTON_REACH = (60, -200, 40)  # 対象のマスに対するボタンの位置: 横の幅、上端、下端
BUTTON_COVER = 55  # タップする点がボタンの中心からこの距離以内なら、ボタンを押してしまう
CHECK_REACH = 40
# マスの中で、ボタンに隠れていない点を選ぶ順
NEIGHBORS = ((0, 1), (0, -1), (1, 0), (-1, 0))
CELL_OFFSETS = ((0, 0), (0, 28), (-28, 0), (28, 0), (0, -28))
MOVE_ICONS = ("icon_move", "icon_climb")  # 同じ高さの移動は足跡、屋根の登り降りは別の絵

Image = NDArray[np.uint8]


class _StopError(Exception):
    """想定と違う画面。理由を持って、操作を打ち切る。"""


class _Session:
    """1手分の入出力。画面は基準の向きに揃え、送った入力を記録する。"""

    def __init__(self, io: GameIo, sleep: Callable[[float], None]) -> None:
        self._io = io
        self._sleep = sleep
        self._shift = 0
        self.actions: list[InputAction] = []

    def look(self) -> Image:
        image, self._shift = layout.normalize(self._io.capture().image)
        return image

    def tap(self, x: int, y: int) -> None:
        action = Tap(Point(x + self._shift, y))
        self._io.perform(action)
        self.actions.append(action)
        self._sleep(TAP_WAIT_SEC)

    def wait(self) -> None:
        self._sleep(TAP_WAIT_SEC)


class KnaExecutor:
    def __init__(
        self,
        rules: KnaRules,
        memo: Memo | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._rules = rules
        self._board = rules.board
        self._memo = memo or Memo()
        self._sleep = sleep

    def execute(self, io: GameIo, state: KnaState, move: KnaMove) -> ExecutionResult:
        session = _Session(io, self._sleep)
        self._memo.exhausted = None
        try:
            match move:
                case FinishTurn():
                    self._finish(session)
                case Step(to=None):
                    raise _StopError("城へ出る操作は、実機で未確認")
                case Step() | Capture() | Kill():
                    self._act(session, state, move)
                case _:
                    raise _StopError(f"King 側の手ではない: {move}")
        except _StopError as stop:
            return ExecutionResult(False, str(stop), tuple(session.actions))
        return ExecutionResult(True, None, tuple(session.actions))

    # --- 行動 ---

    def _act(self, session: _Session, state: KnaState, move: Step | Capture | Kill) -> None:
        predicted = self._rules.apply(state, move)
        actor = state.piece(move.piece if isinstance(move, Step) else move.actor)
        if actor is None:
            raise _StopError(f"駒が盤に無い: {move}")
        if isinstance(move, Step):
            assert move.to is not None
            target = move.to
            icons = ("icon_push",) if target in state.occupancy() else MOVE_ICONS
        else:
            victim = state.piece(move.target)
            if victim is None:
                raise _StopError(f"相手が盤に無い: {move}")
            target = victim.cell
            icons = ("icon_cuffs",) if isinstance(move, Capture) else ("icon_sword",)

        self._deselect(session, state)
        self._require_board(session.look())
        self._tap_cell(session, actor.cell)
        if not self._is_selected(session, actor.cell):
            raise _StopError(f"駒を選択できない: {tuple(actor.cell)}")
        if icons == MOVE_ICONS:
            self._tap_cell(session, target)
        image = session.look()
        button = self._near_target(image, icons, target)
        session.tap(*button)
        checks = [
            c
            for c in buttons.find(session.look(), "check")
            if max(abs(c[0] - button[0]), abs(c[1] - button[1])) <= CHECK_REACH
        ]
        if not checks:
            raise _StopError("確認のチェックが出ない")
        session.tap(*checks[0])
        self._confirm_result(session, predicted)

    def _near_target(self, image: Image, icons: tuple[str, ...], target: Cell) -> tuple[int, int]:
        x, y = layout.cell_center(self._board, target)
        width, above, below = BUTTON_REACH
        found: list[tuple[int, int]] = []
        for threshold in (buttons.THRESHOLD, LOOSE_THRESHOLD):
            found = [
                (bx, by)
                for icon in icons
                for bx, by in buttons.find(image, icon, threshold)
                if abs(bx - x) <= width and above <= by - y <= below
            ]
            if found:
                break
        if len(found) != 1:
            raise _StopError(f"ボタン {icons} が1つに決まらない: {found}")
        return found[0]

    def _confirm_result(self, session: _Session, predicted: KnaState) -> None:
        for _ in range(RESULT_TRIES):
            image = session.look()
            screen = screens.classify(image)
            if screen in (Screen.WON, Screen.LOST):
                return  # 行動で終局した。結果の画面は次の認識で読む
            if screen is Screen.END_TURN:
                if predicted.king_ap or predicted.knight_ap:
                    raise _StopError("AP が残るのに「END TURN?」が出た")
                self._memo.exhausted = predicted
                return
            if screen is Screen.BOARD:
                self._deselect(session, predicted)
                image = session.look()
                if screens.classify(image) is Screen.BOARD and not screens.has_action_buttons(
                    image
                ):
                    if matches(predicted, read_board(image, self._board)):
                        return
            session.wait()
        raise _StopError("行動の後の盤が、予測と一致しない")

    # --- 選択 ---

    def _tap_cell(self, session: _Session, cell: Cell) -> None:
        image = session.look()
        covers = [
            p for name in screens.BUTTON_SHAPES for p in buttons.find(image, name, LOOSE_THRESHOLD)
        ]
        x, y = layout.cell_center(self._board, cell)
        for dx, dy in CELL_OFFSETS:
            px, py = x + dx, y + dy
            if all(abs(px - bx) + abs(py - by) > BUTTON_COVER for bx, by in covers):
                session.tap(px, py)
                return
        raise _StopError(f"マスがボタンに隠れている: {tuple(cell)}")

    def _is_selected(self, session: _Session, cell: Cell) -> bool:
        """タップの反映が遅いことがあるので、数回見て1度でも見えれば選択できたとする。"""
        for _ in range(SELECTION_LOOKS):
            image = session.look()
            if cell in buttons.selected_cells(image, self._board):
                return True
            # 行動のボタンは選択中の駒の隣にしか出ない。枠がボタンに隠れて読めないときの証拠にする
            if screens.classify(image) is Screen.BOARD and screens.has_action_buttons(image):
                return True
            session.wait()
        return False

    def _selected(self, session: _Session) -> tuple[Image | None, Cell | None, bool]:
        """(盤の画像, 選択中のマス, 行動のボタンの有無)。盤でなければ画像は None。

        枠はボタンに覆われなければ毎回読める(実機で30回中30回)。覆うときはボタンが出ているので、
        どちらも無いことが2回続けば、何も選ばれていない。
        """
        image: Image | None = None
        for _ in range(IDLE_LOOKS):
            image = session.look()
            if screens.classify(image) is not Screen.BOARD:
                return None, None, False
            selected = buttons.selected_cells(image, self._board)
            has_buttons = screens.has_action_buttons(image)
            if selected or has_buttons:
                return image, selected[0] if selected else None, has_buttons
        return image, None, False

    def _deselect(self, session: _Session, state: KnaState) -> None:
        """選択を外す。行動のボタンが出ている間は、選択中の駒のマスを押さない。

        ボタン(と確認の矢印)の当たり判定は、見えている絵より広い。駒のマスの端を押すと、
        「押す」の確認になり、2回目で確定して意図しない行動が起きた(2026-12-09)。
        ボタンの無い別の自駒を選び直し、選択をそちらへ移す。
        """
        tried: set[Cell] = set()  # AP の無い駒などは、押しても選択が移らない。次の駒を試す
        for _ in range(PARK_TRIES + 2):
            image, cell, has_buttons = self._selected(session)
            if image is None:
                return
            if buttons.find(image, "check", LOOSE_THRESHOLD):
                raise _StopError("行動の確認待ちが残っている。これ以上は押さない")
            if has_buttons:  # 枠がボタンに隠れて読めなくても、選択は残っている
                self._park(session, state, cell, tried)
            elif cell is None:
                return
            else:
                self._tap_cell(session, cell)
        raise _StopError("選択を解除できない")

    def _park(
        self, session: _Session, state: KnaState, selected: Cell | None, tried: set[Cell]
    ) -> None:
        """選択を、隣に市民・暗殺者のいない別の自駒へ移す(その駒にはボタンが出ない)。騎士を先に試す。"""
        occupied = state.occupancy()
        mine = (Kind.KING, Kind.KNIGHT)
        candidates = sorted(
            (p for p in state.pieces if p.kind in mine and p.cell != selected),
            key=lambda p: p.kind is Kind.KING,
        )
        for piece in candidates:
            if piece.cell in tried:
                continue
            around = [Cell(piece.cell.col + dc, piece.cell.row + dr) for dc, dr in NEIGHBORS]
            if any(c in occupied and occupied[c].kind not in mine for c in around):
                continue
            tried.add(piece.cell)
            self._tap_cell(session, piece.cell)
            return
        raise _StopError("選択を移せる自駒が無い")

    def _require_board(self, image: Image) -> None:
        screen = screens.classify(image)
        if screen is not Screen.BOARD:
            raise _StopError(f"自分の手番の盤ではない: {screen.value}")

    # --- 手番の終了 ---

    def _finish(self, session: _Session) -> None:
        screen = screens.classify(session.look())
        if screen is Screen.BOARD:
            session.tap(*FINISH_BUTTON)
            screen = screens.classify(session.look())
        if screen is not Screen.END_TURN:
            raise _StopError(f"「END TURN?」が出ない: {screen.value}")
        session.tap(*CONFIRM_BUTTON)
        for _ in range(RESULT_TRIES):
            screen = screens.classify(session.look())
            if screen in (Screen.OPPONENT, Screen.ANIMATING, Screen.BANNER, Screen.LOST):
                return
            session.wait()
        raise _StopError(f"手番が終わらない: {screen.value}")
