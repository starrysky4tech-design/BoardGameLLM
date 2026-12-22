"""画面の座標。すべて基準の視点(右上の表示ボタンを押した状態)の、2432x1080 の画像の座標。

盤は視点の移動で上下左右にずれる。ずれは `view.locate_board` で測り、盤の上の座標に足す。
右上のボタン、左下の操作ボタン、右下の得点札は、視点を動かしても位置が変わらない。
調べた内容は .steering/20261223-phase-manhattan/RESULT.md。
"""

from bglm.core.models import Point
from bglm.plugins.manhattan.logic.models import Space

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
