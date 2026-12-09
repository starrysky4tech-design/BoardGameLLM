"""実機で、King 側の Solo Practice を続けて何局か回し、結果を記録する(Calamity Market)。

開始と終局後の画面送りは、画面の種類を確かめてから、決まった位置だけを押す:
- タイトル → Solo Practice、設定 → Play、終局 → Main Menu、「GOOD GAME」→ Cancel(OK は押さない)
- 想定外の画面になったら、何も押さずに止まる。ログイン済みの表示などはユーザーに確認する

例: uv run python -m scripts.kna.play_games --games 5 --log runs/kna_games.jsonl
"""

import argparse
import json
import subprocess
import time
from datetime import datetime
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from bglm.application.registry import PluginRegistry
from bglm.cli.wiring import execute_run, load_config, make_device
from bglm.core.models import Point, StopReason, Tap
from bglm.infrastructure.adb_device import AdbDevice
from bglm.plugins.kna.vision import layout, screens
from bglm.plugins.kna.vision.screens import Screen

PACKAGE = "com.asmodeedigital.kingandassassins"
# 基準の向きの座標(`layout.normalize` 後)。タップの前に `shift` を足す
SOLO_PRACTICE = (1285, 598)
PLAY = (1282, 953)
MAIN_MENU = (1250, 986)
DIALOG_CANCEL = (1476, 690)  # OK(オンライン対戦へ進む)ではなく、必ず Cancel
NAVIGATE_TRIES = 40
STEP_LIMIT = 600


class StopError(Exception):
    pass


def look(device: AdbDevice) -> tuple[NDArray[np.uint8], int, Screen]:
    image, dx = layout.normalize(device.capture().image)
    return image, dx, screens.classify(image)


def press(device: AdbDevice, at: tuple[int, int], dx: int) -> None:
    if device.focused_package() != PACKAGE:
        raise StopError("対象のアプリが前面に無い。入力を送らない")
    device.perform(Tap(Point(at[0] + dx, at[1])))
    time.sleep(2.5)


def start_game(device: AdbDevice, serial: str) -> None:
    """タイトルから対局の盤まで進める。"""
    if device.focused_package() != PACKAGE:
        subprocess.run(
            ["adb", "-s", serial, "shell", "monkey", "-p", PACKAGE, "1"],
            capture_output=True,
            check=False,
            timeout=30,
        )
        time.sleep(12)
    for _ in range(NAVIGATE_TRIES):
        _, dx, screen = look(device)
        if screen in (Screen.BOARD, Screen.OBLIQUE, Screen.BANNER, Screen.OPPONENT):
            return
        if screen is Screen.TITLE:
            press(device, SOLO_PRACTICE, dx)
        elif screen is Screen.SETUP:
            press(device, PLAY, dx)
        elif screen is Screen.GOOD_GAME:
            press(device, DIALOG_CANCEL, dx)
        else:
            time.sleep(3)
    raise StopError("対局の盤まで進めない")


def leave_game(device: AdbDevice) -> None:
    """終局の画面から、タイトルまで戻す。"""
    for _ in range(NAVIGATE_TRIES):
        _, dx, screen = look(device)
        if screen is Screen.TITLE:
            return
        if screen in (Screen.WON, Screen.LOST):
            press(device, MAIN_MENU, dx)
        elif screen is Screen.GOOD_GAME:
            press(device, DIALOG_CANCEL, dx)
        else:
            time.sleep(3)
    raise StopError("タイトルまで戻れない")


def last_state(run_dir: Path) -> dict[str, object]:
    """実行ログの最後に読んだ局面(ラウンド、傷)。"""
    for path in sorted(run_dir.glob("steps/*/step.json"), reverse=True):
        state = json.loads(path.read_text(encoding="utf-8"))["recognition"].get("state")
        if state:
            return {"round": state["round_no"], "wounds": state["wounds"]}
    return {}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=3)
    parser.add_argument("--log", type=Path, default=Path("runs/kna_games.jsonl"))
    args = parser.parse_args()
    if not 1 <= args.games <= 20:
        parser.error("--games は1〜20")

    config = load_config("kna")
    config = config.model_copy(
        update={"runner": config.runner.model_copy(update={"step_limit": STEP_LIMIT})}
    )
    device = make_device(config)
    serial = config.target.serial  # type: ignore[union-attr]
    args.log.parent.mkdir(parents=True, exist_ok=True)

    for index in range(1, args.games + 1):
        started = time.monotonic()
        print(f"== 第{index}局 {datetime.now():%H:%M:%S}", flush=True)
        try:
            start_game(device, serial)
        except StopError as stop:
            print("停止(開始):", stop, flush=True)
            return
        summary = execute_run(
            plugin=PluginRegistry().load("kna"),
            config=config,
            mode="auto",
            dry_run=False,
            source=device,
            driver=device,
            runs_root=Path("runs"),
            confirm=None,
            echo=lambda line: print(line, flush=True),
            watch_keyboard=False,
        )
        record = {
            "game": index,
            "run_id": summary.run_id,
            "stop": summary.stop_reason.value,
            "result": summary.result,
            "steps": summary.steps,
            "minutes": round((time.monotonic() - started) / 60, 1),
            **last_state(Path("runs") / summary.run_id),
        }
        with args.log.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
        print(record, flush=True)
        if summary.stop_reason is not StopReason.GAME_OVER:
            print("終局以外で止まったので、続けない", flush=True)
            return
        try:
            leave_game(device)
        except StopError as stop:
            print("停止(終局後):", stop, flush=True)
            return


if __name__ == "__main__":
    main()
