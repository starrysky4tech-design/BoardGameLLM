"""executor から recognizer への引き継ぎ。"""

from dataclasses import dataclass

from bglm.plugins.kna.logic.models import KnaState


@dataclass
class Memo:
    """AP を使い切る行動の後は、アプリが「END TURN?」を出して盤を読めない。

    executor がその行動の後の局面をここへ置き、recognizer はそれを現在の局面とする。
    """

    exhausted: KnaState | None = None
    saw_opponent: bool = False  # 前の局面の後に、相手の手番(または開始の帯)を見た
    turned: bool = False  # 視点を戻す入力を送った
