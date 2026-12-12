"""対局の開始と終局後の後始末の、画面送り(端末に依存しない部分)。

画面の種類を見て、その画面で押すと決めた位置だけを押し、目標の画面になるまで繰り返す。
- 計画に無い画面(エラー、一時停止、対局中の盤など)では、何も押さずに止まる。種類が分からない画面は、
  遷移の途中とみなして待つ(推測で押さない)
- 押す点が禁止領域(`layout.forbidden_at`)に入る、画面の左端が既知の位置にない、同じ画面で繰り返し
  押している、のどれかなら止まる
座標は `vision/layout.py` の値(実機の確認は RESULT.md §2、§3.5)。
"""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from bglm.plugins.coltexpress.vision import layout
from bglm.plugins.coltexpress.vision.screens import ScreenKind

Point = tuple[int, int]

START_GOALS = frozenset({ScreenKind.CARD_PLANNING, ScreenKind.TABLE})
FINISH_GOALS = frozenset({ScreenKind.MENU})
REPEAT_LIMIT = 3  # 同じ種類の画面で、計画を実行してよい回数
TRIES = 40


class FlowStopError(Exception):
    """続けられない。入力は送らない。"""


@dataclass(frozen=True)
class Press:
    name: str
    point: Point  # 基準の左端(351)の座標。送るときに、画像ごとのずれを足す


@dataclass(frozen=True)
class Seen:
    kind: ScreenKind
    offset: int | None  # `layout.content_offset`。分からなければ None


def start_plan(kind: ScreenKind, character: str) -> tuple[Press, ...]:
    """メニューから、ローカルの 4 人対局を作り、キャラクターを決定するまで。"""
    if character not in layout.SELECT_X:
        raise ValueError(f"キャラクターが不明: {character}")
    x = layout.SELECT_X[character]
    buttons = layout.BUTTONS
    plans: dict[ScreenKind, tuple[Press, ...]] = {
        ScreenKind.MENU: (Press("menu_classic", buttons["menu_classic"]),),
        ScreenKind.CLASSIC: (Press("classic_create", buttons["classic_create"]),),
        # 上段のタブは「ローカルで遊ぶ」(オンラインは禁止)。人数は 4 人
        ScreenKind.CREATE: (
            Press("create_local_tab", buttons["create_local_tab"]),
            Press("create_players_4", buttons["create_players_4"]),
            Press("create_play", buttons["create_play"]),
        ),
        # 1 回目のタップで能力の説明になり、同じ x の下側が「決定」になる
        ScreenKind.SELECT: (
            Press(f"select_{character}", (x, layout.SELECT_Y)),
            Press(f"confirm_{character}", (x, layout.SELECT_CONFIRM_Y)),
        ),
    }
    return plans.get(kind, ())


def finish_plan(kind: ScreenKind) -> tuple[Press, ...]:
    """終局の「勝利!!」の帯を閉じ、順位表から「メニューへ」でメニューに戻る。"""
    plans: dict[ScreenKind, tuple[Press, ...]] = {
        ScreenKind.WINNER: (Press("dismiss_winner", layout.BUTTONS["dismiss_winner"]),),
        ScreenKind.RESULT: (Press("result_menu", layout.BUTTONS["result_menu"]),),
    }
    return plans.get(kind, ())


def advance(
    look: Callable[[], Seen],
    tap: Callable[[Point], None],
    plan_for: Callable[[ScreenKind], tuple[Press, ...]],
    goals: frozenset[ScreenKind],
    sleep: Callable[[float], None],
    settle_sec: float = 3.0,
    tries: int = TRIES,
) -> ScreenKind:
    """目標の画面になるまで、画面ごとの計画を実行する。なれなければ FlowStopError。"""
    runs: Counter[ScreenKind] = Counter()
    for _ in range(tries):
        seen = look()
        if seen.kind in goals:
            return seen.kind
        plan = plan_for(seen.kind)
        if not plan:
            if seen.kind is not ScreenKind.UNKNOWN:
                raise FlowStopError(f"計画に無い画面: {seen.kind.value}")
            sleep(settle_sec)  # 遷移の途中。待って見直す
            continue
        runs[seen.kind] += 1
        if runs[seen.kind] > REPEAT_LIMIT:
            raise FlowStopError(f"同じ画面で押し続けている: {seen.kind.value}")
        for press in plan:
            current = look()
            if current.kind is not seen.kind:
                break  # 画面が変わった。見直して計画を選び直す
            if current.offset is None:
                raise FlowStopError("画面の左端が既知の位置にない")
            point = (press.point[0] + current.offset, press.point[1])
            hit = layout.forbidden_at(point, current.kind.value, current.offset)
            if hit:
                raise FlowStopError(f"押してはいけない場所: {hit}({press.name})")
            tap(point)
            sleep(settle_sec)
    raise FlowStopError("目標の画面まで進めない")
