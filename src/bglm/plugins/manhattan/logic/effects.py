"""手の適用(予測の盤面)。実際の盤面は、次の観測で画面から読み直す。"""

from dataclasses import replace

from bglm.plugins.manhattan.logic.board import (
    BRIBE_PRICE_FROM,
    FREE_WITH_ENGINEER,
    LOAD_POINTS,
    MARKET_PRICES,
    MAX_AIRCRAFT,
    MAX_FUEL,
    RULES,
    TEST_COUNTERS,
)
from bglm.plugins.manhattan.logic.models import (
    Bomb,
    BombCard,
    BuildBomb,
    Building,
    Cost,
    EndTurn,
    Fuel,
    Gain,
    LoadBomb,
    Move,
    PickBomb,
    PlaceBuilding,
    Placed,
    PlaceMain,
    Player,
    Retrieve,
    Role,
    SkipRepair,
    Space,
    State,
    TestBomb,
    Worker,
)
from bglm.plugins.manhattan.logic.workers import general_available


def _set_player(state: State, index: int, player: Player) -> State:
    players = list(state.players)
    players[index] = player
    return replace(state, players=tuple(players))


def _pay(player: Player, cost: Cost) -> Player:
    return replace(
        player,
        money=player.money - cost.money,
        yellow=player.yellow - cost.yellow,
        uranium=player.uranium - cost.uranium,
    )


def _spend(player: Player, workers: tuple[Worker, ...]) -> Player:
    supply, contractors = player.supply, player.contractors
    for w in workers:
        if w.contractor:
            contractors = contractors.add(w.role, -1)
        else:
            supply = supply.add(w.role, -1)
    return replace(player, supply=supply, contractors=contractors)


def _hire(state: State, index: int, role: Role, amount: int) -> State:
    """常用を先に取り、足りなければ契約。どちらも無ければ取れる分だけ(p.8)。"""
    for contractor in (False, True):
        take = min(amount, general_available(state, index, role, contractor))
        if take <= 0:
            continue
        player = state.players[index]
        if contractor:
            player = replace(player, contractors=player.contractors.add(role, take))
        else:
            player = replace(player, supply=player.supply.add(role, take))
        state = _set_player(state, index, player)
        amount -= take
    return state


def _receive(state: State, index: int, gain: Gain, hire: Role | None = None) -> State:
    p = state.players[index]
    p = replace(
        p,
        money=p.money + gain.money,
        yellow=p.yellow + gain.yellow,
        fighters=min(MAX_AIRCRAFT, p.fighters + gain.fighters),
        bombers=min(MAX_AIRCRAFT, p.bombers + gain.bombers),
        uranium=min(MAX_FUEL, p.uranium + gain.uranium),
        plutonium=min(MAX_FUEL, p.plutonium + gain.plutonium),
    )
    state = _set_player(state, index, p)
    for role in Role:
        if gain.workers.count(role):
            state = _hire(state, index, role, gain.workers.count(role))
    if gain.either_expert and hire is not None:
        state = _hire(state, index, hire, 1)
    return state


def _construct(state: State, move: PlaceMain) -> State:
    assert move.building is not None
    i, index = move.building, state.current
    price = MARKET_PRICES[i]
    if i < FREE_WITH_ENGINEER and move.workers[0].role == Role.ENGINEER:
        price = 0
    player = state.players[index]
    bribe = state.bribe
    money = player.money - price
    if i == 0:  # 一番安い建物は、賄賂の山を全部受け取る(p.8)
        money, bribe = money + bribe, 0
    if i >= BRIBE_PRICE_FROM:
        bribe += 1
    player = replace(player, money=money, buildings=(*player.buildings, Building(state.market[i])))
    market = (*state.market[:i], *state.market[i + 1 :], None)
    return replace(_set_player(state, index, player), market=market, bribe=bribe)


def _place_main(state: State, move: PlaceMain) -> State:
    index = state.current
    state = _set_player(state, index, _spend(state.players[index], move.workers))
    placed = tuple((move.space, Placed(index, w)) for w in move.workers)
    state = replace(state, main=(*state.main, *placed), used_main=True)
    if move.space == Space.CONSTRUCTION:
        return state if move.building is None else _construct(state, move)
    if move.space == Space.DESIGN_BOMB:
        return replace(state, picking=state.offered, offered=())
    rule = RULES[move.space]
    state = _set_player(state, index, _pay(state.players[index], rule.cost))
    state = _receive(state, index, rule.gain, move.hire)
    for other in range(len(state.players)):
        if other != index:
            state = _receive(state, other, rule.others)
    return replace(state, bribe=state.bribe + rule.bribe)


def _place_building(state: State, move: PlaceBuilding) -> State:
    index = state.current
    player = _spend(state.players[index], move.workers)
    building = player.buildings[move.building]
    assert building.card is not None
    buildings = list(player.buildings)
    buildings[move.building] = replace(
        building, workers=tuple(Placed(index, w) for w in move.workers)
    )
    player = _pay(replace(player, buildings=tuple(buildings)), building.card.costs[move.cost])
    state = replace(_set_player(state, index, player), used_building=True)
    return _receive(state, index, building.card.outputs[move.output])


def bomb_points(card: BombCard, tested: bool) -> int:
    return card.tested_points if tested and card.fuel == Fuel.PLUTONIUM else card.points


def _build_bomb(state: State, move: BuildBomb) -> State:
    index = state.current
    player = _spend(state.players[index], move.workers)
    card = player.hand[move.hand]
    if card.fuel == Fuel.PLUTONIUM:
        player = replace(player, plutonium=player.plutonium - card.fuel_amount)
    else:
        player = replace(player, uranium=player.uranium - card.fuel_amount)
    bomb = Bomb(card, workers=tuple(Placed(index, w) for w in move.workers))
    player = replace(
        player,
        hand=(*player.hand[: move.hand], *player.hand[move.hand + 1 :]),
        bombs=(*player.bombs, bomb),
        score=player.score + bomb_points(card, player.test_counter is not None),
    )
    return replace(_set_player(state, index, player), used_bomb=True)


def _load_bomb(state: State, move: LoadBomb) -> State:
    player = state.players[state.current]
    bombs = list(player.bombs)
    bombs[move.bomb] = replace(bombs[move.bomb], loaded=True)
    player = replace(
        player,
        money=player.money - bombs[move.bomb].card.load_cost,
        bombers=player.bombers - 1,
        bombs=tuple(bombs),
        score=player.score + LOAD_POINTS,
    )
    return replace(_set_player(state, state.current, player), used_bomb=True)


def _test_bomb(state: State, move: TestBomb) -> State:
    player = state.players[state.current]
    taken = {p.test_counter for p in state.players}
    counter = max(c for c in TEST_COUNTERS[len(state.players)] if c not in taken)
    tested = player.bombs[move.bomb]
    rest = (*player.bombs[: move.bomb], *player.bombs[move.bomb + 1 :])
    lost = bomb_points(tested.card, False) + (LOAD_POINTS if tested.loaded else 0)
    raised = sum(bomb_points(b.card, True) - bomb_points(b.card, False) for b in rest)
    player = replace(
        player,
        bombs=rest,
        test_counter=counter,
        test_workers=tested.workers,
        score=player.score - lost + counter + raised,
    )
    return replace(_set_player(state, state.current, player), used_bomb=True)


def _retrieve(state: State) -> State:
    """p.5 の 3 段階。契約は全体の供給へ戻るので、どこにも足さない。"""
    me = state.current
    back: list[Placed] = []
    main: list[tuple[Space, Placed]] = []
    for space, p in state.main:
        if p.owner == me or p.worker.contractor:
            back.append(p)
        else:
            main.append((space, p))
    players: list[Player] = []
    for index, player in enumerate(state.players):
        buildings = []
        for b in player.buildings:
            gone = [p for p in b.workers if index == me or p.owner == me]
            back += gone
            buildings.append(replace(b, workers=tuple(p for p in b.workers if p not in gone)))
        player = replace(player, buildings=tuple(buildings))
        if index == me:
            for bomb in player.bombs:
                back += list(bomb.workers)
            back += list(player.test_workers)
            bombs = tuple(replace(b, workers=()) for b in player.bombs)
            player = replace(
                player, bombs=bombs, test_workers=(), contractors=type(player.contractors)()
            )
        players.append(player)
    for p in back:
        if not p.worker.contractor:
            owner = players[p.owner]
            players[p.owner] = replace(owner, supply=owner.supply.add(p.worker.role, 1))
    return replace(state, players=tuple(players), main=tuple(main), retrieved=True)


def _end_turn(state: State) -> State:
    return replace(
        state,
        current=(state.current + 1) % len(state.players),
        used_main=False,
        used_building=False,
        used_bomb=False,
        retrieved=False,
    )


def apply_move(state: State, move: Move) -> State:
    match move:
        case PlaceMain():
            return _place_main(state, move)
        case PlaceBuilding():
            return _place_building(state, move)
        case Retrieve():
            return _retrieve(state)
        case BuildBomb():
            return _build_bomb(state, move)
        case LoadBomb():
            return _load_bomb(state, move)
        case TestBomb():
            return _test_bomb(state, move)
        case EndTurn():
            return _end_turn(state)
        case SkipRepair():
            return replace(state, repairing=False)
        case PickBomb(index=i):
            player = state.players[state.me]
            player = replace(player, hand=(*player.hand, state.picking[i]))
            return replace(_set_player(state, state.me, player), picking=())
