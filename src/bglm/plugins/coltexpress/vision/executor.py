"""Colt Express の手を、ドラッグとタップに変えて実行する(RESULT.md §2・§3.5)。

操作は 3 種類: 手札のカードを上へドラッグ、ボタンのタップ、盤の上の選択の印のタップ。
どれも確認が無いので、送る前に画面の種類と対象を毎回確かめ、送った後に画面が変わったかを確かめる。
- 画面が想定と違う、対象が 1 つに決まらない、押す点が禁止領域に入る、のどれかなら入力を送らず止まる
- 選択の印の対象は、読めた印だけで 1 つに決まるときだけ押す(読めない相手を推測で押さない)
座標は、画像ごとの左端のずれ(`layout.content_offset`)を足して送る。
"""

import time
from collections.abc import Callable, Sequence

import numpy as np
from numpy.typing import NDArray

from bglm.core.models import Drag, ExecutionResult, Point, Tap
from bglm.core.protocols import GameIo
from bglm.plugins.coltexpress.logic import actions
from bglm.plugins.coltexpress.logic.models import (
    Acknowledge,
    Card,
    ChangeFloor,
    ColtMove,
    ColtState,
    DrawCards,
    DropLoot,
    Knock,
    LootKind,
    MoveMarshal,
    MoveTo,
    Phase,
    PlayCard,
    Punch,
    Rob,
    Shoot,
    Turn,
)
from bglm.plugins.coltexpress.vision import layout
from bglm.plugins.coltexpress.vision.hand import Stack, read_hand
from bglm.plugins.coltexpress.vision.prompts import TARGET_HUES, Marker, MarkerKind, read_markers
from bglm.plugins.coltexpress.vision.screens import ScreenKind, classify_screen
from bglm.toolkit.waiting import poll

WAIT_SEC = 1.0  # 操作の後、画面が落ち着くまでの待ち
SETTLE_TRIES = 5
DRAG_MS = 600  # 実機で出せた長さ(RESULT.md §2)
DRAG_END_Y = 450  # 上へ引き上げる先
MARKER_NEAR = 0.6  # 押した印が残っているとみなす距離(印の大きさに対する割合)

Image = NDArray[np.uint8]


def _fail(reason: str) -> ExecutionResult:
    return ExecutionResult(False, reason)


class ColtExecutor:
    def __init__(
        self,
        *,
        sleep: Callable[[float], None] = time.sleep,
        wait_sec: float = WAIT_SEC,
        tries: int = SETTLE_TRIES,
    ) -> None:
        self._sleep = sleep
        self._wait_sec = wait_sec
        self._tries = tries

    def execute(self, io: GameIo, state: ColtState, move: ColtMove) -> ExecutionResult:
        match move:
            case Acknowledge():
                return self._acknowledge(io)
            case PlayCard():
                return self._play_card(io, state, move)
            case DrawCards():
                return self._draw(io, state)
            case MoveTo() | ChangeFloor() | Shoot() | Rob() | Punch() | DropLoot() | Knock():
                return self._choose(io, state, move)
            case MoveMarshal():
                return self._choose(io, state, move)
            case _:
                return _fail(f"未確認の操作: {type(move).__name__}")

    # --- 操作 -------------------------------------------------------------------

    def _acknowledge(self, io: GameIo) -> ExecutionResult:
        image = io.capture().image
        kind, _ = classify_screen(image)
        if kind not in (ScreenKind.CARD_PLANNING, ScreenKind.CARD_EXECUTION):
            return _fail(f"ラウンドカードの表示ではない: {kind.value}")
        sent = self._tap_button(io, image, kind, "dismiss_card")
        if isinstance(sent, ExecutionResult):
            return sent
        _, ok = self._settle(io, lambda img: classify_screen(img)[0] is ScreenKind.TABLE)
        return ExecutionResult(True, actions=(sent,)) if ok else _fail("表示が閉じない")

    def _play_card(self, io: GameIo, state: ColtState, move: PlayCard) -> ExecutionResult:
        if state.phase is not Phase.PLANNING:
            return _fail("計画フェイズではない")
        # トンネルのターンは、アプリが裏向きにする。ゴーストの能力で伏せる操作は未確認
        if move.face_down and state.round_card.turns[state.turn_index] is not Turn.TUNNEL:
            return _fail("裏向きで出す操作は未確認")
        image = io.capture().image
        problem = self._table_problem(image)
        if problem:
            return _fail(problem)
        hand = read_hand(image)
        if hand is None:
            return _fail("手札が縮んでいない(ドラッグすると別のカードが出る)")
        stack = _stack_of(hand, move.card)
        if stack is None:
            return _fail(f"手札に {move.card.value} が見えない")
        start, end = Point(stack.x, stack.y), Point(stack.x + 35, DRAG_END_Y)
        offset = layout.content_offset(image) or 0
        for point in (start, end):
            if layout.forbidden_at((point.x, point.y), ScreenKind.TABLE.value, offset):
                return _fail("押してはいけない場所に入る")
        action = Drag(start, end, DRAG_MS)
        io.perform(action)
        before = stack.count

        def played(img: Image) -> bool:
            if _execution_started(img):
                return True
            after = read_hand(img)
            if after is None:
                return False
            now = _stack_of(after, move.card)
            return (now.count if now else 0) == before - 1

        _, ok = self._settle(io, played)
        return (
            ExecutionResult(True, actions=(action,)) if ok else _fail("カードが出たか確認できない")
        )

    def _draw(self, io: GameIo, state: ColtState) -> ExecutionResult:
        if state.phase is not Phase.PLANNING:
            return _fail("計画フェイズではない")
        image = io.capture().image
        problem = self._table_problem(image)
        if problem:
            return _fail(problem)
        before = read_hand(image)
        if before is None:
            return _fail("手札が縮んでいない")
        sent = self._tap_button(io, image, ScreenKind.TABLE, "draw_cards")
        if isinstance(sent, ExecutionResult):
            return sent
        total = sum(s.count for s in before)

        def drew(img: Image) -> bool:
            if _execution_started(img):
                return True
            after = read_hand(img)
            return after is not None and sum(s.count for s in after) > total

        _, ok = self._settle(io, drew)
        return (
            ExecutionResult(True, actions=(sent,)) if ok else _fail("カードが増えたか確認できない")
        )

    def _choose(self, io: GameIo, state: ColtState, move: ColtMove) -> ExecutionResult:
        pending = state.pending
        if state.phase is not Phase.EXECUTION or pending is None:
            return _fail("選択の場面ではない")
        image = io.capture().image
        problem = self._table_problem(image)
        if problem:
            return _fail(problem)
        legal = actions.options(state, pending)
        if move not in legal:
            return _fail(f"合法な選択肢にない手: {move}")
        markers = read_markers(image)
        if len(markers) != len(legal):
            # 印は点滅する。数が合わないときは、何も送らずに撮り直す
            image, _ = self._settle(io, lambda img: len(read_markers(img)) == len(legal))
            markers = read_markers(image)
        if len(markers) != len(legal):
            return _fail(f"選択の印の数 {len(markers)} が合法な選択肢 {len(legal)} と違う")
        chosen = pick_marker(state, legal, move, markers)
        if isinstance(chosen, str):
            return _fail(chosen)
        offset = layout.content_offset(image) or 0
        point = Point(chosen.x, chosen.y)
        if layout.forbidden_at((point.x, point.y), ScreenKind.TABLE.value, offset):
            return _fail("押してはいけない場所に入る")
        action = Tap(point)
        io.perform(action)

        def gone(img: Image) -> bool:
            if classify_screen(img)[0] is not ScreenKind.TABLE:
                return True
            near = chosen.size * MARKER_NEAR
            return not any(
                m.kind == chosen.kind
                and m.target == chosen.target
                and abs(m.x - chosen.x) <= near
                and abs(m.y - chosen.y) <= near
                for m in read_markers(img)
            )

        _, ok = self._settle(io, gone)
        return ExecutionResult(True, actions=(action,)) if ok else _fail("印が消えない")

    # --- 共通 -------------------------------------------------------------------

    @staticmethod
    def _table_problem(image: Image) -> str | None:
        kind, _ = classify_screen(image)
        if kind is not ScreenKind.TABLE:
            return f"対局中の盤ではない: {kind.value}"
        if layout.content_offset(image) is None:
            return "画面の左端が既知の位置にない"
        return None

    def _tap_button(
        self, io: GameIo, image: Image, kind: ScreenKind, name: str
    ) -> Tap | ExecutionResult:
        offset = layout.content_offset(image)
        if offset is None:
            return _fail("画面の左端が既知の位置にない")
        x, y = layout.BUTTONS[name]
        point = (x + offset, y)
        hit = layout.forbidden_at(point, kind.value, offset)
        if hit:
            return _fail(f"押してはいけない場所: {hit}")
        action = Tap(Point(*point))
        io.perform(action)
        return action

    def _settle(self, io: GameIo, check: Callable[[Image], bool]) -> tuple[Image, bool]:
        """操作の結果を、取り直しながら確かめる(表示は少し遅れて変わる)。"""
        return poll(
            lambda: io.capture().image,
            check,
            tries=self._tries,
            wait_sec=self._wait_sec,
            sleep=self._sleep,
            wait_first=True,
        )


def _execution_started(image: Image) -> bool:
    """ラウンドの最後の手番で打つと、すぐ実行フェイズの札が出て手札が隠れる。手番が進んだ確認になる。"""
    return classify_screen(image)[0] is ScreenKind.CARD_EXECUTION


def _stack_of(hand: Sequence[Stack], card: Card) -> Stack | None:
    return next((s for s in hand if s.card is card), None)


def pick_marker(
    state: ColtState, legal: Sequence[ColtMove], move: ColtMove, markers: Sequence[Marker]
) -> Marker | str:
    """押す印を 1 つに決める。決められなければ理由(文字列)を返す。推測では選ばない。"""
    match move:
        case Shoot(target=t) | Punch(target=t):
            return _pick_target(state, legal, move, t, markers)
        case Rob(kind=kind) | DropLoot(kind=kind):
            return _pick_loot(legal, kind, markers)
        case ChangeFloor():
            ups = [m for m in markers if m.kind in (MarkerKind.UP, MarkerKind.DOWN)]
            return ups[0] if len(ups) == 1 else "階の移動の印が 1 つに決まらない"
        case MoveTo(car=car) | Knock(car=car) | MoveMarshal(car=car):
            return _pick_by_order(legal, car, markers)
    return f"未確認の手: {move}"


def _pick_target(
    state: ColtState,
    legal: Sequence[ColtMove],
    move: ColtMove,
    target: int,
    markers: Sequence[Marker],
) -> Marker | str:
    word = MarkerKind.SHOOT if isinstance(move, Shoot) else MarkerKind.PUNCH
    pool = [m for m in markers if m.kind is word]
    if len(pool) != len(markers):
        return "射撃・殴打の印でないものが混ざっている"
    name = state.players[target].character.value
    named = [m for m in pool if m.target == name]
    if len(named) == 1:
        return named[0]
    if name in TARGET_HUES:
        return f"{name} の印が見つからない"
    # 色で読めない相手(ジャンゴ・ゴースト)。読めない印と読めない相手が 1 つずつのときだけ決まる
    unread = [m for m in pool if m.target is None]
    unread_moves = [
        m for m in legal if isinstance(m, (Shoot, Punch)) and _unreadable(state, m.target)
    ]
    if len(unread) == 1 and len(unread_moves) == 1:
        return unread[0]
    return f"色で読めない相手 {name} の印が 1 つに決まらない"


def _unreadable(state: ColtState, target: int) -> bool:
    return state.players[target].character.value not in TARGET_HUES


def _pick_loot(
    legal: Sequence[ColtMove], kind: LootKind, markers: Sequence[Marker]
) -> Marker | str:
    seen = {LootKind.PURSE: MarkerKind.PURSE, LootKind.JEWEL: MarkerKind.JEWEL}.get(kind)
    if seen is not None:
        found = [m for m in markers if m.kind is seen]
        return found[0] if len(found) == 1 else f"{kind.value} の印が 1 つに決まらない"
    unknown = [m for m in markers if m.kind is None]
    boxes = [m for m in legal if isinstance(m, (Rob, DropLoot)) and m.kind is kind]
    if len(boxes) == 1 and len(unknown) == 1:
        return unknown[0]
    return "金庫の印が 1 つに決まらない(金庫の印は未観測)"


def _pick_by_order(legal: Sequence[ColtMove], car: int, markers: Sequence[Marker]) -> Marker | str:
    """車両の番号(最後尾が 0)と画面の左右(最後尾が左)の順が同じとして、順で対応させる。"""
    cars = sorted(m.car for m in legal if isinstance(m, (MoveTo, Knock, MoveMarshal)))
    if len(cars) != len(markers) or car not in cars:
        return "印と行き先の数が合わない"
    return sorted(markers, key=lambda m: m.x)[cars.index(car)]
