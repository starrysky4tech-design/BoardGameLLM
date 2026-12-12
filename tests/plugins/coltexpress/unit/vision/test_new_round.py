"""ラウンドの配り直しの追跡。自分の受けた弾の数が違う候補を、候補ごとに判定する。"""

from bglm.plugins.coltexpress.logic.models import Card, Character, Phase, RoundCard, Turn
from bglm.plugins.coltexpress.logic.rules import ColtRules
from bglm.plugins.coltexpress.logic.tracking import Node
from bglm.plugins.coltexpress.vision.hand import Stack
from bglm.plugins.coltexpress.vision.observer import start_rounds
from bglm.plugins.coltexpress.vision.recognizer import FrameReading
from bglm.plugins.coltexpress.vision.screens import ScreenKind
from plugins.coltexpress.support.states import bandit, state

ROUND = RoundCard("next", (Turn.NORMAL, Turn.NORMAL))


def dealing(received: int) -> Node:
    s = state(
        bandit(Character.DJANGO, 0, bullets_received=received),
        bandit(Character.DOC, 1),
        bandit(Character.BELLE, 2),
        bandit(Character.GHOST, 3),
        phase=Phase.DEAL,
        round_index=1,
    )
    return Node(s)


def reading(*stacks: tuple[Card, int]) -> FrameReading:
    hand = tuple(Stack(card, count, 0, 0) for card, count in stacks)
    return FrameReading(ScreenKind.TABLE, 1.0, hand=hand)


def test_candidates_with_too_few_received_bullets_are_dropped_not_the_whole_deal() -> None:
    # 手札 6 枚のうち 4 枚が読めた。残り 2 枚は弾。受けた弾が 1 枚の候補は、あり得ない
    seen = reading((Card.MOVE, 2), (Card.ROB, 1), (Card.FIRE, 1))
    nodes = [dealing(1), dealing(2), dealing(3)]

    started = start_rounds(ColtRules(), nodes, seen, ROUND)

    assert [n.state.players[0].bullets_received for n in started] == [2, 3]
    for node in started:
        hand = node.state.players[0].hand
        assert hand is not None and hand.count(Card.BULLET) == 2 and len(hand) == 6


def test_the_first_candidate_being_wrong_does_not_stop_the_round() -> None:
    seen = reading((Card.MOVE, 2), (Card.ROB, 1), (Card.FIRE, 1))

    started = start_rounds(ColtRules(), [dealing(0), dealing(2)], seen, ROUND)

    assert [n.state.players[0].bullets_received for n in started] == [2]


def test_no_candidate_fits_returns_empty() -> None:
    seen = reading((Card.MOVE, 2), (Card.ROB, 1), (Card.FIRE, 1))

    assert start_rounds(ColtRules(), [dealing(0), dealing(1)], seen, ROUND) == ()


def test_unreadable_hand_returns_empty() -> None:
    assert start_rounds(ColtRules(), [dealing(0)], FrameReading(ScreenKind.TABLE, 1.0), ROUND) == ()
