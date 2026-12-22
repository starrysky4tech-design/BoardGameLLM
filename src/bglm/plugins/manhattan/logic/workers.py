"""労働者の選び方と、供給の残り。"""

from collections.abc import Sequence
from itertools import product

from bglm.plugins.manhattan.logic.board import MAX_PER_ROLE
from bglm.plugins.manhattan.logic.models import Placed, Player, Role, State, Worker

Slot = Role | frozenset[Role] | None

_ORDER = {role: i for i, role in enumerate(Role)}


def _key(worker: Worker) -> tuple[int, bool]:
    return (_ORDER[worker.role], worker.contractor)


def _fits(slot: Slot, role: Role) -> bool:
    if slot is None:
        return True
    return role == slot if isinstance(slot, Role) else role in slot


def _held(player: Player, worker: Worker) -> int:
    pool = player.contractors if worker.contractor else player.supply
    return pool.count(worker.role)


def choices(player: Player, slots: Sequence[Slot]) -> list[tuple[Worker, ...]]:
    """slots を満たす労働者の組。同じ組は 1 つにまとめる。"""
    kinds = [Worker(role, contractor) for role in Role for contractor in (False, True)]
    held = [w for w in kinds if _held(player, w) > 0]
    found: dict[tuple[tuple[int, bool], ...], tuple[Worker, ...]] = {}
    for picked in product(*[[w for w in held if _fits(slot, w.role)] for slot in slots]):
        if any(picked.count(w) > _held(player, w) for w in set(picked)):
            continue
        ordered = tuple(sorted(picked, key=_key))
        found.setdefault(tuple(_key(w) for w in ordered), ordered)
    return list(found.values())


def all_placed(state: State) -> list[Placed]:
    """盤・建物・爆弾・実験の札の上の労働者。"""
    placed = [p for _, p in state.main]
    for player in state.players:
        placed += [p for building in player.buildings for p in building.workers]
        placed += [p for bomb in player.bombs for p in bomb.workers]
        placed += list(player.test_workers)
    return placed


def general_available(state: State, player: int, role: Role, contractor: bool) -> int:
    """全体の供給に残る労働者。常用は色ごと、契約は全員で共通(p.3)。"""
    if contractor:
        used = sum(p.contractors.count(role) for p in state.players)
        used += sum(1 for p in all_placed(state) if p.worker.contractor and p.worker.role == role)
    else:
        used = state.players[player].supply.count(role)
        used += sum(
            1
            for p in all_placed(state)
            if p.owner == player and not p.worker.contractor and p.worker.role == role
        )
    return max(0, MAX_PER_ROLE - used)
