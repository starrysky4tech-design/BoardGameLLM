"""ログの窓(`Screen.LOG`)の文章を、上の行から読む。

窓に収まる行だけを読む。画面の外へ流れた行は、この読み取りには含まれない。
"""

import numpy as np
from numpy.typing import NDArray

from bglm.plugins.manhattan.vision import layout
from bglm.toolkit.ocr_reader import RawLine, recognize

ROW_HEIGHT = 30  # これより近い上端は同じ行(行の間隔は約 53)


LEFT_MARGIN = 250  # ログの行は左端(x 約 215)から始まる。暗くなった盤の文字は右にある


def read_log(image: NDArray[np.uint8]) -> list[str]:
    rows: list[list[RawLine]] = []
    for line in sorted(recognize(image, layout.LOG_AREA, 1), key=lambda r: r.y):
        if rows and line.y - rows[-1][0].y < ROW_HEIGHT:
            rows[-1].append(line)
        else:
            rows.append([line])
    ordered = (sorted(row, key=lambda r: r.x) for row in rows)
    return [" ".join(part.text for part in row) for row in ordered if row[0].x < LEFT_MARGIN]
