"""共通基盤の `Recognizer` の実装。画面 1 枚の読み取り(`recognizer.py`)を、追跡中の盤面と照合して返す。

追跡は、あり得る盤面の候補を持ち、画面と合わないものを捨てる(`logic/tracking.py`)。読めないもの・追跡できない
ものは、既定値で埋めず、止める(UNKNOWN)か待つ(WAITING)。
- 最初の盤面: `scan_board` を指定すると、ラウンド 1 の最初の自分の番で盤を横ドラッグして撮り、作る
  (認識が入力を送るのは、この視点の移動だけ)
- 計画フェイズ: 相手は中身の分からないカードを 1 枚出したとする(引いていた場合は、実行フェイズで分かる)
- 実行フェイズ: 相手の裏のカードと選択を候補に展開し、解決中のカード、上段の数、映っている車両で絞る
- 手を決める画面は、間をあけて 2 回、同じに読めたときだけ使う。相手の行動を見るだけの画面は、1 回の読み取りで絞る
  (撮影と読み取りに 2 秒以上かかり、撮り直すと相手の行動を取りこぼす。合わない画面は使わないので、
  誤って絞った場合は、後の照合で止まる)
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, replace

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.core.models import ExecutionResult, Frame, Recognition, UiKind, UiState
from bglm.core.protocols import GameIo
from bglm.plugins.coltexpress.logic import cards, tracking
from bglm.plugins.coltexpress.logic.models import (
    Acknowledge,
    Bandit,
    Card,
    ColtMove,
    ColtState,
    Phase,
    RoundCard,
)
from bglm.plugins.coltexpress.logic.rules import ColtRules
from bglm.plugins.coltexpress.logic.tracking import Node, Sight
from bglm.plugins.coltexpress.vision import board_scan, layout, recognizer
from bglm.plugins.coltexpress.vision.executor import ColtExecutor
from bglm.plugins.coltexpress.vision.recognizer import FrameReading
from bglm.plugins.coltexpress.vision.screens import ScreenKind
from bglm.plugins.coltexpress.vision.sight import read_sight

FORBIDDEN_SCREENS = {ScreenKind.MENU, ScreenKind.CLASSIC, ScreenKind.CREATE}
STOPPING_SCREENS = {ScreenKind.SELECT, ScreenKind.PAUSE, ScreenKind.ERROR, ScreenKind.UNKNOWN}
OVER_SCREENS = {ScreenKind.WINNER, ScreenKind.RESULT}
CARD_SCREENS = {ScreenKind.CARD_PLANNING, ScreenKind.CARD_EXECUTION}
STABLE_SEC = 0.7  # この間をあけて撮り直し、同じに読めたら使う
# 選択の印がある画面は、「あなたの番」の文字が印に重なって、印を読み落とす間がある。文字が消えるまで待って撮り直す
MARKER_SETTLE_SEC = 2.0
BACKLOG_MAX = 200  # 待ちの間の画面を溜める上限(2 秒に 1 枚で約 7 分)
UNKNOWN_TRIES = 5  # 種類の分からない画面(札が出てくる途中など)は、この回数まで撮り直す
UNREADABLE_LIMIT = 10  # 自分の番で、配り直し後の表示を続けてこの回数読めなければ止める


@dataclass
class Memo:
    """認識が呼び出しをまたいで持つもの。executor は直前に送った手を残す。"""

    move: ColtMove | None = None
    nodes: tuple[Node, ...] = ()  # 追跡中の盤面の候補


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


def _stop(screen: str, *problems: str) -> Recognition[ColtState]:
    return _result(UiKind.UNKNOWN, screen, confidence=0.0, low=problems)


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
        self._unreadable = 0
        self._scanned = -1  # 盤を撮り直したラウンド(0 始まり)
        self._backlog: list[Sight] = []  # 撮ってまだ絞り込みに使っていない、待ちの間の画面

    def observe(self, io: GameIo, previous: ColtState | None) -> Recognition[ColtState]:
        image = io.capture().image
        reading = recognizer.read_frame(image)
        for _ in range(UNKNOWN_TRIES - 1):
            if reading.kind is not ScreenKind.UNKNOWN:
                break
            self._sleep(STABLE_SEC)
            image = io.capture().image
            reading = recognizer.read_frame(image)
        kind = reading.kind
        screen = kind.value
        if kind in FORBIDDEN_SCREENS:
            return _result(UiKind.FORBIDDEN, screen)
        if kind in STOPPING_SCREENS:
            return _result(UiKind.UNKNOWN, screen)
        if kind in OVER_SCREENS:
            nodes = self._memo.nodes
            over = replace(nodes[0].state, phase=Phase.FINISHED) if nodes else previous
            return _result(UiKind.GAME_OVER, screen, over)
        if not self._memo.nodes:
            if previous is not None:
                return _stop(screen, "追跡の候補が無い")
            if self._initial is None:
                return self._first(io, image, reading)
            self._memo.nodes = (Node(self._initial),)
        else:
            self._apply_move()
        if not self._memo.nodes:
            return _stop(screen, "送った手に合う追跡の候補が無い")
        if kind in CARD_SCREENS:
            return self._card(reading)
        return self._table(io, image, reading)

    def _first(
        self, io: GameIo, image: NDArray[np.uint8], reading: FrameReading
    ) -> Recognition[ColtState]:
        screen = reading.kind.value
        offset = layout.content_offset(image)
        problem: str | None = "initial_board"
        if self._scan_board and reading.kind is ScreenKind.TABLE and offset is not None:
            problem = board_scan.first_turn_problem(reading, self._me)
        if problem is None and offset is not None:
            count = len(reading.hud.panels) + 1 if reading.hud else 0
            frames = board_scan.scan(io, offset, count, self._sleep)
            state = board_scan.initial_state(frames, reading, self._me)
            if not isinstance(state, str):
                self._memo.nodes = (Node(state),)
                return _result(UiKind.PLAYABLE, screen, state, reading.confidence)
            problem = state
        return _stop(screen, str(problem))

    def _apply_move(self) -> None:
        """直前に送った手を、その手を打てる候補に適用する。"""
        move, self._memo.move = self._memo.move, None
        if move is None or isinstance(move, Acknowledge):
            return
        found: dict[Node, None] = {}
        for node in self._memo.nodes:
            state = node.state
            if _actor(state) != state.me or move not in self._rules.legal_moves(state):
                continue
            if state.phase is Phase.EXECUTION:
                found[tracking.choose(self._rules, node, move)] = None
            else:
                found[Node(self._rules.apply(state, move), node.resolved)] = None
        self._memo.nodes = tuple(found)

    def _card(self, reading: FrameReading) -> Recognition[ColtState]:
        """ラウンドカードの表示は、閉じるだけ。実行フェイズの開始なら、計画の残りを進める。"""
        screen = reading.kind.value
        if reading.kind is ScreenKind.CARD_EXECUTION:
            self._end_planning()
        if not self._memo.nodes:
            return _stop(screen, "自分の計画の番が残っているのに、実行フェイズになった")
        state = replace(self._memo.nodes[0].state, notice=True)
        return _result(UiKind.PLAYABLE, screen, state, reading.confidence)

    def _end_planning(self) -> None:
        # 実行フェイズの画面のたびに呼ぶ。進める候補が無ければ作り直さない(数千件で数秒かかり、
        # その間に相手の行動を撮り逃す)
        if not any(node.state.phase is Phase.PLANNING for node in self._memo.nodes):
            return
        found: dict[Node, None] = {}
        for node in self._memo.nodes:
            state = node.state
            while state.phase is Phase.PLANNING and _actor(state) != state.me:
                state = self._rules.pass_unseen(state)
            if state.phase is not Phase.PLANNING:
                found[Node(state, node.resolved)] = None
        self._memo.nodes = tuple(found)

    def _table(
        self, io: GameIo, image: NDArray[np.uint8], reading: FrameReading
    ) -> Recognition[ColtState]:
        screen = reading.kind.value
        banner = reading.banner
        if banner is None:
            return _result(UiKind.WAITING, screen)
        total = self._memo.nodes[0].state.cars
        sight = read_sight(reading, image, total)
        if banner.phase is Phase.EXECUTION and not reading.markers:
            return self._watch(reading, sight)
        self._catch_up()
        self._sleep(STABLE_SEC)
        again = io.capture().image
        second = recognizer.read_frame(again)
        if second.kind is not reading.kind or read_sight(second, again, total) != sight:
            return _result(UiKind.WAITING, screen)
        if banner.phase is Phase.EXECUTION:
            self._sleep(MARKER_SETTLE_SEC)
            last = io.capture().image
            third = recognizer.read_frame(last)
            if third.kind is not reading.kind or read_sight(third, last, total) != sight:
                return _result(UiKind.WAITING, screen)
        if banner.phase is Phase.EXECUTION:
            return self._execution(reading, sight)
        # ラウンドの数字が読めない画面は、追跡のラウンドと同じとみなす
        current = (
            self._memo.nodes[0].state.round_index
            if banner.round_number is None
            else banner.round_number - 1
        )
        if any(
            n.state.phase is not Phase.PLANNING or n.state.round_index != current
            for n in self._memo.nodes
        ):
            return self._new_round(io, image, reading, sight, current)
        return self._planning(io, image, reading, sight)

    def _my_circle(self, reading: FrameReading) -> bool:
        panels = () if reading.hud is None else reading.hud.panels
        return any(p.active and p.character == self._me for p in panels)

    def _planning(
        self, io: GameIo, image: NDArray[np.uint8], reading: FrameReading, sight: Sight
    ) -> Recognition[ColtState]:
        screen = reading.kind.value
        if not self._my_circle(reading):
            return _result(UiKind.WAITING, screen)
        found: dict[Node, None] = {}
        for node in self._memo.nodes:
            state = node.state
            for _ in range(len(state.players) * 2):
                if state.phase is not Phase.PLANNING or _actor(state) in (None, state.me):
                    break
                state = self._rules.pass_unseen(state)
            if state.phase is Phase.PLANNING:
                found[Node(self._fill_hand(state, reading), node.resolved)] = None
        if not found:
            return _stop(screen, "計画の自分の番が追跡に無い")
        # 盤は計画の間は動かないので、車両の見え方で候補を減らせる。読み違いがあれば減らさない
        seen = [
            n
            for n in found
            if tracking.players_match(n.state, sight.players)
            and tracking.cars_match(n.state, sight.cars)
        ]
        self._memo.nodes = tuple(seen or found)
        self._rescan(io, image, reading)
        state = self._memo.nodes[0].state
        if problems := recognizer.check(state, reading):
            return _stop(screen, *problems)
        return _result(UiKind.PLAYABLE, screen, state, reading.confidence)

    def _rescan(self, io: GameIo, image: NDArray[np.uint8], reading: FrameReading) -> None:
        """ラウンドの最初の自分の番で、盤を端から端まで撮り、映っていない車両の読み取りで候補を絞る。

        相手の位置は、画面に映る 3 両ほどでしか確かめられない。外れた車両にいる相手の違いが
        ラウンドごとに積み重なり、候補が増え続けるのを防ぐ。合う候補が無ければ絞らない。
        """
        nodes = self._memo.nodes
        state = nodes[0].state
        offset = layout.content_offset(image)
        if (
            not self._scan_board
            or len(nodes) <= 1
            or offset is None
            or reading.markers
            or self._scanned >= state.round_index
        ):
            return
        self._scanned = state.round_index
        total = state.cars
        sights = []
        for frame in board_scan.scan(io, offset, total, self._sleep):
            shot = recognizer.read_frame(frame)
            if shot.kind is ScreenKind.TABLE:
                sights.append(read_sight(shot, frame, total))
        narrowed = tuple(
            n
            for n in nodes
            if all(
                tracking.players_match(n.state, s.players) and tracking.cars_match(n.state, s.cars)
                for s in sights
            )
        )
        if narrowed:
            self._memo.nodes = narrowed

    def _fill_hand(self, state: ColtState, reading: FrameReading) -> ColtState:
        """3 枚引いた後の手札は、画面から入れる。"""
        mine = state.players[state.me]
        if mine.hand is not None or not reading.hand:
            return state
        hand = _with_bullets(reading, mine, mine.hand_count)
        if hand is None:
            return state
        return state.with_player(state.me, replace(mine, hand=hand))

    def _new_round(
        self,
        io: GameIo,
        image: NDArray[np.uint8],
        reading: FrameReading,
        sight: Sight,
        current: int,
    ) -> Recognition[ColtState]:
        screen = reading.kind.value
        if not self._my_circle(reading):
            return _result(UiKind.WAITING, screen)
        if not reading.hand or reading.track is None:
            # 演出中は読めないことがある。続くなら見本の無い表示なので、待ち続けない
            self._unreadable += 1
            if self._unreadable >= UNREADABLE_LIMIT:
                return _stop(screen, "配り直し後の手札かターン表示を読めない")
            return _result(UiKind.WAITING, screen)
        self._unreadable = 0
        # 弾はラウンドの間は減る一方なので、画面より少ない候補は途中で捨てられる
        reached = tracking.reach(
            self._rules,
            self._memo.nodes,
            bullets=tracking.bullets_of(sight.players),
            board_only=True,
        )
        if reached is None:
            return _stop(screen, "追跡の候補が多すぎる")
        dealing = [
            n
            for n in reached
            if n.state.phase is Phase.DEAL
            and n.state.round_index == current
            and tracking.players_match(n.state, sight.players)
            and tracking.cars_match(n.state, sight.cars)
        ]
        if not dealing:
            return _stop(screen, "前のラウンドの終わりが、画面と合わない")
        started = start_rounds(self._rules, dealing, reading, reading.track.card)
        if not started:
            return _stop(screen, "配られた手札を読めない")
        self._memo.nodes = started
        return self._planning(io, image, reading, sight)

    def _watch(self, reading: FrameReading, sight: Sight) -> Recognition[ColtState]:
        """実行フェイズの、選ぶ場面でない画面。見えたものに合う候補へ絞って待つ。"""
        screen = reading.kind.value
        self._end_planning()
        if not self._memo.nodes:
            return _stop(screen, "自分の計画の番が残っているのに、実行フェイズになった")
        # 絞り込みは重く、その間に相手のカードが何枚も進んで撮り逃す。撮るだけにして、自分の番で使う
        if not self._backlog or self._backlog[-1] != sight:
            self._backlog.append(sight)
            del self._backlog[:-BACKLOG_MAX]
        return _result(UiKind.WAITING, screen)

    def _catch_up(self) -> None:
        """待ちの間に撮った画面を、撮った順に絞り込みへ使う。"""
        backlog, self._backlog = self._backlog, []
        for sight in backlog:
            if narrowed := tracking.narrow(self._rules, list(self._memo.nodes), sight):
                self._memo.nodes = tuple(narrowed)

    def _execution(self, reading: FrameReading, sight: Sight) -> Recognition[ColtState]:
        """自分が選ぶ場面。"""
        screen = reading.kind.value
        self._end_planning()
        if not self._memo.nodes:
            return _stop(screen, "自分の計画の番が残っているのに、実行フェイズになった")
        awaiting = None
        if reading.active is not None and reading.active.owner in (None, self._me):
            awaiting = (self._memo.nodes[0].state.me, reading.active.card)
        reached = tracking.reach(
            self._rules,
            self._memo.nodes,
            awaiting=awaiting,
            turn=sight.turn,
            bullets=tracking.bullets_of(sight.players),
        )
        if reached is None:
            return _stop(screen, "追跡の候補が多すぎる")
        mine = [
            n
            for n in reached
            if n.state.phase is Phase.EXECUTION
            and n.state.pending is not None
            and n.state.pending.actor == n.state.me
        ]
        fits = [
            n for n in mine if not recognizer.check(n.state, reading) and tracking.matches(n, sight)
        ]
        if not fits:
            problems = recognizer.check(mine[0].state, reading) if mine else []
            return _stop(screen, *(problems or ["盤が合う追跡の候補が無い"]))
        if len({tuple(self._rules.legal_moves(n.state)) for n in fits}) > 1:
            return _stop(screen, "追跡の候補で、選べる手が違う")
        self._memo.nodes = tuple(fits)
        return _result(UiKind.PLAYABLE, screen, fits[0].state, reading.confidence)

    def debug_overlay(self, frame: Frame, result: Recognition[ColtState]) -> NDArray[np.uint8]:
        image = frame.image.copy()
        cv2.putText(image, result.ui.screen, (20, 40), 0, 1.0, (0, 255, 255), 2)
        for row, name in enumerate(result.low_confidence[:6]):
            cv2.putText(image, name[:60], (20, 80 + 36 * row), 0, 0.8, (0, 0, 255), 2)
        return image


def start_rounds(
    rules: ColtRules, dealing: list[Node], reading: FrameReading, card: RoundCard
) -> tuple[Node, ...]:
    """配り直しの候補を、画面の手札と合うものだけ、新しいラウンドへ進める。

    手札の弾は、読めた枚数が足りない分で数える。受けた弾が足りない候補(自分の受けた弾の数が違う)は、
    正しくても別の候補と同じ手札にはならないので、候補ごとに判定する。1 つも合わなければ空。
    """
    started: dict[Node, None] = {}
    for node in dealing:
        mine = node.state.players[node.state.me]
        hand = _with_bullets(reading, mine, cards.hand_size(mine))
        if hand is not None:
            started[Node(rules.start_round(node.state, card, hand))] = None
    return tuple(started)


def _with_bullets(reading: FrameReading, mine: Bandit, size: int) -> tuple[Card, ...] | None:
    """読めた手札を `size` 枚にする。読めた枚数が合わなければ None。

    弾のカードは手札の読み取りに出ないので、足りない分は、受けた弾の枚数までを弾とする。
    """
    hand = tuple(s.card for s in reading.hand or () for _ in range(s.count))
    missing = size - len(hand)
    if not 0 <= missing <= mine.bullets_received:
        return None
    return hand + (Card.BULLET,) * missing


def _actor(state: ColtState) -> int | None:
    try:
        return state.actor()
    except ValueError:
        return None
