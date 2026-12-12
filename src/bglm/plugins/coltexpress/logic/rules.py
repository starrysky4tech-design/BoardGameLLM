"""Colt Express のルール: 合法手、手の適用、フェイズの進行、予測との差。

`apply` は乱数を使わない。配り直しは `deal`(乱数を引数で受ける)で行う。相手の手札の中身が分からない状態にも
`apply` を使える(盤面の追跡と模擬で共用する)。
"""

import random
from dataclasses import replace
from typing import Any

from bglm.plugins.coltexpress.logic import actions, cards, events, scoring
from bglm.plugins.coltexpress.logic.data import ROUNDS
from bglm.plugins.coltexpress.logic.models import (
    Acknowledge,
    Card,
    Character,
    ColtMove,
    ColtState,
    DrawCards,
    Pending,
    Phase,
    PlayCard,
    PlayedCard,
    RoundCard,
    Turn,
)


class ColtRules:
    # --- 合法手 ---

    def legal_moves(self, state: ColtState) -> list[ColtMove]:
        """次に選ぶ人(`state.actor()`)の手。"""
        if state.notice:
            return [Acknowledge()]
        if state.phase is Phase.PLANNING:
            return self._planning_moves(state)
        if state.phase is Phase.EXECUTION and state.pending is not None:
            return actions.options(state, state.pending)
        return []

    def _planning_moves(self, state: ColtState) -> list[ColtMove]:
        index = _planner(state)
        bandit = state.players[index]
        hidden = state.round_card.turns[state.turn_index] is Turn.TUNNEL
        # ゴーストは、ラウンドの最初のターンに裏向きで出せる(p.5)
        sneaky = bandit.character is Character.GHOST and state.turn_index == 0 and not hidden
        moves: list[ColtMove] = []
        for card in sorted(set(bandit.hand or ()), key=lambda c: c.value):
            if card is Card.BULLET:
                continue
            moves.append(PlayCard(card, face_down=hidden))
            if sneaky:
                moves.append(PlayCard(card, face_down=True))
        if cards.deck_count(state, index) > 0:
            moves.append(DrawCards())
        return moves

    # --- 状態の遷移 ---

    def apply(self, state: ColtState, move: ColtMove) -> ColtState:
        if isinstance(move, Acknowledge):
            return replace(state, notice=False)
        if state.phase is Phase.PLANNING:
            return self._plan(state, move)
        if state.phase is Phase.EXECUTION:
            return self.advance(actions.apply_choice(state, move))
        raise ValueError(f"手を打てるフェイズではない: {state.phase}")

    def deal(self, state: ColtState, rng: random.Random) -> ColtState:
        """ラウンドの開始(配り直し)。"""
        if state.phase is not Phase.DEAL:
            raise ValueError(f"配る場面ではない: {state.phase}")
        players = tuple(cards.deal(b, rng) for b in state.players)
        state = replace(
            state, players=players, phase=Phase.PLANNING, turn_index=0, seat=0, repeat=0
        )
        return self._skip_stuck(state)

    def start_round(
        self, state: ColtState, round_card: RoundCard, hand: tuple[Card, ...]
    ) -> ColtState:
        """実機の追跡用の配り直し。自分の手札は画面から、相手は枚数だけが分かる。"""
        if state.phase is not Phase.DEAL:
            raise ValueError(f"配る場面ではない: {state.phase}")
        players = tuple(
            replace(
                b,
                hand=hand if i == state.me else None,
                hand_count=len(hand) if i == state.me else cards.hand_size(b),
                deck=None,
            )
            for i, b in enumerate(state.players)
        )
        r = state.round_index
        rounds = (*state.rounds[:r], round_card, *state.rounds[r + 1 :])
        state = replace(state, players=players, rounds=rounds, phase=Phase.PLANNING)
        return self._skip_stuck(replace(state, turn_index=0, seat=0, repeat=0, stack=()))

    def _plan(self, state: ColtState, move: ColtMove) -> ColtState:
        index = _planner(state)
        bandit = state.players[index]
        if isinstance(move, DrawCards):
            state = state.with_player(index, cards.draw(bandit, cards.deck_count(state, index)))
        elif isinstance(move, PlayCard):
            played = PlayedCard(index, move.card, move.face_down, state.turn_index)
            state = state.with_player(index, cards.discard_from_hand(bandit, move.card))
            state = replace(state, stack=(*state.stack, played))
        else:
            raise ValueError(f"計画フェイズの手ではない: {move}")
        return self._skip_stuck(self._next_turn(state))

    def pass_unseen(self, state: ColtState) -> ColtState:
        """中身を見ていない相手の計画の番を 1 つ進める(実機の追跡用)。

        出したのか 3 枚引いたのかは画面から分からないので、裏の分からないカードが 1 枚出たとする。
        引いていた場合は、実行フェイズで場のカードと食い違うので、そこで止まる。
        """
        index = _planner(state)
        if index == state.me:
            raise ValueError("自分の番は進められない")
        hidden = state.round_card.turns[state.turn_index] is Turn.TUNNEL
        played = PlayedCard(index, None, hidden, state.turn_index)
        return self._next_turn(replace(state, stack=(*state.stack, played)))

    def _next_turn(self, state: ColtState) -> ColtState:
        turns = state.round_card.turns
        if turns[state.turn_index] is Turn.DOUBLE and state.repeat == 0:
            return replace(state, repeat=1)
        if state.seat + 1 < len(state.players):
            return replace(state, seat=state.seat + 1, repeat=0)
        if state.turn_index + 1 < len(turns):
            return replace(state, turn_index=state.turn_index + 1, seat=0, repeat=0)
        # 計画の終わり。残った手札は山札へ戻る(p.3)
        players = tuple(replace(b, hand=None, hand_count=0, deck=None) for b in state.players)
        state = replace(state, players=players, phase=Phase.EXECUTION, seat=0, repeat=0)
        return self.advance(state)

    def _skip_stuck(self, state: ColtState) -> ColtState:
        """出せるカードも引ける山札も無い人の番は飛ばす(手札が分かるときだけ。アプリの挙動は未確認)。"""
        while state.phase is Phase.PLANNING:
            index = _planner(state)
            if state.players[index].hand is None or self._planning_moves(state):
                break
            state = self._next_turn(state)
        return state

    def advance(self, state: ColtState) -> ColtState:
        """選択が要る所まで、場のカードを解決する。対象の無いカードは効果なし。"""
        while state.phase is Phase.EXECUTION:
            if state.pending is not None:
                if actions.options(state, state.pending):
                    return state
                state = replace(state, pending=None)
            if not state.stack:
                return self._end_round(state)
            played = state.stack[0]
            if played.card is None:
                return state  # 裏向きの中身が分からない。表になるまで進めない
            pending = Pending(actions.FIRST_STAGE[played.card], played.owner)
            state = replace(state, stack=state.stack[1:], pending=pending)
        return state

    def _end_round(self, state: ColtState) -> ColtState:
        event = state.round_card.event
        if event is not None:
            state = events.apply_event(state, event)
        if state.round_index + 1 >= ROUNDS:
            return replace(state, phase=Phase.FINISHED)
        return replace(
            state,
            phase=Phase.DEAL,
            round_index=state.round_index + 1,
            first_player=(state.first_player + 1) % len(state.players),  # 左隣へ移る(p.3)
            turn_index=0,
        )

    # --- 終局と差分 ---

    def is_terminal(self, state: ColtState) -> bool:
        return state.phase is Phase.FINISHED

    def outcome(self, state: ColtState) -> str | None:
        return scoring.result_of(state, state.me) if self.is_terminal(state) else None

    def diff(self, predicted: ColtState, actual: ColtState) -> dict[str, Any]:
        """予測と実際の差。次が自分の番でなければ、その間の変化は予測できないので比べない。"""
        if predicted.actor() != predicted.me:
            return {}
        mine, seen = predicted.players[predicted.me], actual.players[actual.me]
        pairs: dict[str, tuple[Any, Any]] = {
            "phase": (predicted.phase.value, actual.phase.value),
            "spot": ((mine.spot.car, mine.spot.roof), (seen.spot.car, seen.spot.roof)),
            "hand_count": (mine.hand_count, seen.hand_count),
            "bullets_left": (mine.bullets_left, seen.bullets_left),
            "loot": (
                sorted(item.kind.value for item in mine.loot),
                sorted(item.kind.value for item in seen.loot),
            ),
            "marshal": (predicted.marshal, actual.marshal),
        }
        return {k: {"predicted": a, "actual": b} for k, (a, b) in pairs.items() if a != b}


def _planner(state: ColtState) -> int:
    index = state.actor()
    if index is None:
        raise ValueError("計画の手番が無い")
    return index
