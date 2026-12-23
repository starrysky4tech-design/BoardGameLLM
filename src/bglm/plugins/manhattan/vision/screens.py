"""画面の種類を、位置の固定された目印で見分ける。

ダイアログを先に調べる。下の画面が暗くなるダイアログでは、右上の歯車の明るさが変わる
(相関は明るさを打ち消すので、画素の差も見る)。どれにも当たらない画面は UNKNOWN。
爆弾の建造・実験などの画面はまだ観測していないので、歯車が明るいまま重なると見分けられない。
盤を読む側は、盤の目印と中身の読み取りでも確かめること。
"""

from enum import Enum

import numpy as np
from numpy.typing import NDArray

from bglm.plugins.manhattan.vision import layout
from bglm.plugins.manhattan.vision.view import locate_board
from bglm.toolkit.matching import best_match

MARK_THRESHOLD = 0.9
MARK_MARGIN = 6  # 探すときに外へ広げる量
BRIGHTNESS_LIMIT = 20.0  # 画素の差の平均の上限(実画面で、同じ画面は 5 未満)
ANY_BRIGHTNESS = {"bomb_design"}  # ボタンが押せる前後で明るさが変わる目印


class Screen(Enum):
    MAIN_MENU = "main_menu"
    OFFLINE_MENU = "offline_menu"
    SETUP = "setup"
    CONSTRUCTION = "construction"
    HIRE = "hire"
    REPAIR = "repair"  # 相手が修理を使うと、こちらにも出る
    BOMB_DESIGN = "bomb_design"
    GEAR_MENU = "gear_menu"
    QUIT_CONFIRM = "quit_confirm"
    LOG = "log"
    TURN_BANNER = "turn_banner"  # 手番の始まりの演出。しばらくで消える
    BOARD = "board"
    BOARD_AWAY = "board_away"  # 対局中だが、盤の目印が画面に無い
    UNKNOWN = "unknown"


# 重なる順。上にあるものを先に調べる
DIALOGS = (
    Screen.TURN_BANNER,
    Screen.QUIT_CONFIRM,
    Screen.GEAR_MENU,
    Screen.LOG,
    Screen.CONSTRUCTION,
    Screen.HIRE,
    Screen.BOMB_DESIGN,
    Screen.REPAIR,
    Screen.SETUP,
    Screen.OFFLINE_MENU,
    Screen.MAIN_MENU,
)


def _shows(image: NDArray[np.uint8], name: str, template: NDArray[np.uint8]) -> bool:
    x0, y0, x1, y1 = layout.SCREEN_MARKS[name]
    m = MARK_MARGIN
    window = image[max(0, y0 - m) : y1 + m, max(0, x0 - m) : x1 + m]
    match = best_match(window, template)
    if match.score < MARK_THRESHOLD:
        return False
    if name in ANY_BRIGHTNESS:
        return True
    h, w = template.shape[:2]
    found = window[match.y : match.y + h, match.x : match.x + w]
    difference = np.abs(found.astype(np.int16) - template.astype(np.int16))
    return float(np.mean(difference)) <= BRIGHTNESS_LIMIT


def classify(
    image: NDArray[np.uint8],
    marks: dict[str, NDArray[np.uint8]],
    anchor: NDArray[np.uint8],
) -> Screen:
    for screen in DIALOGS:
        if _shows(image, screen.value, marks[screen.value]):
            return screen
    if not _shows(image, "buttons", marks["buttons"]):
        return Screen.UNKNOWN
    return Screen.BOARD if locate_board(image, anchor) is not None else Screen.BOARD_AWAY
