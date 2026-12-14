"""鳥表の下書きを作る。印・数値・文章は Claude が画像から確定した値。8B と OCR の読みは比較のために残す。

    .venv\\Scripts\\python.exe .steering/20261214-wingspan-bird-draft/build.py

入力は runs/bird_draft/(Git 管理外)の found.json と reads.json。出力は同じフォルダの birds_draft.json。
"""

import difflib
import json
import re
import unicodedata
from pathlib import Path

RUNS = Path("runs/bird_draft")
OUT = Path(__file__).with_name("birds_draft.json")

FOOD = {"i": "invertebrate", "s": "seed", "f": "fish", "r": "fruit", "d": "rodent"}
HABITAT = {"F": "forest", "G": "grassland", "W": "wetland"}
TIMING = {"b": "when_activated", "w": "when_played", "p": "between_turns", "-": "none"}

# 画像の番号: 名前 | 生息地 | 餌("+"=全部、"/"=どれか 1 つ、"*"=何でもよい) | 点 | 巣 | 卵 | 翼長 | 帯
CARDS = """
4|アンナハチドリ|FGW|*|4|bowl|2|13|b
5|アカケアシノスリ|G|d+d|6|platform|2|142|b
8|アメリカチョウゲンボウ|G|i+d|5|cavity|3|56|b
9|ウロコウズラ|G|s|0|ground|6|36|b
12|エントツアマツバメ|FGW|i+i|3|star|2|36|b
13|メキシコマシコ|FGW|r+s|3|bowl|6|25|b
14|カロライナコガラ|F|i/s|2|cavity|3|20|b
15|ハイイロホシガラス|F|*+s+s|5|platform|2|61|b
17|コリンウズラ|G|s+s+s|5|ground|6|33|b
18|クロコウウチョウ|G|i+s|5|-|0|36|p
19|ヒメゴジュウカラ|F|i+s|2|cavity|4|20|b
20|ニシマキバドリ|G|i+s|2|ground|4|38|b
21|ハシボソキツツキ|FG|r/i/s|2|cavity|4|51|w
22|アメリカヘビウ|W|f+f|6|platform|2|114|b
23|ワタリガラス|FGW|*+*+d|5|platform|2|135|b
24|ステラーカケス|F|*+s+s|5|bowl|2|48|b
26|セジロコゲラ|F|r/i/s|3|cavity|2|30|w
27|ヒガシアメリカオオコノハズク|F|i/d|4|cavity|2|51|b
28|カオグロアメリカムシクイ|W|i|1|bowl|4|18|b
29|サメスズメモドキ|G|i+s|3|ground|2|20|b
30|ミドリツバメ|W|r+i|3|cavity|4|38|b
31|ヤブタヒバリ|G|i+s|3|ground|3|25|w
32|ウィルソンタシギ|W|i|5|ground|2|41|b
33|アメリカミヤコドリ|W|i+i|5|ground|2|81|w
34|ブユムシクイ|F|i|1|bowl|3|15|b
35|シロエリガラス|G|*+*+d|4|platform|3|112|b
36|ムジルリツグミ|G|r+i|4|cavity|5|36|w
37|ムラサキツバメ|GW|i|2|cavity|3|46|b
38|ウオガラス|FGW|*+f|6|platform|2|91|b
40|ウミアイサ|W|f+i|3|ground|4|78|b
41|オオクロムクドリモドキ|FGW|*+s|3|bowl|3|43|b
42|カッショクペリカン|W|f+f|4|platform|2|201|w
43|ルリノジコ|FG|r+i+s|5|bowl|3|20|b
44|ミシシッピートビ|FG|i/d|4|platform|1|79|b
45|クロワカモメ|W|*+*|4|ground|2|122|b
46|エボシガラ|F|r/i/s|2|cavity|3|25|w
47|ソウゲンライチョウ|G|i+s+s|5|ground|4|71|w
48|ハマヒバリ|G|i+s|5|ground|4|30|p
49|ナキハクチョウ|W|*+s+s|9|ground|2|203|-
"""


def tuck(kind: str, **params: int | str) -> tuple[str, dict]:
    return kind, params


# 既存の能力の種類に文面が一致するものだけ割り当てる。ほかは未実装("unmodeled")
KINDS: dict[int, tuple[str, dict]] = {
    **{i: ("predator_roll_cache", {"food": "rodent", "count": 1}) for i in (5, 8, 27, 44)},
    22: ("predator_roll_cache", {"food": "fish", "count": 1}),
    9: ("lay_egg_on_self", {"count": 1}),
    17: ("lay_egg_on_self", {"count": 1}),
    12: ("move_if_rightmost", {}),
    **{i: tuck("tuck_from_hand_then_draw", draw=1) for i in (13, 30, 37, 45)},
    41: tuck("tuck_from_hand_then_lay", lay=1),
    14: ("gain_supply_cache", {"food": "seed", "count": 1}),
    15: ("gain_feeder_cache", {"food": "seed", "count": 1}),
    24: ("gain_feeder_cache", {"food": "seed", "count": 1}),
    18: ("on_opponent_lay_eggs_lay_on_nest", {"nest": "bowl", "count": 1}),
    20: ("all_lay_egg_on_nest", {"nest": "ground", "count": 1, "extra_self": 1}),
    31: ("draw_bonus_keep", {"draw": 2, "keep": 1}),
    47: ("draw_bonus_keep", {"draw": 2, "keep": 1}),
    32: ("all_draw_deck", {"count": 1}),
    34: ("gain_supply", {"food": "invertebrate", "count": 1}),
    42: ("gain_supply", {"food": "fish", "count": 3}),
}
PREDATORS = {5, 8, 22, 27, 44}  # 能力の見出しのどくろの印
FLOCKING = {13, 19, 30, 37, 41, 45, 48}  # 能力の見出しの差し込みの印

_PREDATOR = "餌箱の外にあるダイスをすべて振る。出目に{0}が 1 つでもあるなら、あなたは{0}を 1 個獲得し、この鳥の上に蓄える。"
_TUCK = "あなたは自分の手札からカードを 1 枚選び、この鳥の下に差し込んでもよい。そうしたなら、"
_FEEDER_SEED = "あなたは餌箱から種を 1 個獲得する(餌箱にあるなら)。それをこの鳥の上に蓄えてもよい。"
_DISCARD_EGG = "あなたは自分の他の鳥の上から卵を 1 個捨ててもよい。そうしたなら、共通在庫から好きな餌を {0} 個獲得する。"
_PLAY_MORE = "あなたは{0}に鳥をもう 1 枚プレイする。コストは通常どおり支払う。"
_DRAW_DISCARD = "あなたはカードを 2 枚獲得してもよい。そうしたなら、あなたは手番終了時に手札からカードを 1 枚捨てる。"
_BONUS = "あなたはボーナスの山の上から 2 枚引き、そのうち 1 枚を選んで獲得する。"
_NEST = "各プレイヤーは、地上の巣をもつ鳥のうち 1 羽を選び、その上に卵を 1 個産卵する。あなたはさらに地上の巣をもつ別の鳥の上に卵を 1 個産卵してもよい。"

# 能力の文章は画像を見て確定した(絵の印は語に置き換える)。8B と OCR の読みは _draft に残す
TEXTS = {
    4: "あなたはプレイヤーを 1 人選ぶ。そのプレイヤーから始めて時計回りの順で、各プレイヤーは餌箱から餌を 1 個選んで獲得する。",
    **{i: _PREDATOR.format("ネズミ") for i in (5, 8, 27, 44)},
    22: _PREDATOR.format("魚"),
    9: "卵を 1 個産卵し、この鳥の上に置く。",
    12: "この鳥が置かれている生息地にあるカードのうち、最も右端がこのカードなら、この鳥を別の生息地に移す。",
    **{i: _TUCK + "カードを 1 枚獲得する。" for i in (13, 30, 37, 45)},
    14: "あなたは共通在庫から種を 1 個獲得し、この鳥の上に蓄える。",
    15: _FEEDER_SEED,
    17: "あなたの鳥は卵を 1 個産卵し、この鳥の上に置く。",
    18: "他のプレイヤーが「産卵」アクションを実行した時、この鳥は卵を 1 個産卵し、椀の巣をもつ他の鳥の上に置く。",
    19: _TUCK + "共通在庫から虫か種を 1 個獲得する。",
    20: _NEST,
    21: "あなたは餌箱にあるすべての虫を獲得する。",
    23: _DISCARD_EGG.format(2),
    24: _FEEDER_SEED,
    26: _PLAY_MORE.format("森林"),
    28: _DRAW_DISCARD,
    29: "あなたの鳥は卵を 1 個産卵し、任意の鳥の上に置く。",
    31: _BONUS,
    32: "各プレイヤーは、鳥の山の上からカードを 1 枚ずつ引く。",
    33: "鳥の山の上から「ゲーム人数+1」枚だけカードを公開する。あなたから始めて、各プレイヤーはそこから 1 枚ずつ選択し、手札に加える。あなたは残った 1 枚も獲得する。",
    34: "あなたは共通在庫から虫を 1 個獲得する。",
    35: _DISCARD_EGG.format(2),
    36: _PLAY_MORE.format("草原"),
    38: _DISCARD_EGG.format(1),
    40: _DRAW_DISCARD,
    41: _TUCK + "この鳥は卵を 1 個産卵し、この鳥の上に置く。",
    42: "あなたは共通在庫から魚を 3 個獲得する。",
    43: "あなたは餌箱から虫か果実を 1 個獲得する(餌箱にあるなら)。",
    46: _PLAY_MORE.format("森林"),
    47: _BONUS,
    48: "他のプレイヤーが草原の鳥をプレイした時、あなたは自分の手札からカードを 1 枚選び、この鳥の下に差し込む。",
    49: "",
}


def cost(text: str) -> dict:
    either = "/" in text
    parts = text.split("/" if either else "+")
    return {
        "foods": [FOOD[p] for p in parts if p != "*"],
        "wild": parts.count("*"),
        "either": either,
    }


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"[\s、。,.・「」()○●◆◇()]|起動時:?|プレイ時:?", "", text)


def main() -> None:
    found = list(json.loads((RUNS / "found.json").read_text(encoding="utf-8")).values())
    reads = json.loads((RUNS / "reads.json").read_text(encoding="utf-8"))
    birds, report = [], []
    for line in CARDS.split():
        number, name, habitats, foods, points, nest, eggs, wingspan, band = line.split("|")
        i = int(number)
        read = reads[number]
        vlm = read["vlm"] or {}
        kind, params = KINDS.get(i, ("" if band == "-" else "unmodeled", {}))
        expected = {"points": int(points), "wingspan_cm": int(wingspan), "egg_limit": int(eggs)}
        for key, value in expected.items():
            if vlm.get(key) != value:
                report.append(f"{number} {name} {key}: 目視 {value} / 8B {vlm.get(key)}")
        if normalize(vlm.get("name", "")) != normalize(name):
            report.append(f"{number} {name} name: 8B {vlm.get('name')}")
        agreement = difflib.SequenceMatcher(
            None, normalize(vlm.get("text", "")), normalize(read["ocr_text"]), autojunk=False
        ).ratio()
        bird = {
            "name": name,
            "habitats": [HABITAT[h] for h in habitats],
            "cost": cost(foods),
            "points": int(points),
            "nest": None if nest == "-" else nest,
            "egg_limit": int(eggs),
            "wingspan_cm": int(wingspan),
            "power": {
                "timing": TIMING[band],
                "kind": kind,
                "params": params,
                "text": TEXTS[i],
            },
            "source": Path(found[i]["source"]).name,
            "_draft": {
                "card": f"{i:03d}.png",
                "source_path": found[i]["source"],
                "text_ocr": read["ocr_text"],
                "text_vlm": vlm.get("text", ""),
                "text_agreement": round(agreement, 3),
            },
        }
        if i in PREDATORS:
            bird["predator"] = True
        if i in FLOCKING:
            bird["flocking"] = True
        birds.append(bird)
    OUT.write_text(json.dumps({"birds": birds}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(birds)} 羽")
    print("\n".join(report) or "数値と名前の食い違いは無し")


if __name__ == "__main__":
    main()
