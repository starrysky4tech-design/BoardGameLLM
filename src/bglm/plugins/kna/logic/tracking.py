"""市民の追跡。相手(暗殺者)の手番の前の局面と、後の盤の読み取りから、市民の個体を対応づける。

暗殺者の手番では、王と騎士は動かず(騎士は倒されて減るだけ)、市民は AP の範囲で移動する(p.7)。
見た目の似かたが最も高く、移動の費用の合計が AP に収まる対応を選ぶ。別の対応と僅差なら、
推測せずに失敗とする。画面には依存しない(似かたは数値として受け取る)。
"""

import heapq
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from bglm.plugins.kna.logic.board import Board
from bglm.plugins.kna.logic.models import CITIZEN_IDS, Cell, Kind, KnaState, Piece, Side
from bglm.plugins.kna.logic.rules import ATTACK_COST, KNIGHT_KILL_COSTS

COST_WEIGHT = 0.01  # 似かたが同じなら、動きの少ない対応を選ぶ
MARGIN = 0.05  # 次点の対応との差がこれ未満なら、決められないとする

Scores = Mapping[Cell, Mapping[int, float]]  # 市民のいるマス → 市民の番号ごとの似かた
Pair = tuple[float, int] | None  # (価値, 費用)。None は対応できない組


@dataclass(frozen=True)
class Observation:
    """相手の手番の後に、盤から読んだもの。"""

    king: Cell | None
    knights: frozenset[Cell]
    citizens: frozenset[Cell]
    assassins: frozenset[Cell]  # 公開された暗殺者のいるマス
    scores: Scores
    wounds: int


@dataclass(frozen=True)
class Tracking:
    state: KnaState | None  # 相手の手番の終わりの局面(手番はまだ ASSASSIN)
    reason: str = ""  # state が None のときの理由


def assign(pairs: Sequence[Sequence[Pair]], budget: int = 0) -> tuple[float, list[int]] | None:
    """各行に別々の列を割り当て、費用の合計が budget 以下で価値の合計が最大の対応を返す。"""
    # (使った列の集合, 費用の合計) → (価値の合計, 行ごとの列)
    best: dict[tuple[int, int], tuple[float, list[int]]] = {(0, 0): (0.0, [])}
    for row in pairs:
        following: dict[tuple[int, int], tuple[float, list[int]]] = {}
        for (used, spent), (value, columns) in best.items():
            for column, pair in enumerate(row):
                if pair is None or used >> column & 1 or spent + pair[1] > budget:
                    continue
                key = (used | 1 << column, spent + pair[1])
                total = value + pair[0]
                if key not in following or total > following[key][0]:
                    following[key] = (total, [*columns, column])
        best = following
    return max(best.values(), key=lambda item: item[0], default=None)


def identify(cells: Sequence[Cell], scores: Scores) -> dict[Cell, int]:
    """前の局面が無いときの対応づけ。似かたの合計が最大になる、重複の無い番号を振る。"""
    pairs: list[list[Pair]] = [
        [(scores[cell].get(number, 0.0), 0) for number in CITIZEN_IDS] for cell in cells
    ]
    found = assign(pairs)
    if found is None:
        raise ValueError(f"市民が多すぎる: {len(cells)}")
    return {cell: CITIZEN_IDS[column] for cell, column in zip(cells, found[1], strict=True)}


def path_costs(board: Board, piece: Piece, blocked: frozenset[Cell]) -> dict[Cell, int]:
    """駒が各マスへ移る費用の下限。ほかの市民は動くので、王と残った騎士だけを障害とする。"""
    best = {piece.cell: 0}
    queue = [(0, piece.cell)]
    while queue:
        cost, cell = heapq.heappop(queue)
        if cost > best[cell]:
            continue
        for following in board.neighbors(cell):
            step = board.move_cost(piece, cell, following)
            if following in blocked or step is None:
                continue
            if following not in best or cost + step < best[following]:
                best[following] = cost + step
                heapq.heappush(queue, (cost + step, following))
    return best


def track(before: KnaState, seen: Observation, board: Board) -> Tracking:
    """`before` は暗殺者の手番の始まり(`rules.apply(state, FinishTurn())` の結果)。"""
    if before.side is not Side.ASSASSIN:
        raise ValueError("暗殺者の手番の始まりの局面を渡す")
    king = before.king
    if king is None or seen.king != king.cell:
        return Tracking(None, "王の位置が変わった")
    knights = {p.cell: p for p in before.pieces if p.kind is Kind.KNIGHT}
    if not seen.knights <= knights.keys():
        return Tracking(None, "騎士が動いた")
    killed = len(knights) - len(seen.knights)
    if killed > len(KNIGHT_KILL_COSTS):
        return Tracking(None, f"騎士が{killed}体減った")
    wounded = seen.wounds - before.wounds
    if wounded < 0:
        return Tracking(None, "王の負傷が減った")

    citizens = [p for p in before.pieces if p.kind is Kind.CITIZEN]
    cells = sorted(seen.citizens) + sorted(seen.assassins)
    if len(cells) != len(citizens):
        return Tracking(None, f"市民の数が合わない: {len(citizens)} → {len(cells)}")
    if len(seen.assassins) < sum(p.revealed for p in citizens):
        return Tracking(None, "公開された暗殺者が減った")
    if (killed or wounded) and not seen.assassins:
        return Tracking(None, "公開された暗殺者がいないのに、被害がある")

    budget = before.assassin_ap - sum(KNIGHT_KILL_COSTS[:killed]) - ATTACK_COST * wounded
    if budget < 0:
        return Tracking(None, "被害が AP を超える")
    blocked = frozenset(seen.knights | {king.cell})
    pairs: list[list[Pair]] = []
    for piece in citizens:
        walking = path_costs(board, piece, blocked)
        # 公開は手番の途中でもできるので、公開して終わる駒は、安いほうの費用を下限にする
        hidden = piece if piece.revealed else replace(piece, revealed=True)
        revealing = path_costs(board, hidden, blocked)
        row: list[Pair] = []
        for cell in cells:
            unmasked = cell in seen.assassins
            costs = revealing if unmasked else walking
            if (piece.revealed and not unmasked) or cell not in costs:
                row.append(None)
                continue
            look = 0.0 if unmasked else seen.scores[cell].get(piece.id, 0.0)
            row.append((look - COST_WEIGHT * costs[cell], costs[cell]))
        pairs.append(row)

    found = assign(pairs, budget)
    if found is None:
        return Tracking(None, "AP の範囲で対応づけられない")
    value, columns = found
    # 公開された暗殺者どうしの入れ替えは区別しないので、市民のマスの組だけで次点を調べる
    for index, column in enumerate(columns):
        if cells[column] in seen.assassins:
            continue
        without = [list(row) for row in pairs]
        without[index][column] = None
        other = assign(without, budget)
        if other is not None and value - other[0] < MARGIN:
            return Tracking(None, f"市民の対応が決められない: {tuple(cells[column])}")

    moved = {
        piece.id: replace(piece, cell=cells[column], revealed=cells[column] in seen.assassins)
        for piece, column in zip(citizens, columns, strict=True)
    }
    pieces = tuple(
        moved.get(p.id, p)
        for p in before.pieces
        if p.kind is not Kind.KNIGHT or p.cell in seen.knights
    )
    return Tracking(replace(before, pieces=pieces, wounds=seen.wounds, knights_killed=killed))
