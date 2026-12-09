"""終局後の後始末: 得点を読んで記録し、「メニュー」→ 保存の確認で × を押す(保存しない)。

使い方: uv run python -m scripts.wingspan.finish_game [--save] [--keep-open]
- 画面が終局(下に「概観 リプレイ 詳細」がある dialog:final)でなければ、何も押さない。演出が終わるまで待つ
- 得点は総得点と内訳を読む。内訳が出ていなければ「詳細」を 1 回だけ押す
- 画面は datasets/raw/wingspan/results/ に残し、結果は同じ場所の results.jsonl に 1 行足す。読めなければ null
- 既定は保存しない(RESULT.md §10: × (1416,700))。--save は、保存の位置が未測定のため未対応(押さずに止まる)
- --keep-open は、得点を読むだけで終局の画面を閉じない
繰り返しの自動対局で、保護区の記録を残すかは、ユーザーと決める(docs 01 の前提)。
"""

import argparse
import json
import sys
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from bglm.core.config import AndroidTarget
from bglm.infrastructure.adb_device import AdbDevice
from bglm.infrastructure.run_logger import write_png
from bglm.plugins.wingspan.vision.dialogs import DIALOG_SCALE, DialogKind, read_dialog
from bglm.plugins.wingspan.vision.executor import press
from bglm.plugins.wingspan.vision.final_score import FinalScore, read_final_score
from bglm.plugins.wingspan.vision.mat import Image
from bglm.plugins.wingspan.vision.ocr import japanese_reader
from bglm.plugins.wingspan.vision.prompt import MIN_SCORE, phrase_score
from bglm.plugins.wingspan.vision.recognizer import WingspanRecognizer

SERIAL = "355092380222016"
MENU = (687, 985)
DETAIL = (1747, 985)
DECLINE_SAVE = (1416, 700)
BUTTONS_TEXT = "概観リプレイ詳細"
FINAL_WAIT_SEC = 120.0  # 得点の演出は約 20 秒(RESULT.md §10)。余裕を取る
WAIT_SEC = 20.0
RESULTS_DIR = Path("datasets/raw/wingspan/results")


def wait_for(rec: WingspanRecognizer, io: AdbDevice, name: str) -> bool:
    deadline = time.monotonic() + WAIT_SEC
    while time.monotonic() < deadline:
        if rec.screen_name(io.capture().image) == name:
            return True
        time.sleep(1.0)
    return False


def wait_final(io: AdbDevice) -> Image | None:
    """演出が終わって、下のボタンが出た終局の画面を返す。"""
    reader = japanese_reader(scale=DIALOG_SCALE)
    deadline = time.monotonic() + FINAL_WAIT_SEC
    while time.monotonic() < deadline:
        image = io.capture().image
        read = read_dialog(image, reader)
        if read.kind is DialogKind.FINAL and phrase_score(read.text, BUTTONS_TEXT) >= MIN_SCORE:
            return image
        time.sleep(2.0)
    return None


def has_details(score: FinalScore | None) -> bool:
    return score is not None and score.mine.items is not None and score.opponent.items is not None


def read_score(io: AdbDevice, image: Image, stamp: str) -> FinalScore | None:
    write_png(RESULTS_DIR / f"{stamp}_final.png", image)
    score = read_final_score(image)
    if has_details(score):
        return score
    io.perform(press(*DETAIL))
    time.sleep(3.0)
    detail = io.capture().image
    write_png(RESULTS_DIR / f"{stamp}_detail.png", detail)
    return read_final_score(detail) or score


def record(stamp: str, score: FinalScore | None) -> None:
    entry = {
        "time": stamp,
        "score": asdict(score) if score else None,
        "outcome": score.outcome if score else None,
    }
    line = json.dumps(entry, ensure_ascii=False)
    with (RESULTS_DIR / "results.jsonl").open("a", encoding="utf-8") as f:
        f.write(line + "\n")
    print(line)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--save", action="store_true", help="保存する(未対応)")
    parser.add_argument("--keep-open", action="store_true", help="得点を読むだけで閉じない")
    args = parser.parse_args()
    if args.save:
        print("--save は未対応(保存の位置が未測定)。押さずに止まる")
        return 2
    io = AdbDevice(AndroidTarget(serial=SERIAL))
    image = wait_final(io)
    if image is None:
        print("終局の画面(下のボタンがある dialog:final)ではない。何も押さない")
        return 1
    stamp = f"{datetime.now():%Y%m%d-%H%M%S}"
    record(stamp, read_score(io, image, stamp))
    if args.keep_open:
        return 0
    rec = WingspanRecognizer()
    io.perform(press(*MENU))
    if not wait_for(rec, io, "dialog:save_prompt"):
        print("保存の確認が出ない。止まる")
        return 1
    io.perform(press(*DECLINE_SAVE))
    time.sleep(6.0)
    print("保存せずにメニューへ戻した。画面:", rec.screen_name(io.capture().image))
    return 0


if __name__ == "__main__":
    sys.exit(main())
