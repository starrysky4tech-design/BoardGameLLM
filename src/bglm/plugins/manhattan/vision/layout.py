"""画面の座標。すべて基準の視点(右上の表示ボタンを押した状態)の、2432x1080 の画像の座標。

盤は視点の移動で上下左右にずれる。ずれは `view.locate_board` で測り、盤の上の座標に足す。
右上のボタン、左下の操作ボタン、右下の得点札は、視点を動かしても位置が変わらない。
調べた内容は .steering/20261223-phase-manhattan/RESULT.md。
"""

from bglm.core.models import Point
from bglm.plugins.manhattan.logic.models import Role, Space

# 盤の位置を測る目印(FACTORIES の見出し)の、基準の視点での左上
ANCHOR_AT = Point(1286, 430)

# 労働者が 1 人入るマスの中心。建設は何人でも入るので、範囲で読む
SLOTS: dict[Space, Point] = {
    Space.AIR_STRIKE_1: Point(1120, 527),
    Space.AIR_STRIKE_2: Point(1163, 527),
    Space.REPAIR: Point(1243, 527),
    Space.FACTORY_FIGHTERS: Point(1313, 527),
    Space.FACTORY_BOMBERS: Point(1359, 527),
    Space.FACTORY_YELLOW: Point(1410, 527),
    Space.FACTORY_SHARED: Point(1456, 527),
    Space.FACTORY_EXPERT: Point(1501, 527),
    Space.MINE_PAY: Point(957, 690),
    Space.MINE_SHARED: Point(1002, 690),
    Space.MINE_ENGINEER: Point(1048, 690),
    Space.UNIVERSITY_LABORERS: Point(1115, 690),
    Space.UNIVERSITY_ENGINEER: Point(1157, 690),
    Space.UNIVERSITY_SCIENTIST: Point(1198, 690),
    Space.UNIVERSITY_PAY: Point(1240, 690),
}
# 建設の範囲(x0, y0, x1, y1)
CONSTRUCTION_AREA = (918, 490, 1082, 590)
SLOT_SIZE = (36, 66)  # 労働者の札の内側(幅, 高さ)

# 建物市場の 7 枚と、表向きの爆弾カードの中心(盤と一緒に動く)
MARKET = tuple(Point(x, 297) for x in (935, 1035, 1136, 1236, 1336, 1436, 1537))
OFFERED = tuple(Point(x, 79) for x in (935, 1035, 1136))
CARD_SIZE = (80, 126)  # テンプレートにする内側(幅, 高さ)
CARD_MARGIN = 6  # 探すときに外へ広げる量

# 右下の得点札(P1, P2)。コインの絵を探す範囲
PANEL_XS = (1900, 1993)
COIN_SEARCH_WIDTH = 40
COIN_Y_RANGE = (810, 880)
COIN_REFERENCE = (1910, 819, 17, 16)  # テンプレートの切り出し(011_start)

# 各自の盤の建物の 10 マスの中心(上の段の左から)。自分の盤(青)は基準の視点では画面の下に切れる
OWN_SLOT_CENTERS = tuple(Point(x, y) for y in (1114, 1266) for x in (1046, 1149, 1252, 1355, 1458))
OPPONENT_SLOT_CENTERS = tuple(Point(x, y) for y in (467, 619) for x in (154, 257, 360, 463, 566))
# 建物の上の労働者の札が隠す範囲(カードの中心からの x0, y0, x1, y1)。札 1 枚ぶん
TOKEN_COVER = (-24, -40, 24, 40)

# 飛行機の目盛り。(0 の目の x, 戦闘機の段の y, 爆撃機の段の y)。目の間隔は AIRCRAFT_STEP
OWN_AIRCRAFT = (1014.5, 963, 1011)
OPPONENT_AIRCRAFT = (122.5, 316, 365)
AIRCRAFT_STEP = 47.5
MARKER_SIZE = (44, 44)

# 燃料と諜報の目盛り。駒を探す範囲(x0, y0, x1, y1)、0 の目の駒の中心の y、目の間隔、最大の値
PLUTONIUM_TRACK = ((1550, 435, 1615, 790), 758, 37.5, 8)
URANIUM_TRACK = ((1635, 435, 1700, 790), 758, 37.5, 8)
SPY_TRACK = ((760, 495, 815, 800), 779, 43.5, 6)

# 画面の種類を見分ける目印の範囲(x0, y0, x1, y1)。盤の移動では動かない
SCREEN_MARKS = {
    "main_menu": (1100, 380, 1400, 436),
    "offline_menu": (1100, 282, 1400, 338),
    "setup": (850, 222, 1050, 268),
    "construction": (1665, 765, 1850, 820),
    "gear_menu": (1100, 645, 1400, 700),
    "quit_confirm": (960, 415, 1540, 475),
    "log": (2238, 178, 2292, 228),
    "hire": (1545, 735, 1618, 808),  # 雇う労働者の選択の Cancel(建設の Cancel と位置が違う)
    "bomb_design": (1000, 410, 1295, 450),  # 「... to Design.」の見出し
    "buttons": (2295, 20, 2365, 90),  # 右上の歯車
}

# ログの窓の文字の範囲(x0, y0, x1, y1)
LOG_AREA = (200, 205, 2200, 830)

# 手元の常用労働者の束。札は左端が固定で、1 人増えるごとに右へ STACK_STEP ずつ広がり、
# いちばん右の札の絵が全部見える。値は 1 人のときの札の中心
OWN_STACKS = {
    Role.LABORER: Point(1067, 862),
    Role.SCIENTIST: Point(1194, 862),
    Role.ENGINEER: Point(1321, 862),
}
OPPONENT_STACKS = {
    Role.LABORER: Point(670, 343),
    Role.SCIENTIST: Point(670, 485),
    Role.ENGINEER: Point(670, 620),
}
STACK_STEP = 11.5
STACK_TOKEN_SIZE = (30, 56)  # 札の内側(幅, 高さ)
