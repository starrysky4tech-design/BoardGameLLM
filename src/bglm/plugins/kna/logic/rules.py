"""King & Assassins のルール(ルールブック Galakta 2013 の p.4〜8)。画面に依存しない。

未確認(アプリで確かめる): 王が城へ出る手の費用(p.8 の「移動して中へ入る」から、王の移動 1AP と扱う)。
"""

from dataclasses import replace
from typing import Any

from bglm.plugins.kna.logic.board import Board, load_board
from bglm.plugins.kna.logic.models import (
    ASSASSIN_COUNT,
    CITIZEN_IDS,
    KING_ID,
    KNIGHT_IDS,
    WOUNDS_TO_DIE,
    AttackKing,
    Capture,
    FinishTurn,
    Kill,
    Kind,
    KnaMove,
    KnaState,
    Piece,
    Reveal,
    RoundCard,
    Side,
    Step,
)
from bglm.plugins.kna.logic.shove import shove_chain

KNIGHT_KILL_COSTS = (1, 2)  # その手番の1体目、2体目。3体目は無い(p.7)
ATTACK_COST = 2


def initial_state(
    board: Board, my_side: Side = Side.KING, assassins: frozenset[int] | None = None
) -> KnaState:
    pieces = [Piece(KING_ID, Kind.KING, board.king_start)]
    pieces += [
        Piece(i, Kind.KNIGHT, c) for i, c in zip(KNIGHT_IDS, board.knight_starts, strict=True)
    ]
    pieces += [
        Piece(i, Kind.CITIZEN, c) for i, c in zip(CITIZEN_IDS, board.citizen_starts, strict=True)
    ]
    return KnaState(
        tuple(pieces), my_side=my_side, total_rounds=board.total_rounds, assassins=assassins
    )


def draw(state: KnaState, card: RoundCard) -> KnaState:
    """ラウンドの最初にカードをめくる。King 側の手番から始まる(p.5)。"""
    if state.card is not None:
        raise ValueError("このラウンドのカードは、めくり済み")
    return replace(
        state,
        side=Side.KING,
        card=card,
        king_ap=card.king_ap,
        knight_ap=card.knight_ap,
        assassin_ap=0,
        cuffs=card.cuffs,
        knights_killed=0,
    )


def winner(state: KnaState) -> Side | None:
    if state.wounds >= WOUNDS_TO_DIE:
        return Side.ASSASSIN
    if state.escaped:
        return Side.KING
    if len(state.slain) >= ASSASSIN_COUNT or (
        state.assassins is not None
        and len(state.assassins) > 0
        and state.assassins <= (state.captured | state.slain)
    ):
        return Side.KING
    return Side.ASSASSIN if state.expired else None


class KnaRules:
    def __init__(self, board: Board | None = None) -> None:
        self.board = board or load_board()

    # --- 合法手 ---

    def legal_moves(self, state: KnaState) -> list[KnaMove]:
        if state.card is None or winner(state) is not None:
            return []
        moves = self._king_moves(state) if state.side is Side.KING else self._assassin_moves(state)
        moves.append(FinishTurn())
        return moves

    def _king_moves(self, state: KnaState) -> list[KnaMove]:
        board = self.board
        occupancy = state.occupancy()
        moves: list[KnaMove] = []
        for piece in state.pieces:
            if piece.kind is Kind.KING and state.king_ap >= 1:
                moves += [
                    Step(piece.id, c)
                    for c in board.neighbors(piece.cell)
                    if c not in occupancy and not board.is_roof(c)
                ]
                if piece.cell in board.gates:
                    moves.append(Step(piece.id, None))
            elif piece.kind is Kind.KNIGHT:
                for cell in board.neighbors(piece.cell):
                    cost = board.move_cost(piece, piece.cell, cell)
                    if cost is not None and cost <= state.knight_ap:
                        if shove_chain(state, board, piece.cell, cell) is not None:
                            moves.append(Step(piece.id, cell))
                    target = occupancy.get(cell)
                    if (
                        target is None
                        or target.kind is not Kind.CITIZEN
                        or state.knight_ap < 1
                        or not board.can_reach(piece.cell, cell)
                    ):
                        continue
                    if target.revealed:
                        moves.append(Kill(piece.id, target.id))
                    elif state.cuffs:
                        moves.append(Capture(piece.id, target.id))
        return moves

    def _assassin_moves(self, state: KnaState) -> list[KnaMove]:
        board = self.board
        occupancy = state.occupancy()
        king = state.king
        moves: list[KnaMove] = []
        for piece in state.pieces:
            if piece.kind is not Kind.CITIZEN:
                continue
            for cell in board.neighbors(piece.cell):
                cost = board.move_cost(piece, piece.cell, cell)
                if cell not in occupancy and cost is not None and cost <= state.assassin_ap:
                    moves.append(Step(piece.id, cell))
            if not piece.revealed:
                if state.assassins is not None and piece.id in state.assassins:
                    moves.append(Reveal(piece.id))
                continue
            if state.knights_killed < len(KNIGHT_KILL_COSTS):
                if KNIGHT_KILL_COSTS[state.knights_killed] <= state.assassin_ap:
                    moves += [
                        Kill(piece.id, target.id)
                        for cell in board.neighbors(piece.cell)
                        if (target := occupancy.get(cell)) is not None
                        and target.kind is Kind.KNIGHT
                        and board.can_reach(piece.cell, cell)
                    ]
            if (
                king is not None
                and state.assassin_ap >= ATTACK_COST
                and board.can_reach(piece.cell, king.cell)
            ):
                moves.append(AttackKing(piece.id))
        return moves

    # --- 適用 ---

    def apply(self, state: KnaState, move: KnaMove) -> KnaState:
        """手を適用した局面。合法かどうかは呼び出し側が `legal_moves` で確かめる。"""
        match move:
            case Step(piece=piece_id, to=to):
                return self._step(state, self._require(state, piece_id), to)
            case Kill(target=target_id):
                target = self._require(state, target_id)
                rest = tuple(p for p in state.pieces if p.id != target_id)
                if target.kind is Kind.KNIGHT:
                    return replace(
                        state,
                        pieces=rest,
                        assassin_ap=state.assassin_ap - KNIGHT_KILL_COSTS[state.knights_killed],
                        knights_killed=state.knights_killed + 1,
                    )
                return replace(
                    state,
                    pieces=rest,
                    knight_ap=state.knight_ap - 1,
                    slain=state.slain | {target_id},
                )
            case Capture(target=target_id):
                return replace(
                    state,
                    pieces=tuple(p for p in state.pieces if p.id != target_id),
                    knight_ap=state.knight_ap - 1,
                    cuffs=False,
                    captured=state.captured | {target_id},
                )
            case Reveal(piece=piece_id):
                return replace(
                    state,
                    pieces=tuple(
                        replace(p, revealed=True) if p.id == piece_id else p for p in state.pieces
                    ),
                )
            case AttackKing():
                return replace(
                    state, assassin_ap=state.assassin_ap - ATTACK_COST, wounds=state.wounds + 1
                )
            case FinishTurn():
                return self._finish(state)

    def _require(self, state: KnaState, piece_id: int) -> Piece:
        piece = state.piece(piece_id)
        if piece is None:
            raise ValueError(f"盤上に無い駒: {piece_id}")
        return piece

    def _step(self, state: KnaState, piece: Piece, to: Any) -> KnaState:
        if to is None:
            return replace(
                state,
                pieces=tuple(p for p in state.pieces if p.id != piece.id),
                king_ap=state.king_ap - 1,
                escaped=True,
            )
        cost = self.board.move_cost(piece, piece.cell, to)
        if cost is None:
            raise ValueError(f"移れないマス: {piece} → {to}")
        moved = {piece.id: to}
        if piece.kind is Kind.KNIGHT:
            pushed = shove_chain(state, self.board, piece.cell, to)
            if pushed is None:
                raise ValueError(f"押せないので移動できない: {piece} → {to}")
            moved |= pushed
        pieces = tuple(replace(p, cell=moved[p.id]) if p.id in moved else p for p in state.pieces)
        if piece.kind is Kind.KING:
            return replace(state, pieces=pieces, king_ap=state.king_ap - cost)
        if piece.kind is Kind.KNIGHT:
            return replace(state, pieces=pieces, knight_ap=state.knight_ap - cost)
        return replace(state, pieces=pieces, assassin_ap=state.assassin_ap - cost)

    def _finish(self, state: KnaState) -> KnaState:
        if state.card is None:
            raise ValueError("ラウンドカードをめくる前に、手番は終えられない")
        if state.side is Side.KING:  # 使い残した AP は消える(p.5)
            return replace(
                state,
                side=Side.ASSASSIN,
                king_ap=0,
                knight_ap=0,
                cuffs=False,
                assassin_ap=state.card.assassin_ap,
            )
        last = state.round_no >= state.total_rounds
        return replace(
            state,
            side=Side.KING,
            card=None,
            assassin_ap=0,
            round_no=state.round_no if last else state.round_no + 1,
            expired=last,
        )

    # --- 判定 ---

    def is_terminal(self, state: KnaState) -> bool:
        return winner(state) is not None

    def outcome(self, state: KnaState) -> str | None:
        side = winner(state)
        if side is None:
            return None
        return "win" if side is state.my_side else "lose"

    def diff(self, predicted: KnaState, actual: KnaState) -> dict[str, Any]:
        """予測と実際の差。相手の手番を挟む予測は、比べられないので差を数えない。"""
        if predicted.card is None or predicted.side is not predicted.my_side:
            return {}
        result: dict[str, Any] = {}

        def view(state: KnaState) -> dict[str, str]:
            return {
                f"{p.cell.col},{p.cell.row}": p.kind.value + ("+revealed" if p.revealed else "")
                for p in state.pieces
            }

        before, after = view(predicted), view(actual)
        for key in sorted(before.keys() | after.keys()):
            if before.get(key) != after.get(key):
                result[f"cell[{key}]"] = [before.get(key), after.get(key)]
        for name in ("side", "round_no", "king_ap", "knight_ap", "assassin_ap", "cuffs", "wounds"):
            if getattr(predicted, name) != getattr(actual, name):
                result[name] = [str(getattr(predicted, name)), str(getattr(actual, name))]
        return result
