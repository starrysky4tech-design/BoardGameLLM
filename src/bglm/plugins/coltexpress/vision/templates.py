"""テンプレートの読み込み。画像は scripts/coltexpress/build_templates.py が記録画面から作る(グレースケール)。"""

from functools import cache
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.core.errors import ConfigError
from bglm.toolkit.images import load_image

TEMPLATE_ROOT = Path(__file__).resolve().parent.parent / "data" / "templates"


@cache
def load_group(group: str) -> dict[str, NDArray[np.uint8]]:
    """`data/templates/<group>/*.png`。名前の `-` より後ろは、同じ種類の別の見本を区別する添字。"""
    found: dict[str, NDArray[np.uint8]] = {}
    for path in sorted((TEMPLATE_ROOT / group).glob("*.png")):
        image = load_image(path, cv2.IMREAD_GRAYSCALE)
        if image is not None:
            found[path.stem] = image
    if not found:
        raise ConfigError(f"テンプレートが無い: {TEMPLATE_ROOT / group}")
    return found


def kind_of(name: str) -> str:
    return name.split("-")[0]


BLACK_MAX = 8  # イベントの絵などの純黒
WHITE_MIN = 200  # 見出しの白い文字(BGR の最小)


def black_mask(image: NDArray[np.uint8]) -> NDArray[np.uint8]:
    """ほぼ黒の画素を 255 にする。半透明の背景に左右されない。"""
    return np.where(image.max(axis=2) < BLACK_MAX, 255, 0).astype(np.uint8)


def white_mask(image: NDArray[np.uint8]) -> NDArray[np.uint8]:
    """白に近い画素を 255 にする。"""
    return np.where(image.min(axis=2) > WHITE_MIN, 255, 0).astype(np.uint8)
