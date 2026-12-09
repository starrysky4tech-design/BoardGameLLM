"""公開情報の追跡。自分の手札と公開イベントだけから `PlayerView` を作る(実機と同じ経路)。

不変条件が崩れたら `ValueError` を送出する。呼び出し側は入力を送らずに止まる。
"""

from collections.abc import Sequence
from dataclasses import replace

from bglm.plugins.jaipur.logic.models import (
    BONUS_SIZES,
    GOODS,
    NUM_CARD_TYPES,
    NUM_GOODS,
    Action,
    ActionKind,
    CardType,
    GameState,
    PlayerView,
    PublicEvent,
)
from bglm.plugins.jaipur.logic.ruleset import GameRules


def event_for_opponent(ev: PublicEvent) -> PublicEvent:
    """相手用のイベント(ボーナスの値を隠す)。自己対戦で両者の追跡に渡すときに使う。"""
    return replace(ev, bonus_value=None)


class KnowledgeTracker:
    def __init__(self, rules: GameRules, me: int) -> None:
        self.rules = rules
        self.me = me
        self._started = False

    def start_round(
        self,
        my_hand: Sequence[CardType],
        my_herd: int,
        opp_hand_size: int,
        opp_herd: int,
        market: Sequence[CardType],
        deck_size: int,
        round_first: int,
        round_wins: tuple[int, int] = (0, 0),
    ) -> None:
        rules = self.rules
        self.market: list[CardType] = list(market)
        self.my_hand: list[CardType] = list(my_hand)
        self.my_herd = my_herd
        self.opp_hand_size = opp_hand_size
        self.opp_herd = opp_herd
        self.opp_known = [0] * NUM_GOODS
        self.my_known_to_opp = [0] * NUM_GOODS
        self.deck_size = deck_size
        self.round_first = round_first
        self.round_wins = round_wins
        self.goods_piles: dict[CardType, list[int]] = {
            t: list(rules.goods_tokens[t]) for t in GOODS
        }
        self.bonus_left = {s: len(rules.bonus_tokens[s - 3]) for s in BONUS_SIZES}
        self.unseen_bonus = {s: sorted(rules.bonus_tokens[s - 3]) for s in BONUS_SIZES}
        self.my_bonus: list[int] = []
        self.my_goods: list[int] = []
        self.opp_goods: list[int] = []
        self.opp_bonus_counts = {s: 0 for s in BONUS_SIZES}

        unseen = list(rules.deck_per_type)
        for c in self.market:
            unseen[c] -= 1
        for c in self.my_hand:
            unseen[c] -= 1
        unseen[CardType.CAMEL] -= my_herd + opp_herd
        self.unseen = unseen
        self._started = True
        self._check()

    # ---- 追跡 ----

    def observe(self, ev: PublicEvent) -> None:
        if not self._started:
            raise ValueError("start_round の前にイベントが来た")
        mine = ev.player == self.me
        a = ev.action
        if a.kind == ActionKind.TAKE_ONE:
            self._take_one(ev, mine)
        elif a.kind == ActionKind.TAKE_CAMELS:
            n = self.market.count(CardType.CAMEL)
            self.market = [c for c in self.market if c != CardType.CAMEL]
            if mine:
                self.my_herd += n
            else:
                self.opp_herd += n
            self._refill(ev.refill)
        elif a.kind == ActionKind.EXCHANGE:
            self._exchange(a, mine)
        else:
            self._sell(ev, mine)
        self._check()

    def _take_one(self, ev: PublicEvent, mine: bool) -> None:
        a = ev.action
        if a.good is None:  # 何を取ったか分からない。内訳は変えず、枚数だけ更新する
            if mine or not ev.hidden_take:
                raise ValueError("hidden_take は相手の手でのみ使える")
            self.opp_hand_size += 1
            self.deck_size -= len(ev.refill)
            return
        self._remove_market(a.good)
        if mine:
            self.my_hand.append(a.good)
            self.my_known_to_opp[a.good] += 1
        else:
            self.opp_known[a.good] += 1
            self.opp_hand_size += 1
        self._refill(ev.refill)

    def _remove_market(self, t: CardType) -> None:
        try:
            self.market.remove(t)
        except ValueError as e:
            raise ValueError(f"市場に無い札を取った: {t.name}") from e

    def _refill(self, cards: Sequence[CardType]) -> None:
        for c in cards:
            self.market.append(c)
            self.unseen[c] -= 1
            self.deck_size -= 1

    def _exchange(self, a: Action, mine: bool) -> None:
        camels = a.give[NUM_GOODS]
        for t in GOODS:
            for _ in range(a.take[t]):
                self._remove_market(t)
            self.market.extend([t] * a.give[t])
        self.market.extend([CardType.CAMEL] * camels)
        if mine:
            for t in GOODS:
                for _ in range(a.give[t]):
                    self.my_hand.remove(t)
                self.my_hand.extend([t] * a.take[t])
                self.my_known_to_opp[t] += a.take[t]
                self.my_known_to_opp[t] = max(0, self.my_known_to_opp[t] - a.give[t])
            self.my_herd -= camels
        else:
            for t in GOODS:
                self.opp_known[t] += a.take[t]
                used = min(self.opp_known[t], a.give[t])
                self.opp_known[t] -= used
                self.unseen[t] -= a.give[t] - used  # 相手の未公開の札が明らかになった
            self.opp_hand_size += camels  # 取った枚数 - 出した商品の枚数 = 出したラクダの枚数
            self.opp_herd -= camels

    def _sell(self, ev: PublicEvent, mine: bool) -> None:
        a = ev.action
        assert a.good is not None
        t, n = a.good, a.count
        pile = self.goods_piles[t]
        if len(ev.tokens) > len(pile):
            raise ValueError("山に無いトークンを取った")
        for v in ev.tokens:
            if pile.pop() != v:
                raise ValueError("取ったトークンの値が山の一番上と違う")
        if mine:
            for _ in range(n):
                self.my_hand.remove(t)
            self.my_known_to_opp[t] = max(0, self.my_known_to_opp[t] - n)
            self.my_goods.extend(ev.tokens)
        else:
            used = min(self.opp_known[t], n)
            self.opp_known[t] -= used
            self.unseen[t] -= n - used
            self.opp_hand_size -= n
            self.opp_goods.extend(ev.tokens)
        if ev.bonus_size is not None:
            self.bonus_left[ev.bonus_size] -= 1
            if mine:
                if ev.bonus_value is None:
                    raise ValueError("自分のボーナスの値が無い")
                self.unseen_bonus[ev.bonus_size].remove(ev.bonus_value)
                self.my_bonus.append(ev.bonus_value)
            else:
                self.opp_bonus_counts[ev.bonus_size] += 1

    def _check(self) -> None:
        expected = self.deck_size + (self.opp_hand_size - sum(self.opp_known))
        if sum(self.unseen) != expected:
            raise ValueError(
                f"sum(unseen)={sum(self.unseen)} が deck+opp_unknown={expected} と不一致"
            )
        if min(self.unseen) < 0 or min(self.opp_known) < 0 or self.opp_hand_size < 0:
            raise ValueError("負の枚数がある")
        if self.unseen[CardType.CAMEL] > self.deck_size:
            raise ValueError("相手の手札にラクダが入っている")
        for size in BONUS_SIZES:
            if len(self.unseen_bonus[size]) != self.bonus_left[size] + self.opp_bonus_counts[size]:
                raise ValueError("ボーナスの値の数が残数と合わない")

    # ---- 視点 ----

    def view(self, legal: Sequence[Action] = ()) -> PlayerView:
        return PlayerView(
            me=self.me,
            market=tuple(self.market),
            my_hand=tuple(self.my_hand),
            my_herd=self.my_herd,
            my_bonus_values=tuple(self.my_bonus),
            my_known_to_opp=tuple(self.my_known_to_opp),
            opp_hand_size=self.opp_hand_size,
            opp_herd=self.opp_herd,
            opp_known=tuple(self.opp_known),
            unseen=tuple(self.unseen),
            deck_size=self.deck_size,
            goods_piles={t: tuple(self.goods_piles[t]) for t in GOODS},
            bonus_left=dict(self.bonus_left),
            unseen_bonus_values={s: tuple(self.unseen_bonus[s]) for s in BONUS_SIZES},
            my_score=sum(self.my_goods) + sum(self.my_bonus),
            my_goods_count=len(self.my_goods),
            opp_score_visible=sum(self.opp_goods),
            opp_goods_count=len(self.opp_goods),
            opp_bonus_counts=dict(self.opp_bonus_counts),
            round_first=self.round_first,
            round_wins=self.round_wins,
            legal=tuple(legal),
        )


def view_from_game_state(s: GameState, player: int, legal: tuple[Action, ...] = ()) -> PlayerView:
    """`GameState` から直接視点を作る(追跡を通さない)。追跡経由の視点と一致するはず。"""
    opp = 1 - player
    rules = s.rules

    sold = [0] * NUM_CARD_TYPES
    for c in s.sold:
        sold[c] += 1
    unseen = [0] * NUM_CARD_TYPES
    for t in CardType:
        unseen[t] = rules.deck_per_type[t] - sold[t]
    for c in s.market:
        unseen[c] -= 1
    for c in s.hands[player]:
        unseen[c] -= 1
    unseen[CardType.CAMEL] -= s.herds[player] + s.herds[opp]
    for t in GOODS:
        unseen[t] -= s.public_hand[opp][t]

    my_bonus = s.earned[player].bonus
    unseen_bonus: dict[int, tuple[int, ...]] = {}
    for size in BONUS_SIZES:
        values = list(rules.bonus_tokens[size - 3])
        for sz, v in my_bonus:
            if sz == size:
                values.remove(v)
        unseen_bonus[size] = tuple(sorted(values))

    opp_earned = s.earned[opp]
    return PlayerView(
        me=player,
        market=tuple(s.market),
        my_hand=tuple(s.hands[player]),
        my_herd=s.herds[player],
        my_bonus_values=tuple(v for _, v in my_bonus),
        my_known_to_opp=tuple(s.public_hand[player]),
        opp_hand_size=len(s.hands[opp]),
        opp_herd=s.herds[opp],
        opp_known=tuple(s.public_hand[opp]),
        unseen=tuple(unseen),
        deck_size=len(s.deck),
        goods_piles={t: tuple(s.goods_piles[t]) for t in GOODS},
        bonus_left={size: len(s.bonus_piles[size]) for size in BONUS_SIZES},
        unseen_bonus_values=unseen_bonus,
        my_score=s.earned[player].score(),
        my_goods_count=s.earned[player].goods_count(),
        opp_score_visible=sum(opp_earned.goods),
        opp_goods_count=opp_earned.goods_count(),
        opp_bonus_counts={
            size: sum(1 for sz, _ in opp_earned.bonus if sz == size) for size in BONUS_SIZES
        },
        round_first=s.round_first,
        round_wins=(s.round_wins[0], s.round_wins[1]),
        legal=legal,
    )
