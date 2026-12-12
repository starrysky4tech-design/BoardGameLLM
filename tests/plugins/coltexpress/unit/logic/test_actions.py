"""行動 6 種と能力(ルールブック p.4〜6)。期待値は本文の記述から手で作る。"""

from dataclasses import replace

from bglm.plugins.coltexpress.logic import actions, train
from bglm.plugins.coltexpress.logic.models import (
    ChangeFloor,
    Character,
    DropLoot,
    Knock,
    LootKind,
    MoveMarshal,
    MoveTo,
    Pending,
    Punch,
    Rob,
    Shoot,
    Spot,
    Stage,
)
from bglm.plugins.coltexpress.logic.rules import ColtRules
from plugins.coltexpress.support.states import BOX, JEWEL, LOCO, PURSE, bandit, choosing, state

C = Character
RULES = ColtRules()


def four(a=(0, False), b=(1, False), c=(2, False), d=(3, False), chars=None, **values):
    chars = chars or (C.DOC, C.CHEYENNE, C.DJANGO, C.GHOST)
    players = [bandit(ch, *at) for ch, at in zip(chars, (a, b, c, d), strict=True)]
    return state(*players, **values)


def moves(s, stage, actor=0):
    return actions.options(s, Pending(stage, actor))


def test_inside_moves_one_car_and_roof_moves_up_to_three():
    # p.4: 車内は隣の車両、屋根は 1〜3 両
    assert moves(four(a=(2, False)), Stage.MOVE) == [MoveTo(1), MoveTo(3)]
    assert moves(four(a=(0, True)), Stage.MOVE) == [MoveTo(1), MoveTo(2), MoveTo(3)]


def test_locomotive_counts_as_a_car():
    assert moves(four(a=(LOCO, False), marshal=0), Stage.MOVE) == [MoveTo(3)]


def test_floor_change_is_a_choice_even_with_one_option():
    s = choosing(four(), Stage.FLOOR)
    assert RULES.legal_moves(s) == [ChangeFloor()]
    assert RULES.apply(s, ChangeFloor()).players[0].spot == Spot(0, roof=True)


def test_inside_fire_reaches_only_adjacent_cars():
    # p.4: 同じ場所は撃てない。2 両以上先は撃てない
    s = four(a=(1, False), b=(1, False), c=(2, False), d=(3, False))
    assert train.fire_targets(s, 0) == [2]


def test_roof_fire_is_blocked_by_a_bandit_in_between():
    # p.4: 屋根は距離を問わないが、間の盗賊が視線を塞ぐ。同じ車両の 2 人は並んでいる扱い
    s = four(a=(0, True), b=(2, True), c=(2, True), d=(3, True))
    assert train.fire_targets(s, 0) == [1, 2]
    assert train.fire_targets(s, 3) == [1, 2]
    assert train.fire_targets(s, 1) == [0, 3]  # 同じ車両の屋根(2)は撃てない


def test_tuco_shoots_through_the_roof():
    s = four(a=(1, False), b=(1, True), chars=(C.TUCO, C.DOC, C.DJANGO, C.GHOST))
    assert 1 in train.fire_targets(s, 0)


def test_belle_is_targeted_only_when_alone():
    chars = (C.DOC, C.BELLE, C.DJANGO, C.GHOST)
    both = four(a=(0, False), b=(1, False), c=(1, False), chars=chars)
    assert train.fire_targets(both, 0) == [2]
    alone = four(a=(0, False), b=(1, False), c=(3, False), chars=chars)
    assert train.fire_targets(alone, 0) == [1]


def test_fire_moves_a_bullet_to_the_target():
    s = choosing(four(), Stage.FIRE)
    after = RULES.apply(s, Shoot(1))
    assert after.players[0].bullets_left == 5
    assert after.players[1].bullets_received == 1
    assert after.players[1].spot == Spot(1)  # ドクの射撃は相手を動かさない


def test_fire_has_no_effect_without_bullets():
    s = four()
    s = s.with_player(0, replace(s.players[0], bullets_left=0))
    assert moves(s, Stage.FIRE) == []


def test_django_pushes_the_target_but_not_off_the_train():
    chars = (C.DJANGO, C.DOC, C.CHEYENNE, C.GHOST)
    s = choosing(four(a=(1, False), b=(2, False), c=(0, False), chars=chars), Stage.FIRE)
    assert RULES.apply(s, Shoot(1)).players[1].spot == Spot(3)
    assert RULES.apply(s, Shoot(2)).players[2].spot == Spot(0)


def test_rob_takes_loot_only_from_the_same_floor():
    # p.4: 屋根にいると車内の略奪品は取れない
    floor = ((Spot(0), PURSE), (Spot(0), JEWEL), (Spot(0, True), BOX))
    inside = four(floor=floor)
    assert moves(inside, Stage.ROB) == [Rob(LootKind.PURSE), Rob(LootKind.JEWEL)]
    after = RULES.apply(choosing(inside, Stage.ROB), Rob(LootKind.JEWEL))
    assert after.players[0].loot == (JEWEL,)
    assert after.loot_at(Spot(0)) == (PURSE,)


def punch_setup(attacker: Character):
    chars = (attacker, C.DOC, C.DJANGO, C.GHOST)
    s = four(a=(1, False), b=(1, False), c=(3, False), d=(3, True), chars=chars)
    return s.with_player(1, replace(s.players[1], loot=(PURSE, JEWEL)))


def test_punch_chooses_target_then_loot_then_direction():
    s = choosing(punch_setup(C.TUCO), Stage.PUNCH_TARGET)
    assert RULES.legal_moves(s) == [Punch(1)]
    s = RULES.apply(s, Punch(1))
    assert RULES.legal_moves(s) == [DropLoot(LootKind.PURSE), DropLoot(LootKind.JEWEL)]
    s = RULES.apply(s, DropLoot(LootKind.PURSE))
    assert RULES.legal_moves(s) == [Knock(0), Knock(2)]
    s = RULES.apply(s, Knock(2))
    assert s.players[1].spot == Spot(2)
    assert s.players[1].loot == (JEWEL,)
    assert s.loot_at(Spot(1)) == (PURSE,)


def test_cheyenne_keeps_a_dropped_purse_but_not_a_jewel():
    s = choosing(punch_setup(C.CHEYENNE), Stage.PUNCH_LOOT, target=1)
    purse = RULES.apply(RULES.apply(s, DropLoot(LootKind.PURSE)), Knock(2))
    assert purse.players[0].loot == (PURSE,)
    jewel = RULES.apply(RULES.apply(s, DropLoot(LootKind.JEWEL)), Knock(2))
    assert jewel.players[0].loot == ()
    assert jewel.loot_at(Spot(1)) == (JEWEL,)


def test_punch_without_loot_goes_straight_to_direction():
    s = choosing(four(a=(0, False), b=(0, False)), Stage.PUNCH_TARGET)
    s = RULES.apply(s, Punch(1))
    assert RULES.legal_moves(s) == [Knock(1)]  # 最後尾からは前だけ


def test_entering_the_marshal_car_gives_a_bullet_and_escape_to_roof():
    # p.4
    s = choosing(four(a=(3, False), d=(0, False)), Stage.MOVE)
    after = RULES.apply(s, MoveTo(LOCO))
    assert after.players[0].spot == Spot(LOCO, roof=True)
    assert after.players[0].bullets_received == 1
    assert after.neutral_bullets == 12


def test_marshal_moving_in_catches_bandits_inside_only():
    s = choosing(four(c=(3, False), d=(3, True)), Stage.MARSHAL)
    assert RULES.legal_moves(s) == [MoveMarshal(3)]
    after = RULES.apply(s, MoveMarshal(3))
    assert after.players[2].spot == Spot(3, roof=True)
    assert after.players[2].bullets_received == 1
    assert after.players[3].bullets_received == 0


def test_neutral_bullets_are_withheld_when_not_enough():
    # p.6: 全員分に足りなければ配らない
    s = choosing(four(b=(3, False), c=(3, False), neutral_bullets=1), Stage.MARSHAL)
    after = RULES.apply(s, MoveMarshal(3))
    assert [after.players[i].bullets_received for i in (1, 2)] == [0, 0]
    assert after.neutral_bullets == 0
    assert after.players[1].spot == Spot(3, roof=True)


def test_a_dropped_loot_stays_with_the_victim_until_the_direction_is_chosen():
    # 画面の所持品と床は、飛ばす向きを選ぶまで変わらない(実機 20261212)
    s = choosing(punch_setup(C.DJANGO), Stage.PUNCH_LOOT, target=1)
    s = RULES.apply(s, DropLoot(LootKind.JEWEL))
    assert s.players[1].loot == (PURSE, JEWEL)
    assert s.loot_at(Spot(1)) == ()
