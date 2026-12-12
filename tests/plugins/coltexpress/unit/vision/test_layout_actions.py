"""操作の位置と、押してはいけない場所。"""

import pytest

from bglm.plugins.coltexpress.vision import layout

BUTTON_SCREEN = {
    "menu_classic": "menu",
    "classic_create": "classic",
    "create_local_tab": "create",
    "create_players_4": "create",
    "create_play": "create",
    "draw_cards": "table",
    "dismiss_card": "card_planning",
    "result_menu": "result",
    "dismiss_winner": "winner",
}


def test_no_button_is_forbidden_on_its_screen() -> None:
    assert set(BUTTON_SCREEN) == set(layout.BUTTONS)
    for name, point in layout.BUTTONS.items():
        assert layout.forbidden_at(point, BUTTON_SCREEN[name]) is None, name
    for x in layout.SELECT_X.values():
        for y in (layout.SELECT_Y, layout.SELECT_CONFIRM_Y):
            assert layout.forbidden_at((x, y), "select") is None, (x, y)


@pytest.mark.parametrize(
    ("point", "screen", "name"),
    [
        ((1222, 845), "menu", "other_games"),
        ((1657, 65), "menu", "bell_icon"),
        ((1852, 65), "classic", "login_icon"),
        ((1272, 855), "classic", "join_game"),
        ((1527, 228), "create", "online_tab"),
        ((2072, 985), "table", "pause"),
    ],
)
def test_forbidden_points(point: layout.Point, screen: str, name: str) -> None:
    assert layout.forbidden_at(point, screen) == name


def test_forbidden_follows_offset() -> None:
    assert layout.forbidden_at((2000, 985), "table", offset=-72) == "pause"
    assert layout.forbidden_at((2000, 985), "table") is None


def test_unknown_screen_forbids_everything_listed() -> None:
    assert layout.forbidden_at((802, 500), "unknown") is not None
    assert layout.forbidden_at((802, 500), "select") is None
