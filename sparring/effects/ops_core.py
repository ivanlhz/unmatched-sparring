"""The op registry and the core ops (docs/effects-dsl.md section 3).

An op handler is `fn(run, game, op) -> pushes | None`. It must ask EVERY decision (`run.ask`, selectors) before
the first mutation: a chooser may pause the run and the handler is then executed again from the top. Control ops
(`if`, `optional`, `for_each`, `choose_effect`) mutate nothing; they return the sub-lists to run next as
`(subpath, loop)` pairs, where subpath is relative to the op (e.g. `("then",)`).

Ops the DSL defines but later phases implement are registered as stubs that raise NotImplementedError naming the
phase ("cancel_effects: C2"), so data using them loads and fails loudly only when such an op actually runs."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Callable

from . import table
from .. import enraged, tracks
from ..i18n import t
from ..spaces import zone_text
from .model import EffectError, load_effects
from .select import (_ref_fighter, _role_fighters, Picked, amount, combat_value, condition, fighter_candidates, find_card, locate, pick_fighters, player_of,
                     players_of, card_candidates, card_ref, select_cards, space_options)

OPS: dict[str, Callable] = {}
PLUGINS: dict[str, Callable] = {}
PLUGIN_TESTS: dict[str, Callable] = {}

PENDING_PHASES: dict[str, str] = {}


def op(name: str):
    def deco(fn):
        OPS[name] = fn
        return fn
    return deco


def plugin(plugin_id: str):
    """Registers the handler of `{"op": "plugin", "id": plugin_id}`."""
    def deco(fn):
        PLUGINS[plugin_id] = fn
        return fn
    return deco


def plugin_condition(plugin_id: str):
    """Registers the evaluator of `{"test": "plugin", "id": plugin_id, "key": ...}`: fn(game, run, key) -> bool."""
    def deco(fn):
        PLUGIN_TESTS[plugin_id] = fn
        return fn
    return deco


def plugin_test(game, run, cond: dict) -> bool:
    try:
        return PLUGIN_TESTS[cond["id"]](game, run, cond["key"])
    except KeyError:
        raise NotImplementedError(f"plugin condition {cond['id']}: not registered") from None


def _pending(name: str, phase: str):
    def stub(run, game, spec):
        raise NotImplementedError(f"{name}: {phase}")
    OPS[name] = stub


for _name, _phase in PENDING_PHASES.items():
    _pending(_name, _phase)


def check_op(spec: dict) -> None:
    if spec.get("op") not in OPS:
        raise EffectError(f"unknown op {spec.get('op')!r}")


def _chooser(game, run, spec: dict) -> int:
    return player_of(game, run, spec.get("chooser", "owner"))


@contextmanager
def _trial():
    """Temporarily applies (fighter, attrs) while planning so later choices see earlier ones; always restored."""
    saved = []
    try:
        yield lambda f, **attrs: (saved.append((f, {k: getattr(f, k) for k in attrs})),
                                  [setattr(f, k, v) for k, v in attrs.items()])
    finally:
        for f, before in reversed(saved):
            for k, v in before.items():
                setattr(f, k, v)


# ---------------------------------------------------------------- fighter state

@op("damage")
def _damage(run, game, spec):
    n = amount(game, run, spec["amount"])
    targets = pick_fighters(game, run, spec["target"], _chooser(game, run, spec), op="damage", amount=n)
    hit = [f.fid for f in targets if game.damage(f, n, "effect") > 0]
    if "as" in spec:
        run.bind("fighters", spec["as"], hit)


@op("defeat")
def _defeat(run, game, spec):
    """"Defeat a Red Rider" (Icy Guile's price, Foul Purpose's): the fighter falls outright, with no damage to stop or change. If that
    leaves the owner's hero enraged in the middle of a combat, the bonus of the ability reaches the card already in play."""
    targets = pick_fighters(game, run, spec["target"], _chooser(game, run, spec), op="defeat")
    owner = run.ctx.owner
    was = enraged.is_enraged(game, owner)
    for f in targets:
        game.defeat(f)
    if not was and enraged.is_enraged(game, owner):
        enraged.reach_combat(run, game, owner)


@op("heal")
def _heal(run, game, spec):
    n = amount(game, run, spec["amount"])
    targets = pick_fighters(game, run, spec["target"], _chooser(game, run, spec), op="heal", amount=n)
    for f in targets:
        game.heal(f, n)


@op("set_hp")
def _set_hp(run, game, spec):
    n = amount(game, run, spec["amount"])
    targets = pick_fighters(game, run, spec["target"], _chooser(game, run, spec), op="set_hp", amount=n)
    for f in targets:
        if n >= f.hp:
            f.hp = min(f.max_hp, n)
        else:
            game.damage(f, f.hp - n, "set_hp")


# ---------------------------------------------------------------- cards

@op("draw")
def _draw(run, game, spec):
    chooser = _chooser(game, run, spec)
    top = amount(game, run, spec["amount"])
    plan = []
    for player in players_of(game, run, spec["player"]):
        n = top
        if spec.get("up_to"):
            n = run.ask(game, "amount", chooser, list(range(top + 1)), 1, 1, "draw how many")[0]
        plan.append((player, n))
    drawn = [c.card_id for player, n in plan for c in game.draw(player, n)]
    if "as" in spec:
        run.bind("cards", spec["as"], drawn)


def _cards_of(game, run, cards, purpose: str, prompt: str | None = None, in_combat: bool = False,
              **extra) -> list[Picked]:
    """`in_combat`: a card ref may also name a card being played in this combat (zone "combat", held by the flow)."""
    if isinstance(cards, str):
        found = []
        flow = getattr(run, "flow", None) if in_combat else None
        for c in card_ref(game, run, cards):
            where = locate(game, c)
            if where is not None:
                found.append(Picked(where[0], where[1], c))
            elif flow is not None and any(card is c for _, card in flow.played):
                found.append(Picked(next(o for o, card in flow.played if card is c), "combat", c))
        return found
    return select_cards(game, run, cards, purpose, prompt, **extra)


def _card_title(game, run) -> str:
    card = find_card(game, run.ctx.card_id, run.ctx.owner) if run.ctx.card_id is not None else None
    return card.title if card else t("fx.cause_default")


def _random_positions_text(game, run, player: int, n: int, title: str) -> str:
    """A random discard from the table player's hand: the engine draws the POSITIONS with the game rng (it only knows
    how many cards they hold, never which) and the human discards those, counted from the left (Ivan, 29/10). The
    draw is memoized in the run so a rerun after a pause names the same positions."""
    size = len(game.players[player].hand) - table.discards_owed(game, player)      # the cards they still hold once what they already owe is on the pile (as `force_discard` counts)
    key = f"random_positions:{run.frames[-1].path}:{run.frames[-1].idx}"
    picked = run.flags.get(key)
    if picked is None:
        picked = sorted(game.rng.sample(range(1, size + 1), min(n, size))) if size > 0 else []
        run.flags[key] = picked
        if picked and size > 1:
            game.fx.random_notice = (picked, size)      # the session shouts it once, where it shows the request
    if not picked:
        return title
    if size == 1:
        return t("ops.random_positions_only", title=title)
    which = t("ops.random_one" if len(picked) == 1 else "ops.random_many") + t("common.and").join(str(p) for p in picked)
    return t("ops.random_positions", title=title, which=which, size=size)


def random_discard_alert(picked: list[int], size: int) -> str:
    """The loud line for a random discard of the human's hand: capitals, one chat line (<= 64 characters)."""
    positions = t("common.and").join(str(p) for p in picked)
    line = t("ops.random_alert_one" if len(picked) == 1 else "ops.random_alert_many", which=positions, size=size).upper()
    return line if len(line) <= 64 else t("ops.random_alert_short", which=positions, size=size).upper()


def _discard_taken_bottom(run, game, spec) -> None:
    """The table player's WILDFIRE: the bot already took the bottom card of their real deck and laid it face up on their pile
    (`Session._wildfire_take`); the engine's copy of that deck is placeholders, so it gives up that very card."""
    player = run.ctx.owner
    card_id = game.fx.wildfire_card
    card = next(c for c in game.players[player].full_set if c.card_id == card_id)
    table.take_from_deck(game, player, card)
    game.players[player].discard.append(card)
    run.flags.setdefault("deck_discards", []).append(card_id)         # the narration: not a hand discard
    game.fx.deck_discarded.add(card_id)
    game.fx.emit("card_discarded", player, card, "deck")
    if "as" in spec:
        run.bind("cards", spec["as"], [card_id], [player])


@op("discard")
def _discard(run, game, spec):
    sel = spec["cards"]
    if run.label == table.WILDFIRE_START and game.fx.wildfire_card is not None:
        return _discard_taken_bottom(run, game, spec)
    if table.hand_pick_is_physical(game, run, sel):
        # the human discards from their own hand at their own choice, at random or all of it: the engine never picks
        # those cards for them (its copy of the hand is placeholders), the table does (`Game.force_discard` -> the
        # human's controller owes the discard, settled at "End action")
        player = player_of(game, run, sel["player"])
        frame = run.frames[-1]
        voluntary = (bool(frame.path) and frame.path[-1] == "cost") or bool(spec.get("voluntary"))      # a price the human chose to pay (a plugin's `voluntary`: Washington's ruse)
        n = len(card_candidates(game, run, sel)) if sel.get("pick") == "all" else int(amount(game, run, sel.get("amount", 1)))
        reason = _card_title(game, run)
        if sel.get("pick") == "random":
            reason = _random_positions_text(game, run, player, n, reason)
        game.fx.whole_hand = sel.get("pick") == "all"      # the table translator may move a whole hand itself
        try:
            chosen = game.force_discard(player, n, reason, player if voluntary else run.ctx.owner)
        finally:
            game.fx.whole_hand = False
            game.fx.random_notice = None      # a request the table never showed (nothing owed, a veto) leaves no notice behind
        run.flags["physical_discard"] = True
        if "as" in spec:
            run.bind("cards", spec["as"], [c.card_id for c in chosen])
        return
    items = _cards_of(game, run, sel, "discard", _card_title(game, run))     # the reason a bot's choose_discard sees
    for player, zone, card in items:
        if zone == "hand":
            game.discard_card(player, card)
        elif zone == "deck":
            game.players[player].deck.remove(card)
            game.players[1 - player].known.drop_top(card.card_id)
            game.players[player].discard.append(card)
            run.flags.setdefault("deck_discards", []).append(card.card_id)     # the narration: not a hand discard
            if table.physical(game, player):          # ids repeat across heroes sharing a sheet: only the table player's own are tracked
                game.fx.deck_discarded.add(card.card_id)
            game.fx.emit("card_discarded", player, card, "deck")
        elif zone == "in_play":
            game.fx.take_ongoing(player)
            if card not in game.players[player].discard:
                game.players[player].discard.append(card)
            table.intent(game, op="discard", zone="in_play", player=player, card=card.card_id)
    if "as" in spec:
        run.bind("cards", spec["as"], [c.card_id for _, _, c in items], [p for p, _, _ in items])


@op("remove_from_game")
def _remove_from_game(run, game, spec):
    """Cards of a discard pile leave the game for good (`PlayerState.removed`): public, and no effect brings them back."""
    sel = spec["cards"]
    if sel["zone"] != "discard":
        raise EffectError("remove_from_game: only cards of a discard pile can be removed")
    items = _cards_of(game, run, sel, "remove", _card_title(game, run))
    for player, _, card in items:
        game.remove_from_game(player, card)
    for player in sorted({p for p, _, _ in items}):
        table.intent(game, op="remove", player=player, cards=[c.card_id for p, _, c in items if p == player])
    if "as" in spec:
        run.bind("cards", spec["as"], [c.card_id for _, _, c in items])


@op("choose")
def _choose(run, game, spec):
    sel = spec["cards"]
    if table.hand_pick_is_physical(game, run, sel):      # the human keeps the cards in their hand: nothing is named
        run.bind("cards", spec["as"], [])
        table.note(run, op="choose", amount=int(amount(game, run, sel.get("amount", 1))))
        return
    items = select_cards(game, run, sel, "choose")
    run.bind("cards", spec["as"], [c.card_id for _, _, c in items], [p for p, _, _ in items])


@op("choose_effect")
def _choose_effect(run, game, spec):
    options, chooser = spec["options"], _chooser(game, run, spec)
    labels = [o["label"] for o in options]
    open_now = [k for k, o in enumerate(options) if "condition" not in o or condition(game, run, o["condition"])]     # an option may be closed (SHOWDOWN: once a turn each)
    left, picked = list(open_now), []
    for _ in range(int(amount(game, run, spec["amount"]))):
        if not left:
            break
        pool = left if spec.get("distinct") else list(open_now)
        extra = {"tag": spec["tag"]} if "tag" in spec else {}       # what the options are about, for the bot's judgement (Jill's gadgets)
        if "tag" in spec and run.ctx.attacker_fid:
            extra["attacker"] = run.ctx.attacker_fid                 # the fighter that attacked in the combat the choice belongs to (SHOWDOWN moves it)
        if "tag" in spec and getattr(run, "flow", None) is not None:
            extra["values"] = [combat_value(game, run, "this"), combat_value(game, run, "opponent_card")]      # the two totals so far (Broken Glass wants them to match)
        k = run.ask(game, "effect", chooser, pool, 1, 1, "choose an effect", labels=labels, **extra)[0]
        picked.append(k)
        if spec.get("distinct"):
            left.remove(k)
    return [(("options", k, "ops"), None) for k in sorted(picked)]     # resolved in printed order, not choice order


# ---------------------------------------------------------------- board

def _one_after_another(fighters) -> list:
    """Several fighters whose destinations are asked one by one go in fighter id order (sidekicks before the hero:
    the order Winged Frenzy and the maneuver have always used), each seeing where the previous ones ended."""
    return sorted(fighters, key=lambda f: f.fid)


@op("move")
def _move(run, game, spec):
    chooser = _chooser(game, run, spec)
    steps, up_to = int(amount(game, run, spec["amount"])), spec["up_to"]
    through = spec.get("through_enemies", False) or ("sidekicks" if spec.get("through_sidekicks") else False)     # False | True | "sidekicks"
    over = bool(spec.get("over_tracks"))        # "do not count spaces with track tokens" (Power Through); John Henry's own moves ignore them by his rule
    targets = pick_fighters(game, run, spec["target"], chooser, op="move", amount=steps, through=through)
    plan, by_hand = [], []
    with _trial() as set_attrs:
        for f in _one_after_another(targets):
            if not f.alive or f.pos is None or not game.fx.can_move(f):
                continue
            dests = sorted(game.legal_moves(f, steps, through, over))
            if not up_to:       # exactly N: with no space exactly N away the move is cancelled (Iván, 2026-11-07)
                free = tracks.free_spaces(game, f, over)
                dests = [d for d in dests if game.board.walk_cost(f.pos, d, free) == steps]
                if not dests:
                    table.note(run, op="move_none", fid=f.fid, amount=steps)
                    continue
            if table.piece_is_physical(game, chooser, f) and not spec.get("await_destination"):     # the human moves their own miniature by hand
                by_hand.append(f)
                continue
            got = run.ask(game, "space", chooser, dests, 0 if up_to else 1, 1, "move to",
                          fighter=f.fid, op="move", steps=steps, through=through, up_to=up_to, **({"over_tracks": True} if over else {}),
                          **({"purpose": spec["purpose"]} if "purpose" in spec else {}))
            if got:
                plan.append((f, got[0]))
                set_attrs(f, pos=got[0])
    passed = run.flags.setdefault("passed", {})
    for f, dest in plan:
        origin = f.pos
        passed[f.fid] = _passed_through(game, f, origin, dest, steps, through, tracks.free_spaces(game, f, over))
        game.move_fighter(f, dest, steps, through, over)
        if f.pos != origin:
            table.intent(game, op="move", fid=f.fid, owner=f.owner)
    for f in by_hand:
        passed[f.fid] = None                      # the human walks their own miniature: the engine never sees the path
        game.hand_moves[f.fid] = {"steps": steps, "up_to": up_to, "through": through, **({"tracks": True} if over else {})}      # the session checks where the table says it ended
        table.note(run, op="move", fid=f.fid, amount=steps, up_to=up_to, through=through, **({"tracks": True} if tracks.free_spaces(game, f, over) else {}))
    if "as" in spec:
        run.bind("fighters", spec["as"], [f.fid for f, _ in plan] + [f.fid for f in by_hand])


def _passed_through(game, mover, origin: int, dest: int, steps: int, through: bool | str, free=frozenset()) -> list[str]:
    """Fighters `mover` may have moved through on its way from `origin` to `dest`: those on some path of at most `steps`
    spaces (the board has no fixed path, the mover's owner chooses it). The fighters that oppose the mover count when it
    may cross them (`through_enemies`); its own side always does (a mover crosses its friends: Power Man hits them)."""
    if origin == dest:
        return []
    dist = (lambda a, b: 99 if (c := game.board.walk_cost(a, b, free)) is None else c) if free else game.board.distance     # a space entered for nothing (a track) is not counted
    rivals = game.own(1 - mover.owner) if through is True else [f for f in game.own(1 - mover.owner) if not f.hero] if through else []
    crossed = rivals + [f for f in game.own(mover.owner) if f is not mover]
    return [e.fid for e in crossed
            if e.pos not in (origin, dest) and dist(origin, e.pos) + dist(e.pos, dest) <= steps]


def _where_refs(game, run, where: dict) -> dict:
    """A SpaceSel with its fighter references resolved to fighter ids (JSON-safe): what the human is told when they
    place a piece by hand."""
    out = {}
    if where.get("any"):
        out["any"] = True
    if where.get("other"):
        out["other"] = True
    if "next_to_nearest_foe" in where:
        out["next_to_nearest_foe"] = True
    if where.get("track"):
        out["track"] = True
    for key in ("zone_of", "no_zone_of", "adjacent_to", "nearest_to"):
        if key in where:
            ref = _ref_fighter(game, run, where[key])
            if ref is not None:
                out[key] = ref.fid
    return out


def _note_where(game, run, where: dict) -> dict:
    """The SpaceSel for the chat line the human reads: the references resolved to who they are NOW (the owner's hero stays
    "hero"; any other fighter, `this` included, is named), so "this fighter's zone" of a sidekick is not "your hero's zone"."""
    out = dict(where)
    for key in ("zone_of", "no_zone_of", "adjacent_to", "nearest_to"):
        if key in where:
            ref = _ref_fighter(game, run, where[key])
            if ref is not None:
                out[key] = "hero" if ref is game.hero(run.ctx.owner) else ref.name
                if key == "zone_of" and ref.alive and ref.pos is not None:
                    # the zone as it is NOW: a bot effect of the same step may move that fighter before the human puts the piece down
                    # (Shield Formation, then Posthumous Power moved Yennenga, Ivan 2026-11-21)
                    out["zone_colors"] = zone_text(game, ref.pos)
    return out


def _plan_spots(game, run, fighters, where: dict, chooser: int, op_name: str, hp=None, await_dest: bool = False, **becomes) -> list[tuple]:
    """(fighter, spot, by_hand): `by_hand` marks the table player's own piece, which they place themselves; its spot
    is provisional (the first legal one) until the table sync reads where they put it."""
    plan = []
    with _trial() as set_attrs:
        for f in _one_after_another(fighters):
            options = space_options(game, run, where, mover=f)
            if not options:                              # no space to choose from: nothing happens
                continue
            by_hand = table.piece_is_physical(game, chooser, f) and not await_dest      # `await_dest`: the human's placement is asked and read from the table
            stays = [f.died_at] if f.hero and f.died_at in options else options[:1]     # a hero put back by hand: where his miniature already stands
            got = stays if by_hand else run.ask(game, "space", chooser, options, 1, 1, f"{op_name} to",
                                                      fighter=f.fid, op=op_name, where=_where_refs(game, run, where),
                                                      **(_near(game, run, where) if await_dest else {}), **({} if hp is None else {"hp": hp}))
            if got:
                plan.append((f, got[0], by_hand))
                set_attrs(f, pos=got[0], **becomes)
    return plan


def _near(game, run, where: dict) -> dict:
    """The combat's other fighter, for a placement on "any space" that counts next to it (Unyielding Hordes): the panel says so."""
    foes = _role_fighters(game, run, "opposing") if where.get("any") else []
    return {"near_opposing": foes[0].fid} if foes else {}


def _return_to_board(run, game, spec, op_name: str, targets, hp) -> None:
    chooser = _chooser(game, run, spec)
    for f, spot, by_hand in _plan_spots(game, run, targets, spec["where"], chooser, op_name, hp=hp,
                                        await_dest=bool(spec.get("await_destination")), alive=True):
        f.alive, f.pos, f.hp = True, spot, min(hp, f.max_hp)
        enraged.sync_move(game, f.owner)
        if by_hand:
            game.placing.add(f.fid)
            table.note(run, op=op_name, fid=f.fid, name=getattr(game, "nicknames", {}).get(f.fid), where=_note_where(game, run, spec["where"]), hp=f.hp)
        else:
            table.intent(game, op=op_name, fid=f.fid, owner=f.owner)


@op("place")
def _place(run, game, spec):
    chooser = _chooser(game, run, spec)
    targets = [f for f in pick_fighters(game, run, spec["target"], chooser, op="place")
               if f.alive and game.fx.can_move(f)]
    for f, spot, by_hand in _plan_spots(game, run, targets, spec["where"], chooser, "place", await_dest=bool(spec.get("await_destination"))):
        if by_hand:
            game.placing.add(f.fid)
            table.note(run, op="place", fid=f.fid, where=_note_where(game, run, spec["where"]))
        elif f.large:                          # a large fighter's tail goes next to its head (Game.place_fighter)
            game.place_fighter(f, spot)
            table.intent(game, op="place", fid=f.fid, owner=f.owner)
        elif spot != f.pos:
            origin, f.pos = f.pos, spot
            table.intent(game, op="place", fid=f.fid, owner=f.owner)
            game.departed(f, origin, moved=False)


@op("swap")
def _swap(run, game, spec):
    chooser = _chooser(game, run, spec)
    a = pick_fighters(game, run, spec["target"], chooser, op="swap")
    b = pick_fighters(game, run, spec["with"], chooser, op="swap")
    swapped = []
    if a and b and a[0] is not b[0] and a[0].alive and b[0].alive and game.fx.can_move(a[0]) and game.fx.can_move(b[0]):
        first, second = a[0], b[0]
        swapped = [first.fid, second.fid]
        origins = (first.pos, second.pos)                # always in the engine, even for the human's two miniatures: the bot swaps them on the table
        first.pos, second.pos = second.pos, first.pos
        for f in (first, second):
            table.intent(game, op="swap", fid=f.fid, owner=f.owner)
        for f, origin in zip((first, second), origins):
            game.departed(f, origin, moved=False)
    if "as" in spec:
        run.bind("fighters", spec["as"], swapped)


@op("revive")
def _revive(run, game, spec):
    chooser = _chooser(game, run, spec)
    # Filter before automatic singleton resolution and before requesting a choice.
    only_owner = chooser if run.revive_allies_only(chooser) else None
    if spec.get("interchangeable"):          # identical tokens: which one returns is no choice (the table adopts whichever the human lays)
        cands = sorted(fighter_candidates(game, run, spec["target"], only_owner=only_owner)[0], key=lambda f: f.fid)
        targets = [f for f in cands[:1] if not f.alive]
    else:
        targets = [f for f in pick_fighters(game, run, spec["target"], chooser, only_owner=only_owner) if not f.alive]
    if targets:
        _return_to_board(run, game, spec, "revive", targets, amount(game, run, spec["hp"]))


@op("summon")
def _summon(run, game, spec):
    reserve = sorted((f for f in game.own(run.ctx.owner, alive_only=False)
                      if f.name == spec["name"] and not f.alive and f.died_at is None), key=lambda f: f.fid)
    if not reserve:
        return
    hp = amount(game, run, spec["hp"]) if "hp" in spec else reserve[0].max_hp
    _return_to_board(run, game, spec, "summon", reserve[:1], hp)


# ---------------------------------------------------------------- counters and turn

@op("counter")
def _counter(run, game, spec):
    for player in players_of(game, run, spec.get("player", "owner")):
        rng = load_effects(game.players[player].hero.slug).counter_range(spec["name"])
        now = game.fx.counter_value(player, spec["name"], rng.start)
        value = spec["set"] if "set" in spec else now + spec["delta"]
        value = max(rng.min, min(rng.max, value))
        game.fx.set_counter(player, spec["name"], value)
        if value != now:
            table.intent(game, op="counter", player=player, name=spec["name"])


@op("gain_action")
def _gain_action(run, game, spec):
    n = int(amount(game, run, spec["amount"]))
    for player in players_of(game, run, spec.get("player", "owner")):
        if player == game.turn:
            before = game.actions_left
            game.grant_actions(n)
            if spec.get("only") == "attack":        # "a free action to attack": the extra action only an attack may spend (Hear That Cold Steel Ring)
                game.fx.attack_credit += game.actions_left - before
                game.attack_grants += 1


@op("spend_action")
def _spend_action(run, game, spec):
    """"Spend an additional action" (The Savage She-Hulk): the owner's turn loses that many actions, as an action taken would
    (`optional` checks the price first: with fewer left the option does not exist)."""
    for _ in range(int(amount(game, run, spec["amount"]))):
        game.use_action()


@op("notice")
def _notice(run, game, spec):
    """Says why a branch did nothing (Sly Monkey with no free space): `text` is the i18n key of the reason, which the card's line carries."""
    notices = run.flags.setdefault("notices", [])
    if spec["text"] not in notices:
        notices.append(spec["text"])


@op("end_turn")
def _end_turn(run, game, spec):
    run.flags["end_turn"] = game.turn      # the CURRENT turn ends, whoever owns the card (a defense can end the attacker's)
    game.actions_left = 0
    game.free_attacks.clear()              # the free actions to attack go with the rest


# ---------------------------------------------------------------- control

@op("if")
def _if(run, game, spec):
    branch = "then" if condition(game, run, spec["condition"]) else "else"
    return [((branch,), None)] if spec.get(branch) else []


def _counters_payable(game, run, cost: list[dict]) -> bool:
    """A cost of the owner's own ability counters (Blackbeard's Treasury) is payable only when no counter would end below its minimum, `set` and
    `delta` alike, op after op. Counters of the HeroDef (destiny) and of another player are not checked."""
    from .select import counter_value
    rng_of = load_effects(game.players[run.ctx.owner].hero.slug).counter_range
    held: dict[str, int] = {}
    for c in cost:
        if c["op"] != "counter" or c.get("player", "owner") != "owner" or c["name"] in game.players[run.ctx.owner].hero.counters:
            continue
        name = c["name"]
        now = held.get(name, counter_value(game, run.ctx.owner, name))
        held[name] = c["set"] if "set" in c else now + c["delta"]
        if held[name] < rng_of(name).min:
            return False
    return True


def _can_pay(game, run, cost: list[dict]) -> bool:
    """Conservative: a discard (or a card put back in the deck) cost needs enough cards (of the table player's hand, those not
    already owed to their discard pile: `table.discards_owed`), an action cost enough actions left on the owner's own turn; any
    other cost is assumed payable (a reveal needs a card to show); a counter cost needs the counter to hold that much (Blackbeard's ransom: the Treasury)."""
    if not _counters_payable(game, run, cost):
        return False
    for c in cost:
        if c["op"] == "spend_action" and (game.turn != run.ctx.owner or game.actions_left < int(amount(game, run, c["amount"]))):
            return False
        if c["op"] == "defeat" and not fighter_candidates(game, run, c["target"])[0]:
            return False                                         # nobody to give up (no Red Rider left)
        if c["op"] == "reveal" and isinstance(c["cards"], dict) and c["cards"]["zone"] == "hand":
            who = player_of(game, run, c["cards"]["player"])
            if not table.physical(game, who) and not card_candidates(game, run, c["cards"]):
                return False                                     # nothing to show (Intercept: no Sai in hand); the table player's real hand is theirs to tell
        if c["op"] in ("discard", "return_to_deck") and isinstance(c["cards"], dict):
            sel = c["cards"]
            need = 0 if sel.get("up_to") else min(int(amount(game, run, sel.get("amount", 1))), 1 << 30)
            owed = table.discards_owed(game, player_of(game, run, sel["player"])) if sel["zone"] == "hand" else 0
            if len(card_candidates(game, run, sel)) - owed < need:
                return False
    return True


def _cost_context(game, run, cost: list[dict], chooser: int) -> dict:
    """What a bot needs to judge an optional cost (`choose.worth_paying`): how many cards it discards and, inside a
    combat, the damage the decision swings (`at_stake`) and the hit points that damage must reach to kill (`hp`).
    For the defender that is the damage it takes as things stand and its own hit points; for the attacker, the
    damage the defense is blocking and what the target would still have left."""
    ctx = {}
    cards = sum(int(c["cards"].get("amount", 1)) for c in cost
                if c["op"] == "discard" and isinstance(c["cards"], dict) and isinstance(c["cards"].get("amount", 1), int))
    if cards:
        ctx["cost_cards"] = cards
    flow = getattr(run, "flow", None)
    if flow is None or flow.ctx is None:
        return ctx
    atk, dfn, dealt = flow.ctx.atk_value, flow.ctx.def_value, max(0, flow.ctx.atk_value - flow.ctx.def_value)
    if flow.tgt.owner == chooser:
        ctx["at_stake"], ctx["hp"] = dealt, flow.tgt.hp
    elif flow.att.owner == chooser:
        ctx["at_stake"], ctx["hp"] = min(atk, dfn), max(0, flow.tgt.hp - dealt)
    return ctx


def _is_card_attr(a) -> bool:
    """An Amount that reads an attribute of a card an earlier op bound (`{"attr": "boost", "of": "$memory"}`)."""
    return isinstance(a, dict) and "attr" in a and isinstance(a.get("of"), str) and a["of"].startswith("$") and "times" not in a


def _choice_context(game, run, spec: dict) -> dict:
    """What the two answers mean, for a panel that names them: `discards` (the cards the yes branch discards, when
    that is all it does: Remove A Painful Memory's "discard it") and `else_damage` (a plain damage in the else branch:
    "or take 2"). For a bot, what a card paid from the hand buys: `gains_action` (Hi-Yaaaaah!!) or `cancels` (Guaranteed
    Delivery: how many moments of the rival's card have effects to cancel)."""
    ctx = {}
    ops, other = spec.get("ops") or [], spec.get("else") or []
    ctx.update(plugins_blackbeard.choice_context(game, run, spec))        # Blackbeard's doubloons: a ransom the opponent may pay, his action, a Sea Dog repositioned
    if any(o["op"] == "plugin" and o["id"] in ("houdini:replace_combatant", "luke:replace_combatant", "washington:replace_combatant", "achilles:replace_combatant", "elektra:replace_combatant") for o in ops):      # Smoke And Mirrors: a bot weighs the swap
        ctx["replaces_combatant"] = {"this": run.ctx.this_fid, "role": run.ctx.played_as}
    if len(ops) == 1 and ops[0]["op"] == "return_to_deck" and isinstance(ops[0]["cards"], dict) \
            and ops[0]["cards"]["zone"] == "deck" and ops[0]["cards"].get("pick") == "top":
        owner = player_of(game, run, ops[0]["cards"]["player"])      # putting the top card at the bottom (The future of Ninjutsu)
        if not table.physical(game, owner):                          # the human's deck is virtual: nothing true to name
            ctx["bury"] = [c.card_id for c in game.players[owner].deck[:int(amount(game, run, ops[0]["cards"].get("amount", 1)))]]
    if any(o["op"] == "return_to_deck" for o in spec.get("cost") or []):
        if any(o["op"] == "gain_action" for o in ops):
            ctx["gains_action"] = True
        if any(o["op"] == "cancel_effects" for o in ops):
            ctx["cancels"] = _cancellable_moments(game, run)
    if len(ops) == 1 and ops[0]["op"] == "discard" and isinstance(ops[0]["cards"], str):
        ctx["discards"] = [c.card_id for c in card_ref(game, run, ops[0]["cards"])]
    if (len(ops) == 1 and ops[0]["op"] == "put_in_hand" and isinstance(ops[0]["cards"], dict)
            and ops[0]["cards"].get("zone") == "discard" and ops[0]["cards"].get("pick") == "last"):
        # the top card of a pile comes back (What Large Hands You Have): the question names it
        pile = game.players[player_of(game, run, ops[0]["cards"]["player"])].discard
        if pile:
            ctx["returns_top"] = pile[-1].card_id
    defeats = [o for o in spec.get("cost") or [] if o["op"] == "defeat"]
    if defeats:                                          # a fighter given up for the effect (Icy Guile, Foul Purpose): `EffectAI._fighter_pays`
        cands, _ = fighter_candidates(game, run, defeats[0]["target"])
        ctx["defeats"] = {"fighters": [f.fid for f in cands],
                          "returns": any(o["op"] == "put_in_hand" and o["cards"] == "this" for o in ops),
                          "ignores": any(o["op"] == "set_value" and o.get("ignore") for o in ops)}
    elif len(ops) == 1 and ops[0]["op"] == "put_in_hand" and ops[0]["cards"] == "this" and run.ctx.card_id is not None:
        ctx["returns_card"] = run.ctx.card_id           # the card played comes back to the hand for the cost (Five Against Thousands)
    pact = _pact_context(game, run, ops)
    if pact is not None:
        ctx["pact"] = pact
    if any(o["op"] == "spend_action" for o in spec.get("cost") or []):
        buys = _action_buys(game, run, ops)
        if buys is not None:
            ctx["action_buys"] = buys
    if any(o["op"] == "damage" for o in spec.get("cost") or []):
        buys = _damage_buys(game, run, spec.get("cost") or [], ops)
        if buys is not None:
            ctx["damage_buys"] = buys
    if not spec.get("cost") and ops and all(o["op"] == "draw" and o.get("player") == "owner"
                                            and (isinstance(o.get("amount"), int) or "hand_deficit" in (o.get("amount") or ())) for o in ops):
        ctx["draws"] = sum(amount(game, run, o["amount"]) for o in ops)         # a free draw; `draws_at`: the event of the trigger that offers it
        ctx["draws_at"] = run.ctx.moment
    if len(other) == 1 and other[0]["op"] == "damage" and (isinstance(other[0].get("amount"), int) or _is_card_attr(other[0].get("amount"))):
        ctx["else_damage"] = amount(game, run, other[0]["amount"])          # a fixed number, or the BOOST of the card an earlier op named (Stolen Memories)
        cands, _ = fighter_candidates(game, run, other[0]["target"])
        if len(cands) == 1:
            ctx["else_fighter"] = cands[0].fid       # who takes it: the answer's price in hit points
    return ctx


def _action_buys(game, run, ops: list[dict]) -> dict | None:
    """An action spent for a value in the running combat (The Savage She-Hulk: the printed value becomes 9): the value it adds to
    the card (`gain`), both totals as things stand (`mine`, `theirs`) and whether the owner attacks, for a bot to price."""
    flow = getattr(run, "flow", None)
    setter = next((o for o in ops if o["op"] == "set_value" and isinstance(o.get("amount"), int)), None)
    card = None if run.ctx.card_id is None else find_card(game, run.ctx.card_id, run.ctx.owner)
    if flow is None or flow.ctx is None or setter is None or card is None:
        return None
    attacking = flow.att.owner == run.ctx.owner
    mine, theirs = (flow.ctx.atk_value, flow.ctx.def_value) if attacking else (flow.ctx.def_value, flow.ctx.atk_value)
    return {"gain": setter["amount"] - (card.value or 0), "mine": mine, "theirs": theirs, "attacking": attacking,
            "target": (flow.tgt if attacking else flow.att).fid}


def _damage_buys(game, run, cost: list[dict], ops: list[dict]) -> dict | None:
    """Hit points of an own fighter paid for a value in the running combat (Achilles' The Day of Your Doom: 2 damage to Patroclus, the printed
    value becomes 5): the fighter and the damage, the points of blow the new value really adds against the other side's total as things stand
    (`gain`) and the fighter on the other side (`target`), for a bot to price."""
    flow = getattr(run, "flow", None)
    hurt = next((o for o in cost if o["op"] == "damage" and isinstance(o.get("amount"), int)), None)
    setter = next((o for o in ops if o["op"] == "set_value" and isinstance(o.get("amount"), int)), None)
    card = None if run.ctx.card_id is None else find_card(game, run.ctx.card_id, run.ctx.owner)
    if flow is None or flow.ctx is None or hurt is None or setter is None or card is None:
        return None
    cands, _ = fighter_candidates(game, run, hurt["target"])
    if len(cands) != 1 or cands[0].owner != run.ctx.owner:
        return None
    attacking = flow.att.owner == run.ctx.owner
    mine, theirs = (flow.ctx.atk_value, flow.ctx.def_value) if attacking else (flow.ctx.def_value, flow.ctx.atk_value)
    now, then = mine + setter["amount"] - (card.value or 0), mine
    gain = max(0, now - theirs) - max(0, then - theirs) if attacking else max(0, theirs - then) - max(0, theirs - now)
    return {"fighter": cands[0].fid, "damage": hurt["amount"], "gain": gain, "target": (flow.tgt if attacking else flow.att).fid}


def _pact_context(game, run, ops: list[dict]) -> dict | None:
    """An optional that costs the owner's own fighter hit points and sends a card to the bottom of the deck for a draw
    (DARK PACT): `fighter`, `damage`, the `card` that goes and the cards it `draws`. A bot weighs these with `EffectAI`."""
    hurt = next((o for o in ops if o["op"] == "damage" and isinstance(o.get("amount"), int)), None)
    back = next((o for o in ops if o["op"] == "return_to_deck" and isinstance(o["cards"], str)
                 and o.get("position") == "bottom"), None)
    if hurt is None or back is None:
        return None
    cands, _ = fighter_candidates(game, run, hurt["target"])
    if len(cands) != 1 or cands[0].owner != run.ctx.owner:
        return None
    cards = card_ref(game, run, back["cards"])
    draws = sum(int(o["amount"]) for o in ops if o["op"] == "draw" and isinstance(o.get("amount"), int))
    return {"fighter": cands[0].fid, "damage": hurt["amount"], "card": cards[0].card_id if cards else None, "draws": draws}


def _cancellable_moments(game, run) -> int:
    """Moments (immediately, during, after) of the rival's card that have effects a `cancel_effects` would erase."""
    from .modifiers import card_effects, is_uncancelable
    cards = card_ref(game, run, "opponent_card")
    fx = card_effects(cards[0]) if cards else None
    flow = getattr(run, "flow", None)
    rival = game.hero(1 - run.ctx.owner) if flow is None else (flow.tgt if run.ctx.played_as == "attack" else flow.att)
    if fx is None or is_uncancelable(cards[0], game, rival):
        return 0
    return sum(1 for m in ("immediately", "during", "after") if fx.moments.get(m))


@op("optional")
def _optional(run, game, spec):
    cost = spec.get("cost") or []
    chooser = _chooser(game, run, spec)
    ctx = _cost_context(game, run, cost, chooser)
    can_pay = _can_pay(game, run, cost)
    meaning = _choice_context(game, run, spec)
    yes = can_pay and run.ask(game, "optional", chooser, [True, False], 1, 1, "do it?", **ctx, **meaning)[0]
    if cost and chooser != run.ctx.owner and chooser == game.bot_player and not all(o["op"] == "counter" for o in cost):      # a price in counters (a ransom) is told by the counters, not as cards
        run.flags["bot_priced"] = {"paid": bool(yes), "can_pay": can_pay, "cards": ctx.get("cost_cards", 0),
                                   "stake": ctx.get("at_stake", 0), "hp": ctx.get("hp"),
                                   # Incinerate's price ignores the card's value; Shield Formation's stops its effect (an Archer's return)
                                   "ignores": any(o.get("op") == "set_value" and o.get("ignore") for o in spec.get("ops") or [])}
    if yes and "ransom" in meaning:         # a coin from the Treasury: the line it cancels is said
        plugins_blackbeard.note_ransom(game, run, chooser, meaning["ransom"], meaning["effect"])
    if yes:
        return ([(("cost",), None)] if cost else []) + [(("ops",), None)]
    return [(("else",), None)] if spec.get("else") else []


@op("for_each")
def _for_each(run, game, spec):
    over = spec["over"]
    if "players" in over:
        kind, items = "players", players_of(game, run, over["players"])
    else:
        kind = "fighters"
        sel, chooser = over["fighters"], player_of(game, run, spec.get("chooser", "owner"))
        if isinstance(sel, dict) and sel.get("pick") == "all":
            cands, _ = fighter_candidates(game, run, sel)
            items = run.ask(game, "order", chooser, [f.fid for f in cands], len(cands), len(cands), "order", ordered=True)
        else:       # `pick: one` (the default): the chooser names ONE fighter and the ops run for it (Coordinated Attack Pattern: "choose one of your Raptors")
            items = [f.fid for f in pick_fighters(game, run, sel, chooser, "choose a fighter", op="for_each")]
    return [(("ops",), {"var": spec["as"], "kind": kind, "items": list(items), "pos": 0})]


@op("plugin")
def _plugin(run, game, spec):
    try:
        handler = PLUGINS[spec["id"]]
    except KeyError:
        raise NotImplementedError(f"plugin {spec['id']}: not registered") from None
    return handler(run, game, spec)


from . import ops_combat  # noqa: E402,F401  (registers the combat ops over the registry above)
from . import ops_info  # noqa: E402,F401  (registers look_hand, reveal, look_deck, search_deck, return_to_deck, put_in_hand)
from . import plugins_raphael  # noqa: E402,F401  (registers raphael:unbridled_rage)
from . import plugins_strange  # noqa: E402,F401  (registers strange:blind_boost, strange:mists_of_munnopor, strange:reveal_to_top)
from . import plugins_houdini  # noqa: E402,F401  (registers houdini:replace_combatant, houdini:return_boosted)
from . import plugins_daredevil  # noqa: E402,F401  (registers daredevil:take_a_knee)
from . import plugins_donatello  # noqa: E402,F401  (registers donatello:future_of_ninjutsu)
from . import plugins_luke  # noqa: E402,F401  (registers luke:replace_combatant)
from . import plugins_jill  # noqa: E402,F401  (registers jill:hypnoray, jill:reveal_tops, jill:insightful_deduction)
from . import plugins_shehulk  # noqa: E402,F401  (registers shehulk:throw, shehulk:mill)
from . import plugins_ciri  # noqa: E402,F401  (registers ciri:channel_the_source)
from . import plugins_eredin  # noqa: E402,F401  (registers eredin:replace_combatant and the test eredin:opponent_card)
from . import plugins_chupacabra  # noqa: E402,F401  (registers chupacabra:ambush, chupacabra:tooth_and_tail)
from . import plugins_yennefer  # noqa: E402,F401  (registers yennefer:/triss: mill and lodge)
from . import plugins_rosie  # noqa: E402,F401  (registers rosie:deactivate, rosie:attack_bonus, the test rosie:upgrade and rosie:loose_lips)
from . import plugins_wyatt  # noqa: E402,F401  (registers wyatt:free_attack, you_die_first, swear_me_in, bring_to_justice)
from . import plugins_philippa  # noqa: E402,F401  (registers philippa: owlform, chain_lightning, blinding_dust, do_my_bidding, spymaster_ruse)
from . import plugins_john  # noqa: E402,F401  (registers john:summon_track and the test john:paths)
from . import plugins_washington  # noqa: E402,F401  (registers washington:use_ruse, washington:offer_removal and washington:replace_combatant)
from . import plugins_raptors  # noqa: E402,F401  (registers blue:ambush)
from . import plugins_robin  # noqa: E402,F401  (registers robin:ambush)
from . import plugins_tesla  # noqa: E402,F401  (registers tesla:reveal_top, tesla:mill)
from . import plugins_achilles  # noqa: E402,F401  (registers achilles:replace_combatant)
from . import plugins_mary  # noqa: E402,F401  (registers mary:out_of_the_mirror)
from . import plugins_elektra  # noqa: E402,F401  (registers elektra:flip, elektra:replace_combatant)
from . import plugins_leshen  # noqa: E402,F401  (registers leshen:mill, leshen:vanish, leshen:return)
from . import plugins_moonknight  # noqa: E402,F401  (registers moonknight:next_identity, past_and_present, insanity, part_i_like)
from . import plugins_pandora  # noqa: E402,F401  (registers pandora:reveal, pandora:look, pandora:close, pandora:shuffle, pandora:fates)
from . import plugins_blackbeard  # noqa: E402,F401  (registers blackbeard:random_discard, blackbeard:queens_revenge)
from . import plugins_little_red  # noqa: E402,F401  (registers the test red:basket and red:stones)
from . import plugins_sherlock  # noqa: E402,F401  (registers holmes:elementary, holmes:deduce_strategy, holmes:confirm_suspicion)
from . import plugins_loki  # noqa: E402,F401  (registers loki:swap_values, loki:laevateinn, loki:looking_for_trouble, loki:return_trick)
from . import plugins_shredder  # noqa: E402,F401  (registers the shredder:* plugins: Foot soldiers and the cards that count them)
