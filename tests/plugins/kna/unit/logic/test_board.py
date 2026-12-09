"""盤の定義。期待値はルールブック p.3 の A 面の図と、実機の画像から手で数えた。"""

from bglm.plugins.kna.logic.board import load_board
from bglm.plugins.kna.logic.models import Cell
from bglm.plugins.kna.logic.rules import initial_state


def test_calamity_market_matches_the_rulebook_figure() -> None:
    board = load_board("calamity_market")
    assert len(board.streets) + len(board.roofs) == 100
    # 屋根: 城 13、右上 7、中央 8、左下 8
    assert len(board.roofs) == 36
    assert board.gates == {Cell(2, 2), Cell(1, 4)}
    assert board.total_rounds == 15


def test_initial_pieces_are_1_king_7_knights_12_citizens_on_distinct_cells() -> None:
    board = load_board()
    state = initial_state(board)
    assert len(state.pieces) == 20
    assert len({p.cell for p in state.pieces}) == 20
    assert board.king_start == Cell(9, 9)
    # 騎士2体は城の屋根から始まる
    assert [c for c in board.knight_starts if board.is_roof(c)] == [Cell(3, 1), Cell(0, 3)]
