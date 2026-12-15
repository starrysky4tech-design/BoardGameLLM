"""画面の固定の領域。取得画像(横向き 2432x1080)の座標で、実機 SHG11 で測った値。

出典: `.steering/20261111-phase-coltexpress/RESULT.md` と `datasets/raw/coltexpress/feasibility/`(Git 管理外)。
列車はカメラが動くので、ここには持たない。
"""

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.toolkit.images import Box

SCREEN_SIZE = (2432, 1080)

# 画面の種類の判別に使う領域
TITLE_BOX: Box = (360, 45, 860, 135)  # 左上の見出し(メニュー、クラシック、ゲーム結果など)
ERROR_BOX: Box = (660, 232, 980, 308)  # 「おっと!」の帯
WINNER_BOX: Box = (736, 352, 1040, 466)  # 「勝利!!」
CARD_WORD_BOX: Box = (832, 372, 1010, 430)  # ラウンドカードの「ラウンド」
CARD_PHASE_BOX: Box = (1160, 372, 1420, 430)  # ラウンドカードの「計画」/「実行」
PAUSE_BOX: Box = (2036, 956, 2108, 1028)  # 対局中の右下の一時停止の丸

# ターンの並び(左下)
TURN_TRACK_BOX: Box = (350, 945, 950, 1068)

# 手札(下段中央)。カード右上の行動の印が出る帯
BANNER_ROUND_BOX: Box = (548, 860, 582, 906)  # 「ラウンド N」の数字
BANNER_PHASE_BOX: Box = (620, 860, 714, 906)  # 「計画」「実行」
BANNER_TEXT_BOX: Box = (370, 858, 900, 906)  # 「ラウンド N : 〜フェイズ!」の全体
HAND_ICON_BOX: Box = (900, 890, 1800, 944)  # 縮んだ手札の角の絵の行
HAND_RAISED_BOX: Box = (700, 650, 1800, 915)  # ここに手札の絵があれば拡大中か演出中
HAND_BEHIND_ROW: Box = (900, 856, 1800, 886)  # 2 枚目の飛び出し(縦の範囲だけを使う)

# 盤(選択の印が出る範囲)。上段の顔と左下の表示を除く
SLOT_CENTERS = (740, 1018, 1296, 1575)  # 上部の 4 人の丸の中心の横位置(4 人の対局)
START_BOX: Box = (560, 40, 1700, 200)  # スタートプレイヤーの印を探す範囲
ACTIVE_ICON_LEFT: Box = (409, 106, 451, 148)  # 実行中のカードの左右の角の絵
ACTIVE_ICON_RIGHT: Box = (562, 106, 604, 148)
BOARD_BOX: Box = (350, 180, 2150, 840)
MARKER_BOX: Box = (420, 280, 2160, 880)  # 選択の印を探す範囲(上の丸と左上の場札を外す)

# 描画領域(幅 1803)は、端末の横向きの向きで左右にずれる。この表の領域はすべて左端が BASE_LEFT のときの座標。
BASE_LEFT = 351
CONTENT_LEFTS = (279, BASE_LEFT)
EDGE_TOLERANCE = 3
BLACK_MAX = 12  # この明るさ以下の列は余白


def content_offset(image: NDArray[np.uint8]) -> int | None:
    """この画像の、基準の座標からの横のずれ。左端が既知の位置に無ければ None。"""
    # 列ごとの最大値。numpy の max(axis=(0, 2)) は数倍遅く、1 回の認識で何度も呼ぶ
    lit = np.flatnonzero(cv2.reduce(image, 0, cv2.REDUCE_MAX).max(axis=2) > BLACK_MAX)
    if lit.size == 0:
        return None
    left = int(lit[0])
    for known in CONTENT_LEFTS:
        if abs(left - known) <= EDGE_TOLERANCE:
            return known - BASE_LEFT
    return None


def shifted(box: Box, offset: int) -> Box:
    x0, y0, x1, y1 = box
    return (x0 + offset, y0, x1 + offset, y1)


# ---- 操作の位置(基準の左端 351 のときの座標。送るときは content_offset を足す) ----
# 値は RESULT.md §2・§3.5(左端 279 の回の値は 72 足した)。実機で押す前に、画面の種類を確かめること。
Point = tuple[int, int]

BUTTONS: dict[str, Point] = {
    "menu_classic": (1672, 540),
    "classic_create": (1632, 740),
    "create_local_tab": (582, 228),
    "create_players_4": (1017, 870),
    "create_play": (1932, 362),
    "draw_cards": (1912, 990),
    # ラウンドカードの表示は、札の外の盤をタップして閉じる(中央では閉じない)
    "dismiss_card": (600, 640),
    "result_menu": (950, 875),
    # 終局の「勝利!!」の帯。タップで閉じる(RESULT.md §3.5。左端 279 の回の (1216, 540) に 72 を足した)
    "dismiss_winner": (1288, 540),
}
SELECT_X = {"doc": 502, "cheyenne": 802, "tuco": 1102, "belle": 1402, "django": 1696, "ghost": 1996}
SELECT_Y = 660
SELECT_CONFIRM_Y = 920  # 1 回目のタップで能力の説明になり、同じ x のこの高さが「決定」になる

# 押してはいけない場所(オンライン・宣伝・ログイン・外部・対局中の一時停止)。実行側は、
# どの手段でも、ここに入る点へは入力を送らない(誤認識でも踏まないための最後の網)。
# 値は (その画面の種類 = ScreenKind.value。空なら全画面, 領域)。同じ座標が別の画面では普通のボタンになる。
FORBIDDEN: dict[str, tuple[tuple[str, ...], Box]] = {
    "story": (("menu",), (700, 420, 1000, 660)),
    "quick_play": (("classic",), (700, 380, 1000, 640)),
    "other_games": (("menu",), (1060, 800, 1400, 890)),
    "bell_icon": ((), (1590, 20, 1720, 110)),
    "login_icon": ((), (1785, 20, 1915, 110)),
    "online_toggle": (("classic",), (680, 770, 880, 850)),
    "join_game": (("classic",), (1130, 820, 1420, 890)),
    "online_tab": (("create",), (1380, 190, 1680, 265)),
    "pause": (("table", "card_planning", "card_execution"), (2012, 925, 2132, 1045)),
}


def forbidden_at(point: Point, screen: str, offset: int = 0) -> str | None:
    """この点(画面の座標)が、その画面で押してはいけない場所に入るなら、その名前。

    screen は ScreenKind.value。offset は content_offset。画面が分からないとき(UNKNOWN)は、
    全部の領域を禁止として扱う。
    """
    x, y = point
    for name, (screens, (x0, y0, x1, y1)) in FORBIDDEN.items():
        if screens and screen != "unknown" and screen not in screens:
            continue
        if x0 + offset <= x <= x1 + offset and y0 <= y <= y1:
            return name
    return None
