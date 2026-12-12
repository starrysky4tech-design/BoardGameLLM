"""画面 1 枚から、追跡の観測(`logic/tracking.Sight`)を作る。読めないものは None にする。"""

import numpy as np
from numpy.typing import NDArray

from bglm.plugins.coltexpress.logic.tracking import CarSight, PlayerSight, Sight
from bglm.plugins.coltexpress.vision.recognizer import FrameReading
from bglm.plugins.coltexpress.vision.templates import kind_of, load_group
from bglm.plugins.coltexpress.vision.tokens import MARSHAL, CarContents, read_row


def _roof_unseen() -> tuple[str, ...]:
    """屋根の姿勢の見本(`<名前>-roof`)が無いキャラクター。"""
    samples = load_group("bandits")
    names = {kind_of(name) for name in samples} - {MARSHAL}
    return tuple(sorted(name for name in names if f"{name}-roof" not in samples))


def _car(position: int, index: int | None, found: CarContents) -> CarSight:
    seen = found.inside_seen
    floor = found.floor if seen else None
    return CarSight(
        position,
        index,
        roof=tuple(sorted(name for name, roof in found.bandits if roof)),
        inside=tuple(sorted(name for name, roof in found.bandits if not roof)) if seen else None,
        marshal=found.marshal if seen else None,
        loot=None if floor is None else (floor.gems, floor.purses, floor.strongbox),
        covered=found.covered,
        roof_unseen=_roof_unseen(),
    )


def read_sight(reading: FrameReading, image: NDArray[np.uint8], total: int) -> Sight:
    """対局中の盤の画面で呼ぶ。`total` は機関車を含む車両の数。"""
    panels = () if reading.hud is None else reading.hud.panels
    card = None if reading.active is None else (reading.active.card, reading.active.owner)
    marks = [marker.x for marker in reading.markers]
    return Sight(
        players=tuple(PlayerSight(p.character, p.bullets, p.purses, p.gems) for p in panels),
        active=next((p.character for p in panels if p.active), None),
        card=card,
        cars=tuple(_car(*row) for row in read_row(image, total, marks)),
        turn=None if reading.track is None else reading.track.current,
    )
