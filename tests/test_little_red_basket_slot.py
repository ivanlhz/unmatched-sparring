"""Little Red's Basket as a SLOT next to her deck (Ivan 2026-11-27) on FakeTTS, both seats.

The newest card of her discard pile lies ON the Basket; the card that lay there goes to the normal pile. The card on the Basket is still part of her
pile for every rule. The bot as Little Red does it itself whenever it discards; the human puts each discarded card on the Basket and the bot READS the
symbol from the card that lies there, moving the older one to the human's pile when two lie there. What TTS does to a card that comes to rest on the
Basket (merge it into a Deck) is covered on the Lua stub in tests/test_little_red_table.py; nothing here depends on it."""
from __future__ import annotations

import json
import re

import pytest

from sparring.effects.plugins_little_red import basket
from sparring.tts.ui import Event
from test_batch import click
from test_d3_table_effects import human_hand, said, twin_session
from test_little_red_human import BOT_HAND, TRAINING, attack, bot_attacks, bot_red, no_defense, rig, with_rig  # noqa: F401  (rig is a fixture)

LR_BOT = dict(bot="little-red-riding-hood", human="hellboy")
BOT_SLOT = (5.13, 2.0 + 0.5, 20.8)                 # where the bot lays a card that must rest on its Basket: the slot, raised


def spy_chat(session):
    """Every line the session says from now on."""
    lines: list[str] = []
    original = session.say

    def say(text, kind=None, **kw):
        lines.append(text)
        return original(text, kind, **kw) if kind is not None else original(text, **kw)
    session.say = say
    return lines


def ids(game, player, *titles):
    out, used = [], set()
    for title in titles:
        c = next(c for c in game.players[player].full_set if c.title == title and c.card_id not in used)
        used.add(c.card_id)
        out.append(c.card_id)
    return out


def bot_discards(session, table, game, *titles):
    """The engine of the bot discards these cards of its hand, in this order, and its pile is reconciled with the table."""
    st = game.players[0]
    for title in titles:
        c = next(c for c in st.hand if c.title == title)
        st.hand.remove(c)
        st.discard.append(c)
    session._reconcile_bot()
    session._flush()


# ---------------------------------------------------------------- the bot as Little Red puts its own discards on the Basket

@with_rig(*BOT_HAND, **LR_BOT)
def test_the_bots_discard_lies_on_the_basket_raised_so_that_it_falls_onto_it(rig):
    session, table, game, fake, cfg = bot_red(rig)
    bot_discards(session, table, game, "Once Upon a Time")
    once, = ids(game, 0, "Once Upon a Time")
    assert table.bot_basket == [once] and table.bot_discard == []
    assert table.discard_spots[once] == BOT_SLOT
    assert session._table_discard() == {once} == {c.card_id for c in game.players[0].discard}      # the card on the Basket is in her pile for every read


@with_rig(*BOT_HAND, **LR_BOT)
def test_the_next_discard_moves_the_card_that_was_on_the_basket_to_its_slot_of_the_pile_and_takes_its_place(rig):
    session, table, game, fake, cfg = bot_red(rig)
    bot_discards(session, table, game, "Once Upon a Time")
    bot_discards(session, table, game, "The Wolf's Skin")
    once, skin = ids(game, 0, "Once Upon a Time", "The Wolf's Skin")
    assert table.bot_basket == [skin] and table.bot_discard == [once]
    settle = table.settles[-1]
    x, y, z = session._discard_slot(0)                                                           # the first slot of the grid: where the first card of the pile goes
    assert re.search(rf"\[{once}\]=\{{{x!r}, {y!r}, {z!r}\}}", settle), settle
    assert basket(game, 0) == "axe"                                                              # the engine reads the card that lies on the Basket


@with_rig(*BOT_HAND, **LR_BOT)
def test_several_discards_in_one_step_leave_the_last_one_in_engine_order_on_the_basket(rig):
    session, table, game, fake, cfg = bot_red(rig)
    bot_discards(session, table, game, "Once Upon a Time")
    bot_discards(session, table, game, "The Wolf's Skin", "What Big Eyes You Have", "Never Leave the Path")        # a hand-limit discard, say
    once, skin, eyes, path = ids(game, 0, "Once Upon a Time", "The Wolf's Skin", "What Big Eyes You Have", "Never Leave the Path")
    assert table.bot_basket == [path]
    assert sorted(table.bot_discard) == sorted([once, skin, eyes])
    assert session._table_discard() == {c.card_id for c in game.players[0].discard}


@with_rig(*BOT_HAND, **LR_BOT)
def test_a_card_that_leaves_the_pile_makes_the_one_under_it_the_top_and_it_is_lifted_onto_the_basket(rig):
    """What Large Hands You Have brings the top card back: the engine's top is then the card under it, which lies in the pile."""
    session, table, game, fake, cfg = bot_red(rig)
    bot_discards(session, table, game, "The Wolf's Skin", "Never Leave the Path")
    skin, path = ids(game, 0, "The Wolf's Skin", "Never Leave the Path")
    assert table.bot_basket == [path]
    st = game.players[0]
    top = st.discard.pop()
    st.hand.append(top)
    table.bot_basket.remove(top.card_id)
    table.bot_hand.append(top.card_id)
    session._reconcile_bot()
    session._flush()
    assert table.bot_basket == [skin] and table.bot_discard == []


@with_rig(*BOT_HAND, **LR_BOT)
def test_a_whole_combat_with_large_hands_ends_with_the_card_it_played_on_the_basket(rig):
    session, table, game, fake, cfg = bot_red(rig, "The Wolf's Skin", "Never Leave the Path", "Once Upon a Time")     # a rose on top
    msgs = bot_attacks(session, table, game, "What Large Hands You Have", "red", "hellboy", TRAINING)
    hands, once, skin, path = ids(game, 0, "What Large Hands You Have", "Once Upon a Time", "The Wolf's Skin", "Never Leave the Path")
    assert said(msgs, "Once Upon a Time vuelve a su mano") and once in table.bot_hand, msgs
    assert table.bot_basket == [hands] and sorted(table.bot_discard) == sorted([skin, path]), (table.bot_basket, table.bot_discard)
    assert not said(msgs, "No encuentro"), msgs


@with_rig(*BOT_HAND, **LR_BOT)
def test_save_and_resume_keep_the_card_on_the_basket_and_the_next_discard_still_moves_it(rig):
    session, table, game, fake, cfg = bot_red(rig)
    bot_discards(session, table, game, "Once Upon a Time")
    twin = twin_session(session, cfg, json.loads(json.dumps(session.to_dict())))
    twin.client = session.client
    table.session = twin
    once, skin = ids(twin.game, 0, "Once Upon a Time", "The Wolf's Skin")
    assert [c.card_id for c in twin.game.players[0].discard] == [once] and table.bot_basket == [once]
    bot_discards(twin, table, twin.game, "The Wolf's Skin")
    assert table.bot_basket == [skin] and table.bot_discard == [once]


@with_rig(*BOT_HAND, **LR_BOT)
def test_a_restart_frees_the_basket_first_and_the_card_on_it_is_gathered_with_the_rest(rig):
    session, table, game, fake, cfg = bot_red(rig)
    bot_discards(session, table, game, "Once Upon a Time", "The Wolf's Skin")
    click(session, table, Event.RESTART)
    click(session, table, Event.RESTART)
    sent = [s.split("\n")[0] for s in table.scripts]
    assert sent.index("-- sparring:basket_aside") < sent.index("-- sparring:reset_plan") < sent.index("-- sparring:reset_deck")
    assert "Vector(5.13, 2.0, 20.8)" in table.asides[0] and f'"{cfg.session_config().bot_discard_zone}"' in table.asides[0]
    assert table.bot_basket == [] and table.bot_discard == [] and session.game is not game


@with_rig(*BOT_HAND, **LR_BOT)
def test_without_a_basket_on_its_slot_the_bot_keeps_laying_its_pile_in_the_grid_and_says_so_once(rig):
    session, table, game, fake, cfg = bot_red(rig)
    table.basket_in = ()
    lines = spy_chat(session)
    bot_discards(session, table, game, "Once Upon a Time")
    bot_discards(session, table, game, "The Wolf's Skin")
    once, skin = ids(game, 0, "Once Upon a Time", "The Wolf's Skin")
    assert table.bot_discard == [once, skin] and table.bot_basket == [] and not table.settles
    assert len([m for m in lines if "No encuentro la Cesta" in m]) == 1, lines


# ---------------------------------------------------------------- the human as Little Red puts their discards on the Basket and the bot reads it

def on_basket(table, game, title):
    """The human takes `title` out of their hand and puts it on the Basket."""
    cid, = ids(game, 1, title)
    if cid in table.human_hand:
        table.human_hand.remove(cid)
        table.human_count -= 1
    table._on("human").append(cid)
    return cid


def on_pile(table, game, *titles):
    """...or on their pile."""
    out = ids(game, 1, *titles)
    for cid in out:
        if cid in table.human_hand:
            table.human_hand.remove(cid)
            table.human_count -= 1
        table.human_discard.append(cid)
    return out


@pytest.fixture
def lr_human(rig):
    session, table, game, fake, cfg = rig
    table.basket_in = ("human",)
    return session, table, game, fake, cfg


@with_rig(TRAINING)
def test_the_symbol_is_read_from_the_card_the_human_put_on_the_basket(lr_human, monkeypatch):
    session, table, game, fake, cfg = lr_human
    no_defense(session, monkeypatch)
    human_hand(table, game, "Once Upon a Time", "The Wolf's Skin")
    on_basket(table, game, "The Wolf's Skin")                                       # an axe
    hp = game.fighters["hellboy"].hp
    msgs = attack(session, table, game, "Once Upon a Time")
    assert session.effect_run is None and game.fighters["hellboy"].hp == hp - 2 - 3 and said(msgs, "cesta: hacha"), msgs
    assert [c.title for c in game.players[1].discard][:1] == ["The Wolf's Skin"] and not said(msgs, "Tu cesta es comodin")


@with_rig(TRAINING)
def test_two_cards_on_the_basket_the_bot_moves_the_older_one_to_the_pile_itself(lr_human):
    session, table, game, fake, cfg = lr_human
    human_hand(table, game, "Once Upon a Time", "Never Leave the Path", "The Wolf's Skin", "Into the Woods")
    old = on_basket(table, game, "Once Upon a Time")                                 # a rose
    session.sync_human()
    session.sync_human()
    assert [c.card_id for c in game.players[1].discard] == [old] and table._on("human") == [old] and basket(game, 1) == "rose"
    lines = spy_chat(session)
    new = on_basket(table, game, "The Wolf's Skin")                                   # an axe, on top of it
    session.sync_human()
    session.sync_human()
    session._flush()
    assert [c.card_id for c in game.players[1].discard] == [old, new] and basket(game, 1) == "axe"      # the card that lies there is the top
    assert table._on("human") == [new] and table.human_discard == [old]               # the older one went to the pile
    assert any("La carta que estaba en la Cesta (Once Upon a Time) pasa a tu pila" in m for m in lines), lines
    assert not game.fx.pile_unsure[1]


@with_rig(TRAINING)
def test_several_discards_in_one_step_the_one_on_the_basket_is_the_top_and_nothing_is_asked(lr_human):
    session, table, game, fake, cfg = lr_human
    human_hand(table, game, "Once Upon a Time", "Never Leave the Path", "The Wolf's Skin", "Into the Woods")
    lines = spy_chat(session)
    path, = on_basket(table, game, "Never Leave the Path"),
    on_pile(table, game, "The Wolf's Skin", "Into the Woods")
    session.sync_human()
    session.sync_human()
    assert [c.title for c in game.players[1].discard][-1] == "Never Leave the Path" and game.fx.pile_unsure[1] == []
    assert len(game.players[1].discard) == 3 and basket(game, 1) == "wolf"
    assert not any(w in m for m in lines for w in ("cual esta arriba", "ninguna sola sobre la Cesta", "No encuentro")), lines


@with_rig(TRAINING)
def test_several_discards_with_none_on_the_basket_the_chat_asks_for_one_and_the_question_remains(lr_human):
    session, table, game, fake, cfg = lr_human
    human_hand(table, game, "Once Upon a Time", "Never Leave the Path", "The Wolf's Skin")
    lines = spy_chat(session)
    path, skin = on_pile(table, game, "Never Leave the Path", "The Wolf's Skin")
    session.sync_human()
    session.sync_human()
    session._flush()
    assert table._on("human") == [], "the bot lifted nothing while the human is still choosing"
    assert any("ninguna sola sobre la Cesta" in m for m in lines), lines
    assert sorted(game.fx.pile_unsure[1]) == sorted([path, skin])


@with_rig(TRAINING)
def test_a_single_card_that_the_human_left_in_the_pile_is_lifted_onto_the_basket_and_the_old_one_goes_down(lr_human):
    session, table, game, fake, cfg = lr_human
    human_hand(table, game, "Once Upon a Time", "Never Leave the Path")
    old = on_basket(table, game, "Once Upon a Time")
    session.sync_human()
    session.sync_human()
    new, = on_pile(table, game, "Never Leave the Path")
    session.sync_human()
    session.sync_human()
    session._flush()
    assert [c.card_id for c in game.players[1].discard] == [old, new]
    assert table._on("human") == [new] and table.human_discard == [old]


@with_rig(TRAINING)
def test_when_the_top_card_leaves_the_pile_the_one_under_it_is_lifted_onto_the_basket(lr_human):
    session, table, game, fake, cfg = lr_human
    human_hand(table, game, "Once Upon a Time", "Never Leave the Path")
    under, = on_pile(table, game, "Once Upon a Time")
    top = on_basket(table, game, "Never Leave the Path")
    session.sync_human()
    session.sync_human()
    session._flush()
    assert table._on("human") == [top] and table.human_discard == [under]
    st = game.players[1]
    card = st.discard.pop()                                                           # What Large Hands You Have took the top card back to the hand
    st.hand.append(card)
    table._on("human").remove(top)
    table.human_hand.append(top)
    table.human_count += 1
    session.sync_human()
    session.sync_human()
    session._flush()
    assert table._on("human") == [under] and table.human_discard == []


@with_rig(TRAINING)
def test_a_whole_hand_the_bot_moved_itself_with_different_symbols_is_asked_like_any_discard_of_several(lr_human):
    """Crown of Flame: the order the table listed them in is nobody's choice, so the human says which is on top by putting it on the Basket."""
    session, table, game, fake, cfg = lr_human
    human_hand(table, game, "Once Upon a Time", "Never Leave the Path", "The Wolf's Skin", "Into the Woods")
    lines = spy_chat(session)
    a, b = on_pile(table, game, "Never Leave the Path", "The Wolf's Skin")                 # a wolf and an axe
    session._land_in_discard({a, b})
    assert sorted(game.fx.pile_unsure[1]) == sorted([a, b]) and any("ninguna sola sobre la Cesta" in m for m in lines), lines
    session.sync_human()
    session.sync_human()
    session._flush()
    assert table._on("human") == [] and sorted(table.human_discard) == sorted([a, b])      # nothing was lifted: the human is still choosing


@pytest.mark.parametrize("chosen", ["Never Leave the Path", "The Wolf's Skin"])
@with_rig(TRAINING)
def test_the_human_places_the_card_they_want_after_the_chat_asked_and_the_bot_does_not_undo_it(lr_human, chosen):
    """Whichever of the two the engine had guessed as top, the card the human puts on the Basket is the top (the reviewer's probe)."""
    session, table, game, fake, cfg = lr_human
    human_hand(table, game, "Once Upon a Time", "Never Leave the Path", "The Wolf's Skin")
    path, skin = on_pile(table, game, "Never Leave the Path", "The Wolf's Skin")
    session.sync_human()
    session.sync_human()
    session._flush()
    assert table._on("human") == [] and sorted(game.fx.pile_unsure[1]) == sorted([path, skin])
    want, other = (path, skin) if chosen == "Never Leave the Path" else (skin, path)
    table.human_discard.remove(want)
    table._on("human").append(want)
    session.sync_human()
    session.sync_human()
    session._flush()
    assert table._on("human") == [want] and table.human_discard == [other]
    assert game.players[1].discard[-1].card_id == want and game.fx.pile_unsure[1] == []


@with_rig(TRAINING)
def test_two_of_the_unsure_cards_placed_together_on_the_basket_keep_the_question_and_nothing_moves(lr_human):
    session, table, game, fake, cfg = lr_human
    human_hand(table, game, "Once Upon a Time", "Never Leave the Path", "The Wolf's Skin")
    path, skin = on_pile(table, game, "Never Leave the Path", "The Wolf's Skin")
    session.sync_human()
    session.sync_human()
    for c in (path, skin):
        table.human_discard.remove(c)
        table._on("human").append(c)
    session.sync_human()
    session.sync_human()
    session._flush()
    assert sorted(table._on("human")) == sorted([path, skin]) and sorted(game.fx.pile_unsure[1]) == sorted([path, skin])


@with_rig(TRAINING)
def test_a_discard_of_two_or_more_tells_the_human_which_card_goes_on_the_basket(lr_human):
    session, table, game, fake, cfg = lr_human
    lines = spy_chat(session)
    session._owe_discard(2, "Ambush")
    assert any("encima de la Cesta la que quieras que sea la de arriba" in m for m in lines), lines
    lines.clear()
    session._owe_discard(1, "Ambush")
    assert not any("la de arriba" in m for m in lines), lines


@with_rig(TRAINING)
def test_without_a_basket_on_its_slot_the_old_question_stays_and_the_chat_says_why_once(rig):
    session, table, game, fake, cfg = rig
    human_hand(table, game, "Once Upon a Time", "Never Leave the Path", "The Wolf's Skin")
    lines = spy_chat(session)
    path, skin = on_pile(table, game, "Never Leave the Path", "The Wolf's Skin")
    session.sync_human()
    session.sync_human()
    assert sorted(game.fx.pile_unsure[1]) == sorted([path, skin])
    assert len([m for m in lines if "No encuentro tu Cesta" in m]) == 1, lines
    assert not table.settles


def sync_flush(session):
    session.sync_human()
    session.sync_human()
    session._flush()


@with_rig(TRAINING)
def test_a_stale_question_does_not_freeze_the_basket_when_a_newer_card_is_put_on_it(lr_human):
    """The unsure pair was asked about, the human ignored it and discarded another card ON the Basket: that card is the top and the old one goes down."""
    session, table, game, fake, cfg = lr_human
    human_hand(table, game, "Once Upon a Time", "Never Leave the Path", "The Wolf's Skin", "Into the Woods")
    old = on_basket(table, game, "Into the Woods")
    sync_flush(session)
    assert table._on("human") == [old]
    path, skin = on_pile(table, game, "Never Leave the Path", "The Wolf's Skin")
    sync_flush(session)
    assert sorted(game.fx.pile_unsure[1]) == sorted([path, skin]) and table._on("human") == [old]       # asking: nothing moved
    new = on_basket(table, game, "Once Upon a Time")
    sync_flush(session)
    assert table._on("human") == [new] and old in table.human_discard
    assert game.players[1].discard[-1].card_id == new and game.fx.pile_unsure[1] == []


@with_rig(TRAINING)
def test_a_stale_question_does_not_stop_a_later_single_card_left_in_the_pile_from_being_lifted(lr_human):
    session, table, game, fake, cfg = lr_human
    human_hand(table, game, "Once Upon a Time", "Never Leave the Path", "The Wolf's Skin", "Into the Woods")
    old = on_basket(table, game, "Into the Woods")
    sync_flush(session)
    on_pile(table, game, "Never Leave the Path", "The Wolf's Skin")
    sync_flush(session)
    new, = on_pile(table, game, "Once Upon a Time")
    sync_flush(session)
    assert table._on("human") == [new] and old in table.human_discard and game.fx.pile_unsure[1] == []
