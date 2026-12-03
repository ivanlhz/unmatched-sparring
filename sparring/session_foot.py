"""Shredder's Foot soldiers at the live table (docs/heroes/shredder.md, Table).

The bot's Shredder has the engine choose each path and the session lay the physical token (intent `foot`, the stack in his bag, the middle of
the path). The human's Shredder lays his own by hand at the start of his turn (the trigger is physical: the panel waits for End action) or with
Gruff Escort, so the table is the source of truth: `sync` reads every Foot soldier on the board (told apart by the picture of the token, a token
taken out of the stack has neither name nor GUID of its own) and the engine adopts the paths they lie on. It is called before the table's
positions are read: the soldiers decide who may be attacked.

A boosted Maneuver of the OTHER player removes the soldiers its hero crossed. The bot's own (`Game.maneuver`) is the intent `foot_remove`: the
session takes the token off the table. The human's is by hand: they take the tokens off and `sync` forgets those paths for the bot's Shredder
(an edge the table showed before and no longer shows; one the engine laid a moment ago and the table has not shown yet is kept)."""
from __future__ import annotations

from . import foot
from .i18n import t
from .session_translators import BOT, DOMAIN, ERRORS, Ctx, register, result_of
from .spaces import describe
from .tts import lua, lua_foot
from .tts.hero_table import HeroTableError, load_hero_table
from .tts.lua import ChatKind

SLUG = "shredder"
TOKEN = "foot"


def _table(slug: str = SLUG):
    try:
        return load_hero_table(slug)
    except HeroTableError:
        return None


def token_source(slug: str = SLUG) -> str | None:
    """GUID of the stack of Foot soldiers in Shredder's bag (data/tts/shredder.json), None without table data."""
    table = _table(slug)
    return None if table is None else table.tokens.get(TOKEN)


def image_key(slug: str = SLUG) -> str | None:
    """The 40 hex digits the picture of the Foot soldier ends with: how the table scan recognises one."""
    table = _table(slug)
    if table is None:
        return None
    key = table.token_sources.get(TOKEN, {}).get("image", "").rstrip("/").rsplit("/", 1)[-1]
    return key if len(key) == 40 else None


def shredder_player(session) -> int | None:
    for player in (session.bot, session.human):
        if foot.is_shredder(session.game, player):
            return player
    return None


def where(session, edge) -> dict:
    g = session.game
    return {"a": describe(g, edge[0], (), session._name), "b": describe(g, edge[1], (), session._name)}


def table_edges(session) -> tuple[list[tuple[int, int]], int] | None:
    """(the paths with a Foot soldier on the table, one entry per path; how many tokens were found on the board), None when the table cannot be
    read."""
    key = image_key()
    if key is None:
        return None
    try:
        found = session.client.call_lua(lua_foot.read_foot(session.game.board, key))
    except (ERRORS + (ValueError, TypeError, TimeoutError)):
        return None
    if not isinstance(found, dict) or "tokens" not in found:
        return None
    edges: list[tuple[int, int]] = []
    on_board = 0
    for token in found["tokens"]:
        if token.get("dist", 99) <= session.cfg.off_board_dist:
            on_board += 1
            edge = (min(token["a"], token["b"]), max(token["a"], token["b"]))
            if edge not in edges:
                edges.append(edge)
    return edges, on_board


def sync(session) -> None:
    """The engine's Foot soldiers become the table's. The human's Shredder: what lies on the table is adopted (a soldier laid is said in the
    chat, one taken away is forgotten). The bot's Shredder: only removals are adopted (the human took one off after a boosted Maneuver); a
    token the bot did not lay is said once and ignored."""
    g = session.game
    owner = shredder_player(session)
    if owner is None or session.setup is not None:
        return
    read = table_edges(session)
    if read is None:
        return
    edges, on_board = read
    now = g.fx.foot[owner]
    seen = session.__dict__.setdefault("_foot_seen", set())
    hero = g.hero(owner)
    if owner == session.human:
        if set(edges) == set(now):
            seen.clear(); seen.update(edges)
            return
        new = [e for e in edges if e not in now]
        if on_board > foot.SUPPLY:
            session.say(t("foot.too_many", n=on_board, supply=foot.SUPPLY), ChatKind.WARNING)
        elif len(new) > 1 and g.turn_no <= 2 and not now:
            session.say(t("foot.leftover", n=len(new)), ChatKind.WARNING)
        g.fx.foot[owner] = [e for e in now if e in edges] + new
        g.fx.foot[owner] = g.fx.foot[owner][:foot.SUPPLY]
        for edge in new:
            session.say(t("foot.seen", name=session._name(hero), n=foot.left(g, owner), **where(session, edge)), ChatKind.ABILITY)
    else:
        gone = [e for e in now if e in seen and e not in edges]
        for edge in gone:
            foot.remove(g, edge)
            session.say(t("foot.taken_off", **where(session, edge)), ChatKind.NEUTRAL)
        stray = [e for e in edges if e not in now]
        if stray and not session.__dict__.get("_foot_stray_said"):
            session.__dict__["_foot_stray_said"] = True
            session.say(t("foot.stray", name=session._name(hero), **where(session, stray[0])), ChatKind.WARNING)
    seen.clear()
    seen.update(e for e in edges if e in g.fx.foot[owner])


def turn_hint(session) -> None:
    """The human's turn against a Shredder that has soldiers on the board: once per game, how to remove them."""
    g = session.game
    if foot.is_shredder(g, session.bot) and any(g.fx.foot) and not session.__dict__.get("_foot_hint_said"):
        session.__dict__["_foot_hint_said"] = True
        session.say(t("foot.hint", name=session._name(g.hero(session.bot))), ChatKind.ABILITY)


# ---------------------------------------------------------------- translators

def _deploy_mode(session, intent: dict) -> str | None:
    return BOT if intent["owner"] == session.bot else None       # the human lays their own: the table sync reads it


def _deploy_human(session, intent: dict, ctx: Ctx) -> list:
    """The bot could not lay its Foot soldier: the human lays one on the path for it."""
    session.say(t("tr.foot_fail", hero=session._name(session.game.hero(session.bot)), **where(session, intent["edge"])), ChatKind.WARNING)
    return []


@register("foot", mode=_deploy_mode, human=_deploy_human)
def _deploy_bot(session, intent: dict, ctx: Ctx) -> list:
    """A Foot soldier from the stack of the bot's bag to the middle of the path the engine chose; the copy's GUID is kept (`Session.token_copies`)."""
    g = session.game
    source = token_source(g.hero_def(session.bot).slug)
    if source is None:
        return _deploy_human(session, intent, ctx)
    op = session._w(lua_foot.place_foot(g.board, source, tuple(intent["edge"])), DOMAIN)
    session.say(t("tr.foot_laid", hero=session._name(g.hero(session.bot)), n=foot.left(g, session.bot), **where(session, intent["edge"])),
                ChatKind.ABILITY)

    def check() -> None:
        guid = result_of(op).get("taken")
        if guid:
            session.token_copies.setdefault(TOKEN, []).append(guid)
            session.__dict__.setdefault("_foot_seen", set()).add((min(intent["edge"]), max(intent["edge"])))
        else:
            _deploy_human(session, intent, ctx)
    return [check]


def _remove_mode(session, intent: dict) -> str | None:
    return BOT


def _remove_human(session, intent: dict, ctx: Ctx) -> list:
    session.say(t("tr.foot_remove_fail", **where(session, intent["edge"])), ChatKind.WARNING)
    return []


@register("foot_remove", mode=_remove_mode, human=_remove_human)
def _remove_bot(session, intent: dict, ctx: Ctx) -> list:
    """The bot's boosted Maneuver crossed a Foot soldier: the token leaves the table (into the stack when it is there)."""
    g = session.game
    key = image_key()
    edge = tuple(intent["edge"])
    session.say(t("tr.foot_removed", name=session._name(g.hero(session.bot)), **where(session, edge)), ChatKind.ABILITY)
    if key is None:
        return _remove_human(session, intent, ctx)
    op = session._w(lua_foot.remove_foot(g.board, key, edge, token_source()), DOMAIN)

    def check() -> None:
        if not result_of(op).get("removed"):
            _remove_human(session, intent, ctx)
    return [check]
