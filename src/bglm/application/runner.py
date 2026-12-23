"""ゲームに依存しない実行ループ(AgentRunner)。

取得 → 認識 → 思考 → 操作 → 画面変化の確認 を繰り返し、判断できないことが起きたら
推測で操作せず止める。個別のゲームの知識は持たず、GamePlugin の Protocol にだけ依存する。
仕様の正本は docs/02 の「実行状態の遷移」と「エラーハンドリング」。
"""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, Protocol

from bglm.application.safety import SafetyGuard
from bglm.application.serialization import jsonable, recognition_to_dict
from bglm.application.snapshot import Snapshot, dump
from bglm.core.config import RunnerConfig
from bglm.core.errors import InputRejectedError, SourceLostError, UserAbortError
from bglm.core.models import (
    ExecutionResult,
    Frame,
    InputAction,
    Recognition,
    RunSummary,
    StepRecord,
    StopReason,
    TimeBudget,
    UiKind,
    action_to_dict,
)
from bglm.core.protocols import (
    ChangeDetector,
    GameIo,
    GamePlugin,
    RecoverableExecutor,
    ReplayablePlugin,
    RunSink,
)

Mode = Literal["step", "auto"]


class RecordingGameIo(GameIo, Protocol):
    """1手ごとに、取得した画像と送った入力を取り出せる GameIo。"""

    def take_frames(self) -> list[Frame]: ...

    def take_actions(self) -> list[InputAction]: ...


@dataclass
class _Pending[S]:
    """実行済みで、次の観測で画面変化と予測との差異を確定させる手。"""

    record: StepRecord
    before: Frame  # 操作の対象にした画面
    predicted: S


_WAITABLE = frozenset(
    {StopReason.UNKNOWN_SCREEN, StopReason.LOW_CONFIDENCE}
)  # 待って撮り直す対象(禁止画面は含めない)


def _recognition_detail(recognition: Recognition[Any]) -> str:
    """認識で止めた理由: 画面の種類と名前、信頼度、信頼できなかった要素。"""
    ui = recognition.ui
    problems = ",".join(recognition.low_confidence)
    return f"{ui.kind.value}:{ui.screen}:conf={recognition.confidence:.2f}" + (
        f":{problems}" if problems else ""
    )


class AgentRunner[S, M]:
    def __init__(
        self,
        *,
        plugin: GamePlugin[S, M],
        io: RecordingGameIo,
        detector: ChangeDetector,
        sink: RunSink,
        guard: SafetyGuard,
        config: RunnerConfig,
        run_id: str,
        mode: Mode,
        confirm: Callable[[M], bool] | None = None,
        initial_previous: S | None = None,
        resumed_from: str | None = None,
        clock: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = datetime.now,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if mode == "step" and confirm is None:
            raise ValueError("step モードには confirm(人の承認)が必要")
        self._plugin = plugin
        self._recognizer = plugin.recognizer()
        self._rules = plugin.rules()
        self._strategy = plugin.strategy()
        self._executor = plugin.executor()
        self._io = io
        self._detector = detector
        self._sink = sink
        self._guard = guard
        self._config = config
        self._run_id = run_id
        self._mode = mode
        self._confirm = confirm
        self._clock = clock
        self._now = now
        self._sleep = sleep

        self._steps_done = 0
        self._previous: S | None = initial_previous  # 途中再開では、保存した直前の局面
        self._resumed_from = resumed_from
        self._detail: str | None = None  # 止めた理由の詳細(StopReason の中身)
        # 失敗からの回復(docs: .steering の設計「失敗の回復」)。手が 1 つ成功したら全て忘れる
        self._failures = 0  # 続けて失敗した回数
        # 失敗は手の種類で数える。同じ種類の手は、別の引数でも同じ原因で失敗しやすい(手札の照合は、どの PlayBird にも効く)
        self._failed: list[type] = []  # 失敗した手の種類
        self._excluded: list[type] = []  # 2 回失敗して、候補から外した手の種類
        self._recoveries: list[dict[str, Any]] = []
        self._pending: _Pending[S] | None = None
        self._repeated = 0
        self._unchanged = 0
        self._waited_sec = 0.0
        self._result: str | None = None
        self._memory = b""  # 直近の認識を呼ぶ直前の状態(リプレイ用)

    def run(self) -> RunSummary:
        self._sink.start()
        started_at = self._now()
        try:
            reason = self._loop()
        finally:
            # 次の観測が無いまま終わった手は、画面変化を確認できていない(screen_changed=False)
            self._save_pending(diff=None, changed=False)
        summary = RunSummary(
            run_id=self._run_id,
            game=self._plugin.name,
            mode=self._mode,
            started_at=started_at,
            ended_at=self._now(),
            stop_reason=reason,
            result=self._result,
            steps=self._steps_done,
            detail=self._detail,
            resumed_from=self._resumed_from,
            recoveries=list(self._recoveries),
        )
        self._sink.save_summary(summary)
        return summary

    def _loop(self) -> StopReason:
        try:
            while True:
                reason = self._iterate()
                if reason is not None:
                    return reason
        except UserAbortError:
            self._save_stop_record(chosen=None)
            return StopReason.USER_ABORT
        except (SourceLostError, InputRejectedError) as e:
            self._detail = str(e)
            self._save_stop_record(chosen=None, detail=self._detail)
            return StopReason.SOURCE_LOST

    def _iterate(self) -> StopReason | None:
        if self._guard.abort_requested():
            return StopReason.USER_ABORT
        if self._steps_done >= self._config.step_limit:
            return StopReason.STEP_LIMIT

        self._memory = self._snapshot()  # 認識と実行が記憶を書き換えるので、先に固める
        started = self._clock()
        recognition = self._recognizer.observe(self._io, self._previous)
        recognize_ms = self._ms_since(started)
        frames = self._io.take_frames()

        self._flush_pending(frames, recognition)

        kind = recognition.ui.kind
        if kind is UiKind.WAITING:
            self._waited_sec += self._config.wait_poll_sec
            reason = self._guard.check_progress(
                steps_done=self._steps_done, repeated=0, unchanged=0, waited_sec=self._waited_sec
            )
            if reason is not None:
                self._save_stop_record(frames, recognition)
                return reason
            self._sleep(self._config.wait_poll_sec)
            return None
        self._waited_sec = 0.0

        if kind is UiKind.GAME_OVER:
            if recognition.state is not None:
                self._result = self._rules.outcome(recognition.state)
            self._save_stop_record(frames, recognition)
            return StopReason.GAME_OVER

        reason = self._guard.check_ui(recognition)
        if reason is not None:
            self._detail = _recognition_detail(recognition)
            if reason in _WAITABLE and self._absorb(
                step=self._steps_done + 1, kind="re-observe", reason=self._detail
            ):
                return None  # 遷移中などで読めなかった。入力は送らず、待って撮り直す
            self._save_stop_record(frames, recognition, detail=self._detail)
            return reason

        state = recognition.state
        assert state is not None  # check_ui が PLAYABLE の state=None を弾いている
        self._repeated = self._repeated + 1 if state == self._previous else 1
        reason = self._guard.check_progress(
            steps_done=self._steps_done,
            repeated=self._repeated,
            unchanged=self._unchanged,
            waited_sec=0.0,
        )
        if reason is not None:
            self._detail = f"repeated={self._repeated},unchanged={self._unchanged}"
            self._save_stop_record(frames, recognition, detail=self._detail)
            return reason
        self._previous = state

        legal = self._rules.legal_moves(state)
        if not legal:
            self._detail = f"no_legal_move:{recognition.ui.screen}"
            self._save_stop_record(frames, recognition, detail=self._detail)
            return StopReason.NO_LEGAL_MOVE

        candidates = [m for m in legal if type(m) not in self._excluded]
        if not candidates and self._excluded:
            # この決定に、他の種類の手が無い。外した種類も、一時的な失敗だったかもしれないので、戻してやり直す
            # (失敗の連続回数は数え続けるので、`recovery_limit` で必ず止まる)
            self._recoveries.append(
                {
                    "step": self._steps_done + 1,
                    "move": None,
                    "reason": "no_other_move",
                    "kind": "restore-excluded",
                }
            )
            self._excluded.clear()
            candidates = list(legal)
        if not candidates:
            self._detail = "all_moves_failed"
            self._save_stop_record(frames, recognition, detail=self._detail)
            return StopReason.UNKNOWN_SCREEN

        think_started = self._clock()
        budget = TimeBudget(self._config.think_budget_sec, self._clock)
        move = self._strategy.choose(state, candidates, budget)
        if move not in legal:
            raise ValueError(f"Strategy が合法手以外を返した: {move!r}")
        think_ms = self._ms_since(think_started)

        if self._mode == "step":
            assert self._confirm is not None
            if not self._confirm(move):
                self._save_stop_record(frames, recognition, chosen=move)
                return StopReason.USER_ABORT

        predicted = self._rules.apply(state, move)
        act_started = self._clock()
        try:
            result = self._executor.execute(self._io, state, move)
        except (UserAbortError, SourceLostError, InputRejectedError) as e:
            self._detail = str(e) or None
            self._save_stop_record(
                [*frames, *self._io.take_frames()],
                recognition,
                chosen=move,
                legal_count=len(legal),
                detail=self._detail,
            )
            return (
                StopReason.USER_ABORT if isinstance(e, UserAbortError) else StopReason.SOURCE_LOST
            )
        act_ms = self._ms_since(act_started)

        step = self._steps_done + 1
        exec_frames = self._io.take_frames()
        actions = self._io.take_actions()
        self._sink.save_memory(step, self._memory)
        record = StepRecord(
            run_id=self._run_id,
            step=step,
            frame_paths=self._sink.save_frames(step, [*frames, *exec_frames]),
            recognition=recognition_to_dict(recognition),
            legal_move_count=len(legal),
            chosen_move=jsonable(move),
            actions=[action_to_dict(a) for a in actions],
            predicted_diff=None,
            screen_changed=False,
            elapsed_ms={"recognize": recognize_ms, "think": think_ms, "act": act_ms},
        )
        if not result.success:
            self._detail = result.reason or "execution_failed"
            if self._recover_move(step, move, result):
                return None  # 盤面は確かめられる状態。次の観測から、やり直すか別の手を選ぶ
            record.detail = self._detail
            self._sink.save_step(record)
            return StopReason.UNKNOWN_SCREEN
        self._failures = 0
        self._failed.clear()
        self._excluded.clear()
        self._steps_done = step
        self._pending = _Pending(record, before=frames[-1], predicted=predicted)
        return None

    def _absorb(self, *, step: int, kind: str, reason: str, move: M | None = None) -> bool:
        """失敗を 1 回、回復として数える。上限を超えていたら False(止める)。入力は送らず、少し待つ。"""
        self._failures += 1
        if self._failures > self._config.recovery_limit:
            return False
        self._repeated = 0  # 回復のための読み直しは、同じ局面の繰り返し(進まない)に数えない
        self._recoveries.append(
            {
                "step": step,
                "move": None if move is None else type(move).__name__,
                "reason": reason,
                "kind": kind,
            }
        )
        self._io.take_frames()  # 失敗した試みの画像と入力は、次の手の記録に混ぜない
        self._io.take_actions()
        self._sleep(self._config.wait_poll_sec)
        return True

    def _recover_move(self, step: int, move: M, result: ExecutionResult) -> bool:
        """手の実行に失敗した後の回復。1 回目は読み直してやり直し、同じ種類の手が 2 回続けて失敗したら、その種類の手を外す(入力の途中なら取り消して戻す)。"""
        reason = result.reason or "execution_failed"
        again = type(move) in self._failed
        kind = "retry"
        if again:
            kind = "exclude"
            if result.actions and isinstance(self._executor, RecoverableExecutor):
                kind = "undo+exclude"
        if self._failures >= self._config.recovery_limit:
            return False
        if again and kind == "undo+exclude":
            assert isinstance(self._executor, RecoverableExecutor)
            if not self._executor.recover(self._io, result):
                self._detail = f"{reason};recover_failed"
                return False
        if not self._absorb(step=step, kind=kind, reason=reason, move=move):
            return False
        self._failed.append(type(move))
        if again:
            self._excluded.append(type(move))
        return True

    def _snapshot(self) -> bytes:
        plugin = self._plugin
        memory = plugin.snapshot_memory() if isinstance(plugin, ReplayablePlugin) else None
        return dump(Snapshot(self._previous, memory))

    def _flush_pending(self, frames: Sequence[Frame], recognition: Recognition[S]) -> None:
        """前の手の画面変化と予測との差異を確定して保存し、画面が変わらなかった連続回数を更新する。"""
        pending = self._pending
        if pending is None:
            return
        changed = True if not frames else self._detector.changed(pending.before, frames[0])
        self._unchanged = 0 if changed else self._unchanged + 1
        diff: dict[str, Any] | None = None
        if recognition.state is not None:
            diff = self._rules.diff(pending.predicted, recognition.state)
        self._save_pending(diff=diff, changed=changed)

    def _save_pending(self, *, diff: dict[str, Any] | None, changed: bool) -> None:
        pending = self._pending
        if pending is None:
            return
        pending.record.predicted_diff = jsonable(diff) if diff is not None else None
        pending.record.screen_changed = changed
        self._sink.save_step(pending.record)
        self._pending = None

    def _save_stop_record(
        self,
        frames: Sequence[Frame] | None = None,
        recognition: Recognition[S] | None = None,
        *,
        chosen: M | None = None,
        legal_count: int = 0,
        detail: str | None = None,
    ) -> None:
        """止めた原因の画像とログを残す(操作は送らない)。"""
        step = self._steps_done + 1
        taken = list(frames) if frames is not None else self._io.take_frames()
        overlay = None
        if recognition is not None and taken:
            overlay = self._recognizer.debug_overlay(taken[-1], recognition)
        if recognition is not None:
            self._sink.save_memory(step, self._memory)
        record = StepRecord(
            run_id=self._run_id,
            step=step,
            frame_paths=self._sink.save_frames(step, taken, overlay),
            recognition=recognition_to_dict(recognition) if recognition is not None else {},
            legal_move_count=legal_count,
            chosen_move=jsonable(chosen) if chosen is not None else None,
            actions=[action_to_dict(a) for a in self._io.take_actions()],
            predicted_diff=None,
            screen_changed=False,
            detail=detail,
        )
        self._sink.save_step(record)

    def _ms_since(self, started: float) -> int:
        return int((self._clock() - started) * 1000)
