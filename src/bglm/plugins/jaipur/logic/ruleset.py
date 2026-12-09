"""Jaipur のルールの数値(data/ruleset.json)の読み込み。出典と未確認の項目は JSON に書く。

ここは `models` から import されるので、札の種類は名前(文字列)の順で持ち、添字は
`CardType` の値と同じ並び(革、香辛料、布、銀、金、ダイヤ、ラクダ)にそろえる。
"""

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from bglm.core.errors import ConfigError

DATA = Path(__file__).resolve().parents[1] / "data"
_ORDER = ("leather", "spice", "cloth", "silver", "gold", "diamond", "camel")
_GOODS = _ORDER[:6]


@dataclass(frozen=True)
class GameRules:
    deck_per_type: tuple[int, ...]  # 7 要素。市場の初期のラクダを含む
    market_start_camels: int
    market_size: int
    hand_start: int
    hand_max: int  # 手札の上限(ラクダを除く)
    min_sell: tuple[int, ...]  # 商品 6 種の最低売却枚数
    goods_tokens: tuple[tuple[int, ...], ...]  # 商品 6 種。末尾が山の一番上(値の小さい順)
    bonus_tokens: tuple[tuple[int, ...], ...]  # 区分 3/4/5 の値(並べ替え前)
    camel_bonus: int
    depleted_piles_for_end: int
    rounds_to_win: int
    camel_token_counts_as_bonus: bool = False  # 未確認。同点判定にラクダトークンを数えるか


@cache
def _raw() -> dict[str, Any]:
    data: dict[str, Any] = json.loads((DATA / "ruleset.json").read_text(encoding="utf-8"))
    return data


def load_rules(
    rounds_to_win: int | None = None, camel_token_counts_as_bonus: bool = False
) -> GameRules:
    d = _raw()
    low, high = d["rounds_to_win_range"]  # アプリの SOLO で選べる先取数(RESULT.md §1)
    rounds = d["rounds_to_win"] if rounds_to_win is None else rounds_to_win
    if not low <= rounds <= high:
        raise ConfigError(f"rounds_to_win は {low}〜{high} で指定する: {rounds}")
    try:
        deck = tuple(d["deck_per_type"][k] for k in _ORDER)
        min_sell = tuple(d["min_sell"][k] for k in _GOODS)
        # JSON は「一番上が先頭」。山は末尾から取るので逆順にする
        goods = tuple(tuple(reversed(d["goods_tokens_top_first"][k])) for k in _GOODS)
        bonus = tuple(tuple(d["bonus_tokens"][str(s)]) for s in (3, 4, 5))
        rules = GameRules(
            deck_per_type=deck,
            market_start_camels=d["market_start_camels"],
            market_size=d["market_size"],
            hand_start=d["hand_start"],
            hand_max=d["hand_max"],
            min_sell=min_sell,
            goods_tokens=goods,
            bonus_tokens=bonus,
            camel_bonus=d["camel_bonus"],
            depleted_piles_for_end=d["depleted_piles_for_end"],
            rounds_to_win=rounds,
            camel_token_counts_as_bonus=camel_token_counts_as_bonus,
        )
    except KeyError as e:
        raise ConfigError(f"ruleset.json に項目が無い: {e}") from e
    return rules
