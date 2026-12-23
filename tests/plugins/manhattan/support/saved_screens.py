"""保存画面を順に返す入出力。画面とテンプレートは Git 管理外なので、無ければ飛ばす。"""

from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
import pytest

from bglm.core.models import Frame, InputAction

ROOT = Path(__file__).resolve().parents[4]
SCREENS = ROOT / "datasets" / "raw" / "manhattan"
ASSETS = ROOT / "assets" / "manhattan"


class FakeIo:
    def __init__(self, *names: str) -> None:
        self.frames = []
        for name in names:
            path = SCREENS / f"{name}.png"
            if not path.exists() or not (ASSETS / "tokens").exists():
                pytest.skip(f"素材が無い(Git管理外): {name}")
            image = np.asarray(cv2.imread(str(path)), dtype=np.uint8)
            self.frames.append(Frame.from_image(image, datetime(2026, 12, 23)))
        self.sent: list[InputAction] = []

    def capture(self) -> Frame:
        return self.frames.pop(0) if len(self.frames) > 1 else self.frames[0]

    def perform(self, action: InputAction) -> None:
        self.sent.append(action)
