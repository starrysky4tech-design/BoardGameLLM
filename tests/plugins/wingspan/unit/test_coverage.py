"""coverage 道具のテスト: 手の種類と回復の集計、重複しない書き込み。"""

import json
from pathlib import Path

from scripts.wingspan import coverage


def _make_run(root: Path, name: str, game: str, moves: list[str | None]) -> Path:
    run = root / name
    (run / "steps").mkdir(parents=True)
    summary = {
        "run_id": name,
        "game": game,
        "stop_reason": "game_over",
        "detail": None,
        "resumed_from": None,
        "steps": len(moves),
        "recoveries": [
            {"step": 2, "move": "PlayBird", "reason": "hand_zoom_stuck", "kind": "retry"}
        ],
    }
    (run / "run.json").write_text(json.dumps(summary), encoding="utf-8")
    for i, m in enumerate(moves, 1):
        step = run / "steps" / f"{i:06d}"
        step.mkdir()
        chosen = {"type": m} if m else None
        (step / "step.json").write_text(json.dumps({"chosen_move": chosen}), encoding="utf-8")
    return run


def test_summarize_counts_moves_and_recoveries(tmp_path: Path) -> None:
    run = _make_run(tmp_path, "r1-wingspan", "wingspan", ["PlayBird", "LayEgg", "PlayBird", None])
    row = coverage.summarize_run(run)
    assert row is not None
    assert row["moves"] == {"LayEgg": 1, "PlayBird": 2}
    assert row["recoveries"] == {"PlayBird:hand_zoom_stuck": 1}


def test_other_games_and_unfinished_runs_are_skipped(tmp_path: Path) -> None:
    other = _make_run(tmp_path, "r2-wingspan", "monopoly", ["X"])
    assert coverage.summarize_run(other) is None
    unfinished = _make_run(tmp_path, "r3-wingspan", "wingspan", ["X"])
    (unfinished / "run.json").unlink()
    assert coverage.summarize_run(unfinished) is None


def test_merge_replaces_the_same_run_and_keeps_pruned_ones(tmp_path: Path) -> None:
    out = tmp_path / "out" / "coverage.jsonl"
    assert coverage.merge(out, [{"run_id": "a", "steps": 1}, {"run_id": "b", "steps": 2}]) == 2
    # 実行の記録が消えた(a が無い)後でも、a の行は残り、b は上書きされる
    assert coverage.merge(out, [{"run_id": "b", "steps": 3}]) == 2
    rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert rows == [{"run_id": "a", "steps": 1}, {"run_id": "b", "steps": 3}]
