"""対局の開始・後始末の道具のテスト。偽のアプリで、押す順序と、押さない場合を確かめる。"""

import pytest
from scripts.coltexpress import flow, start_game

from bglm.plugins.coltexpress.vision import layout
from bglm.plugins.coltexpress.vision.screens import ScreenKind

BUTTONS = layout.BUTTONS
SELECT = (layout.SELECT_X["django"], layout.SELECT_Y)
CONFIRM = (layout.SELECT_X["django"], layout.SELECT_CONFIRM_Y)


class FakeApp:
    """押した位置で画面が変わる偽のアプリ(基準の左端の座標 + offset で受ける)。"""

    def __init__(self, kind: ScreenKind, offset: int | None = 0, *, stuck: bool = False) -> None:
        self.kind = kind
        self.offset = offset
        self.stuck = stuck  # 押しても画面が変わらない
        self.taps: list[tuple[int, int]] = []
        self.sleeps: list[float] = []
        self.unknown_first = 0  # 最初の見るたびに UNKNOWN を返す回数(遷移の途中)

    def look(self) -> flow.Seen:
        if self.unknown_first > 0:
            self.unknown_first -= 1
            return flow.Seen(ScreenKind.UNKNOWN, self.offset)
        return flow.Seen(self.kind, self.offset)

    def tap(self, point: flow.Point) -> None:
        self.taps.append(point)
        if self.stuck:
            return
        base = (point[0] - (self.offset or 0), point[1])
        moves = {
            (ScreenKind.MENU, BUTTONS["menu_classic"]): ScreenKind.CLASSIC,
            (ScreenKind.CLASSIC, BUTTONS["classic_create"]): ScreenKind.CREATE,
            (ScreenKind.CREATE, BUTTONS["create_play"]): ScreenKind.SELECT,
            (ScreenKind.SELECT, CONFIRM): ScreenKind.TABLE,
            (ScreenKind.WINNER, BUTTONS["dismiss_winner"]): ScreenKind.RESULT,
            (ScreenKind.RESULT, BUTTONS["result_menu"]): ScreenKind.MENU,
        }
        self.kind = moves.get((self.kind, base), self.kind)

    def run(self, plan_for, goals):  # type: ignore[no-untyped-def]
        return flow.advance(self.look, self.tap, plan_for, goals, self.sleeps.append)


def start(app: FakeApp) -> ScreenKind:
    return app.run(lambda kind: flow.start_plan(kind, "django"), flow.START_GOALS)


@pytest.mark.parametrize("offset", [0, -72])
def test_start_goes_from_the_menu_to_the_table_with_the_planned_taps(offset: int) -> None:
    app = FakeApp(ScreenKind.MENU, offset)

    assert start(app) is ScreenKind.TABLE

    expected = [
        BUTTONS["menu_classic"],
        BUTTONS["classic_create"],
        BUTTONS["create_local_tab"],
        BUTTONS["create_players_4"],
        BUTTONS["create_play"],
        SELECT,
        CONFIRM,
    ]
    assert app.taps == [(x + offset, y) for x, y in expected]


def test_nothing_is_pressed_on_a_screen_outside_the_plan() -> None:
    for kind in (ScreenKind.ERROR, ScreenKind.PAUSE, ScreenKind.RESULT):
        app = FakeApp(kind)
        with pytest.raises(flow.FlowStopError):
            start(app)
        assert app.taps == []


def test_an_unknown_screen_is_waited_out_not_pressed() -> None:
    app = FakeApp(ScreenKind.MENU)
    app.unknown_first = 2

    assert start(app) is ScreenKind.TABLE
    assert len(app.sleeps) >= 2  # 遷移の途中は、待って見直した
    assert app.taps[0] == BUTTONS["menu_classic"]  # 種類が分かるまで、何も押していない


def test_an_unreadable_left_edge_stops_without_input() -> None:
    app = FakeApp(ScreenKind.MENU, None)

    with pytest.raises(flow.FlowStopError, match="左端"):
        start(app)
    assert app.taps == []


def test_pressing_the_same_screen_again_and_again_stops() -> None:
    app = FakeApp(ScreenKind.MENU, stuck=True)

    with pytest.raises(flow.FlowStopError, match="押し続けている"):
        start(app)
    assert len(app.taps) == flow.REPEAT_LIMIT


def test_finish_closes_the_winner_banner_then_returns_to_the_menu() -> None:
    app = FakeApp(ScreenKind.WINNER)

    assert app.run(flow.finish_plan, flow.FINISH_GOALS) is ScreenKind.MENU
    assert app.taps == [BUTTONS["dismiss_winner"], BUTTONS["result_menu"]]


@pytest.mark.parametrize("kind", [ScreenKind.TABLE, ScreenKind.CARD_PLANNING, ScreenKind.PAUSE])
def test_finish_never_presses_during_a_game(kind: ScreenKind) -> None:
    app = FakeApp(kind)

    with pytest.raises(flow.FlowStopError):
        app.run(flow.finish_plan, flow.FINISH_GOALS)
    assert app.taps == []  # 対局中の「メニューへ」は、対局を捨てるか保存するか未確認


@pytest.mark.parametrize("offset", [0, -72])
def test_no_planned_press_is_in_a_forbidden_area(offset: int) -> None:
    for kind in ScreenKind:
        plans = [*flow.start_plan(kind, "django"), *flow.finish_plan(kind)]
        for press in plans:
            point = (press.point[0] + offset, press.point[1])
            assert layout.forbidden_at(point, kind.value, offset) is None, (kind, press.name)


def test_every_character_has_a_select_plan() -> None:
    for name in layout.SELECT_X:
        assert [p.name for p in flow.start_plan(ScreenKind.SELECT, name)] == [
            f"select_{name}",
            f"confirm_{name}",
        ]
    with pytest.raises(ValueError):
        flow.start_plan(ScreenKind.SELECT, "nobody")


def test_start_game_refuses_without_yes(monkeypatch: pytest.MonkeyPatch, capsys) -> None:  # type: ignore[no-untyped-def]
    def forbidden(*_: object) -> None:
        raise AssertionError("端末に接続してはいけない")

    monkeypatch.setattr(start_game, "make_device", forbidden)

    assert start_game.main([]) == 2
    assert "--yes" in capsys.readouterr().out
