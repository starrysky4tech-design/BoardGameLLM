"""画面 1 枚の読み取りをまとめ、追跡中の状態(ColtState)と照合する。

盤面の位置(盗賊・保安官・略奪品の場所)は画面から読まず、論理側の追跡から得る。画面は、追跡の検算に使う。
読めたものが追跡と食い違えば、`check` がその内容を返す。1 件でもあれば、呼び出し側は入力を送らず止まる。
読めなかったもの(None)は食い違いではない。ただし、手を決める根拠(選択の印)は、読めたもの全部が
合法な選択肢と一致することを求める。
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from bglm.plugins.coltexpress.logic import actions
from bglm.plugins.coltexpress.logic.models import (
    Card,
    ChangeFloor,
    ColtMove,
    ColtState,
    DropLoot,
    Knock,
    LootKind,
    MoveMarshal,
    Phase,
    Punch,
    Rob,
    Shoot,
    Turn,
)
from bglm.plugins.coltexpress.vision.hand import Stack, read_hand
from bglm.plugins.coltexpress.vision.hud import Hud, read_hud
from bglm.plugins.coltexpress.vision.played_cards import ActiveCard, read_active_card
from bglm.plugins.coltexpress.vision.prompts import TARGET_HUES, Marker, MarkerKind, read_markers
from bglm.plugins.coltexpress.vision.screens import ScreenKind, classify_screen
from bglm.plugins.coltexpress.vision.turn_track import (
    Banner,
    TurnTrack,
    read_banner,
    read_turn_track,
)

LOOT_MARKER = {LootKind.PURSE: MarkerKind.PURSE, LootKind.JEWEL: MarkerKind.JEWEL}  # 金庫は未観測


@dataclass(frozen=True)
class FrameReading:
    """画面 1 枚から読めたもの。読めなかったものは None(または空)。"""

    kind: ScreenKind
    confidence: float
    banner: Banner | None = None
    track: TurnTrack | None = None
    hud: Hud | None = None
    hand: tuple[Stack, ...] | None = None
    markers: tuple[Marker, ...] = ()
    active: ActiveCard | None = None


def read_frame(image: NDArray[np.uint8]) -> FrameReading:
    """対局中の盤(TABLE)のときだけ、中身を読む。"""
    kind, confidence = classify_screen(image)
    if kind is not ScreenKind.TABLE:
        return FrameReading(kind, confidence)
    banner = read_banner(image)
    executing = banner is not None and banner.phase is Phase.EXECUTION
    return FrameReading(
        kind,
        confidence,
        banner=banner,
        track=read_turn_track(image),
        hud=read_hud(image),
        hand=None if executing else read_hand(image),  # 実行中の手札は使わないので、読まない
        markers=read_markers(image),
        active=read_active_card(image),
    )


def check(state: ColtState, reading: FrameReading) -> list[str]:
    """追跡中の状態と、画面の読み取りの食い違い。空なら一致(または読めたものがすべて一致)。"""
    if reading.kind in (ScreenKind.CARD_PLANNING, ScreenKind.CARD_EXECUTION):
        return [] if state.notice else ["ラウンドカードの表示が出ているが、追跡では出ていない"]
    if reading.kind is not ScreenKind.TABLE:
        return [f"対局中の盤ではない: {reading.kind.value}"]
    problems: list[str] = []
    if state.notice:
        problems.append("追跡ではラウンドカードの表示が出ているが、盤が映っている")
    problems += _check_progress(state, reading)
    problems += _check_hud(state, reading.hud)
    problems += _check_hand(state, reading)
    problems += _check_choice(state, reading)
    return problems


def _check_progress(state: ColtState, reading: FrameReading) -> list[str]:
    problems: list[str] = []
    banner, track = reading.banner, reading.track
    if banner is not None:
        if banner.round_number is not None and banner.round_number - 1 != state.round_index:
            problems.append(f"ラウンド: 画面 {banner.round_number}、追跡 {state.round_index + 1}")
        if state.phase in (Phase.PLANNING, Phase.EXECUTION) and banner.phase is not state.phase:
            problems.append(f"フェイズ: 画面 {banner.phase.value}、追跡 {state.phase.value}")
    if track is not None and state.rounds[state.round_index] is not None:
        if track.card.id != state.round_card.id:
            problems.append(f"ラウンドカード: 画面 {track.card.id}、追跡 {state.round_card.id}")
        elif state.phase is Phase.PLANNING and track.current != state.turn_index:
            problems.append(f"ターン: 画面 {track.current}、追跡 {state.turn_index}")
    return problems


def _check_hud(state: ColtState, hud: Hud | None) -> list[str]:
    if hud is None:
        return []
    problems: list[str] = []
    by_character = {bandit.character.value: i for i, bandit in enumerate(state.players)}
    actor = _actor(state)
    for panel in hud.panels:
        index = by_character.get(panel.character)
        if index is None:
            problems.append(f"追跡にいないキャラクターが映っている: {panel.character}")
            continue
        bandit = state.players[index]
        name = panel.character
        if panel.bullets is not None and panel.bullets != bandit.bullets_left:
            problems.append(f"{name}の弾: 画面 {panel.bullets}、追跡 {bandit.bullets_left}")
        for label, kind, seen in (
            ("財布", LootKind.PURSE, panel.purses),
            ("宝石", LootKind.JEWEL, panel.gems),
        ):
            have = sum(1 for loot in bandit.loot if loot.kind is kind)
            if seen is not None and seen != have:
                problems.append(f"{name}の{label}: 画面 {seen}、追跡 {have}")
        if actor is not None and panel.active != (index == actor):
            problems.append(f"{name}の手番の丸: 画面 {panel.active}、追跡 {index == actor}")
    if hud.start_slot is not None:
        seen_first = hud.panels[hud.start_slot].character
        if seen_first != state.players[state.first_player].character.value:
            problems.append(f"スタートプレイヤー: 画面 {seen_first}")
    if state.phase is Phase.PLANNING and state.rounds[state.round_index]:
        reverse = state.round_card.turns[min(state.turn_index, len(state.round_card.turns) - 1)]
        if hud.start_slot is not None and hud.reverse != (reverse is Turn.REVERSE):
            problems.append(f"回る向き: 画面 {'逆' if hud.reverse else '順'}")
    problems += _check_money(state, hud)
    return problems


def _actor(state: ColtState) -> int | None:
    """次に選ぶ人。今のラウンドカードを追跡していなければ(まだめくられていない)None。"""
    try:
        return state.actor()
    except ValueError:
        return None


def _check_money(state: ColtState, hud: Hud) -> list[str]:
    """財布だけで額が全部分かるときだけ照合する(宝石と金庫の額の表示は未確認)。"""
    me = state.players[state.me]
    if hud.money is None:
        return []
    values: list[int] = []
    for loot in me.loot:
        if loot.kind is not LootKind.PURSE or loot.value is None:
            return []
        values.append(loot.value)
    total = sum(values) + me.cash
    return [] if total == hud.money else [f"所持金: 画面 {hud.money}、追跡 {total}"]


def _check_hand(state: ColtState, reading: FrameReading) -> list[str]:
    """計画フェイズの、縮んだ手札。弾のカードは数えない(見た目が未確認)。"""
    if reading.hand is None or state.phase is not Phase.PLANNING or not reading.hand:
        return []
    me = state.players[state.me]
    if me.hand is None:
        return []
    expected: dict[Card, int] = {}
    for card in me.hand:
        if card is not Card.BULLET:
            expected[card] = expected.get(card, 0) + 1
    seen = {stack.card: stack.count for stack in reading.hand}
    if seen != expected:
        return [f"手札: 画面 {_hand_text(seen)}、追跡 {_hand_text(expected)}"]
    return []


def _hand_text(hand: dict[Card, int]) -> str:
    return " ".join(
        f"{card.value}{count}" for card, count in sorted(hand.items(), key=lambda i: i[0].value)
    )


def _check_choice(state: ColtState, reading: FrameReading) -> list[str]:
    if state.phase is not Phase.EXECUTION or state.pending is None:
        return []
    pending = state.pending
    problems: list[str] = []
    active = reading.active
    if active is not None:
        if active.card is not actions.STAGE_CARD[pending.stage]:
            problems.append(f"解決中のカード: 画面 {active.card.value}、追跡 {pending.stage.value}")
        owner = state.players[pending.actor].character.value
        if active.owner is not None and active.owner != owner:
            problems.append(f"解決中のカードの持ち主: 画面 {active.owner}、追跡 {owner}")
    legal = actions.options(state, pending)
    markers = reading.markers
    if len(markers) != len(legal):
        problems.append(f"選択の印の数: 画面 {len(markers)}、合法な選択肢 {len(legal)}")
        return problems
    problems += _check_marker_kinds(state, legal, markers)
    return problems


def _check_marker_kinds(
    state: ColtState, legal: Sequence[ColtMove], markers: tuple[Marker, ...]
) -> list[str]:
    """印の種類を、段階ごとに確かめる。未観測の印(車内の移動など)は数だけで済ませる。"""
    seen = sorted(m.kind.value if m.kind else "?" for m in markers)
    problems: list[str] = []
    if legal and all(isinstance(move, (Shoot, Punch)) for move in legal):
        word = MarkerKind.SHOOT if isinstance(legal[0], Shoot) else MarkerKind.PUNCH
        problems += _expect(seen, [word.value] * len(legal))
        expected = {
            state.players[move.target].character.value
            for move in legal
            if isinstance(move, (Shoot, Punch))
        }
        read = {m.target for m in markers if m.target is not None}
        # 色で読める相手は、印の色に必ず出る。出ていなければ、読めない色の印は別の相手
        if missing := sorted((expected & set(TARGET_HUES)) - read):
            problems.append(f"印に出ていない相手: {missing}")
        wrong = sorted(read - expected)
        if wrong:
            problems.append(f"選択の印の相手: 画面 {wrong}、合法な選択肢 {sorted(expected)}")
    elif legal and all(isinstance(move, (Rob, DropLoot)) for move in legal):
        wanted = [
            LOOT_MARKER[move.kind].value if move.kind in LOOT_MARKER else "?"
            for move in legal
            if isinstance(move, (Rob, DropLoot))
        ]
        problems += _expect(seen, wanted)
    elif legal and all(isinstance(move, ChangeFloor) for move in legal):
        problems += _expect_within(seen, {MarkerKind.UP.value, MarkerKind.DOWN.value})
    elif legal and all(isinstance(move, (Knock, MoveMarshal)) for move in legal):
        problems += _expect_within(seen, {MarkerKind.LEFT.value, MarkerKind.RIGHT.value})
    return problems


def _expect(seen: list[str], wanted: list[str]) -> list[str]:
    if seen == sorted(wanted):
        return []
    return [f"選択の印の種類: 画面 {seen}、合法な選択肢 {sorted(wanted)}"]


def _expect_within(seen: list[str], allowed: set[str]) -> list[str]:
    if set(seen) <= allowed:
        return []
    return [f"選択の印の種類: 画面 {seen}、想定 {sorted(allowed)}"]
