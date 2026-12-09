"""King 側から見た、暗殺者の候補の組。均等な重みで持つ。"""

from itertools import combinations

from bglm.plugins.kna.logic.models import ASSASSIN_COUNT, CITIZEN_IDS, KnaState


def hypotheses(state: KnaState) -> list[frozenset[int]]:
    """今の事実と矛盾しない、暗殺者3人の組。

    公開された駒と倒した駒は必ず含む。3人とも除かれていれば終局しているはずなので、
    除いた駒(捕縛・撃破)だけでできる組は外す(p.6、p.8)。
    """
    removed = state.captured | state.slain
    on_board = {p.id for p in state.pieces if p.id in CITIZEN_IDS}
    known = state.slain | {p.id for p in state.pieces if p.revealed}
    rest = sorted((on_board | removed) - known)
    result = []
    for extra in combinations(rest, max(0, ASSASSIN_COUNT - len(known))):
        group = frozenset(known) | frozenset(extra)
        if not group <= removed:
            result.append(group)
    return result
