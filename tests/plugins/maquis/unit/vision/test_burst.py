"""まとめて出た巡回(配置の途中で、残りの巡回が一度に出る)の認識のテスト。

盤の画像は 2局目ターン12(2026-11-15)の実画面(Git管理外。無ければ飛ばす)。描画が72px左へずれていたので、
補正して使う。山札の画面は開かず、読んだカードを偽の DeckReader で与える(実機で読んだ5枚)。
"""

from dataclasses import replace

import pytest
from tests.plugins.maquis.support.helpers import (
    FakeDeckReader,
    ScriptedIo,
    frame_path,
    load_frame_image,
)

from bglm.core.models import UiKind
from bglm.plugins.maquis.logic.models import MaquisState, Phase, Resources
from bglm.plugins.maquis.logic.patrol import PatrolDeck, full_deck
from bglm.plugins.maquis.vision.alignment import shifted_back
from bglm.plugins.maquis.vision.cards import visible_cards
from bglm.plugins.maquis.vision.deck_reader import DiscardRead, DiscardsRead
from bglm.plugins.maquis.vision.recognizer import MaquisRecognizer

# 実機で読んだ捨札(新しい順)。ログの出現順(古い順): 故買屋、食料品店、無線A、ポン・レヴェック、ポン・デュ・ノール
BURST_CARDS = (
    ("pont_leveque", "pont_du_nord", "doctor"),
    ("pont_leveque", "black_market", "doctor"),
    ("radio_a", "parade_street", "grocer"),
    ("grocer", "slums", "doctor"),
    ("black_market_fence", "pont_du_nord", "pont_leveque"),
)


def need(*names: str) -> None:
    missing = [n for n in names if not frame_path(n).exists()]
    if missing:
        pytest.skip(f"記録画面が無い(Git管理外): {missing}")


def aligned(name: str):  # type: ignore[no-untyped-def]
    return shifted_back(load_frame_image(name), -72)


def turn_12_start() -> MaquisState:
    return MaquisState(
        turn=12,
        phase=Phase.PLACEMENT,
        agents_total=5,
        unplaced=5,
        prisoners=1,
        deck=full_deck(),
        resources=Resources(morale=1, food=2, medicine=1, funds=2),
        stars=(0, 2),
        recruits_left=0,
    )


def test_visible_cards_reads_the_first_discard_card() -> None:
    need("z_06")
    cards = visible_cards(aligned("z_06"))
    assert cards[0][0] == ("pont_leveque", "pont_du_nord", "doctor")


def test_burst_after_the_first_placement_is_recognised_from_the_discards() -> None:
    # 実機(ターン12): 空き部屋(右上)に1人置くと、巡回が5つ(故買屋・食料品店・無線A・ポン・レヴェック・
    # ポン・デュ・ノール)まとめて出て、未配置が 0 になった
    need("x_18", "x_19")
    reader = FakeDeckReader(
        DiscardRead(None, 0.0, problem="never"), DiscardsRead(BURST_CARDS, 0.99)
    )
    rec = MaquisRecognizer(deck_reader=reader)  # type: ignore[arg-type]
    image = aligned("x_19")
    result = rec.recognize(ScriptedIo([image]), image, turn_12_start())  # type: ignore[arg-type]
    assert result.ui.kind is UiKind.PLAYABLE, result.low_confidence
    state = result.state
    assert state is not None
    assert reader.requested == 5  # そのターンの巡回の合計は M(5)
    assert state.unplaced == 0
    assert state.patrols == {
        "black_market_fence",
        "grocer",
        "radio_a",
        "pont_leveque",
        "pont_du_nord",
    }
    assert state.agents == ("spare_room_ne",)
    assert state.deck.size() == 5  # 全10枚から5枚引いた


def test_burst_is_refused_when_the_cards_do_not_explain_the_board() -> None:
    need("x_18", "x_19")
    wrong = tuple(reversed(BURST_CARDS))  # 引いた順が逆(出現地点が合わない)
    reader = FakeDeckReader(DiscardRead(None, 0.0, problem="never"), DiscardsRead(wrong, 0.99))
    rec = MaquisRecognizer(deck_reader=reader)  # type: ignore[arg-type]
    image = aligned("x_19")
    result = rec.recognize(ScriptedIo([image]), image, turn_12_start())  # type: ignore[arg-type]
    assert result.ui.kind is UiKind.UNKNOWN
    assert result.state is None


def test_burst_stops_when_the_discards_cannot_be_read() -> None:
    need("x_18", "x_19")
    reader = FakeDeckReader(
        DiscardRead(None, 0.0, problem="never"), DiscardsRead((), 0.9, problem="too_few_cards")
    )
    rec = MaquisRecognizer(deck_reader=reader)  # type: ignore[arg-type]
    image = aligned("x_19")
    result = rec.recognize(ScriptedIo([image]), image, turn_12_start())  # type: ignore[arg-type]
    assert result.ui.kind is UiKind.UNKNOWN
    assert "too_few_cards" in result.low_confidence


def test_burst_across_a_reshuffle_reads_only_the_cards_drawn_after_it() -> None:
    # 山札の残りが2枚で5枚引くと、途中で捨札が混ぜ直されて山札が10枚に戻る(実機、2026-11-15)。
    # 混ぜ直す前の2枚は、山札の残り(多重集合)と分かり、順序は盤と照らして決める。捨札に見えるのは後の3枚
    need("x_18", "x_19")
    oldest_two = (BURST_CARDS[4], BURST_CARDS[3])  # 故買屋の巡回、食料品店の巡回
    previous = replace(turn_12_start(), deck=PatrolDeck.of(list(oldest_two)))
    reader = FakeDeckReader(
        DiscardRead(None, 0.0, problem="never"), DiscardsRead(BURST_CARDS[:3], 0.99)
    )
    rec = MaquisRecognizer(deck_reader=reader)  # type: ignore[arg-type]
    image = aligned("x_19")
    result = rec.recognize(ScriptedIo([image]), image, previous)  # type: ignore[arg-type]
    assert result.ui.kind is UiKind.PLAYABLE, result.low_confidence
    assert result.state is not None
    assert reader.requested == 3  # 捨札に見えるのは、混ぜ直した後の分だけ
    assert result.state.deck.size() == 7  # 混ぜ直して10枚、3枚引いた
