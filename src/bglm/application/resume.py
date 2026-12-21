"""止まった実行の続きから、同じ対局を動かす(途中再開)。

実行ログには、手ごとに「認識を呼ぶ直前の状態」(直前の局面とプラグインの記憶)が残っている(`snapshot.py`)。
最後に保存した状態を読み戻せば、止まった手の直前まで戻れる。続きの最初の観測は、画面から読み直す。
画面とずれた記憶は、通常の観測と同じように画面の読み取りで上書きされる。
停止の原因を直した後に、対局を捨てずに続けるために使う。再開した実行は、完走の数には入れない(`RunSummary.resumed_from`)。
"""

from dataclasses import dataclass
from typing import Any

from bglm.application.snapshot import SnapshotError, load
from bglm.core.errors import BglmError
from bglm.core.protocols import GamePlugin, ReplayablePlugin, RunReader


class ResumeError(BglmError):
    """続きから動かせない(ログが無い、保存した状態が無い・読めないなど)。"""


@dataclass(frozen=True)
class ResumePoint:
    run_id: str
    step: int  # 状態を読み戻した手(止まった手)
    previous: Any  # 実行ループが持つ直前の局面


def restore_for_resume(plugin: GamePlugin[Any, Any], reader: RunReader, run_id: str) -> ResumePoint:
    """run_id の最後に保存した状態を、プラグインに読み戻す。"""
    if not reader.has_run(run_id):
        raise ResumeError(f"実行ログが無い: {run_id}")
    if not isinstance(plugin, ReplayablePlugin):
        raise ResumeError(f"{plugin.name} は記憶を出し入れできないので、途中再開できない")
    for record in sorted(reader.steps(run_id), key=lambda r: r.step, reverse=True):
        data = reader.memory(run_id, record.step)
        if data is None:
            continue
        try:
            snapshot = load(data)
        except SnapshotError as e:
            raise ResumeError(f"手 {record.step}: {e}") from e
        if snapshot.memory is None:
            raise ResumeError(f"手 {record.step}: プラグインの記憶が保存されていない")
        plugin.restore_memory(snapshot.memory)
        return ResumePoint(run_id, record.step, snapshot.previous)
    raise ResumeError(f"{run_id} に、保存した状態が無い(古い実行ログ)")
