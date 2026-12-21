"""画面種別の判別。盤を読んでよい画面か、どんな表示かを、色の特徴だけで決める(OCR もテンプレートも使わない)。

2026-11-13 に、実機の保存画面 324 枚で特徴量を測って閾値を決めた(RESULT.md §2、§9〜§11)。

- 全体ボード(MAT): 盤の上端の帯(革色)が見える。札の重なり(引く画面の大きい札など)は、色では見分けない
- 生息地の表示: 左端に 4 つの色の菱形(紫・緑・橙・青)が縦に並ぶ
- 中央の大きなパネル(手番の開始、ラウンドの採点、終局、確認): 中央が紙の色で覆われる
- 右下の案内パネル(決定の案内): 右下が紙の色。`prompt` が真

**札の重なりを色で見分けない理由**: 札が各行に 3 羽あるだけで、中央の紙色は 0.36 になる(合成画像で確認)。引く画面の大きい札(0.49〜0.51)と区別できない。
そのため、盤を読んでよいのは「MAT で、案内パネルが無い(決定を待っていない)」ときだけとし、読んだ結果は追跡している状態と照合する
(食い違えば止まる)。ダイアログは 0.73〜0.92 で、札を全枠に貼った合成の盤(0.63)とは分かれる。判別できない画面は UNKNOWN とし、入力を送らない。
"""

from dataclasses import dataclass
from enum import StrEnum

import cv2
import numpy as np

from bglm.plugins.wingspan.vision.counters import hud_shift
from bglm.plugins.wingspan.vision.mat import Image, paper_fraction

Rect = tuple[int, int, int, int]

BOARD_STRIP: Rect = (500, 100, 1900, 122)  # 盤の上端。卵のコストの印より上で、革色だけが見える
CENTER: Rect = (760, 280, 1680, 780)  # 中央のパネルが覆う範囲
PROMPT_PANEL: Rect = (2010, 800, 2200, 960)  # 案内パネルの右側(カードトレイより右)
CONFIRM_PANEL: Rect = (
    960,
    330,
    1460,
    740,
)  # 確認ダイアログ(スキップなど)の紙のパネルの中。背景は暗くなる

# 生息地の表示の 4 つの菱形: (中心 x, 中心 y, OpenCV の色相)。紫、緑、橙、青
DIAMONDS: tuple[tuple[int, int, int], ...] = (
    (141, 152, 140),
    (141, 302, 62),
    (141, 459, 18),
    (141, 602, 105),
)

# 盤の上端の帯で革色がこれ以上なら、全体ボードの表示。札を選んだ後の引く画面は、持ち上がった大きい札が上端を覆い、
# 1 枚で 0.43〜0.47、2 枚で 0.30、3 枚で 0.20 まで下がる(実測)。盤以外の画面は 0.15 未満
LEATHER_MIN = 0.18
DIALOG_MIN = 0.70  # 中央がこれ以上紙の色なら、中央のパネルが出ている
HABITAT_CENTER_MAX = 0.45  # 生息地の表示は、中央がこれ未満(初期選択の画面は 0.58 以上)
PROMPT_MIN = 0.50  # 右下の案内パネルの紙の色
CONFIRM_MIN = 0.75  # 確認ダイアログのパネルの内側の紙の色(候補。文言は OCR で確かめる)
DIAMONDS_MIN = 3  # 4 つのうち、これ以上の菱形が見えれば生息地の表示


class ScreenKind(StrEnum):
    MAT = "mat"  # 全体ボード(大きい札やパネルが重なることがある)
    HABITAT = "habitat"  # 生息地の表示
    DIALOG = "dialog"  # 中央の大きなパネル
    CONFIRM = "confirm"  # 確認ダイアログの候補(スキップなど。文言は OCR で確かめる)
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class ScreenInfo:
    kind: ScreenKind
    prompt: bool  # 右下に案内パネル(決定の案内)がある


def _leather_fraction(image: Image, rect: Rect) -> float:
    x0, y0, x1, y1 = rect
    hsv = cv2.cvtColor(image[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    return float(np.mean((hue >= 5) & (hue <= 22) & (sat >= 90) & (val >= 60) & (val <= 200)))


DRAW_SPREAD = (900, 150, 1800, 500)  # 札を引く画面で、トレイの大きい札が並ぶ帯
DRAW_SPREAD_LEATHER_MAX = (
    0.25  # 大きい札が出ていれば革色は約 0.1、出ていない盤では約 0.4(実機 2026-12-15)
)


def draw_spread_visible(image: Image) -> bool:
    """札を引く画面の、トレイと山札の大きい札が出ているか(盤の革色が帯を埋めていなければ出ている)。"""
    return _leather_fraction(image, DRAW_SPREAD) < DRAW_SPREAD_LEATHER_MAX


REVEAL_TITLE_STRIP = (880, 200, 1800, 300)  # 能力で公開された札(中央の大きい札)の、題名の帯
REVEAL_CARD_WIDTH = (200, 300)  # 大きい札 1 枚の幅(実測 253。2 枚が 921〜1174、1249〜1502)


def revealed_card_centers(image: Image) -> list[int]:
    """能力で公開された大きい札(「1枚カードを選ぶ」で中央に並ぶ)の、中心の x を左から返す。

    札の題名の帯が紙の色で埋まっている範囲を、札 1 枚の幅のものだけ数える(文字で途切れるので隙間は埋める)。
    トレイと山札が並ぶ標準の引く画面(`draw_spread_visible`)とは別の配置で、2 枚のときは札が中央寄りに出る(実機 2026-12-22)。
    """
    x0, y0, x1, y1 = REVEAL_TITLE_STRIP
    hsv = cv2.cvtColor(image[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    paper = (val >= 170) & (sat <= 120) & (hue >= 10) & (hue <= 40)
    column = (paper.mean(axis=0) > 0.5).astype(np.uint8).reshape(1, -1)
    closed = cv2.morphologyEx(column, cv2.MORPH_CLOSE, np.ones((1, 40), np.uint8))[0]
    centers: list[int] = []
    start: int | None = None
    for i, filled in enumerate([*closed.tolist(), 0]):
        if filled and start is None:
            start = i
        elif not filled and start is not None:
            if REVEAL_CARD_WIDTH[0] <= i - start <= REVEAL_CARD_WIDTH[1]:
                centers.append(x0 + (start + i) // 2)
            start = None
    return centers


DRAW_DECK_RECT = (500, 200, 760, 700)  # 札を引く画面の山札(左の大きい札)
DRAW_DECK_LEATHER_MAX = 0.15  # 山札が出ていれば約 0.006、盤のままなら 0.35〜0.7(実機 2026-12-16)


def draw_deck_visible(image: Image) -> bool:
    """札を引く画面の、山札の大きい札が出ているか(トレイの 3 枚が出ない「山札だけ」の案内でも出る)。"""
    return _leather_fraction(image, DRAW_DECK_RECT) < DRAW_DECK_LEATHER_MAX


BONUS_CARD_RECTS = (
    (960, 330, 1140, 700),
    (1290, 330, 1470, 700),
)  # 能力で選ぶボーナスカード 2 枚(左と右)
BONUS_CARD_PAPER_MIN = 0.7  # 実機: 出ていれば 0.86〜0.92、出ていなければ 0.01(2026-12-15)


UNDO_CENTER = (162, 987)  # 左下の取り消しの矢印(基準の画面。左のパネルと同じだけずれる)
UNDO_HALF = (70, 60)  # 矢印の周りの範囲(半幅, 半高)
# 取り消せる案内は、矢印が赤い(赤い画素 0.065〜0.067)。取り消せない案内(山札から引いた後)と、案内の無い画面は
# 0.0〜0.021(実機 2026-12-21、保存画面 461 枚)。両者の間
UNDO_RED_MIN = 0.04


def undo_visible(image: Image) -> bool:
    """左下に、押せる取り消しの矢印(赤)が出ているか。出ていなければ、取り消しの入力は送らない。"""
    x = UNDO_CENTER[0] + hud_shift(image)
    y = UNDO_CENTER[1]
    hw, hh = UNDO_HALF
    crop = image[y - hh : y + hh, max(0, x - hw) : x + hw]
    if crop.size == 0:
        return False
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    hue = hsv[..., 0]
    red = ((hue < 10) | (hue > 170)) & (hsv[..., 1] > 90) & (hsv[..., 2] > 100)
    return float(red.mean()) >= UNDO_RED_MIN


def bonus_cards_visible(image: Image) -> bool:
    """「ボーナスカードを選んでください」の 2 枚(盤の上に、目的の説明のように並ぶ)が出ているか。"""
    return all(paper_fraction(image, r) >= BONUS_CARD_PAPER_MIN for r in BONUS_CARD_RECTS)


DIAMOND_SHIFT = (
    60  # 画面の描画が左右にずれても見つける範囲(実機: 新しい対局で 141 → 97 と、左へ約 44px ずれた)
)


def _diamond_visible(image: Image, cx: int, cy: int, hue: int) -> bool:
    x0 = max(0, cx - 18 - DIAMOND_SHIFT)
    hsv = cv2.cvtColor(image[cy - 18 : cy + 18, x0 : cx + 18 + DIAMOND_SHIFT], cv2.COLOR_BGR2HSV)
    h = hsv[..., 0].astype(np.int16)
    mask = (np.abs(h - hue) <= 10) & (hsv[..., 1] >= 110) & (hsv[..., 2] >= 90)
    # 幅方向に動かした窓の中で、36 px 幅あたりの最大の割合(ずれた菱形を、1 つの窓に収める)
    columns = mask.mean(axis=0)
    width = 36
    if columns.size < width:
        return False
    window = np.convolve(columns, np.ones(width) / width, mode="valid")
    return float(window.max()) >= 0.3


def classify(image: Image) -> ScreenInfo:
    """画面種別と、案内パネルの有無。画像は原寸(2432x1080)。"""
    if image.shape[:2] != (1080, 2432):
        return ScreenInfo(ScreenKind.UNKNOWN, False)
    center = paper_fraction(image, CENTER)
    dx = hud_shift(image)  # 描画が左右にずれる対局では、案内パネルも同じだけずれる(実機: −43)
    x0, y0, x1, y1 = PROMPT_PANEL
    prompt = paper_fraction(image, (x0 + dx, y0, x1 + dx, y1)) >= PROMPT_MIN
    if center >= DIALOG_MIN:
        return ScreenInfo(ScreenKind.DIALOG, False)
    if paper_fraction(image, CONFIRM_PANEL) >= CONFIRM_MIN:
        return ScreenInfo(ScreenKind.CONFIRM, False)
    if _leather_fraction(image, BOARD_STRIP) >= LEATHER_MIN:
        return ScreenInfo(ScreenKind.MAT, prompt)
    visible = sum(_diamond_visible(image, *d) for d in DIAMONDS)
    if visible >= DIAMONDS_MIN and center < HABITAT_CENTER_MAX:
        return ScreenInfo(ScreenKind.HABITAT, prompt)
    return ScreenInfo(ScreenKind.UNKNOWN, False)


TOAST_BANNER: Rect = (
    760,
    60,
    1740,
    190,
)  # Android の通知(「実績を達成しました」など)の帯。画面の上端中央に重なる
TOAST_DARK_MIN = (
    0.80  # 帯の中で暗い画素(R、G、B のどれも 70 未満)の割合。盤・メニューは 0.0〜0.13、通知は 0.95
)


def is_toast(image: Image) -> bool:
    """OS の通知(実績の解除など)が上端に重なっているか。数秒で消えるので、待てばよい(盤の判別は崩れる)。

    暗い背景のダイアログ(確認)も帯が暗くなるが、それは `classify` が先に CONFIRM と決める。呼ぶのは UNKNOWN のときだけ。
    """
    x0, y0, x1, y1 = TOAST_BANNER
    crop = image[y0:y1, x0:x1]
    return crop.size > 0 and float(np.mean(crop.max(axis=2) < 70)) >= TOAST_DARK_MIN
