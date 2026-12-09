"""盤(通り・屋根・城門)と、隣接・移動の費用・攻撃の届く範囲。"""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from bglm.plugins.kna.logic.models import Cell, Kind, Piece

BOARD_DIR = Path(__file__).resolve().parents[1] / "data" / "boards"
DIRECTIONS = ((1, 0), (-1, 0), (0, 1), (0, -1))  # 斜めは無い(p.4)


@dataclass(frozen=True)
class Board:
    name: str
    streets: frozenset[Cell]
    roofs: frozenset[Cell]
    gates: frozenset[Cell]
    king_start: Cell
    knight_starts: tuple[Cell, ...]
    citizen_starts: tuple[Cell, ...]
    total_rounds: int

    def __contains__(self, cell: object) -> bool:
        return cell in self.streets or cell in self.roofs

    def is_roof(self, cell: Cell) -> bool:
        return cell in self.roofs

    @cached_property
    def adjacency(self) -> dict[Cell, tuple[Cell, ...]]:
        cells = self.streets | self.roofs
        return {
            c: tuple(n for dc, dr in DIRECTIONS if (n := Cell(c.col + dc, c.row + dr)) in cells)
            for c in cells
        }

    def neighbors(self, cell: Cell) -> Iterator[Cell]:
        yield from self.adjacency[cell]

    def can_reach(self, source: Cell, target: Cell) -> bool:
        """倒す・捕らえる・攻撃の届く範囲。通りからは屋根に届かない(p.5、p.7)。"""
        if target not in self.adjacency[source]:
            return False
        return self.is_roof(source) or not self.is_roof(target)

    def move_cost(self, piece: Piece, source: Cell, target: Cell) -> int | None:
        """隣の1マスへ移る費用。その駒が移れない地形なら None(p.5、p.7)。"""
        climbs = not self.is_roof(source) and self.is_roof(target)
        descends = self.is_roof(source) and not self.is_roof(target)
        if piece.kind is Kind.KING:
            return None if self.is_roof(target) else 1
        if piece.revealed:  # 公開された暗殺者: 移動1、登る1、降りる0
            return 0 if descends else 1
        return 2 if climbs else 1  # 騎士と市民: 移動1、登る2、降りる1


def load_board(name: str = "calamity_market", directory: Path = BOARD_DIR) -> Board:
    data = json.loads((directory / f"{name}.json").read_text(encoding="utf-8"))
    cells = {Cell(c, r): mark for r, line in enumerate(data["rows"]) for c, mark in enumerate(line)}
    unknown = set(cells.values()) - {".", "R", "G"}
    if unknown:
        raise ValueError(f"盤の定義に未知の記号がある: {sorted(unknown)}")
    return Board(
        name=data["name"],
        streets=frozenset(c for c, m in cells.items() if m in ".G"),
        roofs=frozenset(c for c, m in cells.items() if m == "R"),
        gates=frozenset(c for c, m in cells.items() if m == "G"),
        king_start=Cell(*data["king"]),
        knight_starts=tuple(Cell(*c) for c in data["knights"]),
        citizen_starts=tuple(Cell(*c) for c in data["citizens"]),
        total_rounds=int(data["total_rounds"]),
    )
