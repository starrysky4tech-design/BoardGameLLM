"""ローカル VLM の正答率と所要時間を、保存済み画面で測る。実機は操作しない。

使い方(プロジェクトのルートで):
    .venv\\Scripts\\python.exe .steering/20261213-llm-vlm-measurement/bench.py ocr qwen3-vl:2b-instruct

引数の "ocr" は現行の日本語 OCR(カードだけ)。結果は runs/vlm_bench/results/ に書く。
"""

import base64
import difflib
import json
import re
import sys
import time
import unicodedata
import urllib.request
from pathlib import Path

import cv2

from bglm.plugins.wingspan.vision.ocr import japanese_reader

HOST = "http://127.0.0.1:11434"
OUT = Path("runs/vlm_bench/results")
WING = Path("datasets/raw/wingspan/feasibility")
KNA = Path("datasets/eval/kna")
COLT = Path("datasets/raw/coltexpress/feasibility")

CARD_SHEETS = ("009_turn_start.png", "203_select.png", "433_turn.png")  # 準備画面(5 枚並び)
CARD_X = (584, 894, 1198, 1490, 1800)
SCREEN_WIDTH = 1280  # 画面全体を渡すときの幅

SCREENS = {
    "menu": [
        KNA / "f_042.png",
        WING / "002_menu.png",
        COLT / "p0_102_menu.png",
        COLT / "p0_105_after_error.png",
        COLT / "p0_106_create.png",
        COLT / "p0_107_select.png",
    ],
    "play": [
        KNA / "f_007.png",
        KNA / "f_011.png",
        KNA / "f_017.png",
        KNA / "g_002.png",
        WING / "007_next.png",
        WING / "024_icon_a.png",
        WING / "302_opp_turn_1.png",
        COLT / "p0_013.png",
    ],
    "dialog": [
        WING / "001_initial.png",
        WING / "034_skip_power.png",
        WING / "042_gear.png",
        WING / "178_menu.png",
        KNA / "f_041.png",
        KNA / "g_003.png",
    ],
    "result": [
        KNA / "h_end_lost.png",
        KNA / "x_018.png",
        WING / "175_final_1.png",
        COLT / "p0_171_end.png",
        COLT / "p0_173_end_list.png",
    ],
}

CARD_PROMPT = """これはボードゲーム「ウイングスパン」の鳥カード 1 枚の画像です。
印刷されている内容を読み取り、JSON で答えてください。
name: 鳥の名前(2 行なら続けて書く)
points: 左の羽の印の横にある数字
wingspan_cm: 「CM」の前の数字
egg_limit: 下端に並ぶ卵の印の個数
text: 能力の文章。「起動時:」などの見出しは含めない。文章の中の絵の印は、
卵・魚・果実・虫・ネズミ・種・カード のどれかの語に置き換える。文章が無ければ空文字。"""

CARD_SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": "string"},
        "points": {"type": "integer"},
        "wingspan_cm": {"type": "integer"},
        "egg_limit": {"type": "integer"},
        "text": {"type": "string"},
    },
    "required": ["name", "points", "wingspan_cm", "egg_limit", "text"],
}

SCREEN_PROMPT = """ボードゲームのアプリの画面です。次のどれか 1 つを JSON で答えてください。
menu: タイトル、メニュー、対局を始める前の設定の画面
play: 対局中の盤面。手前に確認の箱は出ていない
dialog: 手前に箱(小さなウィンドウ)が出ていて、文章とボタンがある
result: 対局が終わった後の勝敗や得点の画面"""

SCREEN_SCHEMA = {
    "type": "object",
    "properties": {"kind": {"type": "string", "enum": list(SCREENS)}},
    "required": ["kind"],
}


def post(path: str, body: dict) -> dict:
    request = urllib.request.Request(
        HOST + path, json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=900) as response:
        return json.load(response)


def ask(model: str, image, prompt: str, schema: dict) -> tuple[dict | None, float]:
    """1 枚を読ませる。返すのは応答(壊れていれば None)と、モデルの読み込みを除いた秒数。"""
    png = cv2.imencode(".png", image)[1].tobytes()
    reply = post(
        "/api/chat",
        {
            "model": model,
            "stream": False,
            "format": schema,
            "keep_alive": "10m",
            "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 600},
            "messages": [
                {"role": "user", "content": prompt, "images": [base64.b64encode(png).decode()]}
            ],
        },
    )
    seconds = (reply["total_duration"] - reply.get("load_duration", 0)) / 1e9
    try:
        return json.loads(reply["message"]["content"]), seconds
    except json.JSONDecodeError:
        return None, seconds


def normalize(text: str) -> str:
    return re.sub(r"[\s、。,.::・「」()()]", "", unicodedata.normalize("NFKC", text))


def similarity(expected: str, actual: str) -> float:
    a, b = normalize(expected), normalize(actual)
    return 1.0 if a == b else difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def cards():
    """(正解, 画像全体, カードの中心 x) を返す。birds.json に無いカードは対象外。"""
    table = json.loads(
        Path("src/bglm/plugins/wingspan/data/birds.json").read_text(encoding="utf-8")
    )["birds"]
    by_name = {bird["name"]: bird for bird in table}
    order = {
        "009_turn_start.png": "クロズキンアメリカムシクイ イヌワシ クロハサミアジサシ ヒメウタスズメ カンムリウズラ",
        "203_select.png": "ハシビロガモ アメリカヤマセミ アメリカワシミミズク アメリカヨタカ ヤブガラ",
        "433_turn.png": "アメリカヨタカ ホオジロシマアカゲラ ベルモズモドキ エボシクマゲラ ハネビロノスリ",
    }
    for sheet in CARD_SHEETS:
        image = cv2.imread(str(WING / sheet))
        for x, name in zip(CARD_X, order[sheet].split(), strict=True):
            yield by_name[name], image, x


def run_cards(model: str) -> list[dict]:
    reader = japanese_reader() if model == "ocr" else None
    rows = []
    for bird, image, x in cards():
        if reader:
            start = time.perf_counter()
            name = "".join(reader(image, (x - 90, 212, x + 150, 272)))
            text = "".join(reader(image, (x - 145, 558, x + 145, 760)))
            answer, seconds = {"name": name, "text": text}, time.perf_counter() - start
        else:
            crop = image[200:806, x - 150 : x + 150]
            answer, seconds = ask(model, crop, CARD_PROMPT, CARD_SCHEMA)
        answer = answer or {}
        row = {
            "bird": bird["name"],
            "seconds": round(seconds, 1),
            "answer": answer,
            "name_ok": normalize(answer.get("name", "")) == normalize(bird["name"]),
            "text_similarity": round(similarity(bird["power"]["text"], answer.get("text", "")), 3),
        }
        if not reader:
            for key in ("points", "wingspan_cm", "egg_limit"):
                row[f"{key}_ok"] = answer.get(key) == bird[key]
        rows.append(row)
        print(
            model, row["bird"], row["seconds"], row["name_ok"], row["text_similarity"], flush=True
        )
    return rows


def run_screens(model: str) -> list[dict]:
    rows = []
    for kind, paths in SCREENS.items():
        for path in paths:
            image = cv2.imread(str(path))
            height = round(image.shape[0] * SCREEN_WIDTH / image.shape[1])
            small = cv2.resize(image, (SCREEN_WIDTH, height), interpolation=cv2.INTER_AREA)
            answer, seconds = ask(model, small, SCREEN_PROMPT, SCREEN_SCHEMA)
            got = (answer or {}).get("kind")
            rows.append(
                {"file": path.name, "expected": kind, "got": got, "seconds": round(seconds, 1)}
            )
            print(model, path.name, kind, got, round(seconds, 1), flush=True)
    return rows


def main(models: list[str]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for model in models:
        result: dict = {"model": model}
        if model != "ocr":
            start = time.perf_counter()
            post(
                "/api/generate", {"model": model, "keep_alive": "10m", "options": {"num_ctx": 4096}}
            )
            result["load_seconds"] = round(time.perf_counter() - start, 1)
        result["cards"] = run_cards(model)
        if model != "ocr":
            result["screens"] = run_screens(model)
            with urllib.request.urlopen(HOST + "/api/ps") as response:
                result["ps"] = json.load(response)["models"]
            post("/api/generate", {"model": model, "keep_alive": 0})
        name = re.sub(r"[^\w.-]", "_", model)
        (OUT / f"{name}.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8"
        )


if __name__ == "__main__":
    main(sys.argv[1:])
