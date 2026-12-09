"""テスト用の盤面を手で組み立てる。4 人戦(客車 0〜3、機関車 4)。"""

from dataclasses import replace

from bglm.plugins.coltexpress.logic.models import (
    Bandit,
    Card,
    Character,
    ColtState,
    Loot,
    LootKind,
    Pending,
    Phase,
    RoundCard,
    Spot,
    Stage,
    Turn,
)

LOCO = 4
PLAIN = RoundCard("plain", (Turn.NORMAL, Turn.NORMAL))
PURSE = Loot(LootKind.PURSE, 300)
JEWEL = Loot(LootKind.JEWEL, 500)
BOX = Loot(LootKind.STRONGBOX, 1000)


def bandit(character: Character, car: int, roof: bool = False, **values: object) -> Bandit:
    return replace(Bandit(character, Spot(car, roof)), **values)  # type: ignore[arg-type]


def state(*players: Bandit, **values: object) -> ColtState:
    """指定しない盗賊は、離れた屋根に置かず、そのまま与えた人数で作る(車両数は人数 + 1)。"""
    base = ColtState(
        players=players,
        me=0,
        marshal=len(players),
        floor=(),
        rounds=(PLAIN,) * 5,
        phase=Phase.EXECUTION,
    )
    return replace(base, **values)  # type: ignore[arg-type]


def choosing(s: ColtState, stage: Stage, actor: int = 0, target: int | None = None) -> ColtState:
    # 場に 1 枚残しておき、選んだ直後にラウンドが終わらないようにする(裏向きの不明なカードで止まる)
    from bglm.plugins.coltexpress.logic.models import PlayedCard

    return replace(
        s,
        phase=Phase.EXECUTION,
        pending=Pending(stage, actor, target),
        stack=(PlayedCard(actor, None, face_down=True),),
    )


__all__ = ["BOX", "JEWEL", "LOCO", "PLAIN", "PURSE", "Card", "bandit", "choosing", "state"]
