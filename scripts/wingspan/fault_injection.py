"""模擬の端末で、実行ループを最後まで回し、故障(誤読・画面の遅れ・実行の失敗)を混ぜて、停止の理由を集計する。

使い方: uv run python -m scripts.wingspan.fault_injection [--games 100] [--unknown 0.02] [--pre 0.01] [--mid 0.01]

実機の前に、実行ループと回復処理(`recovery_limit`)の弱点を洗い出す。画面と OCR は使わない。
本物のルールと盤面で 1 局を回し、認識と実行の結果だけを偽にする(画面の認識の誤りは、保存画面のテストで確かめる)。
故障は、実機の停止の記録(2026-12-15 以降の 18 回)から、次の 3 種類にした:
- 認識が不明になる(遷移中、信頼度不足): 1〜`burst` 回の観測の間、続けて不明になる
- 手の実行が、入力を送る前に失敗する(手札の照合、位置の取得)
- 手の実行が、入力の途中で失敗する(想定外の画面)
どれも一時的(次の試みでは成功する)。`bad_moves` に挙げた手の種類は、いつも入力の途中で失敗する(未対応の手の模擬)。
"""

import argparse
import collections
import random
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import numpy as np

from bglm.application.runner import AgentRunner
from bglm.application.safety import AbortFlag, SafetyGuard
from bglm.core.config import RunnerConfig
from bglm.core.models import (
    ExecutionResult,
    Frame,
    InputAction,
    Point,
    Recognition,
    RunSummary,
    StepRecord,
    StopReason,
    Tap,
    TimeBudget,
    UiKind,
    UiState,
)
from bglm.plugins.wingspan.logic.cards import default_table
from bglm.plugins.wingspan.logic.rules import WingspanRules
from bglm.plugins.wingspan.logic.setup import initial_state
from bglm.plugins.wingspan.logic.state import Move, WingspanState

NOW = datetime(2026, 12, 21, 12, 0, 0)
ME = 0


@dataclass(frozen=True)
class Faults:
    unknown: float = 0.0  # 観測ごとに、認識が不明になり始める確率
    burst: int = 2  # 不明が続く観測の最大の回数(1〜burst 回)
    pre: float = 0.0  # 手ごとに、入力の前に失敗する確率
    mid: float = 0.0  # 手ごとに、入力の途中で失敗する確率
    bad_moves: frozenset[str] = frozenset()  # いつも入力の途中で失敗する手の種類
    unrecoverable: float = 0.0  # 取り消し(recover)が、戻せない確率


@dataclass
class World:
    """模擬の対局。真の盤面を持ち、相手の手番は無作為に進める。"""

    seed: int
    faults: Faults
    rules: WingspanRules = field(init=False)
    state: WingspanState = field(init=False)
    rng: random.Random = field(init=False)
    unknown_left: int = 0
    injected: collections.Counter[str] = field(default_factory=collections.Counter)

    def __post_init__(self) -> None:
        table = default_table()
        self.rules = WingspanRules(table, me=ME)
        self.state = initial_state(table, self.seed)
        self.rng = random.Random(self.seed * 7919 + 1)  # 故障と相手の手の乱数

    def advance_opponent(self) -> None:
        while not self.rules.is_terminal(self.state) and self.state.to_move != ME:
            legal = self.rules.legal_moves(self.state)
            self.state = self.rules.apply(self.state, self.rng.choice(legal))


class SimIo:
    def __init__(self) -> None:
        self._frames: list[Frame] = []
        self._actions: list[InputAction] = []
        self._n = 0

    def capture(self) -> Frame:
        self._n += 1
        frame = Frame.from_image(np.full((8, 8, 3), self._n % 250, dtype=np.uint8), NOW)
        self._frames.append(frame)
        return frame

    def perform(self, action: InputAction) -> None:
        self._actions.append(action)

    def take_frames(self) -> list[Frame]:
        frames, self._frames = self._frames, []
        return frames

    def take_actions(self) -> list[InputAction]:
        actions, self._actions = self._actions, []
        return actions


class SimRecognizer:
    def __init__(self, world: World) -> None:
        self._w = world

    def observe(self, io: Any, previous: WingspanState | None) -> Recognition[WingspanState]:
        w = self._w
        io.capture()
        f = w.faults
        if w.unknown_left == 0 and w.rng.random() < f.unknown:
            w.unknown_left = w.rng.randint(1, f.burst)
        if w.unknown_left > 0:
            w.unknown_left -= 1
            w.injected["unknown"] += 1
            return Recognition(UiState(UiKind.UNKNOWN, "my_turn"), None, 0.3, ("sim",))
        w.advance_opponent()
        if w.rules.is_terminal(w.state):
            return Recognition(UiState(UiKind.GAME_OVER, "game_over"), w.state, 1.0)
        return Recognition(UiState(UiKind.PLAYABLE, "my_turn"), w.state, 1.0)

    def debug_overlay(self, frame: Frame, result: Recognition[WingspanState]) -> Any:
        return frame.image


class SimStrategy:
    def __init__(self, world: World) -> None:
        self._rng = random.Random(world.seed * 31 + 5)

    def choose(self, state: WingspanState, legal: Sequence[Move], budget: TimeBudget) -> Move:
        return self._rng.choice(list(legal))


class SimExecutor:
    def __init__(self, world: World) -> None:
        self._w = world
        self.recovers = 0

    def execute(self, io: Any, state: WingspanState, move: Move) -> ExecutionResult:
        w, f = self._w, self._w.faults
        name = type(move).__name__
        if name in f.bad_moves:
            w.injected["bad_move"] += 1
            io.perform(Tap(Point(1, 1)))
            return ExecutionResult(False, f"unsupported_in_sim:{name}", (Tap(Point(1, 1)),))
        roll = w.rng.random()
        if roll < f.pre:
            w.injected["pre"] += 1
            return ExecutionResult(False, "hand_mismatch:sim")
        if roll < f.pre + f.mid:
            w.injected["mid"] += 1
            io.perform(Tap(Point(1, 1)))
            return ExecutionResult(False, "step_1_failed:sim", (Tap(Point(1, 1)),))
        io.perform(Tap(Point(2, 2)))
        w.state = w.rules.apply(w.state, move)
        return ExecutionResult(True, actions=(Tap(Point(2, 2)),))

    def recover(self, io: Any, result: ExecutionResult) -> bool:
        self.recovers += 1
        return self._w.rng.random() >= self._w.faults.unrecoverable


class SimPlugin:
    name = "wingspan-sim"

    def __init__(self, world: World) -> None:
        self._recognizer = SimRecognizer(world)
        self._rules = world.rules
        self._strategy = SimStrategy(world)
        self._executor = SimExecutor(world)

    def recognizer(self) -> SimRecognizer:
        return self._recognizer

    def rules(self) -> WingspanRules:
        return self._rules

    def strategy(self) -> SimStrategy:
        return self._strategy

    def executor(self) -> SimExecutor:
        return self._executor

    def vlm_profile(self) -> None:
        return None


class AlwaysChanged:
    def changed(self, before: Frame, after: Frame, region: object = None) -> bool:
        return True


class ListSink:
    def __init__(self) -> None:
        self.steps: list[StepRecord] = []

    def start(self) -> None: ...

    def save_frames(self, step: int, frames: Sequence[Frame], overlay: Any = None) -> list[str]:
        return [f"steps/{step:06d}/frame_{i:02d}.png" for i in range(1, len(frames) + 1)]

    def save_memory(self, step: int, data: bytes) -> None: ...

    def save_step(self, record: StepRecord) -> None:
        self.steps.append(record)

    def save_summary(self, summary: RunSummary) -> None: ...


@dataclass(frozen=True)
class GameRun:
    seed: int
    summary: RunSummary
    injected: dict[str, int]

    @property
    def completed(self) -> bool:
        return self.summary.stop_reason is StopReason.GAME_OVER

    @property
    def stop_key(self) -> str:
        s = self.summary
        return f"{s.stop_reason.value}:{(s.detail or '').split(':')[0]}"


def run_game(seed: int, faults: Faults, recovery_limit: int) -> GameRun:
    world = World(seed, faults)
    plugin = SimPlugin(world)
    config = RunnerConfig(recovery_limit=recovery_limit, step_limit=5000)
    flag = AbortFlag()
    runner: AgentRunner[WingspanState, Move] = AgentRunner(
        plugin=plugin,
        io=SimIo(),
        detector=AlwaysChanged(),
        sink=ListSink(),
        guard=SafetyGuard(config, flag),
        config=config,
        run_id=f"sim-{seed}",
        mode="auto",
        clock=lambda: 0.0,
        now=lambda: NOW,
        sleep=lambda _s: None,
    )
    return GameRun(seed, runner.run(), dict(world.injected))


def summarize(runs: Sequence[GameRun]) -> dict[str, Any]:
    stops = collections.Counter(r.stop_key for r in runs if not r.completed)
    recoveries = collections.Counter(rec["kind"] for r in runs for rec in r.summary.recoveries)
    return {
        "games": len(runs),
        "completed": sum(r.completed for r in runs),
        "stops": dict(stops.most_common()),
        "recoveries": dict(recoveries),
        "injected": dict(
            sum((collections.Counter(r.injected) for r in runs), collections.Counter())
        ),
        "avg_steps": round(sum(r.summary.steps for r in runs) / max(1, len(runs)), 1),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--games", type=int, default=60)
    parser.add_argument("--unknown", type=float, default=0.02)
    parser.add_argument("--pre", type=float, default=0.01)
    parser.add_argument("--mid", type=float, default=0.01)
    parser.add_argument(
        "--bad", default="", help="いつも失敗する手の種類(カンマ区切り。例: PlayBird)"
    )
    args = parser.parse_args()
    faults = Faults(
        unknown=args.unknown,
        pre=args.pre,
        mid=args.mid,
        bad_moves=frozenset(m for m in args.bad.split(",") if m),
    )
    for limit in (0, 3):
        runs = [run_game(seed, faults, limit) for seed in range(args.games)]
        print(f"recovery_limit={limit}: {summarize(runs)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
