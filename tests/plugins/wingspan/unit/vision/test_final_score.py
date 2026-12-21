"""終局の得点の読み取り。実画面の期待値は、画像を目で見て確かめた値。"""

from pathlib import Path

import cv2
import numpy as np
import pytest

from bglm.plugins.wingspan.vision.final_score import (
    FinalScore,
    ScoreRow,
    my_row,
    parse_items,
    parse_total,
    read_final_score,
)
from bglm.toolkit.ocr_reader import RawLine

DATA = Path("datasets/raw/wingspan/feasibility")
needs_images = pytest.mark.skipif(
    not (DATA / "177_detail.png").exists(), reason="実画面が無い(Git 管理外)"
)


def lines(*items: tuple[str, int]) -> list[RawLine]:
    return [RawLine(y=0.0, text=text, confidence=1.0, x=float(x)) for text, x in items]


def test_total_is_the_rightmost_number() -> None:
    assert parse_total(lines(("17", 1168), ("52", 1532))) == 52


def test_total_ignores_the_feather_mark_after_the_number() -> None:
    assert parse_total(lines(("60》", 1673))) == 60


def test_total_ignores_the_animation_increment() -> None:
    assert parse_total(lines(("+13", 915))) is None


def test_items_split_merged_zero_cards() -> None:
    read = lines(("27", 829), ("0", 1039), ("18", 1172), ("18", 1423), ("00", 1568))
    assert parse_items(read, 63) == (27, 0, 18, 18, 0, 0)


def test_items_split_three_merged_cards() -> None:
    # 実機 2026-12-22: 「2」「0」「0」の札が並び、OCR が「200」と返した(合計 15)
    read = lines(("8", 712), ("0", 782), ("5", 830), ("200", 940))
    assert parse_items(read, 15) == (8, 0, 5, 2, 0, 0)


def test_items_only_split_numbers_that_contain_a_zero_card() -> None:
    # 実機 2026-12-22: 「20」は 2 と 0。「24」を 2 と 4 に分けても合計 59 になるが、0 の無い数字は分けない
    read = lines(("24", 817), ("13", 1109), ("10", 1294), ("20", 1404), ("10", 1535))
    assert parse_items(read, 59) == (24, 13, 10, 2, 0, 10)


def test_items_with_no_split_that_fits_the_total_and_the_count_are_rejected() -> None:
    # 「10」は 10 とも 1 と 0 とも読めるが、どの分け方でも、6 個で合計 11 にならない
    read = lines(("10", 1), ("1", 2), ("0", 3), ("0", 4), ("0", 5))
    assert parse_items(read, 11) is None


def test_items_split_a_zero_card_merged_with_the_next_card() -> None:
    read = lines(("28", 842), ("0", 1068), ("15", 1185), ("15", 1400), ("02", 1530))
    assert parse_items(read, 60) == (28, 0, 15, 15, 0, 2)


@pytest.mark.parametrize(
    ("read", "total"),
    [
        (lines(("19", 1), ("1", 2), ("7", 3), ("17", 4), ("7", 5)), 51),  # 5 項目しかない
        (lines(("19", 1), ("1", 2), ("7", 3), ("17", 4), ("7", 5), ("1", 6)), 53),  # 合計が違う
        (lines(("19", 1), ("l", 2)), 20),  # 数字でない断片
        ([], 0),
    ],
)
def test_items_that_do_not_add_up_are_rejected(read: list[RawLine], total: int) -> None:
    assert parse_items(read, total) is None


def test_row_is_unknown_without_the_icon() -> None:
    assert my_row(np.zeros((1080, 2432, 3), dtype=np.uint8)) is None


def test_outcome() -> None:
    assert FinalScore(ScoreRow(52, None), ScoreRow(63, None)).outcome == "loss"
    assert FinalScore(ScoreRow(63, None), ScoreRow(52, None)).outcome == "win"
    assert FinalScore(ScoreRow(50, None), ScoreRow(50, None)).outcome == "tie"


@needs_images
def test_real_final_screen_without_details() -> None:
    score = read_final_score(cv2.imread(str(DATA / "176_final.png")))
    assert score == FinalScore(ScoreRow(52, None), ScoreRow(63, None))


@needs_images
def test_real_final_screen_with_details() -> None:
    score = read_final_score(cv2.imread(str(DATA / "177_detail.png")))
    assert score == FinalScore(
        ScoreRow(52, (19, 1, 7, 17, 7, 1)), ScoreRow(63, (27, 0, 18, 18, 0, 0))
    )


@needs_images
@pytest.mark.parametrize("name", ["175_final_1", "175_final_2"])
def test_real_animation_is_not_read(name: str) -> None:
    assert read_final_score(cv2.imread(str(DATA / f"{name}.png"))) is None


@needs_images
def test_real_final_screen_with_feather_mark_and_merged_cards() -> None:
    """総得点の横の羽根の飾り(「60》」)と、0 と 2 の札のまとまり(「02」)がある画面。"""
    assert read_final_score(cv2.imread(str(DATA / "464_final_feather.png"))) == FinalScore(
        ScoreRow(51, None), ScoreRow(60, None)
    )
    assert read_final_score(cv2.imread(str(DATA / "464_final_detail_feather.png"))) == FinalScore(
        ScoreRow(51, (20, 4, 12, 11, 1, 3)), ScoreRow(60, (28, 0, 15, 15, 0, 2))
    )


@needs_images
def test_real_detail_with_three_merged_cards() -> None:
    score = read_final_score(cv2.imread(str(DATA / "467_final_detail_merged.png")))
    assert score == FinalScore(
        ScoreRow(15, (8, 0, 5, 2, 0, 0)), ScoreRow(64, (25, 0, 16, 22, 0, 1))
    )


@needs_images
def test_real_detail_where_a_zero_card_merged_with_a_two() -> None:
    score = read_final_score(cv2.imread(str(DATA / "468_final_detail_zero_two.png")))
    assert score == FinalScore(
        ScoreRow(44, (20, 0, 10, 6, 0, 8)), ScoreRow(59, (24, 13, 10, 2, 0, 10))
    )
