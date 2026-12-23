"""手元の常用労働者の人数を、束の広がりから読む。

いちばん右の札の絵を探し、その位置から人数を数える。札が見当たらなければ 0 人、
似ているが確かでないもの、目の位置から外れたものは None。
契約労働者の束は、まだ観測していないので読まない。
"""

import numpy as np
from numpy.typing import NDArray

from bglm.core.models import Point
from bglm.plugins.manhattan.logic.board import MAX_PER_ROLE
from bglm.plugins.manhattan.logic.models import Role
from bglm.plugins.manhattan.vision import layout
from bglm.plugins.manhattan.vision.card_reading import Templates
from bglm.plugins.manhattan.vision.workers_reading import Token
from bglm.toolkit.matching import best_match

FOUND = 0.8
ABSENT = 0.55  # これ未満なら札は無い
MARGIN = 6
OFF_STEP_LIMIT = 0.35


def read_stack(
    image: NDArray[np.uint8], at: Point, shift: tuple[int, int], template: NDArray[np.uint8]
) -> int | None:
    h, w = template.shape[:2]
    left = at.x + shift[0] - w // 2 - MARGIN
    right = at.x + shift[0] + round((MAX_PER_ROLE - 1) * layout.STACK_STEP) + w // 2 + MARGIN
    top = at.y + shift[1] - h // 2 - MARGIN
    bottom = top + h + 2 * MARGIN
    if left < 0 or top < 0 or bottom > image.shape[0] or right > image.shape[1]:
        return None
    match = best_match(image[top:bottom, left:right], template)
    if match.score < ABSENT:
        return 0
    if match.score < FOUND:
        return None
    position = (left + match.x + w / 2 - at.x - shift[0]) / layout.STACK_STEP
    value = int(round(position))
    if not 0 <= value < MAX_PER_ROLE or abs(position - value) > OFF_STEP_LIMIT:
        return None
    return value + 1


def read_supply(
    image: NDArray[np.uint8],
    token: Token,
    shift: tuple[int, int],
    templates: Templates,
) -> dict[Role, int | None]:
    """token は持ち主の色(自分は青)。"""
    stacks = layout.OWN_STACKS if token is Token.BLUE else layout.OPPONENT_STACKS
    return {
        role: read_stack(image, at, shift, templates[f"{token.value}_{role.value}"])
        for role, at in stacks.items()
    }
