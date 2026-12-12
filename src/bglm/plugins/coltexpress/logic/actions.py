"""6 種の行動の解決(p.4)と、能力の効果(p.5)。選べる手の列挙と、選んだ手の適用。"""

from dataclasses import replace

from bglm.plugins.coltexpress.logic import marshal, train
from bglm.plugins.coltexpress.logic.models import (
    Card,
    ChangeFloor,
    Character,
    ColtMove,
    ColtState,
    DropLoot,
    Knock,
    Loot,
    LootKind,
    MoveMarshal,
    MoveTo,
    Pending,
    Punch,
    Rob,
    Shoot,
    Spot,
    Stage,
)

FIRST_STAGE = {
    Card.MOVE: Stage.MOVE,
    Card.FLOOR: Stage.FLOOR,
    Card.FIRE: Stage.FIRE,
    Card.ROB: Stage.ROB,
    Card.PUNCH: Stage.PUNCH_TARGET,
    Card.MARSHAL: Stage.MARSHAL,
}
STAGE_CARD = {
    **{stage: card for card, stage in FIRST_STAGE.items()},
    Stage.PUNCH_LOOT: Card.PUNCH,
    Stage.PUNCH_DIRECTION: Card.PUNCH,
}


def options(state: ColtState, pending: Pending) -> list[ColtMove]:
    """選べる手。空なら、そのカードは効果なし。"""
    actor = state.players[pending.actor]
    spot = actor.spot
    match pending.stage:
        case Stage.MOVE:
            return [MoveTo(car) for car in train.move_destinations(state, spot)]
        case Stage.FLOOR:
            return [ChangeFloor()]
        case Stage.FIRE:
            if actor.bullets_left == 0:
                return []
            return [Shoot(i) for i in train.fire_targets(state, pending.actor)]
        case Stage.ROB:
            return [Rob(kind) for kind in _kinds(state.loot_at(spot))]
        case Stage.PUNCH_TARGET:
            return [Punch(i) for i in train.punch_targets(state, pending.actor)]
        case Stage.PUNCH_LOOT:
            return [DropLoot(kind) for kind in _kinds(state.players[_target(pending)].loot)]
        case Stage.PUNCH_DIRECTION:
            return [Knock(car) for car in train.adjacent_cars(state, spot.car)]
        case Stage.MARSHAL:
            return [MoveMarshal(car) for car in train.adjacent_cars(state, state.marshal)]


def apply_choice(state: ColtState, move: ColtMove) -> ColtState:
    """選んだ手を適用する。続きの選択が無ければ `pending` は None になる。"""
    pending = state.pending
    if pending is None:
        raise ValueError(f"選択の場面ではない: {move}")
    actor = pending.actor
    spot = state.players[actor].spot
    done = replace(state, pending=None)
    match move:
        case MoveTo(car=car):
            return marshal.relocate(done, actor, Spot(car, spot.roof))
        case ChangeFloor():
            return marshal.relocate(done, actor, Spot(spot.car, not spot.roof))
        case Shoot(target=target):
            return _shoot(done, actor, target)
        case Rob(kind=kind):
            return _rob(done, actor, kind)
        case Punch(target=target):
            stage = Stage.PUNCH_LOOT if state.players[target].loot else Stage.PUNCH_DIRECTION
            return replace(state, pending=Pending(stage, actor, target))
        case DropLoot(kind=kind):
            return replace(state, pending=replace(pending, stage=Stage.PUNCH_DIRECTION, drop=kind))
        case Knock(car=car):
            target = _target(pending)
            if pending.drop is not None:
                done = _drop(done, actor, target, pending.drop)
            return marshal.relocate(done, target, Spot(car, state.players[target].spot.roof))
        case MoveMarshal(car=car):
            return marshal.move_marshal(done, car)
    raise ValueError(f"実行フェイズの手ではない: {move}")


def _target(pending: Pending) -> int:
    if pending.target is None:
        raise ValueError("殴打の相手が決まっていない")
    return pending.target


def _kinds(loot: tuple[Loot, ...]) -> list[LootKind]:
    return [kind for kind in LootKind if any(item.kind is kind for item in loot)]


def _rob(state: ColtState, actor: int, kind: LootKind) -> ColtState:
    # 財布の額は伏せられているので、種類が同じなら先頭を取る(額の散らばりは belief が標本にする)
    bandit = state.players[actor]
    i = next(
        i for i, (at, loot) in enumerate(state.floor) if at == bandit.spot and loot.kind is kind
    )
    item = state.floor[i][1]
    state = replace(state, floor=state.floor[:i] + state.floor[i + 1 :])
    return state.with_player(actor, replace(bandit, loot=(*bandit.loot, item)))


def _drop(state: ColtState, actor: int, target: int, kind: LootKind) -> ColtState:
    victim = state.players[target]
    i = next(i for i, item in enumerate(victim.loot) if item.kind is kind)
    item = victim.loot[i]
    state = state.with_player(target, replace(victim, loot=victim.loot[:i] + victim.loot[i + 1 :]))
    puncher = state.players[actor]
    if puncher.character is Character.CHEYENNE and item.kind is LootKind.PURSE:
        return state.with_player(actor, replace(puncher, loot=(*puncher.loot, item)))
    return replace(state, floor=(*state.floor, (puncher.spot, item)))


def _shoot(state: ColtState, actor: int, target: int) -> ColtState:
    shooter = state.players[actor]
    state = state.with_player(actor, replace(shooter, bullets_left=shooter.bullets_left - 1))
    state = marshal.give_bullet(state, target)
    victim = state.players[target]
    if shooter.character is Character.DJANGO and victim.spot.car != shooter.spot.car:
        car = victim.spot.car + (1 if victim.spot.car > shooter.spot.car else -1)
        if 0 <= car < state.cars:  # 列車の外へは出ない(p.6)
            return marshal.relocate(state, target, Spot(car, victim.spot.roof))
    return state
