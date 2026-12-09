"""暗殺者が王を攻撃するまでに要る AP の見積もりと、王が城へ着くまでの距離。"""

import heapq
from collections import deque

from bglm.plugins.kna.logic.board import Board
from bglm.plugins.kna.logic.models import Cell, Kind, KnaState


def approach_costs(state: KnaState, board: Board) -> dict[Cell, int]:
    """各マスにいる(公開した)暗殺者が、王に攻撃の届くマスまで進むのに要る AP の下限の見積もり。

    騎士のいるマスは「倒して入る」(+1)、市民のいるマスは「先にどかす」(+1)として数える。
    通りから屋根の上の騎士は倒せないので、通れない。
    """
    king = state.king
    if king is None:
        return {}
    occupancy = state.occupancy()
    best: dict[Cell, int] = {
        c: 0 for c in board.neighbors(king.cell) if board.can_reach(c, king.cell)
    }
    queue = [(0, c) for c in best]
    heapq.heapify(queue)
    while queue:
        cost, cell = heapq.heappop(queue)
        if cost > best[cell]:
            continue
        # 逆向きに広げる: previous から cell へ入る費用を足す
        blocker = occupancy.get(cell)
        for previous in board.neighbors(cell):
            climbs_or_walks = 0 if board.is_roof(previous) and not board.is_roof(cell) else 1
            extra = 0
            if blocker is not None:
                if blocker.kind is Kind.KING:
                    continue
                if blocker.kind is Kind.KNIGHT and not board.can_reach(previous, cell):
                    continue
                extra = 1
            total = cost + climbs_or_walks + extra
            if total < best.get(previous, 1_000):
                best[previous] = total
                heapq.heappush(queue, (total, previous))
    return best


def gate_distance(state: KnaState, board: Board) -> int:
    """王が城へ出るまでの AP の見積もり(通りだけを歩き、騎士と市民はどくものとする)。"""
    king = state.king
    if king is None:
        return 0
    seen = {king.cell}
    queue = deque([(king.cell, 0)])
    while queue:
        cell, steps = queue.popleft()
        if cell in board.gates:
            return steps + 1  # 城門のマスから中へ出る1歩
        for nxt in board.neighbors(cell):
            if nxt not in seen and not board.is_roof(nxt):
                seen.add(nxt)
                queue.append((nxt, steps + 1))
    raise ValueError("王から城門への通りが無い")
