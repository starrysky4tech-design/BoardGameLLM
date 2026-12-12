"""2 局目の記録画面に合わせて手で組んだ状態。p0_113(計画)と p0_128(実行)。"""

from dataclasses import replace

from bglm.plugins.coltexpress.logic.data import round_cards
from bglm.plugins.coltexpress.logic.models import (
    Bandit,
    Card,
    Character,
    ColtState,
    Loot,
    LootKind,
    Phase,
    Spot,
    Stage,
)
from plugins.coltexpress.support.states import choosing

PURSE = Loot(LootKind.PURSE, 250)
JEWEL = Loot(LootKind.JEWEL, 500)
ANGRY = next(card for card in round_cards() if card.id == "angry_marshal")


def _bandit(character: Character, car: int, *loot: Loot, **values: object) -> Bandit:
    return replace(Bandit(character, Spot(car)), loot=loot, **values)  # type: ignore[arg-type]


def _base(phase: Phase) -> ColtState:
    players = (
        _bandit(Character.TUCO, 1, PURSE),
        _bandit(Character.DOC, 2, PURSE, JEWEL),
        _bandit(Character.CHEYENNE, 1, PURSE, JEWEL),
        _bandit(Character.DJANGO, 2, PURSE),
    )
    return ColtState(
        players=players,
        me=3,
        marshal=4,
        floor=((Spot(1), PURSE),) * 4 + ((Spot(2), PURSE),) * 3,  # p0_128 に映る床
        rounds=(ANGRY, None, None, None, None),
        phase=phase,
    )


def planning() -> ColtState:
    """p0_113: ラウンド 1 の計画、1 ターン目の 2 人目(ドク)の番。トゥーコがスタートプレイヤー。"""
    base = _base(Phase.PLANNING)
    players = (
        base.players[0],
        replace(base.players[1], loot=(PURSE,)),
        replace(base.players[2], loot=(PURSE,)),
        replace(
            base.players[3],
            hand=(Card.FLOOR, Card.ROB, Card.ROB, Card.FIRE, Card.PUNCH, Card.MARSHAL),
            hand_count=6,
        ),
    )
    return replace(base, players=players, turn_index=0, seat=1)


def execution() -> ColtState:
    """p0_128: ラウンド 1 の実行、1 ターン目。自分(ジャンゴ)の射撃の相手を選ぶ。"""
    return choosing(_base(Phase.EXECUTION), Stage.FIRE, actor=3)
