"""Little Red at the table: the Basket and the order of her pile (docs/heroes/little-red-riding-hood.md, Table).

Ivan 2026-11-27: the Basket is a loose card (CardID 17600 like the first card of every sheet-176 deck) on its own SLOT next to her deck, and the
NEWEST card of her discard pile lies ON it; the rest of the pile lies in the pile. The symbol of the card on the Basket is the one that is active.
Nothing changes for the rules: the card on the Basket is still part of her pile.

  * It is told from a card by its GUID, never by its CardID: `strip` takes it out of every read of a pile, so no flow that counts the pile (a manual
    discard from the bot's hand, a ruse, the adoption of a table) calls it foreign or counts it. It is found by GUID inside a Deck too: the GUID of a card
    in a Deck is kept in the Deck's data. `rows_on_basket` reads what lies on it, and the reads of her pile add those rows (`with_basket`): to every
    flow, the card on the Basket is a card of her pile.
  * The bot as Little Red puts its own top card on the Basket whenever it differs from what lies there (`BasketPlan`, used by `Session._reconcile_stage`),
    and moves the card that was on it to its pile slot. It is a state rule, not an event: a card returned to the hand makes the one under it the top, and
    the next reconciliation lifts that one onto the Basket.
  * The human as Little Red puts each discarded card on the Basket. When two cards lie there the bot knows from the engine which was there before and moves
    that older one to their pile (`settle_human`, the same Lua). `landed` reads which of several cards that came together is on top from the Basket;
    only when the Basket cannot be found does it keep the old question (`fx.pile_unsure`: "which one is on top?").
  * `aside` frees the Basket of every Deck before a restart (`lua_little_red.basket_aside`)."""
from __future__ import annotations

import functools
from dataclasses import dataclass

from .effects.plugins_little_red import ambiguous_top, symbol_of
from .i18n import t
from .tts import lua_little_red
from .tts.hero_table import load_hero_table
from .tts.lua import ChatKind

SLUG = "little-red-riding-hood"
TOKEN = "basket"


def _sides(session) -> list[tuple[str, str]]:
    """(side, hero slug) of each side that plays Little Red."""
    g = session.game
    return [("bot" if p == session.bot else "human", g.players[p].hero.slug) for p in (0, 1) if g.players[p].hero.slug == SLUG]


def plays(session, side: str) -> bool:
    return any(s == side for s, _ in _sides(session))


@functools.cache
def _guids(slugs: tuple[str, ...]) -> frozenset[str]:
    return frozenset(load_hero_table(slug).tokens[TOKEN] for slug in slugs)


def basket_guids(session) -> frozenset[str]:
    return _guids(tuple(slug for _, slug in _sides(session)))


def slot(session, side: str):
    """((x, y, z), (rx, ry, rz)) of the Basket's slot on `side`, None when `side` does not play her."""
    if not plays(session, side):
        return None
    table = load_hero_table(SLUG)
    rows = table.token_slots.get(TOKEN, {}).get(side) or [None]
    return rows[0]


def basket_guid(session) -> str:
    return load_hero_table(SLUG).tokens[TOKEN]


def strip(session, rows):
    """`rows` of a read of a discard pile without the Basket (by GUID)."""
    guids = basket_guids(session)
    if not guids or not isinstance(rows, list):
        return rows
    return [r for r in rows if not (isinstance(r, dict) and r.get("guid") in guids)]


def basket_spots(session) -> dict[str, tuple[float, float, float]]:
    """The slot of each side that plays her, for the snapshot and the scope of the table writes."""
    return {side: tuple(slot(session, side)[0]) for side, _ in _sides(session)}


def read(session, side: str) -> tuple[bool, list[dict]]:
    """(the Basket is on its slot, the cards of her side that lie on it) as the table shows them; (False, []) for a side that does not play her.

    In batch mode this is free (the click's snapshot carries it). Without `batch` each call is one more RPC (a step of Little Red costs 2-3 of them,
    also when nothing changed): left as is, because the non-batch path is the slow legacy mode and caching a read across writes would risk a stale Basket."""
    spot = slot(session, side)
    if spot is None:
        return False, []
    if session.cfg.batch:
        got = session._view("cards").get(f"{side}_basket")
    else:
        got = session.client.call_lua(lua_little_red.basket_read(basket_guid(session), tuple(spot[0])))
    if not isinstance(got, dict) or got.get("found") is not True:
        return False, []
    rows = got.get("rows")
    return True, [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def with_basket(session, side: str, rows):
    """`rows` of a read of `side`'s discard pile plus the cards that lie on her Basket (which is outside the zone): to every flow they are her pile."""
    if rows is None or not plays(session, side):
        return rows
    _, on = read(session, side)
    seen = {r.get("guid") for r in rows if isinstance(r, dict)}
    return [*rows, *(r for r in on if r.get("guid") not in seen)]


def _say_once(session, key: str, text: str) -> None:
    said = session.__dict__.setdefault("_lr_said", set())
    if key not in said:
        said.add(key)
        session.say(text, ChatKind.WARNING)


def _side_name(side: str) -> str:
    return t("sess.side.bot" if side == "bot" else "sess.side.human")


@dataclass
class BasketPlan:
    """What the bot has to do on its own Basket for one reconciliation of its pile."""
    spot: tuple[float, float, float]            # where the top card lies: on the Basket, raised so that it falls onto it
    rot: tuple[float, float, float]
    guid: str
    top: int | None                              # CardID of the card that must be on the Basket (None: its pile is empty)
    on: list[dict]                               # the cards that lie on it now

    @property
    def lift_to(self) -> tuple[float, float, float]:
        return (self.spot[0], self.spot[1] + lua_little_red.LIFT, self.spot[2])


def bot_plan(session, pile_top: int | None) -> BasketPlan | None:
    """The bot's Basket, or None when the bot does not play her or the Basket is not on its slot (said once: the pile then lies in its grid as before)."""
    spot = slot(session, "bot")
    if spot is None:
        return None
    found, on = read(session, "bot")
    if not found:
        _say_once(session, "bot_missing", t("lr.basket_missing", side=_side_name("bot")))
        return None
    return BasketPlan(tuple(spot[0]), tuple(spot[1]), basket_guid(session), pile_top, on)


def bot_settle(session, plan: BasketPlan, order: list[int], rows: dict[int, str], on_table: set[int], grid):
    """Queues the write that frees the Basket of the cards that are not the top and brings the top onto it when it lies in the pile.
    `order` is the engine's pile in order, `rows` the GUID of each card the table shows, `on_table` the CardIDs on the table's pile, `grid(k)` the
    slot of the k-th card of the pile. Returns the op or None when there is nothing to move."""
    on_ids = {r["id"] for r in plan.on}
    evict = {i: grid(order.index(i)) for i in on_ids if i != plan.top and i in order}
    lift = None
    if plan.top is not None and plan.top not in on_ids and plan.top in on_table and plan.top in rows:
        lift = (rows[plan.top], plan.top)
    if not evict and lift is None:
        return None
    return session._w(lua_little_red.basket_settle(
        plan.guid, plan.spot, plan.rot, plan.top, evict, identity=session._identity(), id_range=session.cfg.bot_card_ids,
        evict_rot_y=session.cfg.bot_discard_rot_y, lift=lift), "cards")


def settle_human(session) -> None:
    """The human's Basket in order after a table read: their top card lies on it and no other card of theirs does. A card of theirs that lies
    on it and is not the top (the one that was there before) goes to their pile; the top, when it lies in the pile, is lifted onto the Basket. Only
    cards the table shows are touched: a top that is still in the air (`_transit`) waits for the next read."""
    if not plays(session, "human"):
        return
    st = session.game.players[session.human]
    found, on = read(session, "human")
    if not found:
        return
    by_id = {c.card_id: c for c in st.full_set}
    known = {c.card_id for c in st.discard}
    unsure = {c.card_id for c in ambiguous_top(session.game, session.human)}      # a marker that went stale (a newer card landed, same symbols) is dropped here
    if unsure:
        # Several cards landed together and the table has not said which is on top: "the card on the Basket IS the top". One of them alone on the
        # Basket says it (it goes last, the question is gone); none or two of them: keep asking and move nothing, the human is still placing it.
        alone = [c for c in st.discard if c.card_id in unsure and any(r["id"] == c.card_id for r in on)]
        if len(alone) != 1:
            return
        st.discard.remove(alone[0])
        st.discard.append(alone[0])
        session.game.fx.pile_unsure[session.human] = []
    top = st.discard[-1].card_id if st.discard else None
    on_ids = {r["id"] for r in on if r["id"] in known}            # a card the engine has not landed yet is the next top, not the old one
    rows = {r["id"]: r["guid"] for r in session._rd_human_discard() if isinstance(r, dict) and isinstance(r.get("guid"), str)}
    if top is not None and top not in rows:
        return
    evict = sorted(i for i in on_ids if i != top)
    lift = (rows[top], top) if top is not None and top not in on_ids else None
    if not evict and lift is None:
        return
    spot = slot(session, "human")
    session._w(lua_little_red.basket_settle(
        basket_guid(session), tuple(spot[0]), tuple(spot[1]), top, {}, identity=session._identity("human"), id_range=session.cfg.human_card_ids,
        evict_rot_y=spot[1][1], lift=lift, dump_zone=session.cfg.human_discard_zone, dump_ids=tuple(evict)), "cards")
    for i in evict:
        session.say(t("lr.basket_pile", title=by_id[i].title), ChatKind.YOUR_TURN)


def aside(session) -> None:
    """Before a restart: the Basket of each side free of every Deck and on its own slot. A Basket that is nowhere is said, the restart goes on
    (it is not a card: the game does not need it)."""
    for side, _ in _sides(session):
        pos, rot = slot(session, side)
        zone = session.cfg.bot_discard_zone if side == "bot" else session.cfg.human_discard_zone
        res = session._w(lua_little_red.basket_aside(basket_guid(session), tuple(pos), tuple(rot), zone), "cards").result
        if not isinstance(res, dict) or not res.get("found"):
            session.say(t("lr.basket_missing", side=_side_name(side)), ChatKind.WARNING)


def landed(session, cards: list) -> None:
    """Cards that came onto the human's pile in the same step (a hand-limit discard, or the whole hand that the bot moved itself: nobody knows the
    order the table put them in, so that is no different). The Basket says it: the card of them that lies on it is the top, and the engine's order
    puts it last. With none on it, or two, or with no Basket to read, the table does not say which is on top: when they show different symbols
    the chat asks the human to put the one they want on the Basket and the next line that reads the basket asks too
    (`plugins_little_red.ambiguous_top`); `settle_human` waits for the answer."""
    g = session.game
    if g.players[session.human].hero.slug != SLUG or not cards:
        return
    pile = g.players[session.human].discard
    if len(cards) < 2:
        return
    found, on = read(session, "human")
    if found:
        on_ids = {r["id"] for r in on}
        mine = [c for c in cards if c.card_id in on_ids]
        if len(mine) == 1:
            pile.remove(mine[0])
            pile.append(mine[0])
            return
    differ = len({symbol_of(c) for c in cards}) >= 2
    if found and differ:
        session.say(t("lr.basket_choose"), ChatKind.YOUR_TURN)
    elif not found:
        _say_once(session, "human_unfound", t("lr.basket_unfound"))
    if differ:
        g.fx.pile_unsure[session.human] = [c.card_id for c in cards]


def start(session) -> None:
    """The first turn of a game: a human Little Red is told where the Basket is and what goes on it."""
    if any(side == "human" for side, _ in _sides(session)):
        session.say(t("lr.basket_keep"), ChatKind.WARNING)
