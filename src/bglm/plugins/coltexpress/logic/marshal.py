"""中立の弾と、保安官との遭遇。盗賊を動かす操作はここを通し、遭遇を必ず判定する。"""

from dataclasses import replace

from bglm.plugins.coltexpress.logic.models import Card, ColtState, Spot


def give_bullet(state: ColtState, index: int) -> ColtState:
    """弾カードを 1 枚、山札の上へ置く(p.4)。"""
    bandit = state.players[index]
    deck = None if bandit.deck is None else (Card.BULLET, *bandit.deck)
    return state.with_player(
        index, replace(bandit, bullets_received=bandit.bullets_received + 1, deck=deck)
    )


def give_neutral_bullets(state: ColtState, targets: list[int]) -> ColtState:
    """中立の弾が全員分に足りなければ、誰にも配らず、中立の弾の山を取り除く(p.6)。"""
    if len(targets) > state.neutral_bullets:
        return replace(state, neutral_bullets=0)
    for index in targets:
        state = give_bullet(state, index)
    return replace(state, neutral_bullets=state.neutral_bullets - len(targets))


def encounter(state: ColtState) -> ColtState:
    """保安官のいる車内の盗賊は、中立の弾を受けて屋根へ逃げる(p.4)。"""
    inside = Spot(state.marshal, roof=False)
    caught = [i for i, b in enumerate(state.players) if b.spot == inside]
    if not caught:
        return state
    for index in caught:
        bandit = state.players[index]
        state = state.with_player(index, replace(bandit, spot=Spot(state.marshal, roof=True)))
    return give_neutral_bullets(state, caught)


def relocate(state: ColtState, index: int, spot: Spot) -> ColtState:
    bandit = state.players[index]
    return encounter(state.with_player(index, replace(bandit, spot=spot)))


def move_marshal(state: ColtState, car: int) -> ColtState:
    return encounter(replace(state, marshal=car))
