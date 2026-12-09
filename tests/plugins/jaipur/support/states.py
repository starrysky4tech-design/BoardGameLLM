"""テスト用の局面の組み立て。期待値は、ここではなく各テストにルールの記述から書く。"""

from bglm.plugins.jaipur.logic.models import (
    BONUS_SIZES,
    GOODS,
    NUM_GOODS,
    CardType,
    Earned,
    GameState,
)
from bglm.plugins.jaipur.logic.ruleset import GameRules, load_rules

L, SP, CL, SI, GO, DI, CA = (
    CardType.LEATHER,
    CardType.SPICE,
    CardType.CLOTH,
    CardType.SILVER,
    CardType.GOLD,
    CardType.DIAMOND,
    CardType.CAMEL,
)


def make_state(
    hand0: list[CardType] | None = None,
    hand1: list[CardType] | None = None,
    market: list[CardType] | None = None,
    deck: list[CardType] | None = None,
    herds: tuple[int, int] = (0, 0),
    rules: GameRules | None = None,
    to_move: int = 0,
) -> GameState:
    """トークンの山は満杯。ボーナスの山は並べ替えず、末尾(一番上)が最大の値になる。"""
    rules = rules or load_rules()
    return GameState(
        rules=rules,
        deck=list(deck or []),
        market=list(market if market is not None else [CA, CA, CA, L, SP]),
        hands=[list(hand0 or []), list(hand1 or [])],
        public_hand=[[0] * NUM_GOODS, [0] * NUM_GOODS],
        herds=list(herds),
        goods_piles={t: list(rules.goods_tokens[t]) for t in GOODS},
        bonus_piles={s: sorted(rules.bonus_tokens[s - 3]) for s in BONUS_SIZES},
        earned=[Earned(camel_bonus_value=rules.camel_bonus) for _ in range(2)],
        sold=[],
        to_move=to_move,
        round_first=0,
        round_wins=[0, 0],
        round_no=1,
        round_moves=0,
        deal_seed=0,
    )
