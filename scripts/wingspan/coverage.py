"""実行の記録(runs/)から、通った手の種類と回復を、消えない集計(coverage.jsonl)へ写す。

実行の記録は、総量の上限を超えると古いものから消える。フェーズ B の確認(どの場面を実機で通したか)が
後から追えるように、1 局ごとに、手の種類ごとの回数と停止・回復の概要を 1 行にして残す。
同じ run_id は、再実行しても重複しない(上書き)。

使い方: uv run python -m scripts.wingspan.coverage [--runs runs] [--out datasets/raw/wingspan/coverage.jsonl]
"""

import argparse
import collections
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

DEFAULT_RUNS = Path("runs")
DEFAULT_OUT = Path("datasets/raw/wingspan/coverage.jsonl")


def summarize_run(run_dir: Path) -> dict[str, Any] | None:
    """1 局の概要。run.json が無い(実行中)・ゲームが違うときは None。"""
    summary_path = run_dir / "run.json"
    if not summary_path.exists():
        return None
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    if summary.get("game") != "wingspan":
        return None
    moves: collections.Counter[str] = collections.Counter()
    for step in sorted((run_dir / "steps").glob("*/step.json")):
        chosen = json.loads(step.read_text(encoding="utf-8")).get("chosen_move")
        if isinstance(chosen, dict) and chosen.get("type"):
            moves[str(chosen["type"])] += 1
    recoveries = collections.Counter(
        f"{r.get('move')}:{r.get('reason')}" for r in summary.get("recoveries", [])
    )
    return {
        "run_id": summary["run_id"],
        "stop_reason": summary.get("stop_reason"),
        "detail": summary.get("detail"),
        "resumed_from": summary.get("resumed_from"),
        "steps": summary.get("steps"),
        "moves": dict(sorted(moves.items())),
        "recoveries": dict(sorted(recoveries.items())),
    }


def merge(out: Path, rows: Sequence[dict[str, Any]]) -> int:
    """既存の行に rows を重ねる(run_id が同じなら置き換え)。書いた行数を返す。"""
    known: dict[str, dict[str, Any]] = {}
    if out.exists():
        for line in out.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                known[row["run_id"]] = row
    for row in rows:
        known[row["run_id"]] = row
    out.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(known[k], ensure_ascii=False) + "\n" for k in sorted(known))
    out.write_text(text, encoding="utf-8")
    return len(known)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, default=DEFAULT_RUNS)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    rows = [r for d in sorted(args.runs.glob("*-wingspan")) if (r := summarize_run(d))]
    total = merge(args.out, rows)
    print(f"{len(rows)} 局を写した。{args.out} は計 {total} 局")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
