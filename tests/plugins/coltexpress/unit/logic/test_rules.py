"""ターン、ラウンドの進行、イベント、得点(ルールブック p.3、p.5)。期待値は本文の記述から手で作る。"""

import random
from dataclasses import replace

from bglm.plugins.coltexpress.logic import cards, events, scoring
from bglm.plugins.coltexpress.logic.models import (
    Card,
    Character,
    ColtState,
    DrawCards,
    Event,
    Loot,
    LootKind,
    Phase,
    PlayCard,
    PlayedCard,
    RoundCard,
    Spot,
    Turn,
)
from bglm.plugins.coltexpress.logic.rules import ColtRules
from bglm.plugins.coltexpress.logic.setup import new_game
from plugins.coltexpress.support.states import BOX, JEWEL, LOCO, PLAIN, PURSE, bandit, state

C = Character
RULES = ColtRules()
CHARS = (C.DOC, C.CHEYENNE, C.DJANGO, C.GHOST)


def planning(turns: tuple[Turn, ...]) -> ColtState:
    s = new_game(CHARS, random.Random(1))
    s = replace(s, rounds=(RoundCard("t", turns),) * 5)
    return RULES.deal(s, random.Random(2))


def order_of_actors(s: ColtState) -> list[int]:
    seen = []
    while s.phase is Phase.PLANNING:
        seen.append(s.actor())
        move = next(m for m in RULES.legal_moves(s) if isinstance(m, PlayCard))
        s = RULES.apply(s, move)
    return seen


def test_setup_places_odd_seats_in_caboose():
    s = new_game(CHARS, random.Random(0))
    assert [b.spot for b in s.players] == [Spot(0), Spot(1), Spot(0), Spot(1)]
    assert s.marshal == LOCO
    assert [loot.kind for loot in s.loot_at(Spot(LOCO))] == [LootKind.STRONGBOX]
    assert all(b.loot == (Loot(LootKind.PURSE, 250),) for b in s.players)
    assert s.rounds[-1].station and not any(c.station for c in s.rounds[:-1])


def test_doc_draws_seven_others_six():
    s = planning((Turn.NORMAL,))
    assert [b.hand_count for b in s.players] == [7, 6, 6, 6]


def test_turn_orders():
    assert order_of_actors(planning((Turn.NORMAL,))) == [0, 1, 2, 3]
    assert order_of_actors(planning((Turn.REVERSE,))) == [0, 3, 2, 1]
    assert order_of_actors(planning((Turn.DOUBLE,))) == [0, 0, 1, 1, 2, 2, 3, 3]


def test_tunnel_cards_are_face_down_and_ghost_may_hide_on_first_turn():
    s = planning((Turn.TUNNEL,))
    assert all(m.face_down for m in RULES.legal_moves(s) if isinstance(m, PlayCard))
    ghost = replace(planning((Turn.NORMAL, Turn.NORMAL)), seat=3)
    assert {m.face_down for m in RULES.legal_moves(ghost) if isinstance(m, PlayCard)} == {
        True,
        False,
    }
    later = replace(ghost, turn_index=1)
    assert {m.face_down for m in RULES.legal_moves(later) if isinstance(m, PlayCard)} == {False}


def test_draw_takes_three_or_what_is_left():
    s = planning((Turn.NORMAL,) * 3)
    after = RULES.apply(s, DrawCards())
    assert after.players[0].hand_count == 10  # ドク 7 + 3
    assert cards.deck_count(after, 0) == 0


def test_bullet_cards_cannot_be_played():
    s = planning((Turn.NORMAL,))
    s = s.with_player(0, replace(s.players[0], hand=(Card.BULLET,), hand_count=1))
    assert RULES.legal_moves(s) == [DrawCards()]


def test_round_end_returns_hands_and_passes_first_player():
    # 全員が「3 枚引く」だけなら場は空で、実行は何もせずに次のラウンドへ
    s = planning((Turn.NORMAL,))
    for _ in range(4):
        s = RULES.apply(s, DrawCards())
    assert s.phase is Phase.DEAL
    assert (s.round_index, s.first_player) == (1, 1)
    assert all(b.hand_count == 0 for b in s.players)


def test_cards_resolve_in_the_order_played_and_useless_ones_are_skipped():
    s = planning((Turn.NORMAL,))
    # 席 0 の射撃は届く相手がいなければ飛ばされ、席 1 の階の移動で選択になる
    players = tuple(
        replace(b, spot=Spot(car, roof=False), hand=(card,), hand_count=1)
        for b, car, card in zip(
            s.players, (0, 2, 2, 3), (Card.FIRE, Card.FLOOR, Card.FLOOR, Card.FLOOR), strict=True
        )
    )
    s = replace(s, players=players)
    for card in (Card.FIRE, Card.FLOOR, Card.FLOOR, Card.FLOOR):
        s = RULES.apply(s, PlayCard(card))
    assert s.phase is Phase.EXECUTION
    assert s.actor() == 1


def at(event: Event, *spots: tuple[int, bool], marshal: int = LOCO, **values) -> ColtState:
    players = [bandit(c, *spot) for c, spot in zip(CHARS, spots, strict=True)]
    return events.apply_event(state(*players, marshal=marshal, **values), event)


def test_braking_moves_roof_bandits_forward():
    s = at(Event.BRAKING, (0, True), (4, True), (1, False), (3, True))
    assert [b.spot.car for b in s.players] == [1, 4, 1, 4]


def test_swivel_arm_sends_roof_bandits_to_caboose():
    s = at(Event.SWIVEL_ARM, (3, True), (2, True), (2, False), (0, True))
    assert [b.spot.car for b in s.players] == [0, 0, 2, 0]


def test_angry_marshal_shoots_his_roof_then_moves_back():
    s = at(Event.ANGRY_MARSHAL, (4, True), (3, False), (0, False), (1, False))
    assert s.marshal == 3
    assert s.players[0].bullets_received == 1
    # 移った先の車内にいた盗賊は、遭遇して屋根へ
    assert s.players[1].spot == Spot(3, roof=True)
    assert s.players[1].bullets_received == 1


def test_angry_marshal_stays_in_caboose():
    assert (
        at(Event.ANGRY_MARSHAL, (1, False), (1, False), (2, False), (3, False), marshal=0).marshal
        == 0
    )


def test_rebellion_shoots_everyone_inside():
    s = at(Event.REBELLION, (0, False), (1, True), (2, False), (3, True))
    assert [b.bullets_received for b in s.players] == [1, 0, 1, 0]


def test_take_it_all_adds_the_second_strongbox_once():
    s = at(Event.TAKE_IT_ALL, (0, False), (1, False), (2, False), (3, False), marshal=4)
    assert [loot.kind for loot in s.loot_at(Spot(4))] == [LootKind.STRONGBOX]
    assert events.apply_event(s, Event.TAKE_IT_ALL).floor == s.floor


def test_pickpocketing_only_for_bandits_alone():
    floor = ((Spot(0), PURSE), (Spot(2), PURSE), (Spot(3), JEWEL))
    s = at(Event.PICKPOCKETING, (0, False), (2, False), (2, False), (3, False), floor=floor)
    assert [len(b.loot) for b in s.players] == [1, 0, 0, 0]


def test_marshals_revenge_takes_the_cheapest_purse_only():
    cheap = Loot(LootKind.PURSE, 250)
    players = [
        bandit(C.DOC, 4, True, loot=(PURSE, cheap, JEWEL)),
        bandit(C.CHEYENNE, 4, True, loot=(BOX,)),
        bandit(C.DJANGO, 0),
        bandit(C.GHOST, 1),
    ]
    s = events.apply_event(state(*players), Event.MARSHALS_REVENGE)
    assert s.players[0].loot == (PURSE, JEWEL)
    assert s.players[1].loot == (BOX,)


def test_hostage_pays_bandits_in_or_on_the_locomotive():
    s = at(Event.HOSTAGE, (4, True), (4, False), (3, True), (0, False))
    assert [b.cash for b in s.players] == [250, 250, 0, 0]


def test_gunslinger_ties_and_bullet_tiebreak():
    # p.3: 同数のガンスリンガーは全員に 1000$。同額なら受けた弾の少ない方が勝ち
    players = [
        bandit(C.DOC, 0, loot=(JEWEL,), bullets_left=3, bullets_received=2),
        bandit(C.CHEYENNE, 0, loot=(JEWEL,), bullets_left=3, bullets_received=1),
        bandit(C.DJANGO, 0, loot=(BOX,), bullets_left=6),
    ]
    s = state(*players, phase=Phase.FINISHED, rounds=(PLAIN,) * 5)
    assert scoring.final_money(s) == [1500, 1500, 1000]
    assert [scoring.result_of(s, i) for i in range(3)] == ["lose", "win", "lose"]
    assert RULES.outcome(s) == "lose"


def test_diff_ignores_changes_while_others_move():
    s = planning((Turn.NORMAL,) * 2)
    predicted = RULES.apply(s, DrawCards())  # 次は席 1
    assert RULES.diff(predicted, s) == {}
    assert RULES.diff(s, s) == {}
    moved = s.with_player(0, replace(s.players[0], spot=Spot(2)))
    assert set(RULES.diff(s, moved)) == {"spot"}


def test_unknown_face_down_card_stops_execution():
    s = state(bandit(C.DOC, 0), bandit(C.DJANGO, 1), bandit(C.TUCO, 2))
    s = replace(s, stack=(PlayedCard(1, None, face_down=True),))
    assert RULES.advance(s) == s
