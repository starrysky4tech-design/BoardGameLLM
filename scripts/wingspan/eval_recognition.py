"""手で付けた正解ラベル(datasets/eval/wingspan/*.json)と、画面の読み取りを比べる(docs/01 の正答率)。

ラベル: {"file": "173b.png", "screen": "mat", "elements": {"cubes": 1, ...}, "method": "目視"}
`screen` は全件、`elements` は人が目で確かめた要素だけに付ける。要素は添字の前の名前ごとに集計する。
`WingspanRecognizer` は追跡の状態を持つので、`bglm eval` ではなく、状態なしで読む部分(describe)を使う。

使い方:
    uv run python -m scripts.wingspan.eval_recognition datasets/raw/wingspan/feasibility datasets/eval/wingspan
"""

import argparse
import json
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.plugins.wingspan.vision.describe import describe_reading, read_frame
from bglm.plugins.wingspan.vision.recognizer import WingspanRecognizer


def evaluate(src: Path, labels: Path) -> tuple[dict[str, list[int]], list[str], int]:
    """(要素名 -> [正解数, 総数], 外れの一覧, 画面の数)。"""
    stats: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    misses: list[str] = []
    cases = 0
    recognizer = WingspanRecognizer()
    for path in sorted(labels.glob("*.json")):
        label = json.loads(path.read_text(encoding="utf-8"))
        loaded = cv2.imread(str(src / label["file"]))
        if loaded is None:
            misses.append(f"{path.stem}: 画像が無い")
            continue
        image: NDArray[np.uint8] = loaded.astype(np.uint8)
        reading = read_frame(image, recognizer)
        cases += 1
        ok = reading.screen == label["screen"]
        stats["screen"][0] += int(ok)
        stats["screen"][1] += 1
        if not ok:
            misses.append(f"{path.stem}: 画面 {reading.screen} (正解 {label['screen']})")
        actual = describe_reading(reading)
        for key, want in label.get("elements", {}).items():
            ok = actual.get(key) == want
            group = key.split("[", 1)[0]
            stats[group][0] += int(ok)
            stats[group][1] += 1
            if not ok:
                misses.append(f"{path.stem}: {key} {actual.get(key)!r} (正解 {want!r})")
    return stats, misses, cases


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("src", type=Path)
    parser.add_argument("labels", type=Path)
    args = parser.parse_args()
    stats, misses, cases = evaluate(args.src, args.labels)
    print(f"画面 {cases} 枚")
    for group, (hit, total) in sorted(stats.items()):
        print(f"  {group:<14} {hit}/{total} = {hit / total:.1%}")
    for m in misses:
        print("  外れ:", m)


if __name__ == "__main__":
    main()
