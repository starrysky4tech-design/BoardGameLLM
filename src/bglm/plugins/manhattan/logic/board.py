"""メインボードのマスの定義と定数。ページ番号はアプリ内ルールブックのもの。"""

from dataclasses import dataclass

from bglm.plugins.manhattan.logic.models import Cost, Gain, Role, Space, Workers

# 市場の価格。左から(p.8、実画面で確認)
MARKET_PRICES = (2, 3, 5, 7, 10, 14, 20)
FREE_WITH_ENGINEER = 2  # 左から 2 枚は、技師を置けば無料(p.8)
BRIBE_PRICE_FROM = 4  # この番号以降を建てると賄賂の山に $1(p.8)

MAX_AIRCRAFT = 10  # p.9
MAX_FUEL = 8  # p.9, p.13
MAX_SPIES = 6  # p.12
# 1 色の常用労働者は、各種類 4 人。契約労働者も各種類 4 人(p.3)
MAX_PER_ROLE = 4

# 目標点(p.2, p.16)
GOAL_POINTS = {2: 70, 3: 60, 4: 50, 5: 45}
# 実験の得点の札。人数で使う札が違う(p.4)
TEST_COUNTERS = {2: (6, 0), 3: (8, 4, 0), 4: (6, 4, 2, 0), 5: (8, 6, 4, 2, 0)}
LOAD_POINTS = 5  # p.15


@dataclass(frozen=True)
class SpaceRule:
    """マス 1 つの条件と産出。slots の None はどの労働者でもよい。"""

    slots: tuple[Role | frozenset[Role] | None, ...]
    gain: Gain = Gain()
    cost: Cost = Cost()
    others: Gain = Gain()  # 相手全員が受ける産出
    bribe: int = 0


_EXPERT = frozenset({Role.ENGINEER, Role.SCIENTIST})

# 建設(PlaceMain.building)と爆弾の設計は、産出ではなく別の処理になる
RULES: dict[Space, SpaceRule] = {
    Space.CONSTRUCTION: SpaceRule((None,)),
    Space.MINE_PAY: SpaceRule((None,), Gain(yellow=4), Cost(money=5)),
    Space.MINE_SHARED: SpaceRule((None,), Gain(yellow=3), others=Gain(yellow=1)),
    Space.MINE_ENGINEER: SpaceRule((Role.ENGINEER,), Gain(yellow=2)),
    Space.UNIVERSITY_LABORERS: SpaceRule((None,), Gain(workers=Workers(laborers=3))),
    Space.UNIVERSITY_ENGINEER: SpaceRule((None,), Gain(workers=Workers(engineers=1))),
    Space.UNIVERSITY_SCIENTIST: SpaceRule((None,), Gain(workers=Workers(scientists=1))),
    Space.UNIVERSITY_PAY: SpaceRule((None,), Gain(either_expert=True), Cost(money=3)),
    Space.FACTORY_FIGHTERS: SpaceRule((None,), Gain(fighters=2)),
    Space.FACTORY_BOMBERS: SpaceRule((None,), Gain(bombers=2)),
    Space.FACTORY_YELLOW: SpaceRule((None,), Gain(money=5), Cost(yellow=3), bribe=1),
    Space.FACTORY_SHARED: SpaceRule((None,), Gain(money=5), others=Gain(money=2), bribe=1),
    Space.FACTORY_EXPERT: SpaceRule((_EXPERT,), Gain(money=3), bribe=1),
    Space.DESIGN_BOMB: SpaceRule((Role.ENGINEER, Role.SCIENTIST)),
    Space.REACTOR: SpaceRule((Role.SCIENTIST,), Gain(plutonium=1), Cost(yellow=2)),
    Space.ENRICHMENT: SpaceRule((Role.SCIENTIST,), Gain(uranium=1), Cost(money=3, yellow=2)),
}
