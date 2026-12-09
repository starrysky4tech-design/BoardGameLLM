"""Jaipur のルールの進行(準備、手の適用、ラウンドの終了と勝者、マッチ)。

状態を持たない。変更されるのは引数の `GameState` だけ。`apply` は乱数を使わない
(山札は準備のときに並べ済み)。ルールの根拠は `data/ruleset.json` の `source` と `unverified`。
"""

from collections.abc import Sequence
from random import Random

from bglm.plugins.jaipur.logic import actions as act
from bglm.plugins.jaipur.logic.models import (
    BONUS_SIZES,
    GOODS,
    MAX_ROUND_MOVES,
    NUM_GOODS,
    Action,
    ActionKind,
    CardType,
    Earned,
    GameState,
    PublicEvent,
    RoundResult,
)
from bglm.plugins.jaipur.logic.ruleset import GameRules


def _deal_rng(deal_seed: int, round_no: int) -> Random:
    """配り用の乱数。プレイヤー側の乱数とは独立で、種とラウンド番号だけで決まる。"""
    return Random(deal_seed * 1000 + round_no)


def bonus_size_for(count: int) -> int | None:
    """売った枚数に対するボーナスの区分。2 枚以下は無し、5 枚以上は 5。"""
    if count < 3:
        return None
    return min(count, 5)


class Engine:
    def new_match(self, rules: GameRules, deal_seed: int, first: int) -> GameState:
        s = GameState(
            rules=rules,
            deck=[],
            market=[],
            hands=[[], []],
            public_hand=[[0] * NUM_GOODS, [0] * NUM_GOODS],
            herds=[0, 0],
            goods_piles={},
            bonus_piles={},
            earned=[],
            sold=[],
            to_move=first,
            round_first=first,
            round_wins=[0, 0],
            round_no=1,
            round_moves=0,
            deal_seed=deal_seed,
        )
        self._setup_round(s)
        return s

    def _setup_round(self, s: GameState) -> None:
        """準備。ラウンドごとにやり直す。残るのはラウンドの勝利数だけ。

        公開ルールの手順: ラクダ 3 枚を市場に表向きに置き、残りの札を混ぜ、各自に 5 枚配り、
        市場に山札から 2 枚足す。配られたラクダは群れに移す。
        """
        rules = s.rules
        rng = _deal_rng(s.deal_seed, s.round_no)

        cards: list[CardType] = []
        for t in CardType:
            n = rules.deck_per_type[t]
            if t == CardType.CAMEL:
                n -= rules.market_start_camels
            cards.extend([t] * n)
        rng.shuffle(cards)
        s.deck = cards

        s.market = [CardType.CAMEL] * rules.market_start_camels
        while len(s.market) < rules.market_size:
            s.market.append(s.deck.pop())

        s.hands = [[], []]
        s.herds = [0, 0]
        s.public_hand = [[0] * NUM_GOODS, [0] * NUM_GOODS]
        for seat in (s.round_first, 1 - s.round_first):
            for _ in range(rules.hand_start):
                card = s.deck.pop()
                if card == CardType.CAMEL:
                    s.herds[seat] += 1
                else:
                    s.hands[seat].append(card)

        s.goods_piles = {t: list(rules.goods_tokens[t]) for t in GOODS}
        s.bonus_piles = {}
        for size in BONUS_SIZES:
            pile = list(rules.bonus_tokens[size - 3])
            rng.shuffle(pile)
            s.bonus_piles[size] = pile

        s.earned = [Earned(camel_bonus_value=rules.camel_bonus) for _ in range(2)]
        s.sold = []
        s.events = []
        s.round_moves = 0
        s.to_move = s.round_first
        s.round_done = False
        s.last_result = None

    # ---- 合法手 ----

    def legal_actions(self, s: GameState) -> list[Action]:
        if s.round_done:
            return []
        return act.legal_actions(s.rules, s.market, s.hands[s.to_move], s.herds[s.to_move])

    # ---- 手の適用 ----

    def apply(
        self,
        s: GameState,
        a: Action,
        take_order: Sequence[CardType] | None = None,
        give_order: Sequence[CardType] | None = None,
    ) -> PublicEvent:
        """手を適用して公開イベントを返す。交換の札の並びは省略できる(省略時は種類の昇順)。"""
        if s.round_done:
            raise ValueError("ラウンドは終了している")
        if s.round_moves >= MAX_ROUND_MOVES:
            raise ValueError(f"1 ラウンドの手数が {MAX_ROUND_MOVES} を超えた")
        p = s.to_move
        if not act.is_legal(s.rules, s.market, s.hands[p], s.herds[p], a):
            raise ValueError(f"不正な手: seat={p} {a}")

        refill: tuple[CardType, ...] = ()
        tokens: tuple[int, ...] = ()
        bonus_size: int | None = None
        bonus_value: int | None = None
        over = False

        if a.kind == ActionKind.TAKE_ONE:
            assert a.good is not None
            s.market.remove(a.good)
            s.hands[p].append(a.good)
            s.public_hand[p][a.good] += 1
            refill, over = self._refill(s, 1)
        elif a.kind == ActionKind.TAKE_CAMELS:
            n = s.market.count(CardType.CAMEL)
            s.market = [c for c in s.market if c != CardType.CAMEL]
            s.herds[p] += n
            refill, over = self._refill(s, n)
        elif a.kind == ActionKind.EXCHANGE:
            self._exchange(s, p, a, take_order, give_order)
        else:
            tokens, bonus_size, bonus_value, over = self._sell(s, p, a)

        ev = PublicEvent(
            player=p,
            action=a,
            refill=refill,
            tokens=tokens,
            bonus_size=bonus_size,
            bonus_value=bonus_value,
            round_over=over,
        )
        s.events.append(ev)
        s.round_moves += 1
        if over:
            s.round_done = True
        else:
            s.to_move = 1 - p
        return ev

    @staticmethod
    def _refill(s: GameState, n: int) -> tuple[tuple[CardType, ...], bool]:
        """山札から市場の末尾へ n 枚補充する。補充が要るのに山札が空ならラウンド終了。

        山札の最後の 1 枚を引いて市場が埋まったときは終わらない(公開ルール:
        市場を 5 枚に戻せなくなったとき)。
        """
        drawn: list[CardType] = []
        for _ in range(n):
            if not s.deck:
                return tuple(drawn), True
            card = s.deck.pop()
            s.market.append(card)
            drawn.append(card)
        return tuple(drawn), False

    @staticmethod
    def _exchange(
        s: GameState,
        p: int,
        a: Action,
        take_order: Sequence[CardType] | None,
        give_order: Sequence[CardType] | None,
    ) -> None:
        take_cards = _expand(a.take, take_order, "take")
        camels = a.give[NUM_GOODS]
        give_cards = _expand(a.give[:NUM_GOODS], give_order, "give", camels=camels)
        for t in take_cards:
            s.market.remove(t)
            s.public_hand[p][t] += 1
        for t in give_cards:
            if t == CardType.CAMEL:
                continue
            s.hands[p].remove(t)
            s.public_hand[p][t] = max(0, s.public_hand[p][t] - 1)
        s.herds[p] -= camels
        s.hands[p].extend(take_cards)
        s.market.extend(give_cards)

    @staticmethod
    def _sell(
        s: GameState, p: int, a: Action
    ) -> tuple[tuple[int, ...], int | None, int | None, bool]:
        assert a.good is not None
        t = a.good
        for _ in range(a.count):
            s.hands[p].remove(t)
        s.sold.extend([t] * a.count)
        s.public_hand[p][t] = max(0, s.public_hand[p][t] - a.count)

        pile = s.goods_piles[t]
        taken = tuple(pile.pop() for _ in range(min(a.count, len(pile))))
        s.earned[p].goods.extend(taken)

        size = bonus_size_for(a.count)
        bonus_size: int | None = None
        bonus_value: int | None = None
        if size is not None and s.bonus_piles[size]:
            bonus_size = size
            bonus_value = s.bonus_piles[size].pop()
            s.earned[p].bonus.append((size, bonus_value))

        empty = sum(1 for g in GOODS if not s.goods_piles[g])
        return taken, bonus_size, bonus_value, empty >= s.rules.depleted_piles_for_end

    # ---- ラウンドとマッチ ----

    def settle_round(self, s: GameState) -> RoundResult:
        """ラクダの最多ボーナスと勝者の決定。ラウンドの勝利数を更新する。"""
        if not s.round_done:
            raise ValueError("ラウンドが終了していない")
        if s.last_result is not None:
            raise ValueError("このラウンドは確定済み")

        camel_to: int | None = None
        if s.herds[0] != s.herds[1]:
            camel_to = 0 if s.herds[0] > s.herds[1] else 1
            s.earned[camel_to].camel_bonus = True

        camel_counts = s.rules.camel_token_counts_as_bonus
        e0, e1 = s.earned
        scores = (e0.score(), e1.score())
        if scores[0] != scores[1]:
            winner, by = (0 if scores[0] > scores[1] else 1), "score"
        elif e0.bonus_count(camel_counts) != e1.bonus_count(camel_counts):
            more = e0.bonus_count(camel_counts) > e1.bonus_count(camel_counts)
            winner, by = (0 if more else 1), "bonus_count"
        elif e0.goods_count() != e1.goods_count():
            winner, by = (0 if e0.goods_count() > e1.goods_count() else 1), "goods_count"
        else:
            winner, by = 1, "tie"  # 完全な同点は席 1(未確認。ruleset.json の unverified)

        s.round_wins[winner] += 1
        result = RoundResult(winner=winner, scores=scores, camel_bonus_to=camel_to, decided_by=by)
        s.last_result = result
        return result

    def next_round(self, s: GameState) -> None:
        """負けた側が先手になり(未確認)、準備をやり直す。"""
        if s.last_result is None:
            raise ValueError("ラウンドが確定していない")
        if self.match_winner(s) is not None:
            raise ValueError("マッチは終了している")
        s.round_first = 1 - s.last_result.winner
        s.round_no += 1
        self._setup_round(s)

    def match_winner(self, s: GameState) -> int | None:
        for seat in (0, 1):
            if s.round_wins[seat] >= s.rules.rounds_to_win:
                return seat
        return None


def _expand(
    counts: Sequence[int],
    order: Sequence[CardType] | None,
    label: str,
    camels: int = 0,
) -> list[CardType]:
    """枚数の組を札の並びにする。順序の指定が無ければ種類の昇順(ラクダは最後)。"""
    default: list[CardType] = []
    for i, n in enumerate(counts):
        default.extend([GOODS[i]] * n)
    default.extend([CardType.CAMEL] * camels)
    if order is None:
        return default
    seq = list(order)
    if sorted(seq) != sorted(default):
        raise ValueError(f"{label} の順序指定が手と一致しない")
    return seq
