"""市民12体の見た目。服の色の分布で個体を区別する。

駒は画面の位置によって傾きと位置が少しずれるので、形の照合ではなく、背景(通り・影・屋根・輪)を
除いた画素の色の分布を比べる。参照の分布は `data/citizens.json`(`scripts.kna.build_templates` で作る)。
"""

import json
from functools import cache
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.plugins.kna.logic.models import CITIZEN_IDS

CITIZENS_PATH = Path(__file__).resolve().parents[1] / "data" / "citizens.json"
RADIUS = 26
LIFT = 6  # 駒の胴は、輪の中心より少し上にある
BINS = 75  # 色相12×彩度2×明度3 と、無彩色の明度3

Feature = NDArray[np.float64]


def feature(image: NDArray[np.uint8], x: int, y: int) -> Feature:
    """輪の中心 (x, y) の駒の、色の分布(合計1)。"""
    cy = y - LIFT
    patch = image[cy - RADIUS : cy + RADIUS + 1, x - RADIUS : x + RADIUS + 1]
    hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV).astype(int)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    yy, xx = np.mgrid[-RADIUS : RADIUS + 1, -RADIUS : RADIUS + 1]
    keep = np.hypot(xx, yy) <= RADIUS
    keep &= ~((s < 45) & (v > 90))  # 通りと影
    keep &= ~((h >= 9) & (h <= 17) & (s > 140) & (v > 190))  # 屋根
    keep &= ~((h >= 21) & (h <= 36) & (s > 150) & (v > 190))  # 市民の輪
    h, s, v = h[keep], s[keep], v[keep]
    result = np.zeros(BINS)
    colored = (s >= 60) & (v >= 40)
    hue = ((h[colored] + 7) % 180) // 15
    index = hue * 6 + (s[colored] >= 170) * 3 + np.digitize(v[colored], [100, 175])
    np.add.at(result, index, 1)
    np.add.at(result, 72 + np.digitize(v[~colored], [60, 130]), 1)
    return np.asarray(result / max(1.0, float(result.sum())), dtype=np.float64)


@cache
def references(path: Path = CITIZENS_PATH) -> dict[int, tuple[str, tuple[Feature, ...]]]:
    """市民の番号 → (呼び名, 参照の分布)。"""
    data = json.loads(path.read_text(encoding="utf-8"))
    result = {
        int(c["id"]): (
            str(c["name"]),
            tuple(np.asarray(f, dtype=np.float64) for f in c["features"]),
        )
        for c in data["citizens"]
    }
    if set(result) != set(CITIZEN_IDS):
        raise ValueError(f"市民の参照が12体そろっていない: {sorted(result)}")
    return result


def similarities(found: Feature) -> dict[int, float]:
    """各市民との似かた(0〜1。分布の重なり。参照の中で最も近いもの)。"""
    return {
        number: max(float(np.minimum(found, ref).sum()) for ref in refs)
        for number, (_, refs) in references().items()
    }


def citizen_name(number: int) -> str:
    return references()[number][0]
