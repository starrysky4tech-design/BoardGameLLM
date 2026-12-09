"""ルールの数値(data/ruleset.json)。期待値は公開ルール(Jaipur 2 人用)の記述から手で書いた。"""

import pytest

from bglm.core.errors import ConfigError
from bglm.plugins.jaipur.logic.models import CardType
from bglm.plugins.jaipur.logic.ruleset import load_rules


def test_cards_total_55_and_counts_per_type() -> None:
    """札は全部で55枚で 種類ごとの枚数はルールどおり"""
    r = load_rules()
    assert r.deck_per_type[CardType.DIAMOND] == 6
    assert r.deck_per_type[CardType.GOLD] == 6
    assert r.deck_per_type[CardType.SILVER] == 6
    assert r.deck_per_type[CardType.CLOTH] == 8
    assert r.deck_per_type[CardType.SPICE] == 8
    assert r.deck_per_type[CardType.LEATHER] == 10
    assert r.deck_per_type[CardType.CAMEL] == 11
    assert sum(r.deck_per_type) == 55


def test_only_precious_goods_need_two_to_sell() -> None:
    """高価な商品だけ最低2枚で売る"""
    r = load_rules()
    assert r.min_sell[CardType.DIAMOND] == 2
    assert r.min_sell[CardType.GOLD] == 2
    assert r.min_sell[CardType.SILVER] == 2
    assert r.min_sell[CardType.CLOTH] == 1
    assert r.min_sell[CardType.SPICE] == 1
    assert r.min_sell[CardType.LEATHER] == 1


def test_goods_token_counts_and_top_values() -> None:
    """商品トークンの枚数と一番上の値"""
    r = load_rules()
    counts = {t: len(r.goods_tokens[t]) for t in range(6)}
    assert counts == {
        CardType.LEATHER: 9,
        CardType.SPICE: 7,
        CardType.CLOTH: 7,
        CardType.SILVER: 5,
        CardType.GOLD: 5,
        CardType.DIAMOND: 5,
    }
    # 山の末尾が一番上。一番上は最も高い値
    assert r.goods_tokens[CardType.DIAMOND][-1] == 7
    assert r.goods_tokens[CardType.LEATHER][-1] == 4
    assert r.goods_tokens[CardType.LEATHER][0] == 1


def test_bonus_token_counts_and_sums() -> None:
    """ボーナストークンの枚数と値の合計"""
    r = load_rules()
    assert [len(b) for b in r.bonus_tokens] == [7, 6, 5]
    assert [sum(b) for b in r.bonus_tokens] == [14, 30, 45]
    assert r.camel_bonus == 5


def test_rounds_to_win_range_1_to_3() -> None:
    """先取数は1から3まで"""
    assert load_rules(rounds_to_win=3).rounds_to_win == 3
    with pytest.raises(ConfigError):
        load_rules(rounds_to_win=0)
    with pytest.raises(ConfigError):
        load_rules(rounds_to_win=4)
