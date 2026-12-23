"""労働者の札の役割(肉体労働者・科学者・技師)を、手元の札と同じ絵の照合で読む。"""

import numpy as np
from numpy.typing import NDArray

from bglm.plugins.manhattan.logic.models import Role
from bglm.plugins.manhattan.vision import layout
from bglm.plugins.manhattan.vision.card_reading import Templates
from bglm.plugins.manhattan.vision.workers_reading import Token
from bglm.toolkit.matching import match_score

ROLE_THRESHOLD = 0.85  # 実画面で、本人の色は 0.93 以上、別の色は 0.79 以下
ROLE_MARGIN = 0.05
# 建設のマスは札が重なる。左端の列だけでも照合する。細い列では別の役割の点も上がる
# (実画面で、本人は 0.94 以上、別の役割は 0.845 以下)
CONSTRUCTION_WIDTHS = (30, 16, 12)
CONSTRUCTION_THRESHOLD = 0.8
CONSTRUCTION_MARGIN = 0.08


def _pick(scores: dict[Role, float], threshold: float, margin: float) -> Role | None:
    best, *rest = sorted(scores, key=lambda r: scores[r], reverse=True)
    if scores[best] < threshold or scores[best] - scores[rest[0]] < margin:
        return None
    return best


def read_role(
    image: NDArray[np.uint8], x: int, y: int, token: Token, templates: Templates
) -> Role | None:
    """(x, y) を中心とする札の役割。"""
    w, h = layout.SLOT_SIZE
    patch = image[max(0, y - h // 2 - 7) : y + h // 2 + 7, max(0, x - w // 2 - 4) : x + w // 2 + 4]
    scores = {r: match_score(patch, templates[f"{token.value}_{r.value}"]) for r in Role}
    return _pick(scores, ROLE_THRESHOLD, ROLE_MARGIN)


def read_construction_role(
    image: NDArray[np.uint8], shift: tuple[int, int], token: Token, templates: Templates
) -> Role | None:
    """建設のマスにいる token の色の労働者の役割(色ごとに 1 人ぶん)。"""
    x0, y0, x1, y1 = layout.CONSTRUCTION_AREA
    dx, dy = shift
    patch = image[max(0, y0 + dy - 10) : y1 + dy + 10, max(0, x0 + dx) : x1 + dx]
    scores = {
        r: max(
            match_score(patch, templates[f"{token.value}_{r.value}"][:, :width])
            for width in CONSTRUCTION_WIDTHS
        )
        for r in Role
    }
    return _pick(scores, CONSTRUCTION_THRESHOLD, CONSTRUCTION_MARGIN)
