"""手を画面の操作にする。打った後に画面を読み、確かめられなければ失敗を返す。

労働者は `HoldDrag` で運ぶ。指が画面の中央(y=500〜770)から大きく離れると視点が勝手に動くので、
メインボードは 1 段、自分の建物は 2 段、視点を上げてから運ぶ。
実機で画面を確かめていない手は、`supports` で外す。
"""

import time
from collections.abc import Callable

from bglm.core.models import ExecutionResult, Frame, HoldDrag, InputAction, Point
from bglm.core.protocols import GameIo
from bglm.plugins.manhattan.logic.board import RULES
from bglm.plugins.manhattan.logic.models import (
    EndTurn,
    Move,
    PickBomb,
    PlaceBuilding,
    PlaceMain,
    Retrieve,
    Role,
    SkipRepair,
    Space,
    State,
    Worker,
    Workers,
)
from bglm.plugins.manhattan.logic.workers import general_available
from bglm.plugins.manhattan.vision import layout
from bglm.plugins.manhattan.vision.camera import SETTLE_SEC, Camera, View, tap
from bglm.plugins.manhattan.vision.hud import read_hud
from bglm.plugins.manhattan.vision.recognizer import ME, Assets, Memory, button_lit
from bglm.plugins.manhattan.vision.screens import Screen
from bglm.plugins.manhattan.vision.workers_reading import (
    Token,
    read_construction,
    read_slots,
    read_token,
)

MAIN_STEPS = 1
BUILDING_STEPS = 2


def supports(state: State, move: Move) -> bool:
    """画面の操作を実機で確かめた手かどうか。"""
    match move:
        case EndTurn() | Retrieve() | PickBomb() | SkipRepair():
            return True
        case PlaceMain(space=space, workers=workers):
            # $3 の大学の選択の画面は未観測。2 人以上を置く操作も未観測
            # 建設のマスは色ごとに 1 人までしか読めないので、自分がいる間は置かない
            if space is Space.CONSTRUCTION and any(
                s is space and p.owner == state.me for s, p in state.main
            ):
                return False
            if not _single(workers) or space is Space.UNIVERSITY_PAY:
                return False
            return space is Space.CONSTRUCTION or _regulars_left(state, RULES[space].gain.workers)
        case PlaceBuilding(building=i, workers=workers):
            card = state.players[state.me].buildings[i].card
            # 産出や費用を選ぶ画面は未観測
            if (
                not _single(workers)
                or card is None
                or len(card.outputs) != 1
                or len(card.costs) != 1
            ):
                return False
            return _regulars_left(state, card.outputs[0].workers)
        case _:  # 爆弾の建造・搭載・実験は未観測
            return False


def _regulars_left(state: State, hired: Workers) -> bool:
    """雇う人数の常用が残っているか。足りないと契約を雇う画面になる(自分の契約労働者は読めない)。"""
    return all(
        general_available(state, state.me, role, False) >= hired.count(role) for role in Role
    )


def _single(workers: tuple[Worker, ...]) -> bool:
    return len(workers) == 1 and not workers[0].contractor


def _hired(move: PlaceMain | PlaceBuilding, state: State) -> bool:
    """技師か科学者を雇う手。常用か契約かを選ぶ画面が出ることがある。"""
    if isinstance(move, PlaceMain):
        return move.space in (Space.UNIVERSITY_ENGINEER, Space.UNIVERSITY_SCIENTIST)
    card = state.players[state.me].buildings[move.building].card
    assert card is not None
    gained = card.outputs[move.output].workers
    return gained.engineers + gained.scientists > 0


class _StepError(Exception):
    pass


class _Recording:
    """送った入力を覚える GameIo。"""

    def __init__(self, io: GameIo) -> None:
        self._io = io
        self.actions: list[InputAction] = []

    def capture(self) -> Frame:
        return self._io.capture()

    def perform(self, action: InputAction) -> None:
        self.actions.append(action)
        self._io.perform(action)


class ManhattanExecutor:
    def __init__(
        self,
        assets: Assets,
        memory: Memory,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._assets = assets
        self._memory = memory
        self._camera = Camera(assets.screens, assets.anchor, sleep)

    def execute(self, io: GameIo, state: State, move: Move) -> ExecutionResult:
        record = _Recording(io)
        try:
            if not supports(state, move):
                raise _StepError(f"unsupported:{type(move).__name__}")
            match move:
                case EndTurn():
                    self._end_turn(record)
                case Retrieve():
                    self._retrieve(record)
                case PickBomb(index=i):
                    self._pick(record, i)
                case SkipRepair():
                    self._skip_repair(record)
                case PlaceMain():
                    self._place_main(record, state, move)
                case PlaceBuilding():
                    self._place_building(record, state, move)
        except _StepError as e:
            return ExecutionResult(False, str(e), tuple(record.actions))
        return ExecutionResult(True, None, tuple(record.actions))

    # --- ボタン ---

    def _board(self, io: GameIo) -> View:
        view = self._camera.base(io)
        if view.screen is not Screen.BOARD or view.shift != (0, 0):
            raise _StepError(f"not_board:{view.screen.value}")
        return view

    def _press(self, io: GameIo, at: Point) -> None:
        tap(io, at)
        self._camera.sleep(SETTLE_SEC)

    def _lit(self, view: View, name: str) -> bool | None:
        box = layout.END_TURN_BUTTON if name == "end_turn" else layout.RETRIEVE_BUTTON
        return button_lit(view.image, box, self._assets.buttons[name])

    def _end_turn(self, io: GameIo) -> None:
        view = self._board(io)
        if self._lit(view, "end_turn") is not True:
            raise _StepError("end_turn_disabled")
        self._press(io, layout.END_TURN_AT)
        after = self._board(io)
        # 相手の手番が終わって自分に戻っていても、ボタンは暗い
        hud = read_hud(after.image, self._assets.coin)
        passed = hud is not None and hud.current not in (None, ME)
        if not passed and self._lit(after, "end_turn") is not False:
            raise _StepError("end_turn_not_accepted")

    def _retrieve(self, io: GameIo) -> None:
        view = self._board(io)
        if self._lit(view, "retrieve") is not True:
            raise _StepError("retrieve_disabled")
        self._press(io, layout.RETRIEVE_AT)
        after = self._board(io)
        if Token.BLUE in read_slots(after.image, (0, 0)).values():
            raise _StepError("retrieve_not_accepted")

    def _pick(self, io: GameIo, index: int) -> None:
        view = self._camera.look(io)
        if view.screen is not Screen.BOMB_DESIGN or index >= len(self._memory.choices):
            raise _StepError(f"not_design:{view.screen.value}")
        self._press(io, self._memory.choices[index])
        self._press(io, layout.DESIGN_OK)
        if self._camera.look(io).screen is Screen.BOMB_DESIGN:
            raise _StepError("design_still_open")

    def _skip_repair(self, io: GameIo) -> None:
        screen = self._camera.look(io).screen
        if screen is not Screen.REPAIR:
            raise _StepError(f"not_repair:{screen.value}")
        self._press(io, layout.REPAIR_DONE)
        if self._camera.look(io).screen is Screen.REPAIR:
            raise _StepError("repair_still_open")

    # --- 労働者を置く ---

    def _drag(self, io: GameIo, view: View, state: State, role: Role, to: Point) -> None:
        """手元の束のいちばん右の労働者を、to(基準の視点の座標)へ運ぶ。"""
        assert view.shift is not None
        dx, dy = view.shift
        count = state.players[state.me].supply.count(role)
        if count < 1:
            raise _StepError(f"no_worker:{role.value}")
        stack = layout.OWN_STACKS[role]
        start = Point(round(stack.x + (count - 1) * layout.STACK_STEP) + dx, stack.y + dy)
        end = Point(to.x + dx, to.y + dy)
        io.perform(HoldDrag(start, end, layout.HOLD_MS, layout.DRAG_STEPS, layout.DRAG_STEP_MS))
        self._camera.sleep(SETTLE_SEC)

    def _raise_view(self, io: GameIo, steps: int) -> View:
        self._board(io)
        view = self._camera.up(io, steps)
        if view is None:
            raise _StepError("view")
        return view

    def _answer_hire(self, io: GameIo, hired: bool) -> View:
        view = self._camera.look(io)
        if view.screen is Screen.HIRE:
            if not hired:
                raise _StepError("unexpected_hire")
            self._press(io, layout.HIRE_OWN)  # 左が常用(自分の色)
            self._press(io, layout.HIRE_OK)
            view = self._camera.look(io)
        return view

    def _place_main(self, io: GameIo, state: State, move: PlaceMain) -> None:
        view = self._raise_view(io, MAIN_STEPS)
        role = move.workers[0].role
        if move.space is Space.CONSTRUCTION:
            self._construct(io, view, state, role, move.building)
        else:
            self._drag(io, view, state, role, layout.SLOTS[move.space])
            view = self._answer_hire(io, _hired(move, state))
            if view.screen is not Screen.BOARD:
                raise _StepError(f"unexpected:{view.screen.value}")
        after = self._board(io)
        if move.space is Space.CONSTRUCTION:
            placed = Token.BLUE in read_construction(after.image, (0, 0))
        else:
            at = layout.SLOTS[move.space]
            placed = read_token(after.image, at.x, at.y) is Token.BLUE
        if not placed:
            raise _StepError(f"not_placed:{move.space.value}")

    def _construct(
        self, io: GameIo, view: View, state: State, role: Role, building: int | None
    ) -> None:
        card = None if building is None else state.market[building]
        if building is None or card is None:
            raise _StepError("no_building")
        x0, y0, x1, y1 = layout.CONSTRUCTION_AREA
        self._drag(io, view, state, role, Point((x0 + x1) // 2, (y0 + y1) // 2))
        if self._camera.look(io).screen is not Screen.CONSTRUCTION:
            raise _StepError("no_construction_dialog")
        self._press(io, layout.CONSTRUCTION_CARDS[building])
        self._press(io, layout.CONSTRUCTION_OK)
        screen = self._camera.look(io).screen
        if screen is not Screen.BOARD:
            raise _StepError(f"construction_not_accepted:{screen.value}")

    def _place_building(self, io: GameIo, state: State, move: PlaceBuilding) -> None:
        if move.building >= len(self._memory.building_slots):
            raise _StepError("building_slot_unknown")
        slot = self._memory.building_slots[move.building]
        at = layout.OWN_SLOT_CENTERS[slot]
        view = self._raise_view(io, BUILDING_STEPS)
        self._drag(io, view, state, move.workers[0].role, at)
        view = self._answer_hire(io, _hired(move, state))
        if view.screen is not Screen.BOARD or view.shift is None:
            raise _StepError(f"unexpected:{view.screen.value}")
        dx, dy = view.shift
        if read_token(view.image, at.x + dx, at.y + dy) is not Token.BLUE:
            raise _StepError("not_placed:building")
        self._board(io)
