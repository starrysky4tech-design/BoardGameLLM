"""押す。期待値はルールブック p.6 の本文と図の例。"""

from bglm.plugins.kna.logic.models import Cell, KnaState
from bglm.plugins.kna.logic.shove import shove_chain
from plugins.kna.support.positions import board, citizen, king, knight


def chain(rows: str, *pieces):  # type: ignore[no-untyped-def]
    state = KnaState(pieces)
    return shove_chain(state, board(rows), Cell(0, 0), Cell(1, 0))


def test_empty_destination_pushes_nothing() -> None:
    assert chain("...", knight(1, 0, 0)) == {}


def test_citizens_and_assassins_are_pushed_one_space_in_a_chain() -> None:
    pushed = chain(
        ".....",
        knight(1, 0, 0),
        citizen(8, 1, 0),
        citizen(9, 2, 0, revealed=True),
        citizen(10, 3, 0),
    )
    assert pushed == {8: Cell(2, 0), 9: Cell(3, 0), 10: Cell(4, 0)}


def test_pushed_from_rooftop_into_street_is_allowed() -> None:
    assert chain(".R.", knight(1, 0, 0), citizen(8, 1, 0)) == {8: Cell(2, 0)}


def test_illegal_street_to_rooftop() -> None:
    assert chain("..R", knight(1, 0, 0), citizen(8, 1, 0)) is None


def test_illegal_into_the_king() -> None:
    assert chain("....", knight(1, 0, 0), citizen(8, 1, 0), king(2, 0)) is None
    assert chain("...", knight(1, 0, 0), king(1, 0)) is None


def test_illegal_off_the_board() -> None:
    assert chain("..", knight(1, 0, 0), citizen(8, 1, 0)) is None


def test_illegal_into_a_knight_at_the_end_of_a_chain() -> None:
    assert (
        chain(".....", knight(1, 0, 0), citizen(8, 1, 0), citizen(9, 2, 0), knight(2, 3, 0)) is None
    )
