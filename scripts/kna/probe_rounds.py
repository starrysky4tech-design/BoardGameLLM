"""調査用: King 側で何も動かさずに手番を送り、ラウンドカードと相手の手番の結果を記録する。

Solo Practice の対局中(真上の視点、自分の手番)で始める。「FINISH TURN」「END TURN?」の画像が
一致したときだけタップし、それ以外の画面(終局など)になったら、何も押さずに止まる。

例: uv run python -m scripts.kna.probe_rounds --serial SERIAL --out DIR --rounds 15
"""

import argparse
import json
import subprocess
import time
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray

from bglm.plugins.kna.logic.board import load_board
from bglm.plugins.kna.vision.hud import read_hud
from scripts.kna.read_board import read

PACKAGE = "com.asmodeedigital.kingandassassins"
TEMPLATES = Path("assets/kna/templates")
BANNER = (962, 1004, 1765, 2000)  # 上, 下, 左, 右
CONFIRM = (2095, 960)
WAIT_SEC = 90.0


class Device:
    def __init__(self, serial: str) -> None:
        self._serial = serial

    def _adb(self, *args: str) -> bytes:
        return subprocess.run(
            ["adb", "-s", self._serial, *args], check=True, capture_output=True, timeout=30
        ).stdout

    def capture(self) -> NDArray[np.uint8]:
        data = np.frombuffer(self._adb("exec-out", "screencap", "-p"), dtype=np.uint8)
        image = cv2.imdecode(data, cv2.IMREAD_COLOR)
        if image is None or image.shape[:2] != (1080, 2432):
            raise RuntimeError("画面を取得できない、または大きさが違う")
        return np.asarray(image, dtype=np.uint8)

    def tap(self, x: int, y: int) -> None:
        front = self._adb("shell", "dumpsys", "activity", "activities").decode(errors="replace")
        resumed = [line for line in front.splitlines() if "topResumedActivity" in line]
        if not resumed or PACKAGE not in resumed[0]:
            raise RuntimeError("対象のアプリが前面に無い。入力を送らない")
        self._adb("shell", "input", "tap", str(x), str(y))


def shows(image: NDArray[np.uint8], name: str) -> bool:
    template = cv2.imread(str(TEMPLATES / f"{name}.png"))
    if template is None:
        raise RuntimeError(f"テンプレートが無い: {name}")
    top, bottom, left, right = BANNER
    area = image[top - 4 : bottom + 4, left - 4 : right + 4]
    return float(cv2.matchTemplate(area, template, cv2.TM_CCOEFF_NORMED).max()) > 0.92


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=1)
    args = parser.parse_args()
    if not 1 <= args.rounds <= 15:  # アプリの最長は15ラウンド
        parser.error("--rounds は1〜15")
    args.out.mkdir(parents=True, exist_ok=True)
    device = Device(args.serial)
    board = load_board()

    def save(name: str, image: NDArray[np.uint8]) -> None:
        cv2.imwrite(str(args.out / f"{name}.png"), image)

    for index in range(1, args.rounds + 1):
        image = device.capture()
        if not shows(image, "finish_turn"):
            save(f"stop_{index:02d}", image)
            print("stop: 自分の手番の画面ではない")
            return
        save(f"turn_{index:02d}", image)
        card = read_hud(image).card()
        if card is None:
            print("stop: ラウンドカードを読めない")
            return
        pieces, _ = read(image, board)
        record = {
            "index": index,
            "card": [card.assassin_ap, card.king_ap, card.knight_ap, card.cuffs],
            "pieces": {f"{c.col},{c.row}": v for c, v in pieces.items()},
        }
        with (args.out / "rounds.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record) + "\n")
        print(index, record["card"], {v: list(pieces.values()).count(v) for v in "KNCA"})

        device.tap(2000, 982)
        time.sleep(2.0)
        image = device.capture()
        if not shows(image, "end_turn"):
            save(f"stop_{index:02d}", image)
            print("stop: 「END TURN?」が出ない")
            return
        device.tap(*CONFIRM)
        deadline = time.monotonic() + WAIT_SEC
        frame = 0
        while True:
            time.sleep(2.0)
            image = device.capture()
            frame += 1
            save(f"ai_{index:02d}_{frame:02d}", image)
            if shows(image, "finish_turn"):
                time.sleep(3.0)
                break
            if time.monotonic() > deadline:
                print("stop: 自分の手番に戻らない(終局の可能性)")
                return


if __name__ == "__main__":
    main()
