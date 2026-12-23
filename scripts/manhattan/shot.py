"""観測用: 指定した順に操作を送り、画面を 1 枚保存する(原寸と、確認用の縮小)。

使い方: python -m scripts.manhattan.shot NAME [操作 ...]
操作: `x,y`(タップ) / `pan:x1,y1,x2,y2`(視点の移動) / `drop:x1,y1,x2,y2`(つかんで離す)
座標は取得画像(2432x1080)の座標。撮影だけなら操作を渡さない。
Play Online(1250,310 のメインメニュー)は押さない。
"""

import argparse
import subprocess
import time
from pathlib import Path

import cv2
import numpy as np

SERIAL = "355092380222016"  # adb は必ずシリアルを付けて呼ぶ
OUT = Path("datasets/raw/manhattan/phase3")


def adb(*args: str) -> bytes:
    return subprocess.run(["adb", "-s", SERIAL, *args], check=True, capture_output=True).stdout


def send(action: str) -> None:
    kind, _, numbers = action.rpartition(":")
    values = numbers.split(",")
    if kind == "":
        # 短いタップは反応しないことがある。同じ点の swipe で 150 ms 押す
        adb("shell", "input", "swipe", *values, *values, "150")
    elif kind == "pan":
        adb("shell", "input", "swipe", *values, "1500")
    elif kind == "drop":
        adb("shell", "input", "draganddrop", *values, "1500")
    else:
        raise SystemExit(f"未知の操作: {action}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("actions", nargs="*")
    parser.add_argument("--wait", type=float, default=2.0)
    args = parser.parse_args()

    for action in args.actions:
        send(action)
        time.sleep(args.wait)

    png = adb("exec-out", "screencap", "-p")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{args.name}.png").write_bytes(png)
    image = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise SystemExit("画面を読めなかった(screencap の出力が画像でない)")
    cv2.imwrite(str(OUT / "_view.png"), image)


if __name__ == "__main__":
    main()
