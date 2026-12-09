"""認識の結果を、評価セットの正解と比べる要素に分解する。"""

from typing import Any

from bglm.core.models import Recognition
from bglm.plugins.kna.logic.models import Kind, KnaState
from bglm.plugins.kna.vision.appearance import citizen_name

LETTERS = {Kind.KING: "K", Kind.KNIGHT: "N", Kind.CITIZEN: "C"}


def describe_recognition(recognition: Recognition[KnaState]) -> dict[str, Any]:
    state = recognition.state
    if state is None or state.card is None:
        return {}
    result: dict[str, Any] = {
        "piece_count": len(state.pieces),
        "king_ap": state.king_ap,
        "knight_ap": state.knight_ap,
        "assassin_ap": state.card.assassin_ap,
        "cuffs": state.cuffs,
        "round": state.round_no,
        "wounds": state.wounds,
    }
    for piece in state.pieces:
        key = f"{piece.cell.col},{piece.cell.row}"
        result[f"piece[{key}]"] = "A" if piece.revealed else LETTERS[piece.kind]
        if piece.kind is Kind.CITIZEN and not piece.revealed:
            result[f"citizen[{key}]"] = citizen_name(piece.id)
    return result
