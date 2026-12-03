"""TTS translators: what an op does to the real table, one function per op type and per who moves the objects.

An op that touches what is on the table leaves an intent (`effects.table.intent`: {"op", ...}); the session hands each
one, with the cause the chat blames, to `translate`. The registry `TRANSLATORS` is keyed by op type and holds two
variants:

  * `bot`   the bot moves the objects itself (a Lua write through `Session._w`, said in the chat) and returns the
            checks to run once the step's composite went out; when the table refuses, the check falls back to the
            human variant, so a failed write never leaves the game stuck;
  * `human` the human acts by hand: the variant says what to move and owes it to the existing flows that wait for it
            and validate it (`Session.pending_discard` settled at "End action", the table sync, the draws the
            human takes themselves).

`mode` picks the variant for an intent, or None when the op has no business with the table (the bot's own draws and
discards are reconciled with its piles). The before/after diff of `session_bot_effects.project` is the final
consistency check: it detects what changed, the intents say which op did it and how (a position in the deck, a zone),
and whatever the ops did not report is translated through this same registry with an intent inferred from the diff.
Phase 1: `draw`, `discard`, `move`. Phase 2: `place`, `swap`, `revive`, `summon` (the human's pieces, as `move`),
`return_to_deck`, `put_in_hand`, `search_deck`, `counter` (the bot's ability tokens), `form` (Hellboy's miniature,
inferred from the counter) and `ongoing` (a scheme entering play). `damage`, `heal` and `set_hp` have no translator:
the dials mirror the engine's HP after every step (`Session._write_dials`), they are not the work of one op. The look
rows of `look_hand` run from the op itself (`session_hidden`). docs/effects-dsl.md, section 21."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from . import session_little_red
from .i18n import plural, t
from .spaces import describe
from .tts import effects_bridge, lua
from .tts.client import TTSLuaError
from .tts.hero_table import HeroTable, HeroTableError, load_hero_table
from .tts.lua import ChatKind

PLACED_TOKEN = "gadget"         # a counter whose token is moved between two places instead of copied (Jill Trent's gadget)
DOMAIN = "fx"                  # queue domain of the writes of a projection: no read of the session forces them out early
ERRORS = (TTSLuaError, OSError)
BOT, HUMAN = "bot", "human"
ABILITY_TOKEN = "ability"      # the two-faced token of a hero with forms (Hellboy's)
TOKEN_STEP = 1.5               # distance between the copies of an ability token on the table

Check = Callable[[], None]
Variant = Callable[["object", dict, "Ctx"], list[Check]]


@dataclass(frozen=True)
class Ctx:
    """What a translation needs besides the intent: whose effect the chat blames and the engine snapshot taken before
    the step (`session_bot_effects.snapshot`), None where no diff is involved. `bot_discard`: the loose cards of the
    bot's discard pile as {card id: GUID}, read once before the step's writes (None when nothing needs them)."""
    cause: str = ""
    before: dict | None = None
    bot_discard: dict | None = None


@dataclass(frozen=True)
class Translator:
    mode: Callable[[object, dict], str | None]
    bot: Variant
    human: Variant


TRANSLATORS: dict[str, Translator] = {}


def register(op: str, *, mode: Callable[[object, dict], str | None], human: Variant) -> Callable[[Variant], Variant]:
    """Registers the decorated function as the bot variant of `op`; `human` is the by-hand variant."""
    def wrap(bot: Variant) -> Variant:
        TRANSLATORS[op] = Translator(mode, bot, human)
        return bot
    return wrap


def translate(session, intent: dict, ctx: Ctx) -> list[Check] | None:
    """The checks of the variant that handles `intent`, or None when no translator takes it (the op has none, or the
    intent is not about the table): the caller keeps its diff path."""
    translator = TRANSLATORS.get(intent["op"])
    if translator is None:
        return None
    mode = translator.mode(session, intent)
    if mode is None:
        return None
    return (translator.bot if mode == BOT else translator.human)(session, intent, ctx)


# ---------------------------------------------------------------- shared helpers

def result_of(op) -> dict:
    try:
        return op.result or {}
    except ERRORS:
        return {}


def join_titles(titles) -> str:
    titles = list(titles)
    return titles[0] if len(titles) == 1 else ", ".join(titles[:-1]) + t("common.and") + titles[-1]


# ---------------------------------------------------------------- draw (the human's draws)

def _draw_mode(session, intent: dict) -> str | None:
    if intent["player"] != session.human:
        return None                               # the bot's draws are its own hidden zones (`_bot_cards`)
    return BOT if session.cfg.human_deck_guid else HUMAN


def _draw_human(session, intent: dict, ctx: Ctx) -> list[Check]:
    why = f" ({intent['cause']})" if intent.get("cause") else ""
    session.say(t("tr.draw_human", cards=plural(intent["n"], "noun.card"), why=why), ChatKind.YOUR_TURN)
    return []


@register("draw", mode=_draw_mode, human=_draw_human)
def _draw_bot(session, intent: dict, ctx: Ctx) -> list[Check]:
    """The cards owed to the human are dealt from their physical deck to their hand (`Session._deal_human_cards`)."""
    session._deal_human_cards(intent["n"], intent.get("cause"))
    return []


# ---------------------------------------------------------------- discard

def _discard_mode(session, intent: dict) -> str | None:
    if intent["player"] != session.human:
        return None                               # the bot's discards are reconciled with its pile
    if intent["zone"] == "in_play":
        return BOT if session.cfg.human_ongoing_spot is not None else HUMAN
    return BOT if intent.get("all") else HUMAN    # a whole hand (Crown Of Flame, Ivan 30/10) is moved by the bot


def _discard_human(session, intent: dict, ctx: Ctx) -> list[Check]:
    st = session.game.players[session.human]
    zone = intent["zone"]
    if zone == "in_play":
        return _left_play_by_hand(session, intent, ctx)
    d = session.pending_discard or {"n": 0, "baseline": intent.get("baseline", len(st.discard)), "kind": "cards"}
    if zone == "hand" and "cards" in intent:      # named cards: the human puts them on the pile, the sync waits for them
        by_id = {c.card_id: c for c in st.full_set}
        d["cards"] = list(d.get("cards") or []) + intent["cards"]
        session.pending_discard = d
        session.say(t("tr.discard_named", titles=join_titles(by_id[i].title for i in intent["cards"]), cause=ctx.cause), ChatKind.YOUR_TURN)
    elif intent["n"] > 0:                         # a count: the human chooses which ones
        if not d.get("hand"):
            session._deal_owed_draws()            # the draws that resolved BEFORE this discard are in the hand he discards from
        d["n"] += intent["n"]
        d["hand"] = True                          # the draws the effect owes come after this discard
        session.pending_discard = d
        session.say(t("tr.discard_count", n=intent["n"], reason=intent["reason"], hint=session._wildfire_hint()), ChatKind.YOUR_TURN)
        if intent["n"] >= 2 and session_little_red.plays(session, "human"):
            session.say(t("lr.basket_several"), ChatKind.YOUR_TURN)        # which one is on top: the one they put on the Basket
    return []


@register("discard", mode=_discard_mode, human=_discard_human)
def _discard_bot(session, intent: dict, ctx: Ctx) -> list[Check]:
    if intent["zone"] == "in_play":
        return _left_play_by_bot(session, intent, ctx)
    # Crown Of Flame (Ivan, 30/10): the bot moves the human's whole hand; what the table could not move is asked by hand
    st = session.game.players[session.human]
    left = session._discard_human_hand(intent["n"], intent["reason"])
    baseline = len(st.discard) + (0 if any(c.title == intent["reason"] for c in st.discard) else 1)   # the plan lands after
    return _discard_human(session, {**intent, "n": left, "baseline": baseline}, ctx)


def _title_of(session, card_id: int) -> str:
    return next(c.title for c in session.game.players[session.human].full_set if c.card_id == card_id)


def _left_play_by_hand(session, intent: dict, ctx: Ctx) -> list[Check]:
    """Your ONGOING left play. With an ONGOING spot it is owed to your discard pile (the sync protects it until it
    is there); without one it already sits on the pile."""
    card_id, title = intent["card"], _title_of(session, intent["card"])
    if session.cfg.human_ongoing_spot is None:
        session.say(t("tr.left_play", title=title, cause=ctx.cause), ChatKind.SCHEME)
        return []
    st = session.game.players[session.human]
    d = session.pending_discard or {"n": 0, "baseline": len(st.discard), "kind": "cards"}
    if card_id in (d.get("cards") or []):
        return []
    d["cards"] = list(d.get("cards") or []) + [card_id]
    session.pending_discard = d
    session.say(t("tr.left_play_hand", title=title, cause=ctx.cause), ChatKind.YOUR_TURN)
    return []


def _left_play_by_bot(session, intent: dict, ctx: Ctx) -> list[Check]:
    """Your ONGOING scheme left play (Pact Of Freedom when Baba Yaga takes 2+ combat damage...): the bot pings it on
    your ONGOING zone, says why it leaves, waits `ongoing_hold` seconds and moves it to your discard pile itself. Any
    failure (the zone cannot be read, the card is not there exactly once, no identity, the table refuses) falls back
    to asking you to move it (`_left_play_by_hand`)."""
    from .session import TABLE_ERRORS             # the session imports this module: resolved at call time
    cfg, card_id = session.cfg, intent["card"]
    title = _title_of(session, card_id)
    try:
        here = [r for r in session._rd_ongoing("human")
                if isinstance(r, dict) and r.get("id") == card_id and isinstance(r.get("guid"), str)]
        if len(here) != 1:
            raise TTSLuaError(f"{title} is not exactly once in your ONGOING zone ({len(here)})")
        identity = session._identity("human")
        move = lua.card_to_discard(here[0]["guid"], cfg.human_discard_zone, cfg.human_card_ids, identity=identity)
        _show_and_wait(session, here[0]["guid"], t("tr.left_play_ping", title=title, cause=ctx.cause))
        op = session._w(move, "cards")
    except TABLE_ERRORS:
        return _left_play_by_hand(session, intent, ctx)
    session._transit[card_id] = 0                 # the sync keeps it on the engine's pile until the table shows it there

    def check() -> None:
        res = result_of(op)
        if res.get("zone") is not True or res.get("moved") != [card_id]:
            _left_play_by_hand(session, intent, ctx)
    return [check]


def _show_and_wait(session, guid: str, text: str) -> None:
    """Pings the card, says why in the chat and on screen, and lets the ping be seen: in a batch the wait is inside
    the TTS script that carries the ping (`lua.hold`), otherwise it is a sleep."""
    cfg = session.cfg
    session._w(lua.ping_objects([cfg.bot_seat, cfg.human_seat], [[guid]]), "misc")
    session.say(text, ChatKind.SCHEME, shown=True)
    for chunk in lua.ascii_text(text):
        session._w(lua.broadcast(chunk, ChatKind.SCHEME), "misc")
    session._hold(cfg.ongoing_hold)


# ---------------------------------------------------------------- move (the human's miniatures the bot's effects move)

def _move_mode(session, intent: dict) -> str | None:
    return BOT if intent["owner"] == session.human else None     # the human moves their own by hand (session_moves)


def _moved_piece(session, intent: dict, ctx: Ctx):
    """The human's fighter if it really ended elsewhere than it started (a fall is announced by the combat / hp
    code), else None."""
    pos0, alive0 = ctx.before["human_pieces"][intent["fid"]]
    f = session.game.fighters[intent["fid"]]
    if not f.alive or f.pos is None or (alive0 and f.pos == pos0):
        return None
    if session.hand_moved.get(f.fid) == f.pos:        # the human put it there by hand (session_moves): nothing to project or say
        return None
    if f.fid in session.game.placing and f.fid not in session.table_stale:     # the card told them to place it (Unyielding Hordes): the bot never moves it; a piece owed by a failed bot move still is the bot's
        return None
    return f


def _move_say(session, intent: dict, ctx: Ctx, moved: bool) -> None:
    g = session.game
    f = g.fighters[intent["fid"]]
    name, space = session._name(f), describe(g, f.pos, (f.fid,), session._name)
    walks = ctx.before["human_pieces"][f.fid][1]
    if moved:       # a swap moves both pieces: each says where it went
        done = "tr.moved.swap.done" if intent["op"] == "swap" else "tr.moved.moves.done" if walks else "tr.moved.returns.done"
        session.say(t(done, name=name, space=space), ChatKind.MOVE)
    else:
        manual = "tr.moved.swap.manual" if intent["op"] == "swap" else "tr.moved.moves.manual" if walks else "tr.moved.returns.manual"
        session.say(t(manual, name=name, space=space), ChatKind.YOUR_TURN)


def _move_human(session, intent: dict, ctx: Ctx) -> list[Check]:
    if _moved_piece(session, intent, ctx) is not None:
        _move_say(session, intent, ctx, moved=False)
    return []


@register("move", mode=_move_mode, human=_move_human)
def _move_bot(session, intent: dict, ctx: Ctx) -> list[Check]:
    """Ivan's rule "the bot moves what its card says": `move_piece` by GUID (the one the table shows for a miniature
    with states), said once the table confirms; when it does not, the human is told to move it."""
    f = _moved_piece(session, intent, ctx)
    if f is None:
        return []
    guids = session._guids(f.fid)
    guid = guids[0]
    if len(guids) > 1:                            # a miniature with states: the GUID the table shows now
        info = session._table_pieces().get(f.fid) or {}
        guid = info["guid"] if info.get("found") else guid
    op = session._w(effects_bridge.move_human_piece(session.game.board, guid, f.pos, upright=session._stands(f.fid)), DOMAIN)

    def check() -> None:
        moved = bool(result_of(op).get("moved"))
        if moved:                                 # the table now shows the engine's space: nothing is owed any more
            session.table_stale.pop(f.fid, None)
            session.game.placing.discard(f.fid)
        else:                                     # the engine has it there, the table does not: the human puts it there by hand, as a placement (no departure, no hazard)
            session.table_stale.setdefault(f.fid, ctx.before["human_pieces"][f.fid][0])      # the table keeps showing the first stale space
            session.game.placing.add(f.fid)
        _move_say(session, intent, ctx, moved=moved)
    return [check]


for _op in ("place", "swap", "revive", "summon"):             # a bot effect that puts the human's miniature elsewhere
    register(_op, mode=_move_mode, human=_move_human)(_move_bot)


# ---------------------------------------------------------------- cards between a hand/discard pile and a deck

WHERE_YOU = {"shuffle": "tr.where.you.shuffle", "bottom": "tr.where.you.bottom", "top": "tr.where.you.top"}
WHERE_BOT = {"shuffle": "tr.where.bot.shuffle", "bottom": "tr.where.bot.bottom", "top": "tr.where.bot.top"}
HAND_WHERE = {"top": "tr.where.hand.top", "bottom": "tr.where.hand.bottom", "shuffle": "tr.where.hand.shuffle"}
WHERE_DONE = {"shuffle": "tr.where.done.shuffle", "bottom": "tr.where.done.bottom", "top": "tr.where.done.top"}


def is_tail(deck: list[int], ids: list[int]) -> bool:
    return bool(ids) and deck[-len(ids):] == ids


def deck_position(d0: list[int], d1: list[int], ids: list[int]) -> tuple[str, list[int]]:
    """Where a step put `ids` (cards that were not in the deck) into a deck that went from `d0` to `d1`: a put on the
    bottom or on top keeps the rest of the deck in its order, a shuffle (the engine permutes the whole deck) does
    not. With fewer than 2 other cards the three are indistinguishable: shuffling is the harmless reading. Returns
    (position, the ids in the order the deck shows them)."""
    n = len(ids)
    rest = [i for i in d1 if i not in ids]
    kept = rest == [i for i in d0 if i in rest]
    if kept and len(rest) >= 2 and set(d1[-n:]) == set(ids):
        return "bottom", d1[-n:]
    if kept and len(rest) >= 2 and set(d1[:n]) == set(ids):
        return "top", d1[:n]
    return "shuffle", list(ids)


def _by_id(session, player: int) -> dict:
    return {c.card_id: c for c in session.game.players[player].full_set}


def _short(session, missing: set[int], by_id: dict, what: str) -> None:
    if missing:
        session.say(t("tr.short", titles=join_titles(by_id[i].title for i in sorted(missing)), what=what), ChatKind.WARNING)


def _unmoved(op, ids: list[int], guids: dict[int, str]) -> set[int]:
    """The ids of a shuffle-into-deck op that did not reach the deck. The script names the GUIDs it moved; a reply
    that does not (an older script) only counts them, and then a short count blames every card."""
    res = result_of(op)
    if isinstance(res.get("moved"), list):
        return {i for i in ids if guids[i] not in res["moved"]}
    return set(ids) if res.get("added") != len(ids) else set()


def _return_mode(session, intent: dict) -> str | None:
    if intent["player"] == session.bot:
        return BOT                                # its own cards: written by GUID, the human moves them if the table refuses
    return BOT if intent["zone"] == "discard" and session.cfg.human_deck_guid else HUMAN    # their hand is theirs


def _bot_position(session, intent: dict) -> str:
    """"bottom" only when the op said so and the engine's deck really ends with those cards, "top" only when it said so and the deck
    really starts with them (a random card of the bot's hand put on top: Eredin's Backhand); else it is shuffled."""
    deck = [c.card_id for c in session.game.players[session.bot].deck]
    if intent.get("position") == "top" and intent["zone"] == "hand" and deck[:len(intent["cards"])] == list(intent["cards"]):
        return "top"
    return "bottom" if intent.get("position") in (None, "bottom") and is_tail(deck, intent["cards"]) else "shuffle"


def _bot_what(zone: str, position: str) -> str:
    if zone == "hand":
        return t("tr.bot_what.hand")
    return t("tr.bot_what.bottom" if position == "bottom" else "tr.bot_what.shuffled")


def _return_human(session, intent: dict, ctx: Ctx) -> list[Check]:
    """The human puts the cards back by hand: their own hand cards (named in the chat), their own discard pile cards
    when the bot has no deck to write to, and the bot's cards when the table refused."""
    ids, zone = intent["cards"], intent["zone"]
    if intent["player"] == session.bot:
        position = intent.get("resolved") or _bot_position(session, intent)
        _short(session, set(ids), _by_id(session, session.bot), _bot_what(zone, position))
        return []
    st = session.game.players[session.human]
    by_id = _by_id(session, session.human)
    if zone == "hand":
        position = intent.get("position") or ("top" if [c.card_id for c in st.deck][:len(ids)] == ids else "shuffle")
        session.say(t("tr.put_hand", titles=join_titles(by_id[i].title for i in ids), where=t(HAND_WHERE[position]), cause=ctx.cause),
                    ChatKind.YOUR_TURN)
        return []
    position, ordered = _human_deck_position(session, intent, ctx)
    ordered = _noted_by_hand(session, ordered, position, by_id, ctx)
    if ordered:
        session.say(t("tr.put_discard", titles=join_titles(by_id[i].title for i in ordered), where=t(WHERE_YOU[position]), cause=ctx.cause),
                    ChatKind.YOUR_TURN)
    return []


def _human_deck_position(session, intent: dict, ctx: Ctx) -> tuple[str, list[int]]:
    if intent.get("position"):
        return intent["position"], list(intent["cards"])
    deck = [c.card_id for c in session.game.players[session.human].deck]
    return deck_position(ctx.before["human"]["deck"], deck, intent["cards"])


def _noted_by_hand(session, ordered: list[int], position: str, by_id: dict, ctx: Ctx) -> list[int]:
    """Session_pile: the cards the human already moved and the bot detected are only noted. Returns the rest."""
    by_hand = [i for i in ordered if i in session.hand_deck]
    if by_hand:
        session.say(t("tr.note_deck", titles=join_titles(by_id[i].title for i in by_hand), cause=ctx.cause), ChatKind.SCHEME)
    return [i for i in ordered if i not in by_hand]


@register("return_to_deck", mode=_return_mode, human=_return_human)
def _return_bot(session, intent: dict, ctx: Ctx) -> list[Check]:
    if intent["player"] != session.bot:
        return _human_discard_to_deck(session, intent, ctx)
    cfg, ids, zone = session.cfg, intent["cards"], intent["zone"]
    by_id = _by_id(session, session.bot)
    position = _bot_position(session, intent)
    what = _bot_what(zone, position)
    if zone == "hand":
        bottom = position == "bottom"
        op = session._w(lua.hand_to_deck(cfg.bot_seat, list(reversed(ids)) if position == "top" else ids, cfg.bot_deck_guid, cfg.bot_card_ids,
                                         identity=session._identity(), bottom=bottom, shuffle=position == "shuffle",
                                         **session._deck_kw()), DOMAIN)
        session.say(t(f"tr.bot_puts_hand_{position}", cards=plural(len(ids), "noun.card")), ChatKind.SCHEME)
        return [lambda: _fall_back(session, intent, ctx, position, set(ids) - set(result_of(op).get("placed") or []))]
    titles = join_titles(by_id[i].title for i in ids)
    if position == "bottom":
        ops = [(i, session._w(lua.card_to_deck_bottom(i, cfg.bot_deck_guid, cfg.bot_card_ids,
                                                       identity=session._identity(), **session._deck_kw()), DOMAIN)) for i in ids]
        session.say(t("tr.bot_puts_bottom", titles=titles), ChatKind.SCHEME)
        return [lambda: _fall_back(session, intent, ctx, position,
                                   {i for i, op in ops if not result_of(op).get("placed")})]
    guids = ctx.bot_discard or {}
    known = [i for i in ids if i in guids]
    op = session._w(lua.shuffle_into_deck(cfg.bot_deck_guid, [guids[i] for i in known], cfg.bot_card_ids,
                                          identity=session._identity(), **session._deck_kw()), DOMAIN) if known else None
    session.say(t("tr.bot_shuffles", titles=titles), ChatKind.SCHEME)
    return [lambda: _fall_back(session, intent, ctx, position,
                               set(ids) - (set(known) - _unmoved(op, known, guids) if op is not None else set()))]


def combat_card_to_deck(session, ids: list[int], ctx: Ctx) -> list[Check]:
    """Relentless played by the human: the card sits at their combat spot, face up, and its AFTER sends it into their
    deck. The bot moves it by GUID (the one it read at the reveal), shuffles their deck and the draw the card owes is
    dealt after it (`Session._deal_owed_draws`). No deck GUID, no identity, an unknown GUID or a table that refuses:
    the old chat instruction, the human does it."""
    from .session import SessionError             # the session imports this module: resolved at call time
    by_id = _by_id(session, session.human)
    titles = join_titles(by_id[i].title for i in ids)
    guids = {i: session.combat_guids[i] for i in ids if i in session.combat_guids}

    def by_hand(missing: list[int]) -> None:
        session.say(t("raphael.combat_to_deck", cards=join_titles(by_id[i].title for i in missing), cause=ctx.cause), ChatKind.YOUR_TURN)
    if not session.cfg.human_deck_guid or len(guids) != len(ids):
        by_hand(ids)
        return []
    try:
        identity = session._identity("human")
    except ERRORS + (SessionError,):
        by_hand(ids)
        return []
    session.fx_in_flight.update(ids)
    session.say(t("raphael.combat_to_deck_bot", cards=titles, cause=ctx.cause), ChatKind.SCHEME)
    op = session._w(lua.shuffle_into_deck(session.cfg.human_deck_guid, [guids[i] for i in ids], session.cfg.human_card_ids,
                                          identity=identity, **session._deck_kw("human")), DOMAIN)

    def check() -> None:
        moved = result_of(op).get("moved")
        left = [i for i in ids if not isinstance(moved, list) or guids[i] not in moved]
        if left:
            session.fx_in_flight.difference_update(left)
            session.say(t("raphael.combat_to_deck_failed", cards=join_titles(by_id[i].title for i in left), cause=ctx.cause),
                        ChatKind.YOUR_TURN)
    return [check]


def _fall_back(session, intent: dict, ctx: Ctx, position: str, missing: set[int]) -> None:
    """What the table did not take is left to the human variant, worded for the position the bot tried."""
    if missing:
        _return_human(session, {**intent, "cards": sorted(missing), "resolved": position}, ctx)


def _human_discard_to_deck(session, intent: dict, ctx: Ctx) -> list[Check]:
    """Ivan's rule (29/10): the cards the human picked out of their own discard pile for an effect that moves them into
    their deck are moved by the bot, by GUID off the pile (`_rd_human_discard`), with the HUMAN's deck GUID and
    identity; the bot shuffles their deck when the card says so. Their hand is never touched (the builders refuse
    hand zones) and their deck is never read. A card already gone from the pile was moved by the human: said, not
    failed."""
    cfg, cause = session.cfg, ctx.cause
    by_id = _by_id(session, session.human)
    position, ordered = _human_deck_position(session, intent, ctx)
    ids = ordered = _noted_by_hand(session, ordered, position, by_id, ctx)
    if not ordered:
        return []
    guids = {r["id"]: r["guid"] for r in session._rd_human_discard() if isinstance(r, dict) and "guid" in r}
    gone = [i for i in ordered if i not in guids]
    if gone:
        session.say(t("tr.gone", titles=join_titles(by_id[i].title for i in gone), where=t(WHERE_DONE[position]), cause=cause), ChatKind.SCHEME)
    todo = [i for i in ordered if i in guids]
    if not todo:
        return []
    from .session import SessionError             # the session imports this module: resolved at call time
    try:
        identity = session._identity("human")
    except ERRORS + (SessionError,) as e:         # no identity, no write: the human does it
        session.say(t("tr.cannot_touch_deck", err=e, titles=join_titles(by_id[i].title for i in todo), where=t(WHERE_YOU[position])),
                    ChatKind.WARNING)
        return []
    session.fx_in_flight.update(todo)
    session.say(t("tr.inserts", titles=join_titles(by_id[i].title for i in todo), where=t(WHERE_BOT[position]), cause=cause), ChatKind.SCHEME)
    what = t("tr.what_you", where=t(WHERE_YOU[position]))
    if position == "shuffle":
        op = session._w(lua.shuffle_into_deck(cfg.human_deck_guid, [guids[i] for i in todo], cfg.human_card_ids,
                                              identity=identity, **session._deck_kw("human")), DOMAIN)
        return [lambda: _short(session, _unmoved(op, todo, guids), by_id, what)]
    build = lua.card_to_deck_bottom if position == "bottom" else lua.card_to_deck_top
    order = todo if position == "bottom" else list(reversed(todo))      # putObject adds on top: the first id ends up last
    ops = [(i, session._w(build(guids[i], cfg.human_deck_guid, cfg.human_card_ids, identity=identity,
                                  **session._deck_kw("human")), DOMAIN))
           for i in order]
    return [lambda: _short(session, {i for i, op in ops if not result_of(op).get("placed")}, by_id, what)]


# ---------------------------------------------------------------- put_in_hand (a pile card back into a hand)

def _put_mode(session, intent: dict) -> str | None:
    if intent["zone"] != "discard":
        return None                               # out of a deck: hidden, counted by `search_deck`
    if intent["player"] == session.bot:
        return BOT
    # a card the engine picked for the human (Insight Of The Ancients): the bot moves it; one the human picked is theirs
    return BOT if intent.get("engine") and session.cfg.human_deck_guid else HUMAN


def _put_human(session, intent: dict, ctx: Ctx) -> list[Check]:
    ids = intent["cards"]
    if intent["player"] == session.bot:           # the table refused (or the card is not loose on the pile)
        for i in ids:
            session.say(t("tr.return_bot_fail", title=_by_id(session, session.bot)[i].title), ChatKind.WARNING)
        return []
    session.say(t("tr.pickup", titles=join_titles(_by_id(session, session.human)[i].title for i in ids), cause=ctx.cause), ChatKind.YOUR_TURN)
    return []


def _human_pile_to_hand(session, intent: dict, ctx: Ctx) -> list[Check]:
    """A card the ENGINE chose out of the human's discard pile (a random one) goes to their hand by the bot: taken off the
    pile by GUID, CardID and the human's deck image (sheet-176 decks share CardIDs) into the White seat's hand. A card
    not on the pile, no identity, a table error or a refused move: the old instruction (`_put_human`), so engine and
    table are never left apart in silence."""
    from .session import SessionError             # the session imports this module: resolved at call time
    ids, by_id = intent["cards"], _by_id(session, session.human)
    guids = {r["id"]: r["guid"] for r in session._rd_human_discard() if isinstance(r, dict) and "guid" in r}
    missing = [i for i in ids if i not in guids]
    todo = [i for i in ids if i in guids]
    if missing:
        _put_human(session, {**intent, "cards": missing}, ctx)
    if not todo:
        return []
    try:
        identity = session._identity("human")
    except ERRORS + (SessionError,):
        _put_human(session, {**intent, "cards": todo}, ctx)
        return []
    session.fx_in_flight.update(todo)
    ops = [(i, session._w(lua.pile_card_to_hand(guids[i], i, session.cfg.human_seat, session.cfg.human_card_ids,
                                                identity=identity), DOMAIN)) for i in todo]

    def check() -> None:
        done = [i for i, op in ops if result_of(op).get("moved")]
        left = [i for i in todo if i not in done]
        if done:
            session.say(t("tr.pickup_done", titles=join_titles(by_id[i].title for i in done)), ChatKind.SCHEME)
        if left:
            session.fx_in_flight.difference_update(left)
            _put_human(session, {**intent, "cards": left}, ctx)
    return [check]


@register("put_in_hand", mode=_put_mode, human=_put_human)
def _put_bot(session, intent: dict, ctx: Ctx) -> list[Check]:
    if intent["player"] != session.bot:
        return _human_pile_to_hand(session, intent, ctx)
    cfg, by_id, guids, checks = session.cfg, _by_id(session, session.bot), ctx.bot_discard or {}, []
    for i in intent["cards"]:
        title = by_id[i].title
        if i in session.said_returns:             # the Wildfire scene already said it came back
            session.said_returns.discard(i)
        else:
            session.say(t("tr.bot_recovers", title=title), ChatKind.SCHEME)
        if i not in guids:
            session.say(t("tr.not_loose", title=title), ChatKind.WARNING)
            continue
        op = session._w(lua.reset_card_state_to_hand(guids[i], cfg.bot_seat), DOMAIN)
        checks.append(lambda op=op, i=i: None if result_of(op).get("returned") else _put_human(
            session, {**intent, "cards": [i]}, ctx))
    return checks


# ---------------------------------------------------------------- search_deck (the bot takes cards out of its deck)

def _search_mode(session, intent: dict) -> str | None:
    return BOT if intent["player"] == session.bot else None    # the human's own deck is searched by hand (table notes)


def _search_human(session, intent: dict, ctx: Ctx) -> list[Check]:
    """Nothing for a human to move: the bot's deck is the bot's. The line is all there is."""
    session.say(t("tr.bot_takes", cards=plural(intent["n"], "noun.card")), ChatKind.SCHEME)
    return []


@register("search_deck", mode=_search_mode, human=_search_human)
def _search_bot(session, intent: dict, ctx: Ctx) -> list[Check]:
    """The real order of the bot's deck is unknown to the engine: what it took is a top card on the table, so the
    engine's draw counters follow (the card is dealt from the top of the real deck)."""
    g, bot = session.game, session.bot
    if intent.get("cards"):                       # picked by what it is (Ciri's Searching strike): that very card leaves the real deck
        from .session_search import take
        return take(session, intent, ctx)
    g.drawn[bot] += intent["n"]
    g.draw_events[bot] += intent["n"]
    return _search_human(session, intent, ctx)


# ---------------------------------------------------------------- counter (the bot's ability tokens) and form

def hero_table(session) -> HeroTable | None:
    try:
        return load_hero_table(session.game.hero_def(session.bot).slug)
    except HeroTableError:
        return None


def token_spot(session, k: int) -> tuple[float, float, float]:
    """Where the k-th copy of an ability token goes: `token_spot` of the configuration (calibrate live) or, by
    default, beside the bot's deck."""
    c = session.cfg
    x, y, z = c.token_spot if c.token_spot is not None else (c.bot_deck_spot[0] - 3.0, c.bot_card_spot[1],
                                                               c.bot_deck_spot[1])
    return (x + TOKEN_STEP * k, y, z)


def _counter_mode(session, intent: dict) -> str | None:
    if intent["player"] != session.bot:
        return None                               # the human's counters are their dials (`_track_destiny`)
    if intent["name"] == PLACED_TOKEN:
        return None                               # Jill's gadget token is moved, not copied (session_gadget.track)
    table = hero_table(session)
    return BOT if table is not None and table.tokens.get(intent["name"]) else None    # a counter without a token on the table


def _counter_human(session, intent: dict, ctx: Ctx) -> list[Check]:
    """A token the table could not give or take: the human puts one next to the hero or removes it."""
    g, name, hero = session.game, intent["name"], session._name(session.game.hero(session.bot))
    delta = intent.get("delta") or g.fx.counter_value(session.bot, name, 0) - ctx.before["counters"].get(name, 0)
    if delta > 0:
        session.say(t("tr.token_fail_add", name=name, hero=hero), ChatKind.WARNING)
    else:
        session.say(t("tr.token_fail_remove", name=name, hero=hero), ChatKind.WARNING)
    return []


@register("counter", mode=_counter_mode, human=_counter_human)
def _counter_bot(session, intent: dict, ctx: Ctx) -> list[Check]:
    """One copy taken from the source token per active point, removed when spent."""
    g, bot, name = session.game, session.bot, intent["name"]
    c0, c1 = ctx.before["counters"].get(name, 0), g.fx.counter_value(bot, name, 0)
    if c0 == c1:
        return []
    source = hero_table(session).tokens[name]
    copies = session.token_copies.setdefault(name, [])
    hero, checks = session._name(g.hero(bot)), []
    if c1 > c0:
        for k in range(c1 - c0):
            op = session._w(lua.take_token_copy(source, token_spot(session, len(copies) + k)), DOMAIN)
            checks.append(lambda op=op: _token_taken(session, op, intent, ctx))
        session.say(t("tr.token_on", hero=hero, tokens=plural(c1 - c0, "noun.token"), name=name, n=c1), ChatKind.ABILITY)
    else:
        for _ in range(c0 - c1):
            if not copies:
                session.say(t("tr.token_missing", hero=hero, name=name), ChatKind.WARNING)
                break
            op = session._w(lua.remove_token(copies.pop()), DOMAIN)
            checks.append(lambda op=op: None if result_of(op).get("removed") else _counter_human(
                session, {**intent, "delta": -1}, ctx))
        session.say(t("tr.token_off", hero=hero, tokens=plural(c0 - c1, "noun.token"), name=name, n=c1), ChatKind.ABILITY)
    return checks


def _token_taken(session, op, intent: dict, ctx: Ctx) -> None:
    guid = result_of(op).get("taken")
    if guid:
        session.token_copies.setdefault(intent["name"], []).append(guid)
    else:
        _counter_human(session, {**intent, "delta": 1}, ctx)


def _form_head(session, now: str) -> str:
    g, bot = session.game, session.bot
    forms = g.hero_def(bot).forms
    if forms.cycle:
        return t("tr.identity_head", hero=session._name(g.hero(bot)), form=now)
    return t("tr.form_head", hero=session._name(g.hero(bot)), form=now, n=g.counter(bot, forms.counter), counter=forms.counter)


def _form_mode(session, intent: dict) -> str | None:
    return BOT if intent["player"] == session.bot else None


def _form_human(session, intent: dict, ctx: Ctx) -> list[Check]:
    session.say(t("tr.form_human", head=_form_head(session, intent["form"])), ChatKind.ABILITY)
    return []


@register("form", mode=_form_mode, human=_form_human)
def _form_bot(session, intent: dict, ctx: Ctx) -> list[Check]:
    """Hellboy's form (the bot's): the miniature swaps state, the ability token is flipped and both are pinged."""
    g, bot, now = session.game, session.bot, intent["form"]
    forms, hero = g.hero_def(bot).forms, g.hero(bot)
    name, head = session._name(hero), _form_head(session, now)
    table = hero_table(session)
    pieces = list(table.fighters[hero.fid].pieces) if table and hero.fid in table.fighters else []
    state = forms.cycle.index(now) + 1 if forms.cycle else (1 if now == forms.below else 2)     # the miniature's state: Hellboy's two forms, Moon Knight's three identities
    if len(pieces) < (len(forms.cycle) or 2) or state > len(pieces):
        return _form_human(session, intent, ctx)
    info = session._table_pieces().get(hero.fid) or {}
    current = info["guid"] if info.get("found") else pieces[(state - 2) % len(pieces)]
    token = table.tokens.get(ABILITY_TOKEN)
    op_state = session._w(lua.set_state(current, state), DOMAIN)
    from . import session_moonknight          # imports this module: resolved at call time
    op_card = session_moonknight.set_card_state(session, bot, now) if forms.cycle else None       # Moon Knight's ID card is his identity (MK7)
    op_token = session._w(lua.flip_token(token), DOMAIN) if token else None
    groups = ([[token]] if token else []) + [pieces]
    session._w(lua.ping_objects([session.cfg.bot_seat, session.cfg.human_seat], groups), "misc")
    session.say(t("tr.form_both" if token else "tr.form_state" if forms.cycle else "tr.form_one", head=head), ChatKind.ABILITY)

    def check() -> None:
        if not result_of(op_state).get("guid"):
            session.say(t("tr.form_fail_mini", name=name, form=now), ChatKind.WARNING)
        if forms.cycle and (op_card is None or not result_of(op_card).get("guid")):
            session.say(t("tr.form_fail_card", name=name, form=now), ChatKind.WARNING)
        if op_token is not None and not result_of(op_token).get("flipped"):
            session.say(t("tr.form_fail_token", name=name), ChatKind.WARNING)
    return [check]


def _identity_mode(session, intent: dict) -> str | None:
    return BOT if intent["player"] == session.human else None      # the bot changes the human's card and miniature state too (Ivan MK8); its own change is the `form` the diff sees


def _identity_human(session, intent: dict, ctx: Ctx) -> list[Check]:
    """The human's Moon Knight changed identity and the bot could not change anything on the table (neither the ID card nor the miniature
    answers): they change the states (the key is the state number); the session reads them back at the start of their next turn (`session_moonknight`)."""
    g, human = session.game, session.human
    session.say(t("tr.identity_human", hero=session._name(g.hero(human)), form=intent["form"], key=intent["position"] + 1), ChatKind.ABILITY)
    return []


@register("identity", mode=_identity_mode, human=_identity_human)
def _identity_bot(session, intent: dict, ctx: Ctx) -> list[Check]:
    """The human's Moon Knight changed identity (the end of their turn, I'm Not Real): the bot changes the state of their ID card and miniature itself (Ivan
    2026-12-03, MK8) and says so; what it cannot find it tells them to change, and with neither on the table it asks for both. The bot's own change
    is the `form` the diff sees."""
    from . import session_moonknight          # imports this module: resolved at call time
    g, human, now = session.game, session.human, intent["form"]
    ops, missing = session_moonknight.set_identity_state(session, human, now)
    if not ops:
        return _identity_human(session, intent, ctx)
    session.say(t("tr.identity_done", hero=session._name(g.hero(human)), form=now), ChatKind.ABILITY)
    key = intent["position"] + 1
    for what in missing:
        session.say(t("tr.identity_check_fail", what=t(f"tr.identity_{what}"), form=now, key=key), ChatKind.WARNING)

    def check() -> None:
        for what, op in ops:
            if not result_of(op).get("guid"):
                session.say(t("tr.identity_check_fail", what=t(f"tr.identity_{what}"), form=now, key=key), ChatKind.WARNING)
    return [check]


# ---------------------------------------------------------------- ongoing (a scheme enters play)

def _ongoing_mode(session, intent: dict) -> str:
    if intent["player"] == session.bot:
        return BOT if session.cfg.bot_ongoing_spot is not None else HUMAN
    return HUMAN                                  # theirs: they leave it on their ONGOING zone


def _ongoing_human(session, intent: dict, ctx: Ctx) -> list[Check]:
    if intent["player"] == session.bot:           # no spot configured, or the table refused the card
        title = _by_id(session, session.bot)[intent["card"]].title
        if session.cfg.bot_ongoing_spot is None:
            session.say(t("tr.ongoing_nospot", title=title), ChatKind.WARNING)
        else:
            session.say(t("tr.ongoing_fail", title=title), ChatKind.WARNING)
        return []
    by_id, was = _by_id(session, session.human), intent.get("replaces")
    replaced = t("fx.replaces", title=by_id[was].title) if was is not None and was in by_id else ""
    where = t("fx.where_ongoing" if session.cfg.human_ongoing_spot is not None else "fx.where_discard")
    session.say(t("fx.in_play", title=by_id[intent["card"]].title, replaced=replaced, where=where), ChatKind.SCHEME)
    return []


@register("ongoing", mode=_ongoing_mode, human=_ongoing_human)
def _ongoing_bot(session, intent: dict, ctx: Ctx) -> list[Check]:
    """The bot's ONGOING scheme that just entered play goes face up on its ONGOING spot (its own card, out of its
    hand); when it leaves play the reconciliation discards it from there (the spot is in the scope)."""
    cfg, card = session.cfg, intent["card"]
    title = _by_id(session, session.bot)[card].title
    x, y, z = cfg.bot_ongoing_spot
    op = session._w(lua.place_card_face_up(card, cfg.bot_seat, x, y, z, cfg.rot_y, cfg.bot_card_ids,
                                           identity=session._identity(), zoom=session.zoom()), DOMAIN)
    session.fx_in_flight.add(card)
    session.say(t("tr.ongoing_placed", title=title), ChatKind.SCHEME)

    def check() -> None:
        if not result_of(op).get("placed"):
            _ongoing_human(session, intent, ctx)
    return [check]


# ---------------------------------------------------------------- tucked inventions and cards removed from the game (Donatello)

ASIDE_STEP = 1.6               # distance between the cards laid side by side at a set-aside spot


def _aside_spot(session, intent: dict):
    return session.cfg.bot_tuck_spot if intent["op"] == "tuck" else session.cfg.bot_removed_spot


def _aside_mode(session, intent: dict) -> str:
    if intent["player"] != session.bot:
        return HUMAN                              # theirs: they tuck and set aside by hand
    return BOT if _aside_spot(session, intent) is not None else HUMAN


def _aside_ids(intent: dict) -> list[int]:
    return list(intent["cards"]) if intent["op"] == "remove" else [intent["card"]]


def _aside_human(session, intent: dict, ctx: Ctx) -> list[Check]:
    by_id = _by_id(session, intent["player"])
    titles = join_titles(by_id[i].title for i in _aside_ids(intent))
    mine = intent["player"] == session.human
    kind = "tuck" if intent["op"] == "tuck" else "remove"
    session.say(t(f"tr.{kind}_{'human' if mine else 'bot'}", titles=titles), ChatKind.SCHEME if kind == "tuck" else ChatKind.YOUR_TURN)
    return []


def _lay_aside(session, intent: dict, ctx: Ctx) -> list[Check]:
    """The bot's invention goes under (beside) its hero card, a card it removes from the game away from its discard
    pile: one `discard_cards` write to the configured spot, the cards side by side in the order they left play."""
    cfg, st = session.cfg, session.game.players[session.bot]
    ids = _aside_ids(intent)
    pile = [c.card_id for c in (st.tucked if intent["op"] == "tuck" else st.removed)]
    x, y, z = _aside_spot(session, intent)
    spots = [(x + pile.index(i) * ASIDE_STEP, y, z) for i in ids]
    op = session._w(lua.discard_cards(ids, spots, cfg.rot_y, identity=session._identity(), scope=session._scope(),
                                      id_range=cfg.bot_card_ids), DOMAIN)
    session.fx_in_flight.update(ids)
    session.bot_discarded.difference_update(ids)
    by_id = _by_id(session, session.bot)
    session.say(t(f"tr.{intent['op']}_placed", titles=join_titles(by_id[i].title for i in ids)), ChatKind.SCHEME)

    def check() -> None:
        if set(ids) - set(result_of(op).get("moved") or []):
            session.say(t(f"tr.{intent['op']}_fail"), ChatKind.WARNING)
            _aside_human(session, intent, ctx)
    return [check]


register("tuck", mode=_aside_mode, human=_aside_human)(_lay_aside)
register("remove", mode=_aside_mode, human=_aside_human)(_lay_aside)


# ---------------------------------------------------------------- Doctor Strange: DARK PACT, the reveal, the shuffle

def combat_card_to_bottom(session, ids: list[int], ctx: Ctx) -> list[Check]:
    """DARK PACT paid by the human: the card they played still lies at their combat spot. The bot moves it by GUID (the one
    it read at the reveal, `Session.combat_guids`) to the BOTTOM of their deck and the draw the pact owes is dealt after it.
    No deck GUID, no identity, an unknown GUID or a table that refuses: the chat tells them to do it (the card may
    already be on their pile, which the same instruction covers)."""
    from .session import SessionError             # the session imports this module: resolved at call time
    by_id = _by_id(session, session.human)
    titles = join_titles(by_id[i].title for i in ids)
    guids = {i: session.combat_guids[i] for i in ids if i in session.combat_guids}

    def by_hand(missing: list[int]) -> None:
        session.say(t("strange.combat_to_bottom", cards=join_titles(by_id[i].title for i in missing), cause=ctx.cause), ChatKind.YOUR_TURN)
    if not session.cfg.human_deck_guid or len(guids) != len(ids):
        by_hand(ids)
        return []
    try:
        identity = session._identity("human")
    except ERRORS + (SessionError,):
        by_hand(ids)
        return []
    session.fx_in_flight.update(ids)
    session.say(t("strange.combat_to_bottom_bot", cards=titles, cause=ctx.cause), ChatKind.SCHEME)
    ops = [(i, session._w(lua.card_to_deck_bottom(guids[i], session.cfg.human_deck_guid, session.cfg.human_card_ids,
                                                  identity=identity, **session._deck_kw("human")), DOMAIN)) for i in ids]

    def check() -> None:
        left = [i for i, op in ops if not result_of(op).get("placed")]
        if left:
            session.fx_in_flight.difference_update(left)
            session.say(t("strange.combat_to_bottom_failed", cards=join_titles(by_id[i].title for i in left), cause=ctx.cause),
                        ChatKind.YOUR_TURN)
    return [check]


def _stack_mode(session, intent: dict) -> str | None:
    return BOT if session.cfg.human_deck_guid else HUMAN


def _stack_human(session, intent: dict, ctx: Ctx) -> list[Check]:
    title = _by_id(session, session.human)[intent["card"]].title
    session.say(t("strange.stack_top", title=title, cause=ctx.cause), ChatKind.YOUR_TURN)
    return []


@register("stack_top", mode=_stack_mode, human=_stack_human)
def _stack_bot(session, intent: dict, ctx: Ctx) -> list[Check]:
    """No, Really, I'm a Doctor played by the human: the card they laid on their discard pile to show it goes on top of their
    deck, moved by GUID by the bot (it is public: they showed it)."""
    from .session import SessionError
    cfg, card = session.cfg, intent["card"]
    by_id = _by_id(session, session.human)
    guid = next((r["guid"] for r in session._rd_human_discard() if isinstance(r, dict) and r.get("id") == card and "guid" in r), None)
    try:
        identity = session._identity("human")
    except ERRORS + (SessionError,):
        identity = None
    if guid is None or identity is None:
        return _stack_human(session, intent, ctx)
    session.fx_in_flight.add(card)
    session.say(t("strange.stack_top_bot", title=by_id[card].title, cause=ctx.cause), ChatKind.SCHEME)
    op = session._w(lua.card_to_deck_top(guid, cfg.human_deck_guid, cfg.human_card_ids, identity=identity,
                                                  **session._deck_kw("human")), DOMAIN)

    def check() -> None:
        if not result_of(op).get("placed"):
            session.fx_in_flight.discard(card)
            _stack_human(session, intent, ctx)
    return [check]


def _reveal_mode(session, intent: dict) -> str | None:
    return BOT if intent["player"] == session.bot else None         # the human reveals their own deck by hand


def _reveal_human(session, intent: dict, ctx: Ctx) -> list[Check]:
    return []


@register("reveal_deck", mode=_reveal_mode, human=_reveal_human)
def _reveal_bot(session, intent: dict, ctx: Ctx) -> list[Check]:
    """The Mists of Munnopor against the bot's attack: its deck was revealed from the top by the engine. The revealed cards are
    public, so the chat names them (in order) and the one it plays; the rest went to the bottom in random order."""
    by_id = _by_id(session, session.bot)
    shown = join_titles(by_id[i].title for i in intent["revealed"])
    if intent["found"] is None:
        session.say(t("strange.reveal_none", cards=shown or t("strange.no_cards"), cause=ctx.cause), ChatKind.SCHEME)
    else:
        session.say(t("strange.reveal", cards=shown, played=by_id[intent["found"]].title, cause=ctx.cause), ChatKind.SCHEME)
    return []


def _shuffle_mode(session, intent: dict) -> str | None:
    return BOT if intent["player"] == session.bot else None         # the human's shuffle is a line of their card ("on the table")


def _shuffle_human(session, intent: dict, ctx: Ctx) -> list[Check]:
    session.say(t("strange.shuffle_you", cause=ctx.cause), ChatKind.YOUR_TURN)
    return []


@register("shuffle_deck", mode=_shuffle_mode, human=_shuffle_human)
def _shuffle_bot(session, intent: dict, ctx: Ctx) -> list[Check]:
    """The Winds of Watoomb: the bot shuffles its own draw pile on the table (its order is unknown to the engine anyway)."""
    from .session import SessionError
    cfg = session.cfg
    try:
        session._w(lua.shuffle_deck(cfg.bot_deck_guid, id_range=cfg.bot_card_ids,
                                    identity=session._identity(), **session._deck_kw()), DOMAIN)
    except ERRORS + (SessionError,):
        return []
    session.say(t("strange.shuffle_bot", cause=ctx.cause), ChatKind.SCHEME)
    return []


def _hand_all_mode(session, intent: dict) -> str | None:
    return BOT if session.cfg.human_deck_guid else HUMAN


def _hand_all_human(session, intent: dict, ctx: Ctx, late: bool = False) -> list[Check]:
    """The table did not take the hand: they shuffle it into their deck by hand and draw what the card gives themselves.
    Before any write the cards the engine counted as drawn are not dealt (they would be dealt before the hand went back);
    after one (`late`) the deal is already queued behind it and fails with the same table."""
    g = session.game
    if not late:
        session.human_dealt = g.drawn[session.human]
    session.say(t("strange.hand_to_deck_failed_late" if late else "strange.hand_to_deck_failed", cause=ctx.cause), ChatKind.YOUR_TURN)
    return []


@register("hand_to_deck_all", mode=_hand_all_mode, human=_hand_all_human)
def _hand_all_bot(session, intent: dict, ctx: Ctx) -> list[Check]:
    """Eye of Agamotto played by the human: "Shuffle your hand into your deck" has no choice in it, so the bot puts the cards
    of their seat into their deck and shuffles it (the same two writes as the mulligan); the 5 cards the card draws are dealt
    after, in this same step. A table that refuses: the human does it and draws by hand (`_hand_all_human`)."""
    from .session import SessionError
    cfg = session.cfg
    try:
        identity = session._identity("human")
        back = session._w(lua.return_hand_to_deck(cfg.human_seat, cfg.human_deck_guid, cfg.human_card_ids, identity=identity,
                                                   **session._deck_kw("human")), DOMAIN)
        session._w(lua.shuffle_deck(cfg.human_deck_guid, id_range=cfg.human_card_ids, identity=identity,
                                    **session._deck_kw("human")), DOMAIN)
    except ERRORS + (SessionError,):
        return _hand_all_human(session, intent, ctx)
    session.say(t("strange.hand_to_deck_bot", cause=ctx.cause), ChatKind.SCHEME)

    def check() -> None:
        if result_of(back).get("deck") is False:
            _hand_all_human(session, intent, ctx, late=True)
    return [check]


# ---------------------------------------------------------------- track (John Henry's STEEL-DRIVING MAN)

def _track_mode(session, intent: dict) -> str | None:
    return BOT if intent["owner"] == session.bot else None      # the human lays their own token: the table sync reads it (session_tracks)


def _track_human(session, intent: dict, ctx: Ctx) -> list[Check]:
    """The bot could not lay its track token: the human lays one on the space for it."""
    g = session.game
    session.say(t("tr.track_fail", hero=session._name(g.hero(session.bot)), where=describe(g, intent["space"], (), session._name)),
                ChatKind.WARNING)
    return []


@register("track", mode=_track_mode, human=_track_human)
def _track_bot(session, intent: dict, ctx: Ctx) -> list[Check]:
    """A track token from the stack of the bot's bag to the space the engine chose; the copy's GUID is kept (`Session.token_copies`)."""
    from .session_tracks import TOKEN, token_source
    g = session.game
    source = token_source(g.hero_def(session.bot).slug)
    if source is None:
        return _track_human(session, intent, ctx)
    op = session._w(lua.place_token_at_space(g.board, source, intent["space"]), DOMAIN)
    session.say(t("tr.track_laid", hero=session._name(g.hero(session.bot)), where=describe(g, intent["space"], (), session._name),
                  n=len(g.fx.tracks[session.bot])), ChatKind.ABILITY)

    def check() -> None:
        guid = result_of(op).get("taken")
        if guid:
            session.token_copies.setdefault(TOKEN, []).append(guid)
        else:
            _track_human(session, intent, ctx)
    return [check]


from . import session_foot  # noqa: E402,F401  (registers the translators foot and foot_remove: Shredder's Foot soldiers)
