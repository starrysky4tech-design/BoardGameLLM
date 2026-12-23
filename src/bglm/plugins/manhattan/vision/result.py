"""終局の読み取り。終局の専用画面は無く、左上の記録に勝者の行が出るだけ。"""

import re

import numpy as np
from numpy.typing import NDArray

from bglm.plugins.manhattan.vision import layout
from bglm.toolkit.ocr_reader import recognize

_WINS = re.compile(r"P\s*([12])\s*[:;.]?\s*Wins", re.IGNORECASE)


def read_winner(image: NDArray[np.uint8]) -> int | None:
    """勝者の番号(P1 が 0)。勝者の行が無ければ None。"""
    for line in recognize(image, layout.LOG_BOX, 1):
        found = _WINS.search(line.text)
        if found:
            return int(found.group(1)) - 1
    return None
