"""Wingspan の手を、入力の列に変えて実行する(docs/02「MoveExecutor」、02_DESIGN.md 論点 7)。

1 つの手を、押下(タップ)とドラッグの列に展開し、各入力の後に画面を取り直して、期待した画面(案内の種類など)に
変わったかを確かめる。**変わらなければ再実行せず止まる**(最初の入力だけ、画面が変わっていなければ 1 回だけ再送する)。

- 入力は押下方式(保持 250 ms の HoldDrag)。`input tap` は効かないことがあった(RESULT.md §11)
- 札の移動は、1.5 秒のドラッグ(`input swipe`)。実機で確認済み
- 押してよいのは、自分の手番の全体ボード(案内パネルの有無は問わない)だけ。メニューやダイアログのときは入力しない
- 対応する手: 行動の選択(餌・産卵・札を引く)、ダイスを取る、卵を置く、札を取る(トレイ・山札)、振り直し、
  任意の変換をしない(Decline)、能力のスキップ、能力の使用(差し込んで餌を得る、餌箱から得て蓄える)、鳥のプレイ、
  初期選択。**それ以外は "unsupported" で止まる**(3 生息地の札の選択、札・卵・餌の変換、ほかの能力の使用は、
  実機で流れを確かめてから足す)
- 鳥のプレイは、餌の払い方をアプリの既定のままにする(払い方の変更は未対応)。実行後に画面から読み直した餌の数が、
  手の `spend` と違えば、認識(recognizer)が画面の値で追跡を直す
"""

import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from functools import partial

from bglm.core.models import Drag, ExecutionResult, HoldDrag, InputAction, Point
from bglm.core.protocols import GameIo
from bglm.plugins.wingspan.logic.cards import CardTable, default_table
from bglm.plugins.wingspan.logic.models import (
    FOODS,
    INV_OR_SEED,
    UNKNOWN_CARD,
    Food,
    Habitat,
    Placement,
)
from bglm.plugins.wingspan.logic.powers import pending_power
from bglm.plugins.wingspan.logic.rules import WingspanRules
from bglm.plugins.wingspan.logic.state import (
    AckCancelPlay,
    AckConfirm,
    AckLook,
    AckMatView,
    AckRoll,
    AckRound,
    AckSkip,
    AckTurnStart,
    Decline,
    DrawCards,
    DrawTask,
    GainFood,
    GainFoodTask,
    KeepSetup,
    LayEgg,
    LayEggs,
    LayEggsTask,
    Move,
    PlayBird,
    Reroll,
    SkipPower,
    TakeDeck,
    TakeDie,
    TakeTray,
    TuckCard,
    TuckTask,
    UsePower,
    WingspanState,
)
from bglm.plugins.wingspan.logic.turn import own_deck_draw_powers
from bglm.plugins.wingspan.vision import layout, power_panel
from bglm.plugins.wingspan.vision.counters import hud_shift
from bglm.plugins.wingspan.vision.feeder import read_feeder
from bglm.plugins.wingspan.vision.hand import card_point
from bglm.plugins.wingspan.vision.hand_reader import read_hand_names
from bglm.plugins.wingspan.vision.mat import Image
from bglm.plugins.wingspan.vision.prompt import DEVICE_POWER_PROMPTS, PromptKind
from bglm.plugins.wingspan.vision.recognizer import KNOWN_BONUS_NAMES, WingspanRecognizer
from bglm.plugins.wingspan.vision.screens import (
    bonus_cards_visible,
    draw_deck_visible,
    draw_spread_visible,
    revealed_card_centers,
    undo_visible,
)
from bglm.plugins.wingspan.vision.tracker import Tracker

PRESS_HOLD_MS = 250
DRAG_MS = 1500
POLL_SEC = 1.0
WAIT_SEC = 8.0
DECK_ANIMATION_SEC = 6.0  # 山札から引いた後は、演出の間(約 5 秒)確定が効かない(RESULT.md §9)
TURN_START_AT = (1216, 650)  # 手番開始のダイアログ(中央)を押す位置
FORBIDDEN_SCREENS = ("dialog:game_menu", "dialog:store", "unknown")
SKIP_CONFIRM_SCREEN = "confirm:skip"

# 行動を選べる画面(何も重ならない盤)と、決定に答える画面(案内パネルが出ている盤。案内の種類は問わない)
ACTION_SCREENS = ("mat",)
# 観測の直後に出ることがある、待てば進む画面(手番開始・ラウンドの採点のダイアログ、相手の手番)
DEFERRING_SCREENS = ("dialog:turn_start", "dialog:round_score", "opponent_turn")
DECISION_SCREENS = tuple(f"prompt:{kind.value}" for kind in PromptKind)


def press(x: int, y: int) -> HoldDrag:
    return HoldDrag(Point(x, y), Point(x, y), hold_ms=PRESS_HOLD_MS, steps=1, step_ms=0)


def drag(start: tuple[int, int], end: tuple[int, int]) -> Drag:
    return Drag(Point(*start), Point(*end), DRAG_MS)


@dataclass(frozen=True)
class Step:
    action: InputAction
    expect: frozenset[str] | None = None  # 入力の後に出てよい画面名。None なら確かめない
    pause: float = 0.0  # 入力の後、画面を見る前の待ち
    only_on: frozenset[str] | None = (
        None  # 入力の前の画面がこの中のときだけ送る(外なら、この入力を飛ばす)
    )
    require: frozenset[str] | None = (
        None  # 入力の前に、この中のどれかの画面になるまで待つ(ならなければ止まる)
    )
    skip_if: Callable[[Image], bool] | None = None  # 画面がこれを満たせば、この入力は要らない
    needs: Callable[[Image], bool] | None = None  # 画面がこれを満たさなければ、送らずに止まる


class UnsupportedError(Exception):
    """この手はまだ実機で位置を測っていない。"""


SlotReader = Callable[[Image, Iterable[str]], str]  # 差し込みの枠に置いた札の名前を読む

HandReader = Callable[
    [GameIo, int, list[str]], list[str] | None
]  # 手札(ボーナスを含む)の札名を左から読む


def _hand_matches(tracked: tuple[str, ...], actual: tuple[str, ...]) -> bool:
    """追跡の手札と、読んだ手札が両立するか。不明な札(追跡の?、読めなかった?)は、どの札でもありうる。

    枚数が同じで、追跡で名前が分かるのに読めた札に無いものは、実際に読めなかった札の分まで許す。余った読めた札は、追跡の
    不明な札の分まで許す(実機 2026-12-20: 追跡は [アレチノスリ, ?]、実際は [アレチノスリ, アメリカヨタカ]。12-21: 追跡の
    カオグロアメリカムシクイは、実際は表に無いカタジロアメリカムシクイで読めなかった)。出す札の位置は別に確かめる。
    """
    if len(tracked) != len(actual):
        return False
    rest = [c for c in actual if c != UNKNOWN_CARD]
    missing = 0
    for card in (c for c in tracked if c != UNKNOWN_CARD):
        if card in rest:
            rest.remove(card)
        else:
            missing += 1
    return missing <= actual.count(UNKNOWN_CARD) and len(rest) <= tracked.count(UNKNOWN_CARD)


class WingspanExecutor:
    def __init__(
        self,
        recognizer: WingspanRecognizer | None = None,
        table: CardTable | None = None,
        tracker: Tracker | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        hand_reader: HandReader | None = None,
        slot_reader: SlotReader | None = None,
    ) -> None:
        self._recognizer = recognizer or WingspanRecognizer()
        self._table = table or default_table()
        self._rules = WingspanRules(self._table)
        self._tracker = tracker
        self._sleep = sleep
        self._clock = clock
        self._hand_reader = hand_reader or self._read_hand
        self._slot_reader = slot_reader or self._read_slot
        self._tucked: str | None = None  # 差し込みの枠で実際に読めた札
        self._bonus_picked = False  # 能力のボーナスカード選択(手札ではなくボーナスに入る)を選んだ
        self._reveal_picked = False  # 能力で公開された札(中央に並ぶ大きい札)から 1 枚を選んだ

    def execute(self, io: GameIo, state: WingspanState, move: Move) -> ExecutionResult:
        actions: list[InputAction] = []
        self._tucked = None
        self._bonus_picked = False
        self._reveal_picked = False
        if isinstance(move, PlayBird):
            fixed = self._verify_hand(io, state, move)
            if isinstance(fixed, ExecutionResult):
                return fixed
            state = fixed
        try:
            steps = self._plan(io, state, move)
        except UnsupportedError as exc:
            return ExecutionResult(False, f"unsupported:{exc}")
        starts_action = isinstance(move, GainFood | LayEggs | DrawCards | PlayBird)
        allowed = ACTION_SCREENS if starts_action else DECISION_SCREENS
        if isinstance(move, KeepSetup):
            allowed = ("setup:keep",)
        elif isinstance(move, AckTurnStart):
            allowed = ("dialog:turn_start",)
        elif isinstance(move, AckRound):
            allowed = ("dialog:round_score",)
        elif isinstance(move, AckMatView):
            allowed = ("habitat",)
        for index, step in enumerate(steps):
            if step.require is not None:
                before = self._wait(io, step.require)
                if before not in step.require:
                    return ExecutionResult(False, f"required_screen:{before}", tuple(actions))
            else:
                before = self._screen(io) if index == 0 else self._settled(io)
            if step.only_on is not None and before not in step.only_on:
                continue  # 条件の画面でなければ、この入力は要らない(例: 払い方の要約の確定)
            if step.skip_if is not None and step.skip_if(io.capture().image):
                continue
            if step.needs is not None and not step.needs(io.capture().image):
                return ExecutionResult(False, f"step_{index}_unmet:{before}", tuple(actions))
            if index == 0 and before in DEFERRING_SCREENS and before not in allowed:
                # 観測の後に、手番開始のダイアログなどが出た(観測と実行の間の競合)。入力は送らず、観測からやり直す。
                # 手は実行していないので、追跡の状態は進めない
                return ExecutionResult(True, f"deferred:{before}")
            if before in FORBIDDEN_SCREENS or (index == 0 and before not in allowed):
                return ExecutionResult(False, f"unexpected_screen:{before}", tuple(actions))
            io.perform(step.action)
            actions.append(step.action)
            if step.pause:
                self._sleep(step.pause)
            if step.expect is None:
                continue
            after = self._wait(io, step.expect)
            if after not in step.expect and index == 0 and after == before:
                io.perform(
                    step.action
                )  # 画面が変わらなかったときだけ、最初の入力を 1 回だけ再送する
                actions.append(step.action)
                after = self._wait(io, step.expect)
            if after not in step.expect:
                return ExecutionResult(False, f"step_{index}_failed:{after}", tuple(actions))
        if isinstance(move, TuckCard) and self._tucked is not None:
            move = TuckCard(
                self._tucked
            )  # 枠で読めた札を差し込んだ(手札の並びが追跡と違うことがある)
        if self._tracker is not None:
            predicted = self._rules.apply(state, move)  # 実行できた手の予測を、次の観測の土台にする
            if self._bonus_picked:
                predicted = self._as_bonus_pick(state, predicted)
            if self._reveal_picked:
                predicted = self._as_reveal_pick(state, predicted)
            self._tracker.state = self._count_deck_draws(state, move, predicted)
        return ExecutionResult(True, actions=tuple(actions))

    def recover(self, io: GameIo, result: ExecutionResult) -> bool:
        """入力の途中で失敗した後、盤まで戻す。押すのは、画面で戻せると確かめたときだけ。

        盤: そのまま。自分の盤の閲覧: 盤の切替で戻す。案内: 取り消しの矢印が赤く見えるときだけ押す(山札から引いた後は
        見えないので押さない。その画面は、次の観測が追跡を作り直して続ける)。他の画面(ダイアログなど)は押さず、
        次の観測に任せる。画面が落ち着かなければ False(ランナーが止まる)。
        """
        name = self._settled(io)
        if name == "unknown":
            return False
        self._dx = hud_shift(io.capture().image)  # 左のパネルの押す位置は、画面のずれに合わせる
        if name == "habitat":
            io.perform(self._hud_press(*layout.MAT_BUTTON))
            return self._wait(io, frozenset({"mat"})) == "mat"
        if name.startswith("prompt:") and undo_visible(io.capture().image):
            io.perform(self._hud_press(*layout.UNDO))
            return self._wait(io, frozenset({"mat"})) == "mat"
        return True

    def _read_hand(self, io: GameIo, count: int, names: list[str]) -> list[str] | None:
        return read_hand_names(io, count, self._recognizer.reader(), names, self._sleep)

    def _verify_hand(
        self, io: GameIo, state: WingspanState, move: PlayBird
    ) -> WingspanState | ExecutionResult:
        """札を出す前に、手札の実際の並びを読んで、追跡の手札の順を直す。

        アプリの手札は、引いた札を追跡の順(末尾)に置くとは限らない(実機: 追跡 ヤブガラ → アカハシ、実際は アカハシ → ヤブガラ。
        取り違えて、別の札を出した)。札を出す位置は並びの何番目かで決まるので、押す前に読んで確かめる。同じ名前の札だけなら、
        位置が決まらなくても取り違えない。
        """
        board = state.players[state.to_move]
        if len(set(board.hand)) <= 1:
            return state  # 全て同じ名前なら、どれを押しても同じ札
        names = [*self._table.birds, *KNOWN_BONUS_NAMES]
        count = len(board.bonus) + len(board.hand)
        read = self._hand_reader(io, count, names)
        if read is None:
            return ExecutionResult(False, "hand_zoom_stuck")
        actual = tuple(read[len(board.bonus) :])
        if not _hand_matches(board.hand, actual):
            return ExecutionResult(False, f"hand_mismatch:{actual}")
        # 読めない札(鳥の表に無い札)があっても、出す札がちょうど 1 枚読めていれば、その位置は確か(他の札は押さない)
        if UNKNOWN_CARD in actual and actual.count(move.card) != 1:
            return ExecutionResult(False, f"hand_unreadable:{actual}")
        if actual == board.hand:
            return state
        return state.with_player(state.to_move, replace(board, hand=actual))

    # ---- 画面 ----

    def _screen(self, io: GameIo) -> str:
        return self._recognizer.screen_name(io.capture().image)

    def _settled(self, io: GameIo) -> str:
        """画面が遷移中(unknown)の間は、落ち着くまで待つ。ずっと unknown なら unknown を返す(呼び出し側が止める)。"""
        deadline = self._clock() + WAIT_SEC
        name = self._screen(io)
        while name == "unknown" and self._clock() < deadline:
            self._sleep(POLL_SEC)
            name = self._screen(io)
        return name

    def _wait(self, io: GameIo, expect: frozenset[str]) -> str:
        deadline = self._clock() + WAIT_SEC
        name = self._screen(io)
        while name not in expect and self._clock() < deadline:
            self._sleep(POLL_SEC)
            name = self._screen(io)
        return name

    # ---- 手 → 入力の列 ----

    def _plan(self, io: GameIo, state: WingspanState, move: Move) -> list[Step]:
        # 描画が左右にずれる対局がある(実機: 左右のパネルが 43px 左へ)。パネルのボタンは、そのずれだけ動かして押す
        self._dx = hud_shift(io.capture().image)
        board = state.players[state.to_move]
        match move:
            case GainFood():
                return [
                    self._slot(Habitat.FOREST, len(board.row(Habitat.FOREST)), PromptKind.PICK_DIE)
                ]
            case LayEggs():
                return [
                    self._slot(
                        Habitat.GRASSLAND,
                        len(board.row(Habitat.GRASSLAND)),
                        PromptKind.LAY_EGGS,
                        # 全ての鳥の卵が上限だと、選択ではなく「産卵できる鳥がいません。スキップしてください」が出る
                        also=("prompt:nothing_to_do", "prompt:unknown"),
                    )
                ]
            case DrawCards():
                return [
                    self._slot(
                        Habitat.WETLAND, len(board.row(Habitat.WETLAND)), PromptKind.PICK_CARD
                    )
                ]
            case TakeDie(index=i, food=food):
                return self._take_die(io, state, i, food)
            case LayEgg(at=at):
                return self._lay_egg(state, at)
            case TakeTray(index=i):
                bonus = self._bonus_pick(io)
                if bonus is not None:
                    return bonus
                reveal = self._reveal_pick(io)
                if reveal is not None:
                    return reveal
                self._require_draw_spread(io)
                steps = [Step(press(layout.DRAW_TRAY_X[i], layout.DRAW_Y), pause=1.0)]
                return steps + self._confirm_draw(state)
            case TakeDeck():
                bonus = self._bonus_pick(io)
                if bonus is not None:
                    return bonus
                reveal = self._reveal_pick(io)
                if reveal is not None:
                    return reveal
                steps = self._deck_press(io)
                confirm = self._confirm_draw(state)
                if not steps:
                    confirm += self._deck_second_stage()
                return steps + confirm
            case Reroll():
                return [Step(self._hud_press(*layout.REROLL), pause=3.0)]
            case Decline():
                return [Step(self._hud_press(*layout.CONFIRM), pause=2.0)]
            case UsePower():
                return self._use_power(io, state)
            case TuckCard(card=card):
                return self._tuck_card(state, card)
            case SkipPower():
                # 確認ダイアログ(スキップ)が出ない案内もある(矢印を押すだけで進む)ので、出たときだけ押す
                return [
                    Step(self._hud_press(*layout.CONFIRM), pause=1.5),
                    Step(
                        press(*layout.SKIP_CONFIRM),
                        pause=2.0,
                        only_on=frozenset({"confirm:skip"}),
                    ),
                ]
            case PlayBird():
                return self._play_bird(state, move)
            case KeepSetup():
                return self._keep_setup(state, move)
            case AckTurnStart():
                return [Step(press(*TURN_START_AT), pause=3.0)]
            case AckRound():
                return [Step(self._hud_press(*layout.CONFIRM), pause=3.0)]
            case AckConfirm():
                # 獲得の量を選ぶ能力は、量を選ばずに確定するとスキップの確認が出る。出たときだけ、「スキップしない」→
                # 「全て獲得」→確定にする(出なければ、最初の確定だけで済んだ)
                skip = frozenset({SKIP_CONFIRM_SCREEN})
                return [
                    Step(self._hud_press(*layout.CONFIRM), pause=2.0),
                    Step(press(*layout.SKIP_DECLINE), pause=1.5, only_on=skip),
                    Step(
                        self._hud_press(*layout.GAIN_ALL),
                        pause=1.5,
                        only_on=frozenset({"prompt:power_gain"}),
                    ),
                    Step(
                        self._hud_press(*layout.CONFIRM),
                        pause=3.0,
                        only_on=frozenset({"prompt:power_gain"}),
                    ),
                ]
            case AckMatView():
                return [
                    Step(self._hud_press(*layout.MAT_BUTTON), expect=frozenset({"mat"}), pause=2.0)
                ]
            case AckSkip():
                return self._plan(io, state, SkipPower())
            case AckCancelPlay():
                # 取り消しの矢印は 1 回で 1 段戻る(支払いの要約 → 餌の選択 → 盤)。盤に戻るまで、案内の間だけ押す
                inside = frozenset(
                    f"prompt:{kind.value}"
                    for kind in (
                        PromptKind.PAY_FOOD,
                        PromptKind.PAY_EGGS,
                        PromptKind.CHOOSE_HABITAT,
                    )
                )
                return [
                    Step(self._hud_press(*layout.UNDO), pause=2.5, only_on=inside) for _ in range(4)
                ]
            case AckLook():
                # 山札を押すと一番上の札がめくれて、確定の ▶ が押せるようになる。確定で、差し込むか捨てるかが決まる
                return [
                    Step(press(*layout.LOOK_DECK), pause=3.0),
                    Step(self._hud_press(*layout.CONFIRM), pause=2.0),
                ]
            case AckRoll():
                # 振るボタンを押すと出目が出て、確定の ▶ が押せるようになる。確定を押すと蓄えるかどうかが決まる
                return [
                    Step(self._hud_press(*layout.ROLL_POWER), pause=3.0),
                    Step(self._hud_press(*layout.CONFIRM), pause=2.0),
                ]
        raise UnsupportedError(type(move).__name__)

    _dx = 0  # 直近の _plan で測った、パネルの横のずれ

    def _hud_press(self, x: int, y: int) -> HoldDrag:
        return press(x + self._dx, y)

    @staticmethod
    def _slot(habitat: Habitat, birds: int, prompt: PromptKind, also: tuple[str, ...] = ()) -> Step:
        x, y = layout.action_slot(habitat, birds)
        return Step(press(x, y), expect=frozenset({f"prompt:{prompt.value}", *also}), pause=1.0)

    def _take_die(self, io: GameIo, state: WingspanState, index: int, food: Food) -> list[Step]:
        """餌の選択パネルの下段のダイスのボタンを押す(盤の餌箱のダイスは押しても選べない)。"""
        face = state.feeder[index]
        dice = read_feeder(io.capture().image)  # 上から順 = パネルの並び順
        ranks = [i for i, d in enumerate(dice) if d.face == face]
        if not ranks:
            raise UnsupportedError(f"die_not_found:{face}")
        steps = [Step(self._hud_press(*layout.panel_die(ranks[0], len(dice))), pause=1.5)]
        if face == INV_OR_SEED:  # 2 種の目: 小窓で、取る餌を選ぶ
            choice = layout.TWO_FACED_CHOICE.get(food.value)
            if choice is None:
                raise UnsupportedError(f"two_faced_choice:{food.value}")
            steps.append(Step(self._hud_press(*choice), pause=1.5))
        task = state.queue[0] if state.queue else None
        board = state.players[state.to_move]
        # 餌箱の最後の 1 個を取って、まだ取る餌が残るときは、アプリは自動では振り直さない。振り直しを押す(実機 2026-12-15)。
        # 出る目はアプリの乱数。次の読み取りで、画面の目に置き換わる
        if len(dice) == 1 and isinstance(task, GainFoodTask) and task.remaining > 1:
            steps.append(Step(self._hud_press(*layout.REROLL), pause=3.0))
        # 最後の 1 個を取ったら確定。ただし、札を捨てて餌を足せるとき(変換)は、変換の決定(Decline)が確定を担う
        if (
            isinstance(task, GainFoodTask)
            and task.remaining == 1
            and not (task.convert and board.hand)
        ):
            steps.append(Step(self._hud_press(*layout.CONFIRM), pause=2.0))
        return steps

    def _lay_egg(self, state: WingspanState, at: Placement) -> list[Step]:
        x0, y0, x1, y1 = layout.card_rect(at.habitat, at.index)
        steps = [Step(press((x0 + x1) // 2, (y0 + y1) // 2), pause=1.2)]
        task = state.queue[0] if state.queue else None
        board = state.players[state.to_move]
        # 最後の 1 個を置いたら確定。ただし、餌を払って卵を足せるとき(変換)は、変換の決定(Decline)が確定を担う
        if (
            isinstance(task, LayEggsTask)
            and task.remaining == 1
            and not (task.bonus and sum(board.food) > 0)
        ):
            steps.append(Step(self._hud_press(*layout.CONFIRM), pause=2.0))
        return steps

    def _count_deck_draws(
        self, before: WingspanState, move: Move, predicted: WingspanState
    ) -> WingspanState:
        """自分の能力で足し済みの札の、後から出る山札の案内では、もう 1 枚足さない。"""
        tracker = self._tracker
        assert tracker is not None
        if isinstance(move, KeepSetup | AckTurnStart | AckRound):
            tracker.owed_deck_draws = (
                0  # 自分の能力の案内は、手番の中で出る。相手の能力の案内は足す
            )
            return predicted
        if (
            isinstance(move, TakeDeck)
            and tracker.owed_deck_draws > 0
            and before.queue == (DrawTask(1),)  # 追跡に決定の無い案内
            and not any(before.tray)
        ):
            tracker.owed_deck_draws -= 1
            me = before.to_move
            fixed = replace(predicted.players[me], hand=before.players[me].hand)
            return replace(predicted, deck=before.deck, discard=before.discard).with_player(
                me, fixed
            )
        tracker.owed_deck_draws += own_deck_draw_powers(before, predicted, self._table, move)
        return predicted

    @staticmethod
    def _as_bonus_pick(before: WingspanState, after: WingspanState) -> WingspanState:
        """札を引く手の予測を、ボーナスカードを 1 枚得た形に直す(手札・トレイ・山札は変わらず、ボーナスが 1 枚増える)。"""
        me = before.to_move
        old, new = before.players[me], after.players[me]
        fixed = replace(new, hand=old.hand, bonus=(*old.bonus, UNKNOWN_CARD))
        return replace(
            after, tray=before.tray, deck=before.deck, discard=before.discard
        ).with_player(me, fixed)

    @staticmethod
    def _as_reveal_pick(before: WingspanState, after: WingspanState) -> WingspanState:
        """札を引く手の予測を、公開された札から名前の分からない 1 枚を手札に得た形に直す(トレイ・山札は変わらない)。"""
        me = before.to_move
        old, new = before.players[me], after.players[me]
        fixed = replace(new, hand=(*old.hand, UNKNOWN_CARD), bonus=old.bonus)
        return replace(
            after, tray=before.tray, deck=before.deck, discard=before.discard
        ).with_player(me, fixed)

    def _reveal_pick(self, io: GameIo) -> list[Step] | None:
        """能力で公開された札(「1枚カードを選ぶ」。中央に大きい札が並び、トレイと山札は出ない)なら、左の札を選んで確定する。

        相手が出した鳥の能力で出る(アメリカミヤコドリ。実機 2026-12-22)。札の中身は読まず、左を選ぶ。
        手札に入る札の名前は分からないので、追跡の手札には読めない札を足す(次に札を出すとき、手札を読み直して順を直す)。
        """
        image = io.capture().image
        if draw_spread_visible(image) or bonus_cards_visible(image):
            return None
        if self._screen(io) != f"prompt:{PromptKind.PICK_CARD.value}":
            return None
        centers = revealed_card_centers(image)
        if not centers:
            return None
        self._reveal_picked = True
        return [
            Step(press(centers[0], layout.REVEAL_PICK_Y), pause=1.0),
            Step(self._hud_press(*layout.CONFIRM), pause=2.0),
        ]

    def _bonus_pick(self, io: GameIo) -> list[Step] | None:
        """能力で「ボーナスカードを選んでください」(2 枚から 1 枚。アメリカトキコウなど)が出ていれば、左の札を選んで確定する。

        札を引く画面の大きい札とは別の画面で、押す場所が違う(実機 2026-12-15)。札の中身は読まず、左を選ぶ。
        """
        image = io.capture().image
        if draw_spread_visible(image) or not bonus_cards_visible(image):
            return None
        self._bonus_picked = True
        return [
            Step(press(*layout.BONUS_PICK), pause=1.5),
            Step(self._hud_press(*layout.CONFIRM), pause=2.0),
        ]

    def _deck_press(self, io: GameIo) -> list[Step]:
        """山札を押す。大きい札が出ない案内でも、能力の案内(「全てのプレイヤーは山札から引く」)は、確定だけで引ける。

        札を選ぶ案内(prompt:pick_card)で出ていなければ、押さずに止める。
        """
        image = io.capture().image
        if draw_deck_visible(image):
            return [Step(press(*layout.DRAW_DECK), pause=DECK_ANIMATION_SEC)]
        if self._screen(io) == "prompt:draw_deck":
            return []
        raise UnsupportedError("draw_spread_hidden")

    def _deck_second_stage(self) -> list[Step]:
        """「全てのプレイヤーは山札から引く」は、確定の後に、山札を押して確定する案内が続くことがある(実機 2026-12-22)。

        確定だけでは引けず、続きの案内(山札が出る)で押して初めて引ける。続きが出ていなければ何も押さない。
        続きを同じ手の中で済ませないと、追跡は引いたと数え、次の手でもう 1 枚数えて、手札が実際より増える。
        """
        pressed = [False]

        def deck_missing(image: Image) -> bool:
            pressed[0] = draw_deck_visible(image)
            return not pressed[0]

        asked = frozenset({"prompt:draw_deck"})
        return [
            Step(
                press(*layout.DRAW_DECK),
                pause=DECK_ANIMATION_SEC,
                only_on=asked,
                skip_if=deck_missing,
            ),
            Step(
                self._hud_press(*layout.CONFIRM),
                pause=2.0,
                only_on=asked,
                skip_if=lambda _image: not pressed[0],
            ),
        ]

    @staticmethod
    def _require_draw_spread(io: GameIo) -> None:
        """札を引く画面の大きい札(トレイと山札)が出ていなければ、押さずに止める。

        目的ボードの説明などが重なって大きい札が出ない画面で、押す位置が盤の鳥に当たり、
        鳥を選んで確定し、スキップの確認になった(実機 2026-12-15)。
        """
        if not draw_spread_visible(io.capture().image):
            raise UnsupportedError("draw_spread_hidden")

    def _confirm_draw(self, state: WingspanState) -> list[Step]:
        """札を引く: 最後の 1 枚で、卵を捨てて札を足せる(変換)ときは確定しない。まだ引く札が残るときも確定しない。"""
        task = state.queue[0] if state.queue else None
        board = state.players[state.to_move]
        if isinstance(task, DrawTask):
            has_egg = any(board.bird_at(p).eggs > 0 for p in board.placements())
            if task.remaining > 1 or (task.bonus and has_egg):
                return []
        return [Step(self._hud_press(*layout.CONFIRM), pause=2.0)]

    def _use_power(self, io: GameIo, state: WingspanState) -> list[Step]:
        power = pending_power(state, self._table)
        prompt = DEVICE_POWER_PROMPTS.get(power.kind) if power is not None else None
        if prompt is None:
            raise UnsupportedError("use_power")
        screen = f"prompt:{prompt.value}"
        if prompt is PromptKind.TUCK:
            # 差し込みは、札を置く操作(TuckCard)が能力を使うことになる。ここでは案内だけを確かめる
            seen = self._settled(io)
            if seen != screen:
                raise UnsupportedError(f"tuck_prompt_missing:{seen}")
            return []
        die = power_panel.offered_die(io.capture().image, self._dx)
        if die is None:
            # 餌箱に対象の餌が無く、使えない案内(追跡の餌箱の読み違い)。確定だけで進む(スキップの確認が出れば押す)
            return self._plan(io, state, SkipPower())
        dx = self._dx
        checked = partial(power_panel.keep_checked, dx=dx)
        selected = partial(power_panel.die_selected, dx=dx)
        asked = frozenset({screen})

        def chosen(image: Image) -> bool:
            return selected(image) and checked(image)

        # ダイスと「蓄える」は、最初から選ばれていることがある。選ばれていれば押さない(外れるのを避ける)
        return [
            Step(press(die.x, die.y), pause=1.5, require=asked, skip_if=selected),
            Step(self._hud_press(*power_panel.KEEP_BOX), pause=1.0, require=asked, skip_if=checked),
            Step(self._hud_press(*layout.CONFIRM), pause=2.0, require=asked, needs=chosen),
        ]

    def _tuck_card(self, state: WingspanState, card: str) -> list[Step]:
        """手札の札を斜線の枠へドラッグし、枠の札名が手札の札だと読めたら確定する。"""
        board = state.players[state.to_move]
        if not self._can_tuck(state, card):
            raise UnsupportedError("TuckCard")
        count = len(board.bonus) + len(board.hand)
        start = card_point(count, len(board.bonus) + board.hand.index(card))

        def placed(image: Image) -> bool:
            name = self._slot_reader(image, self._table.birds)
            if name not in board.hand:
                return False
            self._tucked = name
            return True

        return [
            Step(drag(start, power_panel.TUCK_SLOT), pause=2.0),
            Step(self._hud_press(*layout.CONFIRM), pause=2.0, needs=placed),
        ]

    @staticmethod
    def _can_tuck(state: WingspanState, card: str) -> bool:
        """差し込んで餌を得る・札を引く能力の、手札にある札。産卵が続く能力は、後の画面を観測していない。"""
        task = state.queue[0] if state.queue else None
        return (
            isinstance(task, TuckTask)
            and not task.then_lay
            and card in state.players[state.to_move].hand
        )

    def _read_slot(self, image: Image, names: Iterable[str]) -> str:
        return power_panel.read_slot_name(image, self._recognizer.reader(), names)

    def supports(self, state: WingspanState, move: Move) -> bool:
        """この手を、実機で実行できるか(位置を測った手か)。思考がこの手だけから選ぶために使う。"""
        match move:
            case PlayBird():
                return True
            case UsePower():
                power = pending_power(state, self._table)
                return power is not None and power.kind in DEVICE_POWER_PROMPTS
            case TuckCard(card=card):
                return self._can_tuck(state, card)
            case (
                GainFood()
                | LayEggs()
                | DrawCards()
                | TakeDie()
                | LayEgg()
                | TakeTray()
                | TakeDeck()
                | Reroll()
                | Decline()
                | SkipPower()
                | AckTurnStart()
                | AckConfirm()
                | AckSkip()
                | AckRoll()
                | AckLook()
                | AckCancelPlay()
                | AckRound()
                | AckMatView()
                | KeepSetup()
            ):
                return True
        return False

    def _keep_setup(self, state: WingspanState, move: KeepSetup) -> list[Step]:
        """初期選択: 鳥(左からの位置)と餌を押し、確定。続くボーナスの画面で、左の札を選んで確定する。"""
        board = state.players[state.to_move]
        if len(move.birds) + len(move.foods) != 5:
            raise UnsupportedError("setup_count")
        used: set[int] = set()
        steps: list[Step] = []
        for name in move.birds:
            index = next((i for i, h in enumerate(board.hand) if h == name and i not in used), None)
            if index is None:
                raise UnsupportedError("setup_card_missing")
            used.add(index)
            steps.append(Step(press(layout.SETUP_CARD_X[index], layout.SETUP_CARD_Y), pause=0.8))
        for food in move.foods:
            x = layout.SETUP_FOOD_X[layout.FOOD_ORDER_ON_SCREEN.index(food.value)]
            steps.append(Step(self._hud_press(x, layout.SETUP_FOOD_Y), pause=0.8))
        bonus = frozenset({"setup:bonus"})
        steps.append(Step(self._hud_press(*layout.CONFIRM), expect=bonus, pause=2.5))
        index = board.bonus.index(move.bonus)
        steps.append(Step(press(layout.SETUP_BONUS_X[index], layout.SETUP_BONUS_Y), pause=1.0))
        steps.append(Step(self._hud_press(*layout.CONFIRM), pause=4.0))
        return steps

    def _play_bird(self, state: WingspanState, move: PlayBird) -> list[Step]:
        """鳥のプレイ(RESULT.md §9〜§16): 札をドラッグ → (生息地の選択)→ 払い方を「変更」で指定 → 確定 → 卵を払う鳥をタップ → 確定。

        払い方は、アプリの既定に任せず、必ず「変更」で logic の `spend` どおりに指定する(既定が一致する保証が無いため)。
        """
        board = state.players[state.to_move]
        options = sorted(self._table.bird(move.card).habitats, key=lambda h: h.value)
        count = len(board.bonus) + len(board.hand)
        start = card_point(count, len(board.bonus) + board.hand.index(move.card))
        target = layout.action_slot(move.habitat, len(board.row(move.habitat)))
        pay = frozenset({f"prompt:{PromptKind.PAY_FOOD.value}"})
        steps: list[Step] = []
        # ドラッグで札が持ち上がっても、置き先に落ちないことがある(実機: 札が持ち上がり、置ける枠が光ったまま盤に戻る)。
        # そのときは、光った置き先をタップすると置ける。次の案内が出ていなければ(盤のままなら)、置き先を 1 回タップする
        retry = Step(press(*target), only_on=frozenset({"mat"}), pause=2.0)
        if len(options) == 1:
            steps.append(Step(drag(start, target), pause=2.0))
            steps.append(retry)
            # 生息地が 1 つの札でも、置く生息地を聞かれることがある(実機)。置いた先に✓が付いているので、確定だけで進む
            asked = frozenset({f"prompt:{PromptKind.CHOOSE_HABITAT.value}"})
            steps.append(
                Step(self._hud_press(*layout.CONFIRM), only_on=asked, expect=pay, pause=2.0)
            )
        else:
            choose = frozenset({f"prompt:{PromptKind.CHOOSE_HABITAT.value}"})
            xs = layout.HABITAT_CHOICE_XS if len(options) == 2 else layout.HABITAT_CHOICE3_XS
            x = xs[options.index(move.habitat)]
            steps.append(Step(drag(start, target), pause=2.0))
            steps.append(retry)
            steps.append(
                Step(self._hud_press(x, layout.HABITAT_CHOICE_Y), pause=1.0, require=choose)
            )
            steps.append(Step(self._hud_press(*layout.CONFIRM), expect=pay, pause=2.0))
        steps.append(Step(self._hud_press(*layout.PAY_CHANGE), pause=1.5, require=pay))
        for food, n in zip(FOODS, move.spend, strict=True):
            steps += [
                Step(self._hud_press(*layout.pay_food_button(food.value)), pause=0.8)
                for _ in range(n)
            ]
        steps.append(Step(self._hud_press(*layout.CONFIRM), pause=2.0))
        # 払い方の要約が出ていれば、もう一度確定する(出ていなければ、この入力は飛ばす)
        steps.append(Step(self._hud_press(*layout.CONFIRM), pause=2.0, only_on=pay))
        if move.egg_from:
            eggs = frozenset({f"prompt:{PromptKind.PAY_EGGS.value}"})
            for k, at in enumerate(move.egg_from):
                x0, y0, x1, y1 = layout.card_rect(at.habitat, at.index)
                tap = press((x0 + x1) // 2, (y0 + y1) // 2)
                steps.append(Step(tap, pause=1.2, require=eggs if k == 0 else None))
            steps.append(Step(self._hud_press(*layout.CONFIRM), pause=2.5))
        return steps
