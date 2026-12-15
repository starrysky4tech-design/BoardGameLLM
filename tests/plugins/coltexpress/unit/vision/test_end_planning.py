"""実行フェイズの画面を見るたびに、追跡の候補を作り直さないこと。"""

from bglm.plugins.coltexpress.logic.models import Character, Phase
from bglm.plugins.coltexpress.logic.rules import ColtRules
from bglm.plugins.coltexpress.logic.tracking import Node
from bglm.plugins.coltexpress.vision.observer import ColtRecognizer, Memo
from plugins.coltexpress.support.states import bandit, state


def test_execution_candidates_are_kept_as_they_are() -> None:
    # 数千件を作り直すと数秒かかり、相手の行動を撮り逃して候補があふれた(実機 20261213)
    nodes = (
        Node(state(bandit(Character.DJANGO, 0), bandit(Character.GHOST, 1), phase=Phase.EXECUTION)),
    )
    memo = Memo(nodes=nodes)

    ColtRecognizer(ColtRules(), memo)._end_planning()

    assert memo.nodes is nodes
