"""列車の上の位置関係: 隣接、移動できる車両、射撃と殴打の届く相手。"""

from bglm.plugins.coltexpress.logic.models import Character, ColtState, Spot

ROOF_REACH = 3  # 屋根の移動は 1〜3 両(p.4)


def move_destinations(state: ColtState, spot: Spot) -> list[int]:
    """移動で行ける車両。車内は隣の 1 両、屋根は 1〜3 両。列車の外へは出ない(p.4、p.6)。"""
    reach = ROOF_REACH if spot.roof else 1
    return [car for car in range(state.cars) if 0 < abs(car - spot.car) <= reach]


def adjacent_cars(state: ColtState, car: int) -> list[int]:
    return [c for c in (car - 1, car + 1) if 0 <= c < state.cars]


def punch_targets(state: ColtState, actor: int) -> list[int]:
    """同じ車両の同じ階の相手(p.4)。"""
    spot = state.players[actor].spot
    found = [i for i, b in enumerate(state.players) if i != actor and b.spot == spot]
    return _shield_belle(state, found)


def fire_targets(state: ColtState, actor: int) -> list[int]:
    """射撃の届く相手(p.4)。トゥーコは同じ車両の別の階も撃てる(p.5)。"""
    shooter = state.players[actor]
    here = shooter.spot
    others = [(i, b.spot) for i, b in enumerate(state.players) if i != actor]
    found: list[int] = []
    if here.roof:
        # 屋根からは距離を問わないが、間の盗賊が視線を塞ぐ。向きごとに、最も近い車両の全員が対象
        for sign in (-1, 1):
            ahead = [(i, s) for i, s in others if s.roof and (s.car - here.car) * sign > 0]
            if ahead:
                nearest = min(abs(s.car - here.car) for _, s in ahead)
                found += [i for i, s in ahead if abs(s.car - here.car) == nearest]
    else:
        found += [i for i, s in others if not s.roof and abs(s.car - here.car) == 1]
    if shooter.character is Character.TUCO:
        found += [i for i, s in others if s.car == here.car and s.roof != here.roof]
    return _shield_belle(state, sorted(found))


def _shield_belle(state: ColtState, targets: list[int]) -> list[int]:
    """ベルは、他に狙える盗賊がいれば対象にならない(p.5)。"""
    others = [i for i in targets if state.players[i].character is not Character.BELLE]
    return others or targets
