"""1 枚の画面(追跡の状態なし)から、評価セットの正解と比べる要素を読む。

認識(`WingspanRecognizer`)は追跡の状態に依存するので、評価では使わない。画面の種類と、
盤・終局の得点を、状態なしで読む部分だけを取り出して、要素ごとの値に分解する。
"""

from dataclasses import dataclass
from typing import Any

from bglm.plugins.wingspan.logic.cards import CardTable, default_table
from bglm.plugins.wingspan.logic.models import HABITATS
from bglm.plugins.wingspan.vision.board_reader import MatRead, read_mat
from bglm.plugins.wingspan.vision.final_score import FinalScore, read_final_score
from bglm.plugins.wingspan.vision.mat import Image
from bglm.plugins.wingspan.vision.recognizer import WingspanRecognizer
from bglm.plugins.wingspan.vision.viewing import viewing


@dataclass(frozen=True)
class FrameReading:
    screen: str
    owner: str | None  # 何も重ならない盤のとき: "me" / "opponent" / "unknown"
    mat: MatRead | None
    final: FinalScore | None


def read_frame(
    image: Image, recognizer: WingspanRecognizer, table: CardTable | None = None
) -> FrameReading:
    screen = recognizer.screen_name(image)
    owner: str | None = None
    mat: MatRead | None = None
    final: FinalScore | None = None
    if screen in ("mat", "opponent_turn"):
        owner = viewing(image).value
        if owner != "unknown":
            mat = read_mat(
                image,
                recognizer.reader(),
                table or default_table(),
                read_line=recognizer.line_reader(),
            )
    elif screen == "dialog:final":
        final = read_final_score(image)
    return FrameReading(screen, owner, mat, final)


def describe_reading(reading: FrameReading) -> dict[str, Any]:
    """要素名 -> 値。読めなかった要素は含めない。同じ種類は "bird[forest,0]" のように添字を付ける。"""
    out: dict[str, Any] = {}
    if reading.owner is not None:
        out["owner"] = reading.owner
    mat = reading.mat
    if mat is not None:
        for habitat in HABITATS:
            for column, bird in enumerate(mat.rows[habitat]):
                out[f"bird[{habitat.value},{column}]"] = bird.name
                out[f"eggs[{habitat.value},{column}]"] = bird.eggs
        out["eggs_total"] = sum(b.eggs for row in mat.rows.values() for b in row)
        if mat.counters.cubes is not None:
            out["cubes"] = mat.counters.cubes
        if mat.counters.food is not None:
            out["food"] = list(mat.counters.food)
        out["feeder"] = list(mat.feeder)
        out["tray"] = list(mat.tray)
    final = reading.final
    if final is not None:
        out["final_total[me]"] = final.mine.total
        out["final_total[opponent]"] = final.opponent.total
        if final.mine.items is not None:
            out["final_items[me]"] = list(final.mine.items)
        if final.opponent.items is not None:
            out["final_items[opponent]"] = list(final.opponent.items)
    return out
