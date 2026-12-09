"""ラウンドの最後のイベント 8 種(p.5)。"""

from collections.abc import Callable
from dataclasses import replace

from bglm.plugins.coltexpress.logic import marshal
from bglm.plugins.coltexpress.logic.data import loot_data
from bglm.plugins.coltexpress.logic.models import ColtState, Event, Loot, LootKind, Spot

RANSOM = 250  # p.5


def apply_event(state: ColtState, event: Event) -> ColtState:
    match event:
        case Event.ANGRY_MARSHAL:
            roof = Spot(state.marshal, roof=True)
            hit = [i for i, b in enumerate(state.players) if b.spot == roof]
            state = marshal.give_neutral_bullets(state, hit)
            return marshal.move_marshal(state, max(0, state.marshal - 1))
        case Event.SWIVEL_ARM:
            return _move_roof(state, lambda car: 0)
        case Event.BRAKING:
            front = state.cars - 1
            return _move_roof(state, lambda car: min(front, car + 1))
        case Event.TAKE_IT_ALL:
            if not state.spare_strongbox:
                return state
            box = Loot(LootKind.STRONGBOX, loot_data().strongbox)
            floor = (*state.floor, (Spot(state.marshal), box))
            return replace(state, floor=floor, spare_strongbox=False)
        case Event.REBELLION:
            inside = [i for i, b in enumerate(state.players) if not b.spot.roof]
            return marshal.give_neutral_bullets(state, inside)
        case Event.PICKPOCKETING:
            return _pickpocket(state)
        case Event.MARSHALS_REVENGE:
            return _revenge(state)
        case Event.HOSTAGE:
            for i, bandit in enumerate(state.players):
                if bandit.spot.car == state.cars - 1:
                    state = state.with_player(i, replace(bandit, cash=bandit.cash + RANSOM))
            return state


def _move_roof(state: ColtState, destination: Callable[[int], int]) -> ColtState:
    for i, bandit in enumerate(state.players):
        if bandit.spot.roof:
            spot = Spot(destination(bandit.spot.car), roof=True)
            state = state.with_player(i, replace(bandit, spot=spot))
    return state


def _pickpocket(state: ColtState) -> ColtState:
    for i, bandit in enumerate(state.players):
        if sum(1 for b in state.players if b.spot == bandit.spot) != 1:
            continue
        for j, (at, loot) in enumerate(state.floor):
            if at == bandit.spot and loot.kind is LootKind.PURSE:
                state = replace(state, floor=state.floor[:j] + state.floor[j + 1 :])
                state = state.with_player(i, replace(bandit, loot=(*bandit.loot, loot)))
                break
    return state


def _revenge(state: ColtState) -> ColtState:
    """保安官の真上の盗賊は、最も安い財布を失う。失った財布は場に残さない(本文は「失う」だけ。仮定)。"""
    expected = loot_data().expected_purse
    for i, bandit in enumerate(state.players):
        if bandit.spot != Spot(state.marshal, roof=True):
            continue
        purses = [
            (item.value if item.value is not None else expected, j)
            for j, item in enumerate(bandit.loot)
            if item.kind is LootKind.PURSE
        ]
        if purses:
            j = min(purses)[1]
            state = state.with_player(
                i, replace(bandit, loot=bandit.loot[:j] + bandit.loot[j + 1 :])
            )
    return state
