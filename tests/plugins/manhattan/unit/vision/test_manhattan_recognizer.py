"""認識器。保存画面を順に返す入出力で確かめる。期待値は画面の目視。

画面とテンプレートは Git 管理外なので、無ければ飛ばす。
"""

from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
import pytest

from bglm.core.models import Drag, Frame, InputAction, UiKind
from bglm.plugins.manhattan.logic.cards import bomb_cards, building_cards
from bglm.plugins.manhattan.logic.models import Role, Space, Workers
from bglm.plugins.manhattan.logic.rules import ManhattanRules
from bglm.plugins.manhattan.vision import layout
from bglm.plugins.manhattan.vision.design import match_name, read_choices
from bglm.plugins.manhattan.vision.hud import read_hud
from bglm.plugins.manhattan.vision.recognizer import Assets, ManhattanRecognizer, Memory
from bglm.plugins.manhattan.vision.workers_reading import Token, read_slots

ROOT = Path(__file__).resolve().parents[5]
SCREENS = ROOT / "datasets" / "raw" / "manhattan"
ASSETS = ROOT / "assets" / "manhattan"


class FakeIo:
    def __init__(self, *names: str) -> None:
        self.frames = []
        for name in names:
            path = SCREENS / f"{name}.png"
            if not path.exists() or not (ASSETS / "tokens").exists():
                pytest.skip(f"素材が無い(Git管理外): {name}")
            image = np.asarray(cv2.imread(str(path)), dtype=np.uint8)
            self.frames.append(Frame.from_image(image, datetime(2026, 12, 23)))
        self.sent: list[InputAction] = []

    def capture(self) -> Frame:
        return self.frames.pop(0) if len(self.frames) > 1 else self.frames[0]

    def perform(self, action: InputAction) -> None:
        self.sent.append(action)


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


def test_workers_on_the_board() -> None:
    io = FakeIo("phase3/002_continue", "phase3/018_pan2", "phase3/002_continue")
    state = recognizer(Memory()).observe(io, None).state
    assert state is not None
    workers = {(s, p.owner, p.worker.role) for s, p in state.main}
    assert workers == {
        (Space.UNIVERSITY_SCIENTIST, 1, Role.LABORER),
        (Space.UNIVERSITY_PAY, 1, Role.LABORER),
        (Space.CONSTRUCTION, 0, Role.LABORER),
        (Space.CONSTRUCTION, 1, Role.LABORER),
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
