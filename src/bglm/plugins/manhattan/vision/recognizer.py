"""画面から局面(State)を組み立てる。2 人戦で、自分は P1(青)。

盤は 2 つの視点で読む。基準の視点でメインボード・相手の盤・得点札を読み、視点を 2 段上げて
自分の盤と手札を読み、基準の視点に戻す。送る入力は、視点の操作だけ。
読めないものがあれば、その名前を low_confidence に入れる(既定値で埋めない)。

読まずに決めているもの:
- 契約労働者の束は未観測。自分は常用を選ぶので持たない。相手の分は読まない
- 賄賂の山は読まず 0 とする(自分の所持金を少なく見積もる側)
- 建造した爆弾の画面は未観測。自分の得点が 0 でなければ止める。相手は得点だけを読む
- 建設のマスの相手の労働者は読まない。何人も重なって役割を読めず、自分の手の判断にも使わない
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.core.models import Frame, Point, Recognition, UiKind, UiState
from bglm.core.protocols import GameIo
from bglm.plugins.manhattan.logic.cards import bomb_cards, building_cards
from bglm.plugins.manhattan.logic.models import (
    BombCard,
    Building,
    BuildingCard,
    Placed,
    Player,
    Role,
    Space,
    State,
    Worker,
    Workers,
)
from bglm.plugins.manhattan.vision import layout
from bglm.plugins.manhattan.vision.camera import Camera
from bglm.plugins.manhattan.vision.card_reading import (
    Templates,
    card_present,
    load_templates,
    read_card,
)
from bglm.plugins.manhattan.vision.design import read_choices
from bglm.plugins.manhattan.vision.hud import Hud, read_hud
from bglm.plugins.manhattan.vision.player_board import read_buildings
from bglm.plugins.manhattan.vision.result import read_winner
from bglm.plugins.manhattan.vision.roles import read_construction_role, read_role
from bglm.plugins.manhattan.vision.screens import Screen
from bglm.plugins.manhattan.vision.supply import read_supply
from bglm.plugins.manhattan.vision.tracks import read_aircraft, read_disc_track
from bglm.plugins.manhattan.vision.workers_reading import Token, read_construction, read_token

ASSETS = Path("assets/manhattan")
ME, RIVAL = 0, 1
COLORS = {Token.BLUE: ME, Token.GREEN: RIVAL}


@dataclass
class Assets:
    anchor: NDArray[np.uint8]
    coin: NDArray[np.uint8]
    cards: Templates
    bombs: Templates
    screens: Templates
    markers: Templates
    tokens: Templates
    buttons: Templates

    @classmethod
    def load(cls, root: Path = ASSETS) -> "Assets":
        def image(name: str) -> NDArray[np.uint8]:
            loaded = cv2.imread(str(root / name))
            if loaded is None:
                raise FileNotFoundError(
                    f"テンプレートが無い: {root / name}(scripts.manhattan.build_templates)"
                )
            return np.asarray(loaded, dtype=np.uint8)

        return cls(
            anchor=image("anchor.png"),
            coin=image("coin.png"),
            cards=load_templates(root / "cards"),
            bombs=load_templates(root / "bombs"),
            screens=load_templates(root / "screens"),
            markers=load_templates(root / "markers"),
            tokens=load_templates(root / "tokens"),
            buttons=load_templates(root / "buttons"),
        )


@dataclass
class Memory:
    """認識器と実行器で共有する、局面に入らない情報。"""

    # この手番の前に置いてあった自分の労働者(盤のマス, 建物の番号)。手番の途中かを見分ける
    baseline: tuple[frozenset[Space], frozenset[int]] | None = None
    building_slots: tuple[int, ...] = ()  # State の自分の建物の番号 → 盤の 10 マスの番号
    choices: tuple[Point, ...] = ()  # State.picking の番号 → 画面の位置


def button_lit(
    image: NDArray[np.uint8], box: tuple[int, int, int, int], lit: NDArray[np.uint8]
) -> bool | None:
    """box のボタンが押せるか。lit は押せるときの絵。どちらとも言えなければ None。"""
    x0, y0, x1, y1 = box
    difference = float(np.mean(np.abs(image[y0:y1, x0:x1].astype(np.int16) - lit.astype(np.int16))))
    if difference <= layout.BUTTON_SAME:
        return True
    return False if difference >= layout.BUTTON_OTHER else None


def _game_over(winner: int, hud: Hud | None, previous: State | None) -> Recognition[State]:
    """勝敗は得点から決める。得点が読めないか記録の勝者と合わなければ、局面を返さない。"""
    ui = UiState(UiKind.GAME_OVER, "game_over")
    scores = [] if hud is None else [p.score for p in hud.players]
    known = [s for s in scores if s is not None]
    if previous is None or len(known) != len(previous.players) or known[winner] != max(known):
        return Recognition(ui, None, 1.0)
    players = tuple(replace(p, score=s) for p, s in zip(previous.players, known, strict=True))
    return Recognition(ui, replace(previous, players=players), 1.0)


@dataclass
class _Read:
    """1 回の観測で読めなかったものを集める。"""

    problems: list[str] = field(default_factory=list)

    def need[T](self, value: T | None, name: str, default: T) -> T:
        # default は型を埋めるだけ。problems がある局面は使わない
        if value is None:
            self.problems.append(name)
            return default
        return value


class ManhattanRecognizer:
    def __init__(
        self,
        assets: Assets,
        memory: Memory,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._assets = assets
        self._memory = memory
        self._camera = Camera(assets.screens, assets.anchor, sleep)

    # --- 観測 ---

    def observe(self, io: GameIo, previous: State | None) -> Recognition[State]:
        base = self._camera.base(io)
        screen, shift = base.screen, base.shift
        if screen is Screen.TURN_BANNER:
            return Recognition(UiState(UiKind.WAITING, screen.value), None, 1.0)
        if screen is Screen.REPAIR:
            ui = UiState(UiKind.PLAYABLE, screen.value)
            if previous is None:
                return Recognition(
                    UiState(UiKind.UNKNOWN, ui.screen), None, 0.0, ("previous_state",)
                )
            return Recognition(ui, replace(previous, picking=(), repairing=True), 1.0)
        if screen is Screen.BOMB_DESIGN:
            return self._observe_design(base.image, previous)
        if screen is not Screen.BOARD or shift != (0, 0):
            return Recognition(UiState(UiKind.UNKNOWN, screen.value), None, 0.0, (screen.value,))
        hud = read_hud(base.image, self._assets.coin)
        if hud is None or hud.current != ME:  # 終局は相手の番の表示のまま止まる
            winner = read_winner(base.image)
            if winner is not None:
                return _game_over(winner, hud, previous)
        if hud is None or hud.current is None:
            return Recognition(UiState(UiKind.UNKNOWN, "board"), None, 0.0, ("hud",))
        if hud.current != ME:
            return Recognition(UiState(UiKind.WAITING, "board"), None, 1.0)
        own = self._camera.up(io, layout.OWN_VIEW_STEPS)
        self._camera.base(io)  # 画面の変化の確認と実行器のために、基準の視点に戻す
        if own is None or own.shift is None:
            return Recognition(UiState(UiKind.UNKNOWN, "board"), None, 0.0, ("own_view",))
        return self.compose(base.image, own.image, own.shift, hud)

    def _observe_design(
        self, image: NDArray[np.uint8], previous: State | None
    ) -> Recognition[State]:
        ui = UiState(UiKind.PLAYABLE, Screen.BOMB_DESIGN.value)
        choices = read_choices(image, self._assets.bombs)
        if choices is None or previous is None:
            missing = "choices" if choices is None else "previous_state"
            return Recognition(UiState(UiKind.UNKNOWN, ui.screen), None, 0.0, (missing,))
        self._memory.choices = tuple(c.at for c in choices)
        picking = tuple(bomb_cards()[c.name] for c in choices)
        return Recognition(ui, replace(previous, picking=picking, repairing=False), 1.0)

    def compose(
        self,
        base: NDArray[np.uint8],
        own: NDArray[np.uint8],
        own_shift: tuple[int, int],
        hud: Hud,
    ) -> Recognition[State]:
        """基準の視点の画像と、自分の盤の視点の画像から局面を作る。"""
        found = _Read()
        a = self._assets
        main = self._main(base, found)
        rival = self._player(base, (0, 0), base, (0, 0), Token.GREEN, hud, found)
        me = self._player(base, (0, 0), own, own_shift, Token.BLUE, hud, found)
        if me.score != 0:
            found.problems.append("own_bombs")
        market: list[BuildingCard | None] = []
        for at in layout.MARKET:
            name = read_card(base, at, (0, 0), a.cards)
            market.append(None if name is None else building_cards()[name])
        offered = self._bombs(base, layout.OFFERED, (0, 0))
        hand = self._bombs(own, layout.HAND, own_shift)
        held = sum(card_present(own, at, own_shift) is not False for at in layout.HAND)
        if held != len(hand):  # カードがあるのに読めない。手札から黙って落とさない
            found.problems.append("hand")
        used_main, used_building, retrieved = self._turn(base, main, me, found)
        state = State(
            players=(replace(me, hand=hand), rival),
            me=ME,
            current=ME,
            main=main,
            market=tuple(market),
            # 1 枚でも読めなければ、爆弾の設計の手は作らない
            offered=offered if len(offered) == len(layout.OFFERED) else (),
            used_main=used_main,
            used_building=used_building,
            retrieved=retrieved,
        )
        ui = UiState(UiKind.PLAYABLE, Screen.BOARD.value)
        confidence = 0.0 if found.problems else 1.0
        return Recognition(ui, state, confidence, tuple(found.problems))

    def _bombs(
        self, image: NDArray[np.uint8], places: tuple[Point, ...], shift: tuple[int, int]
    ) -> tuple[BombCard, ...]:
        names = (read_card(image, at, shift, self._assets.bombs) for at in places)
        return tuple(bomb_cards()[n] for n in names if n is not None)

    def _placed(
        self, image: NDArray[np.uint8], at: Point, token: Token, name: str, found: _Read
    ) -> Placed:
        if token not in COLORS:
            # 灰色の札は相手の契約労働者(自分は常用を選ぶので持たない)。役割は読まず、枠が埋まることだけを使う
            return Placed(RIVAL, Worker(Role.LABORER, contractor=True))
        role = read_role(image, at.x, at.y, token, self._assets.tokens)
        return Placed(COLORS[token], Worker(found.need(role, name, Role.LABORER)))

    def _main(self, image: NDArray[np.uint8], found: _Read) -> tuple[tuple[Space, Placed], ...]:
        main: list[tuple[Space, Placed]] = []
        for space, at in layout.SLOTS.items():
            token = read_token(image, at.x, at.y)
            if token is not None:
                main.append((space, self._placed(image, at, token, space.value, found)))
        # 建設は何人も重なる。自分の労働者(1 人まで)だけを読む
        if Token.BLUE in read_construction(image, (0, 0)):
            role = read_construction_role(image, (0, 0), Token.BLUE, self._assets.tokens)
            worker = Worker(found.need(role, "construction", Role.LABORER))
            main.append((Space.CONSTRUCTION, Placed(ME, worker)))
        return tuple(main)

    def _player(
        self,
        base: NDArray[np.uint8],
        base_shift: tuple[int, int],
        board: NDArray[np.uint8],
        board_shift: tuple[int, int],
        token: Token,
        hud: Hud,
        found: _Read,
    ) -> Player:
        """base は燃料・諜報・手元の労働者、board は各自の盤を読む画像。"""
        a = self._assets
        index = COLORS[token]
        who = "me" if index == ME else "rival"
        panel = hud.players[index]
        fighters, bombers = read_aircraft(board, token, board_shift, a.markers)
        discs = {
            name: read_disc_track(base, track, base_shift)[token]
            for name, track in (
                ("plutonium", layout.PLUTONIUM_TRACK),
                ("uranium", layout.URANIUM_TRACK),
                ("spies", layout.SPY_TRACK),
            )
        }
        counts = read_supply(base, token, base_shift, a.tokens)
        supply = Workers(
            found.need(counts[Role.LABORER], f"{who}.laborers", 0),
            found.need(counts[Role.ENGINEER], f"{who}.engineers", 0),
            found.need(counts[Role.SCIENTIST], f"{who}.scientists", 0),
        )
        centers = layout.OWN_SLOT_CENTERS if index == ME else layout.OPPONENT_SLOT_CENTERS
        buildings: list[Building] = []
        slots: list[int] = []
        for i, reading in enumerate(read_buildings(board, centers, board_shift, a.cards)):
            if reading is not None and reading.card is None:
                continue
            at = Point(centers[i].x + board_shift[0], centers[i].y + board_shift[1])
            worker = read_token(board, at.x, at.y)
            workers = (
                ()
                if worker is None
                else (self._placed(board, at, worker, f"{who}.building_worker", found),)
            )
            # 知らないカードは中身を None にする(手を作らない)
            card = None if reading is None else building_cards()[str(reading.card)]
            buildings.append(Building(card, workers))
            slots.append(i)
        if index == ME:
            self._memory.building_slots = tuple(slots)
        return Player(
            money=found.need(panel.money, f"{who}.money", 0),
            yellow=found.need(panel.yellow, f"{who}.yellow", 0),
            fighters=found.need(fighters, f"{who}.fighters", 0),
            bombers=found.need(bombers, f"{who}.bombers", 0),
            plutonium=found.need(discs["plutonium"], f"{who}.plutonium", 0),
            uranium=found.need(discs["uranium"], f"{who}.uranium", 0),
            spies=found.need(discs["spies"], f"{who}.spies", 0),
            supply=supply,
            buildings=tuple(buildings),
            score=found.need(panel.score, f"{who}.score", 0),
        )

    def _turn(
        self,
        image: NDArray[np.uint8],
        main: tuple[tuple[Space, Placed], ...],
        me: Player,
        found: _Read,
    ) -> tuple[bool, bool, bool]:
        """(メインボードに置いた, 建物に置いた, 回収した)。手番終了のボタンと、手番の前との差で決める。"""
        spaces = frozenset(s for s, p in main if p.owner == ME)
        used = frozenset(i for i, b in enumerate(me.buildings) if b.workers)
        acted = button_lit(image, layout.END_TURN_BUTTON, self._assets.buttons["end_turn"])
        if acted is None:
            found.problems.append("end_turn_button")
            return False, False, False
        if not acted:
            self._memory.baseline = (spaces, used)
            return False, False, False
        if self._memory.baseline is None:  # 手番の途中から見始めた
            found.problems.append("turn_progress")
            return False, False, False
        before_spaces, before_used = self._memory.baseline
        retrieved = bool(before_spaces or before_used) and not spaces and not used
        return bool(spaces - before_spaces), bool(used - before_used), retrieved

    def debug_overlay(self, frame: Frame, result: Recognition[State]) -> NDArray[np.uint8]:
        image = frame.image.copy()
        text = f"{result.ui.screen} {result.ui.kind.value} {','.join(result.low_confidence)}"
        cv2.putText(image, text, (80, 1000), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 255), 2)
        return np.asarray(image, dtype=np.uint8)
