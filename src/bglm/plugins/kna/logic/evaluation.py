"""局面の評価値。手番を終えたときの局面を、手番を持っていた側から見て採点する。"""

import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from bglm.plugins.kna.logic.board import Board
from bglm.plugins.kna.logic.models import (
    ASSASSIN_COUNT,
    KNIGHT_IDS,
    WOUNDS_TO_DIE,
    KnaState,
    Side,
)
from bglm.plugins.kna.logic.rules import ATTACK_COST, winner
from bglm.plugins.kna.logic.threat import approach_costs, gate_distance

WEIGHTS_PATH = Path(__file__).resolve().parents[1] / "data" / "strategy.toml"
WIN = 1_000_000.0
FAR = 1_000
APPROACH_RANGE = 12  # 王への近さを評価に入れる、攻撃の届くマスまでの AP の上限


@dataclass(frozen=True)
class Weights:
    king: dict[str, float]
    assassin: dict[str, float]


def load_weights(path: Path = WEIGHTS_PATH) -> Weights:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    weights = Weights(dict(data["king"]), dict(data["assassin"]))
    # docs/05 の「パラメータ境界値の設計」: 範囲外は読み込み時に弾く
    floor = weights.assassin["approach_floor"]
    if not 0 <= floor <= APPROACH_RANGE:
        raise ValueError(f"approach_floor は 0〜{APPROACH_RANGE}: {floor}")
    return weights


def _wounds_possible(cost: int, ap: int) -> int:
    """王に迫る費用が `cost` の暗殺者が、`ap` で与えうる傷の数。"""
    return max(0, min(WOUNDS_TO_DIE, (ap - cost) // ATTACK_COST))


def score_for_king(
    state: KnaState,
    board: Board,
    groups: Sequence[frozenset[int]],
    assassin_ap: int,
    weights: Weights,
) -> float:
    """`groups` は、手番の最初の事実から作った暗殺者の候補の組。先読みの局面でも同じ組を使う。

    先読みで捕らえた・倒した結果、3人とも除かれる組は、その組なら King の勝ちと数える(p.8)。
    """
    side = winner(state)
    if side is not None:
        return WIN if side is Side.KING else -WIN
    w = weights.king
    costs = approach_costs(state, board)
    by_id = {p.id: costs.get(p.cell, FAR) for p in state.pieces}
    removed_ids = state.captured | state.slain
    deaths = wounds = removed = wins = 0.0
    for group in groups:
        if group <= removed_ids:
            wins += 1
            removed += len(group)
            continue
        nearest = min((by_id.get(i, FAR) for i in group), default=FAR)
        possible = _wounds_possible(nearest, assassin_ap)
        wounds += possible
        deaths += state.wounds + possible >= WOUNDS_TO_DIE
        removed += len(group & removed_ids)
    count = max(1, len(groups))
    king = state.king
    escort = 0
    if king is not None:
        escort = sum(
            1
            for p in state.pieces
            if p.id in KNIGHT_IDS
            and abs(p.cell.col - king.cell.col) + abs(p.cell.row - king.cell.row) == 1
        )
    knights = sum(1 for p in state.pieces if p.id in KNIGHT_IDS)
    # 残りラウンドが少ないほど、城への距離を重くする
    rounds_left = state.total_rounds - state.round_no + 1
    urgency = 1.0 + max(0, 8 - rounds_left) * 0.5
    return (
        w["win"] * wins / count
        - w["death"] * deaths / count
        - w["wound"] * wounds / count
        - w["wounded"] * state.wounds
        - w["distance"] * urgency * gate_distance(state, board)
        + w["knight"] * knights
        + w["removed"] * min(ASSASSIN_COUNT, removed / count)
        + w["escort"] * escort
    )


def score_for_assassin(state: KnaState, board: Board, weights: Weights) -> float:
    side = winner(state)
    if side is not None:
        return WIN if side is Side.ASSASSIN else -WIN
    if state.assassins is None:
        raise ValueError("暗殺者側の評価には、自分の暗殺者が要る")
    w = weights.assassin
    costs = approach_costs(state, board)
    own = [p for p in state.pieces if p.id in state.assassins]
    knights = [p for p in state.pieces if p.id in KNIGHT_IDS]
    # 近づきすぎて、攻撃の前に王側の番で倒されないよう、下限より近くは評価を増やさない
    floor = w["approach_floor"]
    approach = sum(max(0, APPROACH_RANGE - max(floor, costs.get(p.cell, FAR))) for p in own)
    revealed = [p for p in own if p.revealed]
    exposed = sum(
        1
        for p in revealed
        if any(abs(p.cell.col - k.cell.col) + abs(p.cell.row - k.cell.row) <= 3 for k in knights)
    )
    return (
        w["wound"] * state.wounds
        + w["distance"] * gate_distance(state, board)
        + w["knight"] * (len(KNIGHT_IDS) - len(knights))
        + w["approach"] * approach
        - w["exposed"] * exposed
        - w["revealed"] * len(revealed)
    )
