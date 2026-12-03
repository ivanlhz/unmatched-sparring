"""Event dispatch (docs/effects-dsl.md 2.10 and 4): hero ability triggers, ongoing triggers and `until` expiry.

`EffectState.emit` / `on_damage` land here, only when the game has heroes in `fx.dsl_heroes`. One event does, in order:
  1. bookkeeping the DSL reads (who attacked this turn, where fighters started the turn, actions taken);
  2. expiry: an ongoing card whose `until` matches goes to the discard pile (so Fight Or Flight is gone before the
     Wildfire discard of the same start of turn);
  3. triggers: for the player whose turn it is first, the hero's ability triggers, then the triggers of the ongoing card.
A trigger's decisions go to `fx.choosers` (default: both players' Controllers, i.e. the bots' policy); a run a chooser
pauses is parked in `fx.parked`."""
from __future__ import annotations

from functools import lru_cache

from . import inventions, narrate, table
from .choose import ControllerChooser
from ..i18n import t
from .model import EffectError, load_effects, walk_ops
from .ongoing import leave_play, spec_of
from .run import Ctx, EffectRun
from .select import _matches, condition, fighter_candidates

# Ability triggers the dispatcher leaves to the engine's callers, who decide when and on whom with the cards already
# chosen (Medusa's gaze: `Game.use_ability` from the AI, the session and the search). Skipped here so nothing fires
# twice; `run_trigger` runs them on request.
DRIVEN_BY_THE_ENGINE = frozenset({"medusa_gaze"})

_BOTS = ControllerChooser()

# Turn bookkeeping and the words of an effects file that read it: a hero whose data never names them does not get
# it recorded, so a game of such heroes saves exactly as it did before the interpreter.
TRACKS = {"attacked": ("attacked_this_turn", "combat_damage_dealt", "unless_attacked"),
          "turn_start_pos": ("moved_this_turn", "no_zone_with_turn_start", "washington:started_here"),
          "left_space": ("left_space_this_turn",),
          "taken": ("actions_taken_this_turn", "no_attack_as_first_action"),
          "maneuvers": ("maneuvers_this_turn",),
          "played": ("other_cards_played_this_turn",),
          "lost": ("combat_lost", "combats_lost_this_turn"),
          "won": ("combats_won_this_turn", "consider_won")}


def _strings(node):
    if isinstance(node, dict):
        for k, v in node.items():
            yield k
            yield from _strings(v)
    elif isinstance(node, (list, tuple)):
        for v in node:
            yield from _strings(v)
    elif isinstance(node, str):
        yield node


@lru_cache(maxsize=None)
def tracked(slugs: frozenset) -> frozenset:
    """Which of `TRACKS` the heroes in `slugs` need, read from their effects files."""
    words = set()
    for slug in slugs:
        fx = load_effects(slug)
        words |= set(_strings([fx.triggers, fx.passives, [(c.moments, c.ongoing) for c in fx.cards.values()]]))
    return frozenset(name for name, needles in TRACKS.items() if words & set(needles))


# Triggers of the bot's hero the chat says as well, because the table cannot show their result (Blackbeard's doubloons are not read from the tokens).
SAID_FOR_THE_BOT = frozenset({"doubloon_action", "doubloon_damage"})


def default_choosers(game) -> dict:
    return game.fx.choosers or {0: _BOTS, 1: _BOTS}


# ------------------------------------------------------------------ entry points

def dispatch(game, name: str, args: tuple) -> None:
    ev = _normalize(game, name, args)
    if ev is not None:
        _handle(game, ev)


def damage_dealt(game, fighter, n, source: str, by) -> None:
    """A fighter lost `n` hp. Combat damage is also `combat_damage_dealt` by whoever dealt it (the attacker when the
    engine did not say: Game.attack records it)."""
    _handle(game, {"name": "damage_taken", "fighter": fighter, "amount": n, "source": source})
    if source == "combat":
        if by is None and game.fx.attacked:
            by = game.fighters.get(game.fx.attacked[-1])
        if by is not None:
            _handle(game, {"name": "combat_damage_dealt", "by": by, "to": fighter, "amount": n})


def run_trigger(game, owner: int, trigger_id: str, choosers=None):
    """Runs one ability trigger of `owner`'s hero now (condition included). Returns the Await, if a chooser paused it."""
    trig = load_effects(game.players[owner].hero.slug).trigger(trigger_id)
    return _fire(game, owner, trig, {"name": trig["when"]["event"], "player": owner}, trig["id"], None, choosers)


# ------------------------------------------------------------------ normalizing what the engine emits

def _normalize(game, name: str, args: tuple) -> dict | None:
    if name in ("start_of_turn", "end_of_turn", "after_maneuver"):
        return {"name": name, "player": args[0]}
    if name == "attacked":
        return {"name": name, "attacker": args[0], "target": args[1], "card": args[2]}
    if name == "after_attack":
        return {"name": name, "attacker": args[0], "target": args[1]}
    if name == "after_scheme":
        return {"name": name, "player": args[0], "card": args[1]}
    if name == "card_discarded":
        return {"name": name, "player": args[0], "card": args[1], "zone": args[2] if len(args) > 2 else "hand",
                "cause": args[3] if len(args) > 3 else None, "acting": game.fx.acting}
    if name in ("card_played", "card_boosted"):
        return {"name": name, "player": args[0], "card": args[1]}
    if name == "fighter_defeated":
        return {"name": name, "fighter": args[0]}
    if name == "combat_lost":
        return {"name": name, "player": args[0], "fighter": args[1]}
    if name == "after_combat":
        return {"name": name, "player": args[0], "fighter": args[1], "card": args[2]}
    if name == "left_zone":
        return {"name": name, "fighter": args[0], "origin": args[1], "dest": args[0].pos}
    return None          # force_discard and the like: hooks for other phases, not DSL events


def _bookkeeping(game, ev: dict) -> None:
    fx = game.fx
    keep = tracked(frozenset(fx.dsl_heroes))
    if ev["name"] == "start_of_turn":
        fx.attacked.clear()
        fx.taken = 0
        fx.maneuvers = 0
        fx.played = [0, 0]
        fx.lost = [0, 0]
        fx.won = [0, 0]
        fx.paths.clear()                                 # John Henry's paths and his attack-only action are of the turn
        fx.attack_credit = 0
        fx.left_space.clear()
        fx.turn_start_pos = ({fid: f.pos for fid, f in game.fighters.items() if f.alive}
                             if "turn_start_pos" in keep else {})
    elif ev["name"] == "attacked" and "attacked" in keep:
        fx.attacked.append(ev["attacker"].fid)
    elif ev["name"] == "combat_lost":
        if "lost" in keep:
            fx.lost[ev["player"]] += 1
        if "won" in keep:
            fx.won[1 - ev["player"]] += 1


# ------------------------------------------------------------------ matching

def _handle(game, ev: dict) -> None:
    _bookkeeping(game, ev)
    order = (game.turn, 1 - game.turn)
    for player in order:
        spec = spec_of(game, player)
        if spec is not None and matches(game, player, spec["until"], ev) and _until_holds(game, player, spec):
            leave_play(game, player)
    todo = []
    for player in order:
        slug = game.players[player].hero.slug
        if slug not in game.fx.dsl_heroes:
            continue
        for trig in load_effects(slug).triggers:
            if trig["id"] not in DRIVEN_BY_THE_ENGINE and not table.start_of_turn_is_physical(game, player, trig):
                todo.append((player, trig, None))
        todo += [(player, trig, card_id) for trig, card_id in inventions.triggers(game, player)]
        spec = spec_of(game, player)
        if spec is not None:
            todo += [(player, trig, game.fx.ongoing_card_id(player)) for trig in spec.get("triggers", ())]
    for player, trig, card_id in todo:
        if matches(game, player, trig["when"], ev):
            _fire(game, player, trig, ev, trig["id"], card_id)


def _until_holds(game, player: int, spec: dict) -> bool:
    """The ONGOING's `until_condition` (Advisor to the king: "if you didn't attack"), tested when its `until` event happens."""
    cond = spec.get("until_condition")
    if cond is None:
        return True
    run = EffectRun([], Ctx(owner=player, this_fid=game.hero(player).fid))
    return condition(game, run, cond)


def attack_revealed(game, target) -> bool:
    """`target`'s hero has an ability that, attacked now, turns the attack card face up: an `attacked` trigger on
    the hero with a `reveal` of `attack_card` whose condition holds (UNCANNY INTUITION with an active token).
    Read from the trigger, never from a name; False for a hero outside the interpreter (no engine trigger)."""
    owner = target.owner
    if not game.fx.interprets(owner) or target is not game.hero(owner):
        return False
    try:
        triggers = load_effects(game.players[owner].hero.slug).triggers
    except EffectError:
        return False
    run = EffectRun([], Ctx(owner=owner, this_fid=target.fid))
    for t in triggers:
        when = t.get("when") or {}
        if when.get("event") != "attacked" or when.get("target", "hero") != "hero":
            continue
        if not any(o["op"] == "reveal" and o.get("cards") == "attack_card" for o in walk_ops(t.get("ops") or [])):
            continue
        cond = t.get("condition")
        if cond is None or condition(game, run, cond):
            return True
    return False


def _fighter_ok(game, owner: int, sel, fighter, defeated: bool = False) -> bool:
    if sel is None:
        return True
    sel = {"role": sel} if isinstance(sel, str) else dict(sel)
    if defeated:
        sel.setdefault("state", "defeated")
    run = EffectRun([], Ctx(owner=owner, this_fid=game.hero(owner).fid))
    return fighter in fighter_candidates(game, run, sel)[0]


def _player_ok(want: str, player: int, owner: int) -> bool:
    return want == "any" or (player == owner) == (want == "owner")


def matches(game, owner: int, when: dict, ev: dict) -> bool:
    """Does the event `ev` satisfy the Event `when` of something `owner` has (docs 2.10)?"""
    if when["event"] != ev["name"]:
        return False
    name = ev["name"]
    if name in ("start_of_turn", "after_maneuver", "after_scheme"):
        return _player_ok(when.get("player", "owner"), ev["player"], owner)
    if name == "end_of_turn":
        if when.get("unless_attacked") and game.fx.attacked:       # Might Of The Aen Elle: it only lapses at the end of a turn with no attack
            return False
        return _player_ok(when.get("player", "any"), ev["player"], owner)
    if name == "combat_lost":
        return _player_ok(when.get("player", "owner"), ev["player"], owner)
    if name == "after_combat":
        return _player_ok(when.get("player", "owner"), ev["player"], owner) \
            and _fighter_ok(game, owner, when.get("fighter"), ev["fighter"])
    if name == "attacked":
        return _fighter_ok(game, owner, when.get("target"), ev["target"])
    if name == "after_attack":
        return _fighter_ok(game, owner, when.get("fighter"), ev["attacker"])
    if name == "combat_damage_dealt":
        return _fighter_ok(game, owner, when.get("by"), ev["by"])
    if name == "damage_taken":
        kind = when.get("damage", "any")
        is_combat = ev["source"] == "combat"
        if kind == "combat" and not is_combat or kind == "effect" and (is_combat or ev["source"] == "exhaustion"):
            return False
        return ev["amount"] >= when.get("min", 1) and _fighter_ok(game, owner, when.get("target"), ev["fighter"])
    if name in ("card_discarded", "card_played", "card_boosted"):
        if not _player_ok(when.get("player", "owner"), ev["player"], owner):
            return False
        if "from" in when and ev.get("zone") not in when["from"]:
            return False
        if when.get("by") == "opponent" and ev.get("acting") != 1 - ev["player"]:    # the rival's effect made them discard it
            return False
        if when.get("cause_not") is not None and ev.get("cause") == when["cause_not"]:
            return False
        return _matches(ev["card"], when.get("filter") or {})
    if name == "fighter_defeated":
        return _fighter_ok(game, owner, when.get("fighter"), ev["fighter"], defeated=True)
    if name == "left_zone":
        return _fighter_ok(game, owner, when.get("fighter"), ev["fighter"]) and left_zone_of(game, game.hero(owner), ev)
    return False


def left_zone_of(game, anchor, ev: dict) -> bool:
    """The moved fighter stood in a zone of `anchor`'s space before the move and shares none with it now (`left_zone`)."""
    where, board = anchor.pos, game.board
    return (anchor.alive and where is not None and ev["fighter"] is not anchor
            and board.share_zone(ev["origin"], where) and not board.share_zone(ev["dest"], where))


def departure_damage(game, fighter, dest: int) -> int:
    """The damage the rival hero's ability (`left_zone` triggers whose ops `damage`) would deal `fighter` if it went to `dest`
    now: what the bot counts as the price of leaving a zone (Tomoe Gozen's ATTACK OF OPPORTUNITY). 0 for anything else."""
    rival = 1 - fighter.owner
    slug = game.players[rival].hero.slug
    if slug not in game.fx.dsl_heroes or fighter.pos is None:
        return 0
    ev = {"name": "left_zone", "fighter": fighter, "origin": fighter.pos, "dest": dest}
    total = 0
    for trig in load_effects(slug).triggers:
        if trig["when"]["event"] == "left_zone" and matches(game, rival, trig["when"], ev):
            total += sum(o["amount"] for o in walk_ops(trig["ops"]) if o["op"] == "damage" and isinstance(o.get("amount"), int))
    return total


# ------------------------------------------------------------------ running a trigger

def _fire(game, owner: int, trig: dict, ev: dict, label: str, card_id: int | None, choosers=None):
    ctx = Ctx(owner=owner, this_fid=game.hero(owner).fid, card_id=card_id, moment=trig["when"]["event"])
    run = EffectRun(trig["ops"], ctx, label=label)
    _bind_event(run, ev)
    if ev["name"] == "end_of_turn":
        run.flags["attacked"] = list(game.fx.attacked)       # the next turn begins while a choice of this run waits (FATEFUL BARGAINS)
    if "condition" in trig and not condition(game, run, trig["condition"]):
        return None
    before = narrate.snapshot(game) if table.physical(game, owner) or trig["id"] in SAID_FOR_THE_BOT else None     # the human is told what it did
    pending = run.run(game, choosers or default_choosers(game))
    if pending is not None:
        if before is not None:
            run.flags["said_before"] = before                # the line is written when the human's choice is answered
        game.fx.parked.append(run)
    elif before is not None:
        _say(game, run, before)
    return pending


def run_boost(game, player: int, card, choosers=None):
    """`card` was spent as a BOOST outside a combat (a Maneuver): its `boost` moment runs now as an effect of `player`
    (a combat boost runs inside the flow: `ops_combat.run_boost_moment`). Like a trigger, a run a chooser pauses is
    parked and a human's run is narrated. Returns the Await, if any."""
    slug = game.players[player].hero.slug
    if slug not in game.fx.dsl_heroes:
        return None
    ops = load_effects(slug).moment_ops(card.title, "boost")
    if not ops:
        return None
    run = EffectRun(ops, Ctx(owner=player, this_fid=game.hero(player).fid, card_id=card.card_id, moment="boost"), label="boost")
    before = narrate.snapshot(game) if table.physical(game, player) else None
    pending = run.run(game, choosers or default_choosers(game))
    if pending is not None:
        if before is not None:
            run.flags["said_before"] = before
        game.fx.parked.append(run)
    elif before is not None:
        _say(game, run, before)
    return pending


def _say(game, run: EffectRun, before: dict) -> None:
    card_id = run.ctx.card_id
    title = None if card_id is not None else (t(f"trigger.title.{run.label}") if t(f"trigger.title.{run.label}") != f"trigger.title.{run.label}"
                                               else run.label.replace("_", " ").upper())      # an ability the card does not name: said plainly if the strings have its title
    line = narrate.describe(game, before, run, title=title)
    if not line.endswith(": " + narrate.NOTHING):
        game.fx.said.append(("card" if card_id is not None else "ability", line))


def say_parked(game, run: EffectRun) -> bool:
    """A trigger the human's choice had parked is done: the line `_fire` owed for it. True if it owed one."""
    before = run.flags.pop("said_before", None)
    if before is not None:
        _say(game, run, before)
    return before is not None


def _bind_event(run: EffectRun, ev: dict) -> None:
    """The event's variables (docs 2.10): $attacker, $target, $by, $to, $fighter, $card, $amount."""
    ctx = run.ctx
    for key in ("attacker", "target", "by", "to", "fighter"):
        if key in ev:
            run.bind("fighters", key, [ev[key].fid])
    if "card" in ev:
        run.bind("cards", "card", [ev["card"].card_id])
    if "amount" in ev:
        run.bind("num", "amount", ev["amount"])
    if ev["name"] == "attacked":
        ctx.attacker_fid, ctx.defender_fid = ev["attacker"].fid, ev["target"].fid
        ctx.attack_card_id = ev["card"].card_id
