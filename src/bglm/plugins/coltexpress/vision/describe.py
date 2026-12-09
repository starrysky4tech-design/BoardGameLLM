"""画面 1 枚の読み取り(FrameReading)を、評価セットの正解と比べる要素ごとの値に分解する。

キーは要素名。並ぶ要素は "bullets[2]" のように添字を付ける(添字は左からの順)。読めなかった要素は含めない。
"""

from typing import Any

from bglm.plugins.coltexpress.vision.recognizer import FrameReading


def describe_reading(reading: FrameReading) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if reading.banner is not None:
        out["round"] = reading.banner.round_number
        out["phase"] = reading.banner.phase.value
    if reading.track is not None:
        out["round_card"] = reading.track.card.id
        out["turn"] = reading.track.current
    if reading.hud is not None:
        hud = reading.hud
        out["start"] = hud.start_slot
        out["reverse"] = hud.reverse
        if hud.money is not None:
            out["money"] = hud.money
        for i, panel in enumerate(hud.panels):
            out[f"character[{i}]"] = panel.character
            out[f"active[{i}]"] = panel.active
            if panel.bullets is not None:
                out[f"bullets[{i}]"] = panel.bullets
    if reading.hand is not None:
        out["hand"] = sorted(f"{s.card.value}*{s.count}" for s in reading.hand)
    if reading.active is not None:
        out["executing"] = f"{reading.active.card.value}:{reading.active.owner}"
    out["markers"] = len(reading.markers)
    return out
