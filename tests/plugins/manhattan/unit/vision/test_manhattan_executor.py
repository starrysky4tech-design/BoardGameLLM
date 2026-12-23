"""実行器。保存画面を順に返す入出力で、送る操作と成否を確かめる。

画面とテンプレートは Git 管理外なので、無ければ飛ばす。
"""

from dataclasses import replace

from tests.plugins.manhattan.support.saved_screens import ASSETS, FakeIo

from bglm.core.models import HoldDrag, Point
from bglm.plugins.manhattan import ManhattanPlugin, PlayableRules
from bglm.plugins.manhattan.logic.cards import building_cards
from bglm.plugins.manhattan.logic.models import (
    BuildBomb,
    EndTurn,
    PlaceBuilding,
    PlaceMain,
    Role,
    SkipRepair,
    Space,
    State,
    Worker,
)
from bglm.plugins.manhattan.vision.executor import ManhattanExecutor, supports
from bglm.plugins.manhattan.vision.recognizer import Assets, ManhattanRecognizer, Memory

LABORER = (Worker(Role.LABORER),)


def turn_state() -> State:
    """手番の開始の局面(保存画面の読み取り)。"""
    io = FakeIo("phase3/030_turn_base", "phase3/031_turn_own", "phase3/030_turn_base")
    reader = ManhattanRecognizer(Assets.load(ASSETS), Memory(), sleep=lambda _: None)
    state = reader.observe(io, None).state
    assert state is not None
    return state


def executor(memory: Memory) -> ManhattanExecutor:
    return ManhattanExecutor(Assets.load(ASSETS), memory, sleep=lambda _: None)


def test_place_on_the_upper_row() -> None:
    state = turn_state()
    # 基準 → 1 段上げる → 置いた後 → 基準に戻して確かめる
    io = FakeIo(
        "phase3/040_resume",
        "phase3/041_pan1",
        "phase3/042_drop_top",
        "phase3/042_drop_top",
        "phase3/044_placed_base",
    )
    result = executor(Memory()).execute(io, state, PlaceMain(Space.FACTORY_FIGHTERS, LABORER))
    assert result.success, result.reason
    drags = [a for a in io.sent if isinstance(a, HoldDrag)]
    assert [(d.start, d.end) for d in drags] == [
        (Point(1078, 690), Point(1313, 355))
    ]  # この画面の盤のずれは -172


def test_nothing_happens_is_a_failure() -> None:
    state = turn_state()
    io = FakeIo("phase3/040_resume", "phase3/041_pan1", "phase3/041_pan1", "phase3/040_resume")
    result = executor(Memory()).execute(io, state, PlaceMain(Space.FACTORY_FIGHTERS, LABORER))
    assert not result.success


def test_unverified_moves_are_not_offered() -> None:
    state = turn_state()
    moves = PlayableRules().legal_moves(state)
    assert moves
    assert all(supports(state, m) for m in moves)
    assert not any(isinstance(m, PlaceMain) and m.space is Space.UNIVERSITY_PAY for m in moves)
    assert not supports(state, BuildBomb(0, LABORER))
    # 産出を選ぶ工場は、選ぶ画面が未観測
    me = state.players[0]
    factory = replace(me.buildings[0], card=building_cards()["factory_fighter"], workers=())
    changed = replace(state, players=(replace(me, buildings=(factory,)), state.players[1]))
    assert not supports(changed, PlaceBuilding(0, LABORER))


def test_hiring_without_regulars_is_not_offered() -> None:
    # 常用の科学者が出払うと、契約を雇う画面になる
    state = turn_state()
    me = replace(state.players[0], supply=replace(state.players[0].supply, scientists=4))
    out = replace(state, players=(me, state.players[1]))
    assert not supports(out, PlaceMain(Space.UNIVERSITY_SCIENTIST, LABORER))
    assert supports(out, PlaceMain(Space.UNIVERSITY_ENGINEER, LABORER))


def test_repair_is_declined() -> None:
    state = turn_state()
    reader = ManhattanRecognizer(Assets.load(ASSETS), Memory(), sleep=lambda _: None)
    repairing = reader.observe(FakeIo("phase3/065_repair"), state).state
    assert repairing is not None
    assert PlayableRules().legal_moves(repairing) == [SkipRepair()]
    io = FakeIo("phase3/065_repair", "phase3/040_resume")
    result = executor(Memory()).execute(io, repairing, SkipRepair())
    assert result.success, result.reason


def test_unsupported_move_sends_nothing() -> None:
    state = turn_state()
    io = FakeIo("phase3/040_resume")
    result = executor(Memory()).execute(io, state, BuildBomb(0, LABORER))
    assert not result.success
    assert io.sent == []


def test_end_turn_needs_a_lit_button() -> None:
    state = turn_state()
    io = FakeIo("phase3/040_resume")
    result = executor(Memory()).execute(io, state, EndTurn())
    assert result.reason == "end_turn_disabled"
    assert io.sent == []


def test_plugin_loads_and_restores_memory() -> None:
    FakeIo("phase3/040_resume")  # 素材が無ければ飛ばす
    plugin = ManhattanPlugin(Assets.load(ASSETS))
    plugin.restore_memory(plugin.snapshot_memory())
    assert plugin.name == "manhattan"
