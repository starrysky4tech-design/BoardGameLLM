"""終局後の後始末: 「勝利!!」の帯を閉じ、順位表の「メニューへ」でメニューに戻る。

使い方: uv run python -m scripts.coltexpress.finish_game
- 終局の画面(「勝利!!」の帯、または順位表)でなければ、何も押さない(対局中の盤で「メニューへ」を押すと、
  対局を捨てるか保存するかが未確認のため、決して押さない)
- 順位表の金額は演出の途中で増える(RESULT.md §3.5)。結果の記録は、実行ログ(`run.json`)を使う。ここでは読まない
- 「プレイ」(次の対局)は、押す位置が未測定のため使わない
"""

import sys
import time

from bglm.cli.wiring import load_config, make_device
from scripts.coltexpress import flow
from scripts.coltexpress.start_game import look, tap


def main() -> int:
    device = make_device(load_config("coltexpress"))
    try:
        kind = flow.advance(
            lambda: look(device),
            lambda point: tap(device, point),
            flow.finish_plan,
            flow.FINISH_GOALS,
            time.sleep,
        )
    except flow.FlowStopError as stop:
        print("停止:", stop)
        return 1
    print(f"メニューに戻した(画面: {kind.value})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
