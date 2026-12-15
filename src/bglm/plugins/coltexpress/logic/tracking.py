"""実機の追跡: 画面から分からない相手の選択を、合法な進み方の候補として持ち、観測で絞る。

相手の裏のカードと移動先などは、画面には結果しか出ない。そこで、あり得る盤面を全部持ち(`Node`)、
画面から読めたもの(`Sight`)と合わないものを捨てる。どれにも合わない観測は、演出の途中などとみなして使わない。
読めなかった項目(None)は、比べない。
"""

from collections.abc import Iterable
from dataclasses import dataclass, replace

from bglm.plugins.coltexpress.logic import actions, cards
from bglm.plugins.coltexpress.logic.models import (
    Card,
    ColtMove,
    ColtState,
    LootKind,
    Phase,
    PlayedCard,
    Spot,
)
from bglm.plugins.coltexpress.logic.rules import ColtRules

# 候補がこれを超えたら、観測の取りこぼしで追えないとみなす。実機の最多は 49 万(展開に約 50 秒。
# ローカル対局は自分の番で待つので、時間より追えることを優先する)
NODE_LIMIT = 600_000
SIGHT_REVEALS = 2  # 観測 1 回の間に、相手の裏のカードがめくれる枚数の上限


@dataclass(frozen=True)
class PlayerSight:
    character: str
    bullets: int | None
    purses: int | None
    gems: int | None


@dataclass(frozen=True)
class CarSight:
    position: int  # 画面の中で、左から何両ぶん右か
    index: int | None  # 最後尾が 0。決まらなければ None
    roof: tuple[str, ...]
    inside: tuple[str, ...] | None  # None は車内が読めない画面
    marshal: bool | None
    loot: tuple[int, int, bool] | None  # (宝石, 財布, 金庫)
    covered: bool = False  # 選択の印が重なる車両。隠れて見えない人がいてもよい
    roof_unseen: tuple[str, ...] = ()  # 屋根の姿勢の見本が無く、屋根にいても映ったと分からない人


@dataclass(frozen=True)
class Sight:
    players: tuple[PlayerSight, ...] = ()
    active: str | None = None  # 手番の丸のキャラクター
    card: tuple[Card, str | None] | None = None  # 解決中のカードと持ち主
    cars: tuple[CarSight, ...] = ()
    turn: int | None = None  # ターン表示が示す、解決中のカードのターン


@dataclass(frozen=True)
class Node:
    state: ColtState
    # 直前の 1 歩で解決が終わった (持ち主, カード)。画面には少し残る。相手がいないなどで
    # 選択を経ずに終わったカードも入れる
    resolved: tuple[tuple[int, Card], ...] = ()


def _finished(stack: tuple[PlayedCard, ...], after: ColtState) -> list[tuple[int, Card]]:
    """`stack` のうち、`after` までに場から取られた、中身の分かるカード。"""
    taken = stack[: len(stack) - len(after.stack)]
    return [(p.owner, p.card) for p in taken if p.card is not None]


def choose(rules: ColtRules, node: Node, move: ColtMove) -> Node:
    """実行フェイズの選択を 1 つ適用する。"""
    pending = node.state.pending
    assert pending is not None
    card = actions.STAGE_CARD[pending.stage]
    after = rules.apply(node.state, move)
    follow = after.pending
    same = follow is not None and follow.actor == pending.actor and follow.stage != pending.stage
    if same:
        return Node(after, node.resolved)
    return Node(after, ((pending.actor, card), *_finished(node.state.stack, after)))


def successors(rules: ColtRules, node: Node) -> list[tuple[Node, int]]:
    """相手が 1 つ進めた候補と、そのとき裏のカードがめくれた枚数。自分の選択の場面からは進めない。"""
    state = node.state
    if state.phase is not Phase.EXECUTION:
        return []
    if state.pending is not None:
        if state.pending.actor == state.me:
            return []
        return [(choose(rules, node, m), 0) for m in actions.options(state, state.pending)]
    if not state.stack or state.stack[0].card is not None:
        return []
    owner, rest = state.stack[0].owner, state.stack[1:]
    found = []
    for card in sorted(set(cards.unseen(state, owner)) - {Card.BULLET}, key=lambda c: c.value):
        shown = replace(state, stack=(replace(state.stack[0], card=card), *rest))
        after = rules.advance(shown)
        done = dict.fromkeys([(owner, card), *_finished(shown.stack, after)])
        found.append((Node(after, tuple(done)), 1))
    # 3 枚引いた番だった(出していない)場合
    after = rules.advance(replace(state, stack=rest))
    found.append((Node(after, tuple(_finished(rest, after)) or node.resolved), 1))
    return found


def unobserved_bullets_dropped(state: ColtState) -> ColtState:
    """相手の受けた弾の数と中立の弾を無視した盤面。候補を同じとみなす比較にだけ使う。

    撃たれた相手が違うだけの候補は、画面のどこにも差が出ない(弾のカードは相手が出せず、
    山札の枚数にしか効かない)。1 発ごとに候補が相手の人数ぶん増えるのを防ぐ。
    """
    players = tuple(
        p if i == state.me else replace(p, bullets_received=0) for i, p in enumerate(state.players)
    )
    return replace(state, players=players, neutral_bullets=0)


def reach(
    rules: ColtRules,
    nodes: Iterable[Node],
    reveals: int | None = None,
    awaiting: tuple[int, Card] | None = None,
    turn: int | None = None,
    bullets: dict[str, int] | None = None,
    board_only: bool = False,
) -> list[Node] | None:
    """`nodes` と、そこから相手が進めて届く候補。多すぎれば None。

    `awaiting` は、いま画面で選んでいる (持ち主, カード)。そのカードが場に残っていない候補は、
    進めても画面の場面にならないので、先へ展開しない。`turn` は画面のターン表示で、それより後の
    ターンのカードが次になった候補も同じ。`bullets` は画面の弾の残り。弾は減る一方なので、
    下回った候補は捨てる。

    `awaiting` があるときは自分が選ぶ場面で、盤面が同じ候補は 1 つにまとめる(直前に解決した
    カードは、画面との照合に使わない)。`board_only` も同じようにまとめる。配り直しへ進めるときは
    直前に解決したカードを使わず、区別すると件数が上限を超える。
    """

    def key(node: Node) -> object:
        state = unobserved_bullets_dropped(node.state)
        return (state, node.resolved) if awaiting is None and not board_only else state

    def spent(state: ColtState) -> bool:
        return bullets is not None and any(
            b.bullets_left < bullets.get(b.character.value, 0) for b in state.players
        )

    queue = [node for node in nodes if not spent(node.state)]
    seen: dict[object, int] = {key(node): 0 for node in queue}
    queue = list({key(node): node for node in queue}.values())
    for node in queue:  # 追加しながら先へ進む
        if awaiting is not None and not any(
            (p.owner, p.card) == awaiting and (turn is None or p.turn == turn)
            for p in node.state.stack
        ):
            continue
        # 選択の途中(pending)は、先頭のカードがすでに先のターンでも、解決中のカードは今のターンの
        # ものなので、止めない
        head = node.state.stack[0] if node.state.stack else None
        if turn is not None and node.state.pending is None and head and head.turn > turn:
            continue
        for after, shown in successors(rules, node):
            total = seen[key(node)] + shown
            if (
                key(after) in seen
                or (reveals is not None and total > reveals)
                or spent(after.state)
            ):
                continue
            seen[key(after)] = total
            queue.append(after)
            if len(queue) > NODE_LIMIT:
                return None
    return queue


def _same(seen: tuple[str, ...], have: set[str], covered: bool) -> bool:
    return set(seen) <= have if covered else set(seen) == have


def _car_matches(state: ColtState, index: int, car: CarSight, moving: bool = False) -> bool:
    """`moving` は、移動の演出の途中かもしれない画面。映っていない人と保安官は、根拠にしない。

    同じ段(車内か屋根)に誰かが映っていれば、その陰に別の人が完全に隠れることがある。
    誰も映っていない段には、隠れる場所が無い。
    """
    partial = car.covered or moving
    here = {(b.character.value, b.spot.roof) for b in state.players if b.spot.car == index}
    on_roof = {name for name, roof in here if roof and name not in car.roof_unseen}
    # 屋根の立ち絵は姿勢が多く、見本に無い姿勢だと見落とす(走る、殴る、銃を担ぐ、など)。
    # 映った人は屋根にいる証拠にするが、映らないことは、屋根にいない証拠にしない
    if not _same(car.roof, on_roof, True):
        return False
    inside = {name for name, roof in here if not roof}
    crowded = partial or bool(car.inside) or bool(car.marshal)  # 車内に隠れる場所がある
    if car.inside is not None and not _same(car.inside, inside, crowded):
        return False
    marshal = state.marshal == index
    if car.marshal is not None and car.marshal != marshal and (car.marshal or not crowded):
        return False
    if car.loot is None:
        return True
    kinds = [loot.kind for loot in state.loot_at(Spot(index))]
    have = (
        kinds.count(LootKind.JEWEL),
        kinds.count(LootKind.PURSE),
        int(LootKind.STRONGBOX in kinds),
    )
    # 床の物は、車内の人や選択の印に隠れて少なく読めることがある。そのときは下限として比べる
    hidden = car.covered or bool(car.inside) or bool(car.marshal)
    return all(h >= s if hidden else h == s for h, s in zip(have, car.loot, strict=True))


def cars_match(state: ColtState, seen: tuple[CarSight, ...], moving: bool = False) -> bool:
    """見えている車両の並びが、列車のどこかに当てはまる。番号が分かる車両があれば、位置は決まる。"""
    if not seen:
        return True
    bases = {c.index - c.position for c in seen if c.index is not None}
    if len(bases) > 1:
        return False
    return any(
        all(
            0 <= base + c.position < state.cars
            and _car_matches(state, base + c.position, c, moving)
            for c in seen
        )
        for base in (bases or range(-max(c.position for c in seen), state.cars))
    )


def bullets_of(players: tuple[PlayerSight, ...]) -> dict[str, int]:
    """読めた弾の残り(`reach` の `bullets`)。"""
    return {p.character: p.bullets for p in players if p.bullets is not None}


def players_match(state: ColtState, seen: tuple[PlayerSight, ...]) -> bool:
    by_name = {b.character.value: b for b in state.players}
    for player in seen:
        bandit = by_name.get(player.character)
        if bandit is None:
            return False
        kinds = [loot.kind for loot in bandit.loot]
        pairs = (
            (player.bullets, bandit.bullets_left),
            (player.purses, kinds.count(LootKind.PURSE)),
            (player.gems, kinds.count(LootKind.JEWEL)),
        )
        if any(value is not None and value != have for value, have in pairs):
            return False
    return True


def _shown_owners(node: Node) -> list[tuple[int, Card]]:
    """画面に出ていてよいカード(解決中か、解決が終わった直後)。"""
    shown = list(node.resolved)
    if node.state.pending is not None:
        pending = node.state.pending
        shown.append((pending.actor, actions.STAGE_CARD[pending.stage]))
    return shown


def matches(node: Node, sight: Sight, moving: bool = False) -> bool:
    """`moving` は `_car_matches` を参照。"""
    state = node.state
    if not players_match(state, sight.players) or not cars_match(state, sight.cars, moving):
        return False
    shown = _shown_owners(node)
    names = {state.players[owner].character.value for owner, _ in shown}
    executing = state.phase is Phase.EXECUTION
    # 自分の「3 枚引く」の番は、解決するカードが無いので、手番の丸だけが自分になる
    my_draw = sight.card is None and sight.active == state.players[state.me].character.value
    if (
        executing
        and sight.active is not None
        and shown
        and sight.active not in names
        and not my_draw
    ):
        return False
    if sight.card is not None:  # ラウンドを終えた候補でも、最後のカードは画面に残る
        card, owner = sight.card
        return any(
            c is card and (owner is None or state.players[i].character.value == owner)
            for i, c in shown
        )
    return True


def narrow(rules: ColtRules, nodes: list[Node], sight: Sight) -> list[Node] | None:
    """観測に合う候補。1 つも無ければ None(呼び出し側は、観測を使わない)。"""
    reached = reach(rules, nodes, SIGHT_REVEALS, turn=sight.turn, bullets=bullets_of(sight.players))
    if reached is None:
        return None
    # 相手の行動中の画面は、移動の途中の人がどの車両にも映らないことがある
    found = [node for node in reached if matches(node, sight, moving=True)]
    return found or None
