"""合法手と終局の判定。航空攻撃・修理・諜報は、最初の版では手にしない(01_REQUIREMENTS)。"""

from dataclasses import fields
from typing import Any

from bglm.plugins.manhattan.logic.board import (
    FREE_WITH_ENGINEER,
    GOAL_POINTS,
    MARKET_PRICES,
    RULES,
    TEST_COUNTERS,
)
from bglm.plugins.manhattan.logic.effects import apply_move
from bglm.plugins.manhattan.logic.models import (
    BuildBomb,
    Cost,
    EndTurn,
    Fuel,
    LoadBomb,
    Move,
    PickBomb,
    PlaceBuilding,
    PlaceMain,
    Player,
    Retrieve,
    Role,
    SkipRepair,
    Space,
    State,
    TestBomb,
)
from bglm.plugins.manhattan.logic.workers import all_placed, choices, general_available


def _affords(player: Player, cost: Cost) -> bool:
    return (
        player.money >= cost.money
        and player.yellow >= cost.yellow
        and player.uranium >= cost.uranium
    )


def _can_retrieve(state: State) -> bool:
    """常用労働者が 1 人以上戻らなければ、回収は選べない(p.5)。"""
    me = state.current
    mine = state.players[me]
    own = [p for b in mine.buildings for p in b.workers]
    own += [p for b in mine.bombs for p in b.workers]
    own += list(mine.test_workers)
    return any(not p.worker.contractor and p.owner == me for p in all_placed(state)) or any(
        not p.worker.contractor and p.owner == me for p in own
    )


def _main_moves(state: State) -> list[Move]:
    player = state.players[state.current]
    taken = {space for space, _ in state.main}
    moves: list[Move] = []
    for space, rule in RULES.items():
        if space != Space.CONSTRUCTION and space in taken:
            continue
        if not _affords(player, rule.cost):
            continue
        if space == Space.DESIGN_BOMB and not state.offered:
            continue
        for workers in choices(player, rule.slots):
            if space == Space.CONSTRUCTION:
                for i, card in enumerate(state.market):
                    free = i < FREE_WITH_ENGINEER and workers[0].role == Role.ENGINEER
                    if card is not None and (free or player.money >= MARKET_PRICES[i]):
                        moves.append(PlaceMain(space, workers, building=i))
            elif rule.gain.either_expert:
                for role in (Role.ENGINEER, Role.SCIENTIST):
                    if any(general_available(state, state.current, role, c) for c in (False, True)):
                        moves.append(PlaceMain(space, workers, hire=role))
            else:
                moves.append(PlaceMain(space, workers))
    return moves


def _building_moves(state: State) -> list[Move]:
    player = state.players[state.current]
    moves: list[Move] = []
    for index, building in enumerate(player.buildings):
        card = building.card
        if card is None or building.damage or building.workers:
            continue
        for workers in choices(player, card.slots):
            for cost, price in enumerate(card.costs):
                if not _affords(player, price):
                    continue
                for output in range(len(card.outputs)):
                    moves.append(PlaceBuilding(index, workers, output=output, cost=cost))
    return moves


def _bomb_moves(state: State) -> list[Move]:
    player = state.players[state.current]
    moves: list[Move] = []
    for index, card in enumerate(player.hand):
        fuel = player.plutonium if card.fuel == Fuel.PLUTONIUM else player.uranium
        if fuel < card.fuel_amount:
            continue
        slots = (Role.SCIENTIST,) * card.scientists + (Role.ENGINEER,) * card.engineers
        moves += [BuildBomb(index, workers) for workers in choices(player, slots)]
    taken = {p.test_counter for p in state.players}
    counter_left = any(c not in taken for c in TEST_COUNTERS[len(state.players)])
    for index, bomb in enumerate(player.bombs):
        if not bomb.loaded and player.bombers > 0 and player.money >= bomb.card.load_cost:
            moves.append(LoadBomb(index))
        if player.test_counter is None and counter_left and bomb.card.fuel == Fuel.PLUTONIUM:
            moves.append(TestBomb(index))
    return moves


class ManhattanRules:
    def legal_moves(self, state: State) -> list[Move]:
        if state.repairing:  # 建物の損傷は読まないので、修理しない
            return [SkipRepair()]
        if state.picking:
            return [PickBomb(i) for i in range(len(state.picking))]
        if state.current != state.me or self.is_terminal(state):
            return []
        if state.retrieved:
            return [EndTurn()]
        moves: list[Move] = []
        placed = state.used_main or state.used_building
        if not placed and not state.used_bomb and _can_retrieve(state):
            moves.append(Retrieve())
        if not state.used_main and not state.used_building:
            moves += _main_moves(state)
        moves += _building_moves(state)
        moves += _bomb_moves(state)
        if placed or not moves:
            moves.append(EndTurn())
        return moves

    def apply(self, state: State, move: Move) -> State:
        return apply_move(state, move)

    def is_terminal(self, state: State) -> bool:
        goal = GOAL_POINTS[len(state.players)]
        return any(p.score >= goal for p in state.players)

    def outcome(self, state: State) -> str | None:
        if not self.is_terminal(state):
            return None
        best = max(range(len(state.players)), key=lambda i: state.players[i].score)
        return "win" if best == state.me else "lose"

    def diff(self, predicted: State, actual: State) -> dict[str, Any]:
        """違う項目だけを返す。予測で中身が分からない市場の札は、比べない。"""
        found: dict[str, Any] = {}
        for f in fields(State):
            before, after = getattr(predicted, f.name), getattr(actual, f.name)
            if f.name == "main":  # 置いた順は画面から読めないので、並びは比べない
                before, after = sorted(before, key=repr), sorted(after, key=repr)
            if f.name == "market":
                after = tuple(None if b is None else a for b, a in zip(before, after, strict=True))
            if before != after:
                found[f.name] = {"predicted": before, "actual": after}
        return found
