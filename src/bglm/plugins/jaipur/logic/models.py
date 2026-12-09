"""Jaipur の札・手・状態・視点の型。画面に依存しない。

状態は 2 種類ある。`GameState` はすべてが見える真の状態(自己対戦と探索の中で使う)、
`PlayerView` は一方のプレイヤーに見える情報だけ(判断の入力)。
"""

from dataclasses import dataclass, field
from enum import IntEnum

from bglm.plugins.jaipur.logic.ruleset import GameRules


class CardType(IntEnum):
    LEATHER = 0  # 革
    SPICE = 1  # 香辛料
    CLOTH = 2  # 布
    SILVER = 3  # 銀
    GOLD = 4  # 金
    DIAMOND = 5  # ダイヤモンド
    CAMEL = 6  # ラクダ


GOODS = tuple(CardType(i) for i in range(6))  # 商品(ラクダ以外)
NUM_GOODS = 6
NUM_CARD_TYPES = 7
BONUS_SIZES = (3, 4, 5)  # ボーナストークンの区分。5 は「5 枚以上」
MAX_ROUND_MOVES = 300  # 通常は 1 ラウンド 20〜30 手。これを超えたら異常とみなす


class ActionKind(IntEnum):
    TAKE_ONE = 0  # 市場の商品を 1 枚取る
    TAKE_CAMELS = 1  # 市場のラクダを全部取る
    EXCHANGE = 2  # 市場の複数枚と、手札・ラクダを交換する
    SELL = 3  # 手札の同じ種類を売る


@dataclass(frozen=True, order=True)
class Action:
    """手。札は種類だけで区別する。比較順は kind → good → count → take → give(決定的な並び)。"""

    kind: ActionKind
    good: CardType | None = None  # TAKE_ONE / SELL の対象。hidden_take では None
    count: int = 0  # SELL の枚数
    take: tuple[int, ...] = ()  # EXCHANGE: 市場から取る枚数(商品 6 種)
    give: tuple[int, ...] = ()  # EXCHANGE: 出す枚数(商品 6 種 + ラクダ)


@dataclass(frozen=True)
class PublicEvent:
    """両プレイヤーに見える出来事。`KnowledgeTracker` の入力。"""

    player: int
    action: Action
    refill: tuple[CardType, ...]  # 山札から市場へ補充された札(山札切れのときは途中まで)
    tokens: tuple[int, ...]  # SELL で取った商品トークンの値
    bonus_size: int | None  # SELL でボーナスを取ったときの区分
    bonus_value: int | None  # ボーナスの値。取った本人のときだけ入る
    round_over: bool
    hidden_take: bool = False  # 何を取ったか分からない TAKE_ONE(相手の手を再生で確かめられなかった)


@dataclass
class Earned:
    goods: list[int] = field(default_factory=list)  # 獲得した商品トークンの値(公開)
    bonus: list[tuple[int, int]] = field(default_factory=list)  # (区分, 値)。値は本人にだけ見える
    camel_bonus: bool = False
    camel_bonus_value: int = 0

    def score(self) -> int:
        total = sum(self.goods) + sum(v for _, v in self.bonus)
        return total + (self.camel_bonus_value if self.camel_bonus else 0)

    def bonus_count(self, camel_counts: bool) -> int:
        """同点判定用のボーナストークンの枚数。ラクダトークンを数えるかはルールの未確認項目。"""
        return len(self.bonus) + (1 if camel_counts and self.camel_bonus else 0)

    def goods_count(self) -> int:
        return len(self.goods)


@dataclass(frozen=True)
class RoundResult:
    winner: int
    scores: tuple[int, int]
    camel_bonus_to: int | None  # None は同数で誰も得ない
    decided_by: str  # "score" / "bonus_count" / "goods_count" / "tie"


@dataclass
class GameState:
    """すべてが見える真の状態。手札・市場・山札は順序つきのリスト。"""

    rules: GameRules
    deck: list[CardType]  # 山札(末尾が一番上)
    market: list[CardType]  # 市場(補充と交換で出した札は末尾)
    hands: list[list[CardType]]  # 席別の手札(商品のみ)
    public_hand: list[list[int]]  # 席別の「相手に知られている手札」の種類別枚数(6 要素)
    herds: list[int]  # 席別のラクダの数
    goods_piles: dict[CardType, list[int]]  # 残っている商品トークン(末尾が一番上)
    bonus_piles: dict[int, list[int]]  # 残っているボーナストークン(末尾が一番上)
    earned: list[Earned]  # 席別の獲得トークン(このラウンド)
    sold: list[CardType]  # このラウンドで売られた札(公開情報)
    to_move: int
    round_first: int
    round_wins: list[int]
    round_no: int
    round_moves: int
    deal_seed: int  # 配り用の乱数の種(プレイヤーの乱数とは独立)
    events: list[PublicEvent] = field(default_factory=list)
    round_done: bool = False
    last_result: RoundResult | None = None


@dataclass(frozen=True)
class PlayerView:
    """一方のプレイヤーに見える情報(判断の入力)。相手の手札の未公開分と山札の並びは含まない。"""

    me: int
    market: tuple[CardType, ...]
    my_hand: tuple[CardType, ...]
    my_herd: int
    my_bonus_values: tuple[int, ...]  # 画面で読めない場合は空
    my_known_to_opp: tuple[int, ...]  # 相手が知っている自分の札(商品 6 種の枚数。配り札は含まない)
    opp_hand_size: int
    opp_herd: int
    opp_known: tuple[int, ...]  # 相手の手札のうち確実に分かる札(商品 6 種の枚数)
    unseen: tuple[int, ...]  # 山札と相手の未公開の手札に入っている札の内訳(7 種の枚数)
    deck_size: int
    goods_piles: dict[CardType, tuple[int, ...]]
    bonus_left: dict[int, int]  # ボーナスの区分ごとの残数
    unseen_bonus_values: dict[int, tuple[int, ...]]  # 自分がまだ見ていないボーナスの値(区分別)
    my_score: int
    my_goods_count: int
    opp_score_visible: int  # 相手の商品トークンの合計(ボーナスの値を除く)
    opp_goods_count: int
    opp_bonus_counts: dict[int, int]  # 相手が取ったボーナスの区分別枚数
    round_first: int
    round_wins: tuple[int, int]
    legal: tuple[Action, ...]  # 自分の合法手(手番のときのみ。決定的な順序)

    @property
    def round_no(self) -> int:
        return sum(self.round_wins) + 1
