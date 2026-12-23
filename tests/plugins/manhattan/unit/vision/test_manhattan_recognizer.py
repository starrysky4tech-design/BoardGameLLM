"""認識器。保存画面を順に返す入出力で確かめる。期待値は画面の目視。

画面とテンプレートは Git 管理外なので、無ければ飛ばす。
"""

import pytest
from tests.plugins.manhattan.support.saved_screens import ASSETS, FakeIo

from bglm.core.models import Drag, UiKind
from bglm.plugins.manhattan.logic.cards import bomb_cards, building_cards
from bglm.plugins.manhattan.logic.models import Role, Space, Workers
from bglm.plugins.manhattan.logic.rules import ManhattanRules
from bglm.plugins.manhattan.vision import layout
from bglm.plugins.manhattan.vision.design import match_name, read_choices
from bglm.plugins.manhattan.vision.hud import read_hud
from bglm.plugins.manhattan.vision.recognizer import (
    Assets,
    ManhattanRecognizer,
    Memory,
    button_lit,
)
from bglm.plugins.manhattan.vision.view import locate_board
from bglm.plugins.manhattan.vision.workers_reading import Token, read_slots


def recognizer(memory: Memory) -> ManhattanRecognizer:
    return ManhattanRecognizer(Assets.load(ASSETS), memory, sleep=lambda _: None)


def test_my_turn() -> None:
    # 基準の視点 → 自分の盤の視点 → 基準の視点
    io = FakeIo("phase3/020_after_ai", "phase3/018_pan2", "phase3/020_after_ai")
    memory = Memory()
    result = recognizer(memory).observe(io, None)
    assert result.low_confidence == ()
    assert result.ui.kind is UiKind.PLAYABLE
    state = result.state
    assert state is not None
    me, rival = state.players
    assert (me.money, me.yellow, me.score) == (5, 5, 0)
    assert (me.fighters, me.bombers) == (1, 1)
    assert me.supply == Workers(2, 1, 0)
    assert rival.supply == Workers(4, 2, 1)
    assert [b.card for b in me.buildings] == [building_cards()["mine_1"]]
    assert me.hand == (bomb_cards()["compensator"],)
    assert memory.building_slots == (0,)
    assert state.market == tuple(
        building_cards()[name]
        for name in (
            "factory_fighter",
            "factory_bomber",
            "university_scientist",
            "factory_aircraft_2",
            "factory_bomber_3",
            "enrichment_1",
            "mine_3",
        )
    )
    assert [c.name for c in state.offered] == ["big_enchilada", "tear_drop", "tomboy"]
    # 視点の操作は、2 回の移動だけ(基準の画面が返るので、表示ボタンは押さない)
    pans = [a for a in io.sent if isinstance(a, Drag) and a.start != a.end]
    assert len(pans) == layout.OWN_VIEW_STEPS
    assert ManhattanRules().legal_moves(state)


def test_second_hand_card_and_new_offered_bombs() -> None:
    # 手札の 2 枚目は 1 枚目の下に並ぶ
    io = FakeIo("phase3/030_turn_base", "phase3/031_turn_own", "phase3/030_turn_base")
    result = recognizer(Memory()).observe(io, None)
    assert result.low_confidence == ()
    state = result.state
    assert state is not None
    assert [c.name for c in state.players[0].hand] == ["compensator", "tomboy"]
    assert [c.name for c in state.offered] == ["fat_chance", "small_fry", "oopsie_daisy"]


def test_hand_in_a_subpixel_offset_capture() -> None:
    # 視点が 1 画素未満ずれて止まり、2 枚目の点が 0.83 に下がる撮影
    io = FakeIo("phase3/030_turn_base", "phase3/033_own_offset", "phase3/030_turn_base")
    result = recognizer(Memory()).observe(io, None)
    assert result.low_confidence == ()
    assert result.state is not None
    assert [c.name for c in result.state.players[0].hand] == ["compensator", "tomboy"]


def test_similar_bombs_on_the_market() -> None:
    # 絵がほとんど同じプルトニウム爆弾 3 種
    io = FakeIo("phase3/052_after_end", "phase3/031_turn_own", "phase3/052_after_end")
    state = recognizer(Memory()).observe(io, None).state
    assert state is not None
    assert [c.name for c in state.offered] == ["big_bertha", "nutcracker", "large_marge"]


def test_hand_in_two_columns() -> None:
    io = FakeIo("phase3/059_cancel", "phase3/060_own_view", "phase3/059_cancel")
    state = recognizer(Memory()).observe(io, None).state
    assert state is not None
    names = [c.name for c in state.players[0].hand]
    assert names == ["compensator", "tomboy", "oopsie_daisy"]


def test_unreadable_hand_card_stops() -> None:
    io = FakeIo("phase3/030_turn_base", "phase3/031_turn_own", "phase3/030_turn_base")
    assets = Assets.load(ASSETS)
    del assets.bombs["tomboy"]  # 知らないカードが手札にある
    result = ManhattanRecognizer(assets, Memory(), sleep=lambda _: None).observe(io, None)
    assert "hand" in result.low_confidence


def test_token_in_a_dim_capture() -> None:
    # 緑の割合が 0.079 に下がった撮影でも、持ち主を読む
    image = FakeIo("phase3/032_dim_token").capture().image
    found = read_slots(image, (0, 0))
    assert found == {Space.UNIVERSITY_SCIENTIST: Token.BLUE, Space.DESIGN_BOMB: Token.GREEN}


def test_board_is_found_under_the_log_text() -> None:
    image = FakeIo("phase3/050_log_over_board").capture().image
    shift = locate_board(image, Assets.load(ASSETS).anchor)
    assert shift is not None
    assert abs(shift[1] - 2 * layout.PAN_STEP_SHIFT) <= layout.VIEW_TOLERANCE


def test_card_under_a_dim_button_is_not_lit() -> None:
    # 相手の 6 枚目の手札が、押せない「手番終了」の後ろに透けて明るくなる
    image = FakeIo("phase3/052_card_under_button").capture().image
    lit = Assets.load(ASSETS).buttons["end_turn"]
    assert button_lit(image, layout.END_TURN_BUTTON, lit) is False


def test_rival_with_only_a_contractor() -> None:
    # 常用がいない束の位置に、灰色の技師の札がある
    io = FakeIo("phase3/056_rival_supply", "phase3/031_turn_own", "phase3/056_rival_supply")
    state = recognizer(Memory()).observe(io, None).state
    assert state is not None
    assert state.players[1].supply.engineers == 0


def test_turn_banner_is_waited_out() -> None:
    io = FakeIo("phase3/053_construction_role")
    result = recognizer(Memory()).observe(io, None)
    assert result.ui.kind is UiKind.WAITING
    assert io.sent == []


def test_board_is_found_beside_a_worker_on_the_universities() -> None:
    image = FakeIo("phase3/057_away").capture().image
    assert locate_board(image, Assets.load(ASSETS).anchor) == (0, 0)


def test_two_workers_on_construction() -> None:
    # 緑の 2 人の上に、青の肉体労働者が重なる。自分の分だけを読む
    io = FakeIo("phase3/054_construction_two", "phase3/031_turn_own", "phase3/054_construction_two")
    memory = Memory()
    memory.baseline = (frozenset(), frozenset())
    state = recognizer(memory).observe(io, None).state
    assert state is not None
    found = {(p.owner, p.worker.role) for s, p in state.main if s is Space.CONSTRUCTION}
    assert found == {(0, Role.LABORER)}


def test_workers_on_the_board() -> None:
    io = FakeIo("phase3/002_continue", "phase3/018_pan2", "phase3/002_continue")
    state = recognizer(Memory()).observe(io, None).state
    assert state is not None
    workers = {(s, p.owner, p.worker.role) for s, p in state.main}
    assert workers == {
        (Space.UNIVERSITY_SCIENTIST, 1, Role.LABORER),
        (Space.UNIVERSITY_PAY, 1, Role.LABORER),
        (Space.CONSTRUCTION, 0, Role.LABORER),
    }
    assert [(b.card, len(b.workers)) for b in state.players[1].buildings] == [
        (building_cards()["university_engineer"], 1)
    ]


def test_mid_turn_without_the_start_of_turn_stops() -> None:
    # 手番終了のボタンが点いているのに、手番の前の盤を見ていない
    io = FakeIo("phase3/019_on_mine", "phase3/019_on_mine")
    image = io.frames[0].image
    hud = read_hud(image, Assets.load(ASSETS).coin)
    assert hud is not None
    result = recognizer(Memory()).compose(image, image, (0, -343), hud)
    assert "turn_progress" in result.low_confidence


def test_design_screen() -> None:
    memory = Memory()
    reader = recognizer(memory)
    before = reader.observe(
        FakeIo("phase3/020_after_ai", "phase3/018_pan2", "phase3/020_after_ai"), None
    ).state
    result = reader.observe(FakeIo("phase3/008_after_end"), before)
    assert result.state is not None
    assert [c.name for c in result.state.picking] == ["compensator", "dear_john"]
    assert [p.x // 10 for p in memory.choices] == [116, 133]


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("phase3/009_bomb_selected", ["compensator", "dear_john"]),
        ("phase3/026_next_turn", ["tear_drop", "tomboy"]),
        ("phase3/062_design_unknown", ["nutcracker", "large_marge"]),
    ],
)
def test_design_choices(name: str, expected: list[str]) -> None:
    image = FakeIo(name).capture().image
    choices = read_choices(image, Assets.load(ASSETS).bombs)
    assert choices is not None
    assert [c.name for c in choices] == expected


def test_unknown_design_card_is_not_named() -> None:
    # 絵が似ていても、名前の文字が合わなければ採らない
    assert match_name("DEAR JOHN", ["oopsie_daisy", "tear_drop"]) is None


@pytest.mark.parametrize("name", ["feasibility/001_launch", "feasibility/037_after_quit"])
def test_other_screens_send_nothing(name: str) -> None:
    io = FakeIo(name)
    result = recognizer(Memory()).observe(io, None)
    assert result.ui.kind is UiKind.UNKNOWN
    assert io.sent == []


def test_game_over_is_read_from_the_log() -> None:
    reader = recognizer(Memory())
    start = FakeIo("phase3/030_turn_base", "phase3/031_turn_own", "phase3/030_turn_base")
    before = reader.observe(start, None).state
    assert before is not None
    result = reader.observe(FakeIo("phase3/067_game_over"), before)
    assert result.ui.kind is UiKind.GAME_OVER
    assert result.state is not None
    assert [p.score for p in result.state.players] == [0, 80]
    assert ManhattanRules().outcome(result.state) == "lose"
