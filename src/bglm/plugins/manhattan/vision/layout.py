"""画面の座標。すべて基準の視点(右上の表示ボタンを押した状態)の、2432x1080 の画像の座標。

盤は視点の移動で上下左右にずれる。ずれは `view.locate_board` で測り、盤の上の座標に足す。
右上のボタン、左下の操作ボタン、右下の得点札は、視点を動かしても位置が変わらない。
調べた内容は .steering/20261223-phase-manhattan/RESULT.md。
"""

from bglm.core.models import Point
from bglm.plugins.manhattan.logic.models import Role, Space

# 盤の位置を測る目印(Universities の左上の画びょうと飾り枠)の、基準の視点での左上と大きさ。
# 画面左上のログの文字(y=135 まで)が重ならない高さの絵にする(視点を 2 段上げても y=260 より下)。
# 下は、大学の枠の労働者の札(y=653 から)にかからないところで切る
ANCHOR_AT = Point(1074, 602)
ANCHOR_SIZE = (66, 42)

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
    Space.DESIGN_BOMB: Point(1342, 690),
    Space.REACTOR: Point(1430, 690),
    Space.ENRICHMENT: Point(1483, 690),
    Space.ESPIONAGE: Point(861, 523),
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
    # OK ボタンの中。見出しは後ろの盤が透けるので使えない。選ぶ前は暗いので、明るさは比べない
    "bomb_design": (1780, 818, 1834, 868),
    "buttons": (2295, 20, 2365, 90),  # 右上の歯車
    "repair": (696, 784, 1070, 814),  # 「Player 1, select a building to」
    "turn_banner": (1128, 588, 1590, 628),  # 手番の始まりの帯の「TURN STARTS NOW!」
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

# 右上の表示ボタン(基準の視点に戻す)と、視点を上へ 1 段(約 171 px)動かす操作。
# 自分の盤は基準の視点では画面の下に切れるので、2 段上げて読む
VIEW_BUTTON = Point(2330, 245)
PAN_FROM = Point(1800, 700)
PAN_TO = Point(1800, 528)
PAN_MS = 1500
OWN_VIEW_STEPS = 2
OWN_VIEW_SHIFT = -342
VIEW_TOLERANCE = 8  # 視点のずれの許容(実画面で 1 px の差)
TAP_MS = 150  # 短い tap はボタンが反応しないことがある

# 手札の爆弾カードの中心。右の列の上下、次に左の列(3 枚まで実画面で確認)。
# 5 枚目以降の位置は未観測で、読まない
HAND = (Point(905, 1114), Point(905, 1266), Point(802, 1114), Point(802, 1266))
# カードの白い縁。中心から左右 CARD_EDGE の列が明るければカードがある(実画面で、有りは 255、無しは 80 以下)
CARD_EDGE = 43
CARD_EDGE_BRIGHT = 200

# 左下のボタンの絵の範囲(x0, y0, x1, y1)。押せるボタンは不透明で、押せるときの絵と画素が一致する。
# 押せないボタンは半透明で、後ろ(相手の手札の白いカードなど)が透けるので、明るさでは決めない
END_TURN_BUTTON = (157, 915, 217, 975)
RETRIEVE_BUTTON = (257, 915, 317, 975)
BUTTON_SAME = 15.0  # 押せる絵との画素の差の平均。これ以下は押せる(実画面で 0)
BUTTON_OTHER = 30.0  # これ以上は押せない(実画面で 43 以上)

# 得点の数字の範囲(コインの左上から)
SCORE_OFFSET = (18, 96, 56, 124)

# 爆弾を選ぶ画面の、カードが並ぶ範囲と、カードの拡大率(選んだカードは小さくなる)
DESIGN_STRIP = (650, 505, 1850, 750)
DESIGN_SCALES = (1.29, 1.43)
# 爆弾を選ぶ画面のカード名。カードの中心からの (x0, y0, x1, y1)
DESIGN_NAME = (-55, -43, 10, -27)

# 視点の移動 1 段ぶんの盤のずれ(y)
PAN_STEP_SHIFT = OWN_VIEW_SHIFT // OWN_VIEW_STEPS

# 労働者を運ぶ `HoldDrag`(実機で置けた値)
HOLD_MS = 600
DRAG_STEPS = 12
DRAG_STEP_MS = 60

# 左下のボタン
END_TURN_AT = Point(187, 945)
RETRIEVE_AT = Point(287, 945)

# 建設の選択の画面の、市場の 7 枚と OK
CONSTRUCTION_CARDS = tuple(Point(x, 572) for x in (754, 919, 1084, 1249, 1413, 1578, 1743))
CONSTRUCTION_OK = Point(1805, 791)
# 雇う労働者の選択の、常用(左)と OK
HIRE_OWN = Point(1053, 505)
HIRE_OK = Point(1673, 771)
# 爆弾を選ぶ画面の OK
DESIGN_OK = Point(1806, 843)
# 修理の画面の DONE
REPAIR_DONE = Point(1806, 798)
# 左上の記録(終局の「P2: Wins!」が出る)
LOG_BOX = (90, 0, 1320, 140)
