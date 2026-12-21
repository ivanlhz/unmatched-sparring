"""Table mode (E2): the human's cards on the interpreter.

The human plays at a real table, so an op that touches what only they can see or hold is not performed by the
engine: a pick out of their hand (the engine's copy of it is virtual), a card their deck's order decides (Read The
Bones), the destination of their own miniature (they move it by hand). Those ops leave a JSON-safe note in
`run.flags["table"]` (`note`) and the session says it in the chat's language (`lines`); the table sync reconciles the engine
afterwards (hand counts, the discard pile, the miniatures' spaces). Everything else runs in the engine: damage and
heals (the dials), the bot's cards and pieces, statuses, values, draws (counted; the session deals the real cards to
the human's hand, `Session._deal_owed_draws`).

Who is "the table player" is what the engine already knew: the player whose controller decides at the table
(`Controller.human`); a simulation or a search clone has none, so there every card is fully resolved."""
from __future__ import annotations

from .. import tricks
from ..i18n import plural, t


def table_player(game) -> int | None:
    for player, ctrl in game.controllers.items():
        if getattr(ctrl, "human", False):
            return player
    return None


def physical(game, player: int) -> bool:
    return table_player(game) == player


def discards_owed(game, player: int) -> int:
    """Cards of the table player's hand already owed to their discard pile and not moved there yet: the engine's copy of the
    hand still counts them, and they cannot pay for anything else. 0 for any other player."""
    owed = getattr(game.controllers.get(player), "discards_owed", None)
    return owed() if physical(game, player) and owed is not None else 0


def make_known(game, player: int, card, keep: tuple = ()) -> None:
    """The table player's hand is virtual: when a card is seen (played, boosted, put on their discard pile) it is
    swapped with one of the virtual hand (never with those of `keep`, already known in this same step)."""
    st = game.players[player]
    if card in st.hand:
        return
    if card in st.discard:                    # the card is face down on the table: the discard read was old
        st.discard.remove(card)
    elif card in st.deck:
        st.deck.remove(card)
    known = game.players[1 - player].known.seen
    own = [c for c in st.hand if not tricks.borrowed(game, player, c)]        # a TRICK of Loki's in the hand is a real card, never a placeholder
    spare = [c for c in own if c not in keep and c.card_id not in known] or [c for c in own if c not in keep]
    if spare:
        st.hand.remove(spare[-1])
        st.deck.append(spare[-1])
    st.hand.append(card)


def take_from_deck(game, player: int, card) -> None:
    """A card of the table player's REAL deck went into play or onto a pile (a blind boost, a card a reveal found): the
    engine's copy of the deck is placeholders, so it gives up that card; if it stands in the virtual hand, a placeholder of
    the deck takes its place there (the hand did not change). What the rival knew of their top card is stale."""
    st = game.players[player]
    known = game.players[1 - player].known
    if card in st.deck:
        st.deck.remove(card)
    elif card in st.hand:
        st.hand.remove(card)
        spare = next((c for c in reversed(st.deck) if c.card_id not in known.seen), None) or (st.deck[-1] if st.deck else None)
        if spare is not None:
            st.deck.remove(spare)
            st.hand.append(spare)
    elif card in st.discard:
        st.discard.remove(card)
    known.clear_top()


def hand_pick_is_physical(game, run, sel) -> bool:
    """A choice out of the table player's own hand at their own choice, at random or of all of it: the engine never
    names those cards (its copy of the hand is placeholders), the table settles it."""
    from .select import player_of
    if not isinstance(sel, dict) or sel["zone"] != "hand":
        return False
    player = player_of(game, run, sel["player"])
    if not physical(game, player):
        return False
    pick = sel.get("pick", "chosen")
    if pick == "chosen":
        return player_of(game, run, sel.get("chooser", "owner")) == player
    return pick in ("random", "all")


def piece_is_physical(game, chooser: int, fighter) -> bool:
    """The table player decides where their own miniature goes: they move it by hand. A rival effect that moves it
    (the bot chooses) or their own effect on a bot's piece runs in the engine."""
    return physical(game, chooser) and fighter.owner == chooser


# Triggers the engine runs for the table player although they hurt or summon: Sun Wukong's CLONES is a yes/no, 1 damage to his own dial and a Clone
# placed by hand (nothing hidden); the Leshen's `reappear` (Vanish into Murder: he is placed by hand and a card is drawn) and `pack_heals` (Strength of the Pack: the dial goes up); Pandora's Box asks which Misery came up (the human holds the real cards) and keeps the counts itself. Keyed by id, not by op: Medusa's GAZE (optional + damage) stays the table's.
ENGINE_RUN_TRIGGERS = frozenset({"clone_summon", "pandora_box", "resurrect", "reappear", "pack_heals", "electrical_overflow"})


WILDFIRE_START = "wildfire_start"      # Liz Sherman's start-of-turn trigger (data/heroes/effects/liz-sherman.json)


def start_of_turn_is_physical(game, player: int, trig: dict) -> bool:
    """The table player's start-of-turn ability (Hellboy's ANUNG discard and move, Wildfire's bottom card) reads their
    real hand or an unknown discard: it is theirs on the table, announced by the session. A trigger that only draws
    (OCCULT DETECTIVE's optional draw, Jill Trent's choice of a gadget, Bloody Mary's gained action) is not: the engine asks on the panel and the session deals the cards."""
    from .model import walk_ops
    only_draws = all(o["op"] in ("optional", "draw", "choose_effect", "counter", "gain_action") for o in walk_ops(trig["ops"]))     # Jill's gadget: a button and a counter, nothing on the table
    if trig["id"] == WILDFIRE_START and game.fx.wildfire_turn == game.turn_no:
        return False                      # the bot already took the bottom card of their real deck: the engine does the rest
    return physical(game, player) and trig["when"]["event"] == "start_of_turn" and not only_draws and trig["id"] not in ENGINE_RUN_TRIGGERS


def intent(game, **fields) -> None:
    """What an op just did to the table, for the session's translators (`session_translators`): {"op", ...}. Only a
    game a session listens to keeps them (`fx.intents` is None in a clone); the session drains them at each
    projection and checks them against the before/after diff."""
    if game.fx.intents is not None:
        game.fx.intents.append(fields)


def note(run, **fields) -> None:
    run.flags.setdefault("table", []).append(fields)


def notes(run) -> list[dict]:
    return list(run.flags.get("table") or [])


HAND_OPS = ("choose", "return_to_deck", "search_deck")
BOARD_OPS = ("move", "place", "swap", "revive", "summon")


def hand_step_pending(run) -> bool:
    """The run left the human a step on their own hand or deck (a card to put back, a pile to look through, a discard
    they owe): what a later effect reads of that hand has to wait until they have done it."""
    return bool(run.flags.get("physical_discard")) or any(n["op"] in HAND_OPS for n in notes(run))


BOARD_KEYS = frozenset(("adjacent_only", "adjacent_to", "adjacent_to_any", "is_or_adjacent_to", "nearest_to",
                        "next_to_nearest_foe", "no_zone_of", "zone_of", "space", "space_of", "spaces", "within",
                        "where", "through_enemies", "through_sidekicks", "passed_by"))
BOARD_STATS = frozenset(("zones",))                 # {"stat": "zones"}: how many zones a fighter stands in (Leonardo)
BOARD_TESTS = frozenset(("moved_this_turn", "left_space_this_turn", "no_zone_with_turn_start"))   # conditions on where a fighter went this turn
BOARD_PLUGINS = frozenset(("chupacabra:tooth_and_tail", "philippa:owlform", "philippa:chain_lightning", "shehulk:throw"))


def reads_board(ops) -> bool:
    """The ops move pieces or pick fighters or spaces by where they stand (adjacent, zone, range): what the human
    still has to move by hand changes their outcome. A plugin counts when it reads the engine's board (BOARD_PLUGINS);
    the others only touch cards or the combat."""
    if isinstance(ops, dict):
        return (ops.get("op") in BOARD_OPS or ops.get("stat") in BOARD_STATS or ops.get("test") in BOARD_TESTS
                or (ops.get("op") == "plugin" and ops.get("id") in BOARD_PLUGINS)
                or any(k in BOARD_KEYS or reads_board(v) for k, v in ops.items()))
    if isinstance(ops, list):
        return any(reads_board(v) for v in ops)
    return False


def table_step_pending(run) -> bool:
    """`hand_step_pending`, or a miniature the human moves by hand (Ivan, 20/11: Power Through defends Right Hand Of
    Doom): the next AFTER effect reads where the fighters stand, so it waits until the table has been read."""
    return hand_step_pending(run) or any(n["op"] in BOARD_OPS for n in notes(run))


# ---------------------------------------------------------------- what the chat says

def _where(where) -> str:
    if not isinstance(where, dict):
        return t("tbl.where.default")
    if where.get("apart_from_own"):
        return t("tbl.where.apart")
    if where.get("any"):
        return t("tbl.where.any")
    if where.get("start"):
        return t("tbl.where.start")
    if where.get("track"):
        return t("tbl.where.track")
    if "zone_of" in where:
        who = where["zone_of"]
        if where.get("other"):
            text = t("tbl.where.zone_hero_other") if who == "hero" else t("tbl.where.zone_other", who=who)
        else:
            text = t("tbl.where.zone_hero") if who in ("hero", "this") else t("tbl.where.zone", who=who)
        return t("tbl.where.with_zone", where=text, zone=where["zone_colors"]) if where.get("zone_colors") else text
    if "no_zone_of" in where:
        who = where["no_zone_of"]
        return t("tbl.where.no_zone_hero") if who in ("hero", "this") else t("tbl.where.no_zone", who=who)
    if "nearest_to" in where:
        who = where["nearest_to"]
        return t("tbl.where.nearest_hero") if who in ("hero", "this") else t("tbl.where.nearest", who=who)
    if "next_to_nearest_foe" in where:
        return t("tbl.where.next_to_foe")
    if "adjacent_to" in where:
        return t("tbl.where.adjacent")
    return t("tbl.where.default")


def line(n: dict) -> str:
    op = n["op"]
    if op == "move":
        how = t("tbl.up_to" if n.get("up_to", True) else "tbl.exactly")
        through = t("tbl.through_sidekicks" if n.get("through") == "sidekicks" else "tbl.through") if n.get("through") else ""
        if n.get("tracks"):
            through += t("tbl.over_tracks")
        return t("tbl.move", fid=n["fid"], how=how, squares=plural(n["amount"], "noun.space"), through=through)
    if op == "move_none":
        return t("tbl.move_none", fid=n["fid"], squares=plural(n["amount"], "noun.space"))
    if op == "place":
        return t("tbl.place", fid=n["fid"], where=_where(n.get("where")))
    if op in ("revive", "summon"):
        return t("tbl.put", fid=n.get("name") or n["fid"], where=_where(n.get("where")), hp=f"{n['hp']:g}")
    if op == "choose":
        return t("tbl.keep", cards=plural(n["amount"], "noun.card"))
    if op == "return_to_deck":
        where = t({"top": "tbl.deck.top", "bottom": "tbl.deck.bottom"}.get(n["position"], "tbl.deck.shuffle"))
        if n.get("rest"):
            what = t("tbl.what.rest")
        elif n.get("all"):
            what = t("tbl.what.all")
        else:
            what = t("tbl.what.amount", upto=t("tbl.up_to") if n.get("up_to") else "", cards=plural(n["amount"], "noun.card"))
        order = t("tbl.ordered") if n.get("ordered") and n.get("amount", 1) != 1 else ""
        return t("tbl.return", what=what, where=where, order=order)
    if op == "look_deck":
        return t("tbl.look_deck.top" if n.get("top", True) else "tbl.look_deck.bottom", cards=plural(n["amount"], "noun.card"))
    if op == "deck_to_bottom":
        return t("tbl.deck_to_bottom", cards=plural(n["amount"], "noun.card"))
    if op == "shuffle_deck":
        return t("tbl.shuffle_deck")
    if op == "look_foreign_deck":
        return t("tbl.look_foreign_deck")
    if op == "search_deck":
        look = t("tbl.look.all") if n["look"] == "all" else t("tbl.look.first", n=n["look"])
        rest = t({"bottom_random": "tbl.rest.bottom_random", "bottom_ordered": "tbl.rest.bottom_ordered",
                  "top_ordered": "tbl.rest.top_ordered", "shuffle": "tbl.rest.shuffle"}.get(n["rest"], "tbl.rest.bottom"))
        return t("tbl.search", look=look, take=plural(n["take"], "noun.card"), rest=rest)
    if op == "foot":                                  # Shredder's deployment by hand: Gruff Escort and MASTER OF THE CLAN
        return t("tbl.foot.anywhere" if n.get("where") == "anywhere" else "tbl.foot.adjacent", n=n["n"])
    if op == "swap":                                  # an old save: the bot swaps the pieces itself now and no longer notes it
        return t("tbl.swap_old")
    return op


def lines(run) -> list[str]:
    return [line(n) for n in notes(run)]
