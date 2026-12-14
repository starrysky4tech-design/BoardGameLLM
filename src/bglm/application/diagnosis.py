"""停止した画面の大まかな分類。記録用で、結果を入力の判断に使わない(docs/02「VlmClient」)。"""

from typing import Literal, get_args

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel

from bglm.core.models import StopReason
from bglm.core.protocols import VlmClient

ScreenKind = Literal["menu", "play", "dialog", "result"]

KIND_LABELS: dict[ScreenKind, str] = {
    "menu": "タイトル、メニュー、対局を始める前の設定の画面",
    "play": "対局中の盤面。手前に確認の箱は出ていない",
    "dialog": "手前に箱(小さなウィンドウ)が出ていて、文章とボタンがある",
    "result": "対局が終わった後の勝敗や得点の画面",
}

# 2026-12-13 の測定で使った指示文。変えるときは測り直す
PROMPT = "ボードゲームのアプリの画面です。次のどれか 1 つを JSON で答えてください。\n" + "\n".join(
    f"{kind}: {KIND_LABELS[kind]}" for kind in get_args(ScreenKind)
)

# 画面を読めずに止まった理由。終局や緊急停止では分類しない
DIAGNOSABLE_REASONS = frozenset(
    {
        StopReason.UNKNOWN_SCREEN,
        StopReason.LOW_CONFIDENCE,
        StopReason.NO_SCREEN_CHANGE,
        StopReason.REPEATED_STATE,
    }
)


class ScreenDiagnosis(BaseModel):
    kind: ScreenKind


def classify_screen(client: VlmClient, image: NDArray[np.uint8]) -> ScreenKind:
    return client.ask(image, PROMPT, ScreenDiagnosis).kind
