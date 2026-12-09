"""両陣営を方針で動かして、1ゲームを完走する自己対戦。山札は暫定(`deck.provisional_deck`)。"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from random import Random
from typing import Protocol

from bglm.core.models import TimeBudget
from bglm.plugins.kna.logic.deck import provisional_deck
from bglm.plugins.kna.logic.models import (
    ASSASSIN_COUNT,
    CITIZEN_IDS,
    FinishTurn,
    KnaMove,
    KnaState,
    RoundCard,
    Side,
)
from bglm.plugins.kna.logic.rules import KnaRules, draw, initial_state, winner

MAX_ACTIONS_PER_TURN = 60  # 降りる(0AP)の往復で手番が終わらないのを防ぐ上限


class Policy(Protocol):
    def choose(self, state: KnaState, legal: Sequence[KnaMove], budget: TimeBudget) -> KnaMove: ...


class RandomPolicy:
    def __init__(self, rng: Random) -> None:
        self._rng = rng

    def choose(self, state: KnaState, legal: Sequence[KnaMove], budget: TimeBudget) -> KnaMove:
        return self._rng.choice(list(legal))


@dataclass(frozen=True)
class GameResult:
    winner: Side
    rounds: int
    actions: int
    state: KnaState
    king_actions: int = 0  # King 側の FinishTurn を除く行動の数


def play_game(
    rules: KnaRules,
    king: Policy,
    assassin: Policy,
    rng: Random,
    cards: Sequence[RoundCard] | None = None,
    think_sec: float = 1.0,
) -> GameResult:
    board = rules.board
    deck = list(cards) if cards is not None else provisional_deck(board.total_rounds)
    rng.shuffle(deck)
    assassins = frozenset(rng.sample(CITIZEN_IDS, ASSASSIN_COUNT))
    state = initial_state(board, assassins=assassins)
    actions = king_actions = 0
    while winner(state) is None:
        if state.card is None:
            state = draw(state, deck.pop())
        policy = king if state.side is Side.KING else assassin
        turn = state.side
        taken = 0
        while state.card is not None and state.side is turn and winner(state) is None:
            legal = rules.legal_moves(state)
            if taken >= MAX_ACTIONS_PER_TURN:
                move: KnaMove = FinishTurn()
            else:
                view = replace(state, assassins=None) if turn is Side.KING else state
                move = policy.choose(view, legal, TimeBudget(think_sec))
            if move not in legal:
                raise ValueError(f"合法手でない手を選んだ: {move}")
            state = rules.apply(state, move)
            taken += 1
            actions += 1
            king_actions += int(turn is Side.KING and not isinstance(move, FinishTurn))
    result = winner(state)
    assert result is not None
    return GameResult(result, state.round_no, actions, state, king_actions)
