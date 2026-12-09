"""ラウンドカードの山札(残りの多重集合)。山札は切り直さない(p.7)。"""

import json
from collections.abc import Sequence
from pathlib import Path

from bglm.plugins.kna.logic.models import RoundCard

CARDS_PATH = Path(__file__).resolve().parents[1] / "data" / "round_cards.json"


def load_observed_cards(path: Path = CARDS_PATH) -> tuple[RoundCard, ...]:
    """観測した値を、少なくとも確認できた枚数(min_count)だけ並べて返す。"""
    data = json.loads(path.read_text(encoding="utf-8"))
    return tuple(
        RoundCard(c["assassin_ap"], c["king_ap"], c["knight_ap"], c["cuffs"])
        for c in data["observed"]
        for _ in range(c["min_count"])
    )


def provisional_deck(size: int, observed: Sequence[RoundCard] | None = None) -> list[RoundCard]:
    """観測した枚数に、観測した値を順に足して `size` 枚にした暫定の山札(実際の内訳は未確定)。"""
    cards = tuple(observed) if observed is not None else load_observed_cards()
    if not cards:
        raise ValueError("観測したラウンドカードが無い")
    return [cards[i % len(cards)] for i in range(size)]
