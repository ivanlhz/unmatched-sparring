"""Shredder's plugins (docs/heroes/shredder.md): the Foot soldiers and the cards that count them.

  shredder:deploy       "Deploy N Foot soldiers" `where: adjacent` (MASTER OF THE CLAN: a path next to a friendly fighter) or `anywhere` (Gruff Escort).
                        The bot's engine chooses the paths (`ai_shredder`) and the session lays the tokens (intent `foot`); the human lays theirs by hand.
  shredder:swarm        Swarming Strike: +1 to the card's value for each Foot soldier adjacent to the fighter that plays it.
  shredder:obedient     Obedient Subjects: 1 action for each Foot soldier adjacent to Shredder.
  shredder:master       Master of the Foot: 1 damage to each opposing fighter adjacent to a Foot soldier.
  shredder:think_hard   Think Hard: draw 1 card for each Foot soldier adjacent to the opposing fighter.
  shredder:masterful    Masterful Defense: Shredder recovers 1 health for each adjacent Foot soldier.
  shredder:plan         All According to Plan (`key`: arm | scheme | due): "At the end of this turn, if they didn't play a scheme, they discard 2 cards".
  test shredder:foot    `opposing_two` (the opposing fighter is adjacent to 2 or more soldiers), `ten` (10 or more are deployed).
"""
from __future__ import annotations

from .. import foot
from ..ai_shredder import pick_foot_edges
from . import table
from .model import EffectError
from .ops_core import OPS, plugin, plugin_condition

GANG_UP_SOLDIERS = 2
PERPLEXING_DEPLOYED = 10
PLAN_DISCARDS = 2


def _this(game, run):
    return game.fighters[run.ctx.this_fid]


def _opposing(game, run):
    ctx = run.ctx
    if ctx.attacker_fid is None or ctx.this_fid is None:
        return None
    other = ctx.defender_fid if ctx.this_fid == ctx.attacker_fid else ctx.attacker_fid
    return game.fighters[other] if other else None


def _shredder_hero(game, owner: int):
    hero = game.hero(owner)
    return hero if hero.alive and hero.pos is not None else None


@plugin("shredder:deploy")
def _deploy(run, game, spec):
    args = spec.get("args") or {}
    owner, n, where = run.ctx.owner, int(args.get("amount", 1)), args.get("where", "adjacent")
    if where not in ("adjacent", "anywhere"):
        raise EffectError(f"shredder:deploy: unknown where {where!r}")
    if table.physical(game, owner):          # the human takes the tokens out of the stack and lays them on paths: the table is read afterwards
        if foot.left(game, owner) > 0:
            table.note(run, op="foot", n=min(n, foot.left(game, owner)), where=where)
        return
    for _ in range(n):
        options = foot.next_to_friend(game, owner) if where == "adjacent" else foot.free_paths(game)
        if not options or foot.left(game, owner) <= 0:
            return
        edge = pick_foot_edges(game, owner, options, 1)[0]
        if foot.add(game, owner, edge):
            table.intent(game, op="foot", owner=owner, edge=list(edge))


@plugin("shredder:swarm")
def _swarm(run, game, spec):
    n = foot.count_adjacent(game, _this(game, run), run.ctx.owner)
    if n:
        OPS["modify_value"](run, game, {"op": "modify_value", "card": "this", "amount": n})


@plugin("shredder:obedient")
def _obedient(run, game, spec):
    hero = _shredder_hero(game, run.ctx.owner)
    n = foot.count_adjacent(game, hero, run.ctx.owner) if hero else 0
    if n:
        OPS["gain_action"](run, game, {"op": "gain_action", "amount": n})


@plugin("shredder:master")
def _master(run, game, spec):
    for f in sorted(foot.hurt_by_soldiers(game, run.ctx.owner), key=lambda x: x.fid):
        game.damage(f, 1, "effect")
        if game.winner is not None:
            return


@plugin("shredder:think_hard")
def _think_hard(run, game, spec):
    foe = _opposing(game, run)
    n = foot.count_adjacent(game, foe, run.ctx.owner) if foe is not None else 0
    if n:
        OPS["draw"](run, game, {"op": "draw", "player": "owner", "amount": n})


@plugin("shredder:masterful")
def _masterful(run, game, spec):
    hero = _shredder_hero(game, run.ctx.owner)
    n = foot.count_adjacent(game, hero, run.ctx.owner) if hero else 0
    if n:
        OPS["heal"](run, game, {"op": "heal", "target": "hero", "amount": n})


@plugin("shredder:plan")
def _plan(run, game, spec):
    key = (spec.get("args") or {}).get("key")
    owner = run.ctx.owner
    rival = 1 - owner
    if key == "arm":
        game.fx.set_counter(owner, foot.PLAN_ARMED, 1)
    elif key == "scheme":
        game.fx.set_counter(owner, foot.PLAN_SCHEME, 1)
    elif key == "due":
        armed = game.fx.counter_value(owner, foot.PLAN_ARMED, 0)
        seen = game.fx.counter_value(owner, foot.PLAN_SCHEME, 0)
        game.fx.set_counter(owner, foot.PLAN_ARMED, 0)
        game.fx.set_counter(owner, foot.PLAN_SCHEME, 0)
        if armed and not seen and game.turn == rival:
            OPS["discard"](run, game, {"op": "discard", "cards": {"zone": "hand", "player": "opponent", "amount": PLAN_DISCARDS,
                                                                    "chooser": "opponent"}})
    else:
        raise EffectError(f"shredder:plan: unknown key {key!r}")


@plugin_condition("shredder:foot")
def _foot_test(game, run, key: str) -> bool:
    if key == "opposing_two":
        foe = _opposing(game, run)
        return foe is not None and foot.count_adjacent(game, foe, run.ctx.owner) >= GANG_UP_SOLDIERS
    if key == "ten":
        return foot.deployed(game, run.ctx.owner) >= PERPLEXING_DEPLOYED
    raise EffectError(f"shredder:foot: unknown key {key!r}")
