"""画面の種類の判別。"""

from enum import StrEnum
from functools import cache
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.plugins.kna.vision import layout
from bglm.toolkit.images import Box, crop, load_image
from bglm.toolkit.matching import match_score
from bglm.toolkit.screen import has_size

TEMPLATE_DIR = Path(__file__).resolve().parents[1] / "data" / "templates"
THRESHOLD = 0.85
CHECK_THRESHOLD = 0.8
# ボタンの白い絵。足跡・登り降り・押す・手かせ・剣と、確認のチェック
BUTTON_SHAPES = ("icon_move", "icon_climb", "icon_push", "icon_cuffs", "icon_sword", "check")
GREY_SATURATION = 60  # 砂時計の地。自分の手番は橙(225前後)、相手の手番は灰色(0)
LIT_VALUE = 120  # 暗殺者の肖像の明るさの中央値。相手の手番は148、自分の手番は88
BUTTON_PIXELS = 2000  # 通常の盤面は青が70px以下・緑が20px以下。ボタンがあると3400px以上


class Screen(StrEnum):
    BOARD = "board"
    OBLIQUE = "oblique"
    OPPONENT = "opponent"
    ANIMATING = "animating"  # 自分の手の演出中(砂時計が灰色になる)
    BANNER = "banner"
    END_TURN = "end_turn"
    LOST = "lost"
    WON = "won"
    SETUP = "setup"
    TITLE = "title"
    GOOD_GAME = "good_game"
    OPTIONS = "options"
    UNKNOWN = "unknown"


@cache
def template(name: str) -> NDArray[np.uint8]:
    image = load_image(TEMPLATE_DIR / f"{name}.png")
    if image is None:
        raise FileNotFoundError(f"テンプレートが無い: {name}")
    return image


def score(image: NDArray[np.uint8], name: str, box: Box | None = None) -> float:
    return match_score(crop(image, box or layout.SCREEN_BOXES[name]), template(name))


def white_mask(image: NDArray[np.uint8]) -> NDArray[np.uint8]:
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    return np.asarray(cv2.inRange(hsv, (0, 0, 235), (180, 25, 255)), dtype=np.uint8)


def has_action_buttons(image: NDArray[np.uint8]) -> bool:
    """行動のボタン(移動・押し・逮捕などの菱形と、その確認)が盤の上に出ているか。"""
    area = crop(image, layout.BOARD_AREA)
    hsv = cv2.cvtColor(area, cv2.COLOR_BGR2HSV)
    blue = cv2.countNonZero(cv2.inRange(hsv, (113, 135, 100), (118, 162, 170)))
    green = cv2.countNonZero(cv2.inRange(hsv, (36, 200, 120), (40, 245, 200)))
    if max(blue, green) >= BUTTON_PIXELS:
        return True
    # 地の色が上の範囲に入らないボタンがあるので、白い絵の形でも探す
    mask = white_mask(area)
    return any(
        float(
            cv2.matchTemplate(
                mask, cv2.cvtColor(template(name), cv2.COLOR_BGR2GRAY), cv2.TM_CCOEFF_NORMED
            ).max()
        )
        >= CHECK_THRESHOLD
        for name in BUTTON_SHAPES
    )


def hourglass_is_grey(image: NDArray[np.uint8]) -> bool:
    hsv = cv2.cvtColor(crop(image, layout.SCREEN_BOXES["opponent"]), cv2.COLOR_BGR2HSV)
    return float(np.median(hsv[..., 1])) < GREY_SATURATION


def assassins_are_active(image: NDArray[np.uint8]) -> bool:
    hsv = cv2.cvtColor(crop(image, layout.ASSASSIN_PORTRAIT_BOX), cv2.COLOR_BGR2HSV)
    return float(np.median(hsv[..., 2])) > LIT_VALUE


def classify(image: NDArray[np.uint8]) -> Screen:
    """画面の種類。判別できなければ UNKNOWN。"""
    if not has_size(image, layout.SCREEN_SIZE):
        return Screen.UNKNOWN

    def seen(name: str) -> bool:
        return score(image, name) >= THRESHOLD

    # ダイアログは盤の上に重なるので、盤の部品より先に調べる
    for name, screen in (
        ("good_game", Screen.GOOD_GAME),
        ("options", Screen.OPTIONS),
        ("lost", Screen.LOST),
        ("won", Screen.WON),
        ("end_turn", Screen.END_TURN),
        ("turn_banner", Screen.BANNER),
        ("setup", Screen.SETUP),
        ("title", Screen.TITLE),
    ):
        if seen(name):
            return screen
    # 砂時計は形が同じで色だけが違うので、色でも確かめる。灰色は自分の手の演出中にも出るので、
    # 相手の手番かどうかは、暗殺者の肖像が点灯しているかで分ける
    if seen("opponent") and hourglass_is_grey(image):
        return Screen.OPPONENT if assassins_are_active(image) else Screen.ANIMATING
    if seen("eye_oblique") and score(image, "eye_oblique") > score(image, "eye_top"):
        return Screen.OBLIQUE
    if seen("finish_turn") and seen("eye_top"):
        return Screen.BOARD
    return Screen.UNKNOWN
