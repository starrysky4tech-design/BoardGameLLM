"""認識を呼ぶ直前の状態の保存と読み戻し(リプレイ用。docs/02「データ保存形式」)。

プラグインごとの変換を持たずに型を戻すため、pickle を使う。pickle は読むだけで任意の処理を実行できる形式なので、
読み込みで作れるのは **bglm で定義されたクラスだけ**にする(関数、モジュール、他のパッケージは拒否する)。
"""

import importlib
import io
import pickle
from dataclasses import dataclass
from typing import Any

from bglm.core.errors import BglmError

PACKAGE = "bglm."


class SnapshotError(BglmError):
    """保存した状態を読み戻せない。"""


@dataclass(frozen=True)
class Snapshot:
    previous: Any  # 実行ループが持つ直前の局面
    memory: Any = None  # プラグインの記憶(`ReplayablePlugin`)。持たないプラグインは None


class _Unpickler(pickle.Unpickler):
    def find_class(self, module: str, name: str) -> Any:
        # 名前に "." があると、モジュールが import した別のモジュールの属性まで辿れるので、許さない
        if module.startswith(PACKAGE) and "." not in name:
            found = getattr(importlib.import_module(module), name, None)
            if isinstance(found, type) and found.__module__.startswith(PACKAGE):
                return found
        raise SnapshotError(f"読み込みを許していない型: {module}.{name}")


def dump(snapshot: Snapshot) -> bytes:
    return pickle.dumps((snapshot.previous, snapshot.memory), protocol=pickle.HIGHEST_PROTOCOL)


def load(data: bytes) -> Snapshot:
    try:
        previous, memory = _Unpickler(io.BytesIO(data)).load()
    except SnapshotError:
        raise
    except Exception as e:  # 壊れたファイル、型の定義が変わった場合など
        raise SnapshotError(f"保存した状態を読めない: {e}") from e
    return Snapshot(previous, memory)
