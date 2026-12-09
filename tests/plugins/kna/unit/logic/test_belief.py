"""暗殺者の候補の組。組の数は組合せを手で数えた。"""

from bglm.plugins.kna.logic.belief import hypotheses
from bglm.plugins.kna.logic.models import CITIZEN_IDS, KnaState
from plugins.kna.support.positions import citizen, king

PIECES = (king(0, 0), *(citizen(i, i - 8, 1) for i in CITIZEN_IDS))


def test_all_220_groups_at_the_start() -> None:
    assert len(hypotheses(KnaState(PIECES))) == 220  # 12C3


def test_revealed_assassin_is_in_every_group() -> None:
    pieces = (citizen(8, 0, 1, revealed=True), *(p for p in PIECES if p.id != 8))
    groups = hypotheses(KnaState(pieces))
    assert len(groups) == 55  # 残り11体から2体
    assert all(8 in g for g in groups)


def test_groups_wholly_captured_are_impossible_because_the_game_did_not_end() -> None:
    gone = frozenset({8, 9, 10})
    state = KnaState(tuple(p for p in PIECES if p.id not in gone), captured=gone)
    groups = hypotheses(state)
    assert len(groups) == 219
    assert gone not in groups
