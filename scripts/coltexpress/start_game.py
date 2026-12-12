"""対局の開始: メニュー → クラシック → ゲームを作る(ローカル、4 人)→ キャラクターを決定する。

使い方: uv run python -m scripts.coltexpress.start_game --yes [--character django]
- **ローカル対局が戦績に載るかは未確認**(RESULT.md §4-12)。CLAUDE.md「ユーザーのアカウントに影響する操作は
  事前に確認する」に従い、`--yes` が無ければ何も押さない
- 画面の種類を見て、決めた位置だけを押す(`flow.py`)。計画に無い画面、禁止領域、既知でない左端では、何も押さずに止まる
- キャラクターを決定すると、残りの席はアプリが決め、数秒後に対局へ移る(RESULT.md §2)。盤またはラウンドカードの画面で終わる
- アプリが前面に無いときは、何も押さない
"""

import argparse
import sys
import time

from bglm.cli.wiring import load_config, make_device
from bglm.core.models import Point, Tap
from bglm.infrastructure.adb_device import AdbDevice
from bglm.plugins.coltexpress.vision import layout
from bglm.plugins.coltexpress.vision.screens import classify_screen
from scripts.coltexpress import flow

PACKAGE = "com.asmodeedigital.coltexpress"


def look(device: AdbDevice) -> flow.Seen:
    image = device.capture().image
    kind, _ = classify_screen(image)
    return flow.Seen(kind, layout.content_offset(image))


def tap(device: AdbDevice, point: flow.Point) -> None:
    if device.focused_package() != PACKAGE:
        raise flow.FlowStopError("対象のアプリが前面に無い。入力を送らない")
    device.perform(Tap(Point(*point)))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--yes", action="store_true", help="対局を始めてよい(戦績に載るかは未確認)")
    parser.add_argument("--character", default="django", choices=sorted(layout.SELECT_X))
    args = parser.parse_args(argv)
    if not args.yes:
        print(
            "--yes が無いので何も押さない。対局の開始は、戦績に影響しうるため、ユーザーの確認が要る"
        )
        return 2
    device = make_device(load_config("coltexpress"))
    try:
        kind = flow.advance(
            lambda: look(device),
            lambda point: tap(device, point),
            lambda screen: flow.start_plan(screen, args.character),
            flow.START_GOALS,
            time.sleep,
        )
    except flow.FlowStopError as stop:
        print("停止:", stop)
        return 1
    print(f"対局を開始した(画面: {kind.value})。次: bglm run --game coltexpress --mode auto")
    return 0


if __name__ == "__main__":
    sys.exit(main())
