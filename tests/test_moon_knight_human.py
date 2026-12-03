"""Moon Knight on the table through the panel (FakeTTS, batch mode), both seats. The table story of the identity (docs/heroes/moon-knight.md,
Ivan's MK7): the identity is the state of the ID card (one card, three GUIDs, 1 Moon Knight, 2 Khonshu, 3 Mr. Knight), and of the miniature in step.

The bot's Moon Knight: at the end of its turn the bot turns its own ID card and miniature to the next identity and pings the miniature. The human's
Moon Knight: the chat says which identity they become and which key turns the card and the miniature (the number of the state), the bot reads
the ID card back at the start of their next turn (the miniature when the card is not on the table) and turns what is wrong itself, saying so;
their start-of-turn move is theirs by hand; I'm Not Real asks Yes / No. The bot's side of the same cards is in tests/test_moon_knight_effects.py."""
from __future__ import annotations

import re

import pytest

from sparring.ai_medusa import Act
from sparring.tts.ui import Event
from test_batch import click
from test_d3_table_effects import bot_turn, build, card_ids, human_attack, human_hand, said
from test_doctor_strange_human import StrangeTable
from test_donatello_session import SPOTS
from test_jill_trent_human import JillTable
from test_e2_human_cards import press, put_adjacent

TRAINING = "B.P.R.D. Training"
KEYS = ("9b9a07", "d8b363", "ad857b")
CARD = ("d85f35", "0923ca", "a8fbae")


class MoonTable(StrangeTable):
    """The fake table with Moon Knight's ID card: one card, three GUIDs, only the one of its current state answers (`card_at`)."""

    card_at = 0
    card_missing = False

    def do_inspect_objects(self, s):
        guids = re.findall(r'"(\w+)"', re.search(r"ipairs\(\{(.*?)\}\)", s).group(1))
        here = None if self.card_missing else CARD[self.card_at]
        return {g: ({"found": True, "type": "Card", "name": f"ID - {g}", "state_id": self.card_at + 1} if g == here else {"found": False})
                for g in guids}

    def do_set_state(self, s):
        guid = re.search(r'getObjectFromGUID\("(\w+)"\)', s).group(1)
        if guid not in CARD:
            return super().do_set_state(s)
        n = int(re.search(r"setState\((\d+)\)", s).group(1)) if "setState(" in s else self.card_at + 1
        if self.card_missing or guid != CARD[self.card_at]:
            return {"changed": False}
        if n - 1 == self.card_at:
            return {"guid": guid, "state": n, "same": True}
        self.card_at = n - 1
        self.states.append((guid, n))
        return {"guid": CARD[n - 1], "state": n, "moved": CARD[n - 1]}


def mini(table):
    return [x for x in table.states if x[0] in KEYS]


def card(table):
    return [x for x in table.states if x[0] in CARD]


@pytest.fixture
def rig(request, tmp_path):
    bot, human, hand = request.param
    session, table, game, fake, cfg, client = build(tmp_path, bot, human, hand, table_cls=MoonTable, **SPOTS)
    table.human_card_spot = tuple(cfg.session_config().human_card_spot)
    table.human_deck = []
    table.hand_returns = []
    table.top_discards = []
    yield session, table, game, fake, cfg
    client.close()
    fake.close()


def with_rig(*hand, bot="moon-knight", human="hellboy"):
    return pytest.mark.parametrize("rig", [(bot, human, hand)], indirect=True)


def piece_guids(cfg):
    return list(cfg.session_config().pieces["moonknight"])


# ================================================================ the bot plays Moon Knight

@with_rig("Feint", "I'm Not Real")
def test_the_bot_turns_its_id_card_and_its_miniature_to_khonshu_at_the_end_of_its_turn(rig):
    session, table, game, fake, cfg = rig
    guids = piece_guids(cfg)
    assert len(guids) == 3 and game.form(0) == "Moon Knight"
    msgs = bot_turn(session, table, [])
    assert game.form(0) == "Khonshu" and game.turn == 1
    assert mini(table) == [(guids[0], 2)] and card(table) == [(CARD[0], 2)] and table.card_at == 1
    assert said(msgs, "Moon Knight (bot) pasa a ser Khonshu: cambio su miniatura; ping sobre ella")


@with_rig("Feint", "I'm Not Real")
def test_the_next_end_of_turn_turns_it_again_from_the_guid_it_has_now(rig):
    session, table, game, fake, cfg = rig
    guids = piece_guids(cfg)
    bot_turn(session, table, [])
    human_hand(table, game, "Excalibur")
    session.snap = None
    bot_turn(session, table, [])
    assert game.form(0) == "Mr. Knight"
    assert mini(table) == [(guids[0], 2), (guids[1], 3)] and card(table) == [(CARD[0], 2), (CARD[1], 3)]


@with_rig("Feint", "I'm Not Real")
def test_the_bots_miniature_is_found_under_its_new_guid_afterwards(rig):
    session, table, game, fake, cfg = rig
    bot_turn(session, table, [])
    click(session, table, Event.END_ACTION)
    assert not said(session.messages, "No encuentro la pieza") and game.fighters["moonknight"].alive


@with_rig("Feint", "I'm Not Real")
def test_a_missing_id_card_of_the_bot_is_said_and_the_game_goes_on(rig):
    session, table, game, fake, cfg = rig
    table.card_missing = True
    msgs = bot_turn(session, table, [])
    assert game.form(0) == "Khonshu" and mini(table) and not card(table)
    assert said(msgs, "No he podido girar la carta ID de")


# ================================================================ the human plays Moon Knight

@with_rig("Excalibur", TRAINING, bot="hellboy", human="moon-knight")
def test_the_chat_tells_the_human_which_identity_they_become_and_which_key_turns_the_card_and_the_miniature(rig):
    session, table, game, fake, cfg = rig
    assert game.turn == 1 and game.form(1) == "Moon Knight"
    click(session, table, Event.MANEUVER)
    click(session, table, Event.END_ACTION)
    click(session, table, Event.MANEUVER)
    msgs = click(session, table, Event.END_ACTION)
    assert game.form(1) == "Khonshu"
    assert said(msgs, "Moon Knight pasa a ser Khonshu: gira tu carta ID y tu miniatura a esa identidad (pulsa 2 sobre cada una)")
    assert not table.states                                    # their card and miniature are theirs: the bot only turns its own


def show_state(table, cfg, n, miniature=True, id_card=True):
    """The table shows state n of the human's miniature and ID card (what they get when they press the key)."""
    guids = piece_guids(cfg)
    if miniature:
        table.missing_pieces.update(guids)
        table.missing_pieces.discard(guids[n])
    if id_card:
        table.card_at = n


@with_rig("Excalibur", TRAINING, bot="hellboy", human="moon-knight")
def test_an_identity_that_shows_the_right_state_is_left_alone(rig):
    session, table, game, fake, cfg = rig
    show_state(table, cfg, 1)                                  # the human turns the card and the miniature to Khonshu (key 2) when told
    bot_turn(session, table, [])                               # their turn ends, the bot maneuvers and their next turn starts
    assert game.form(1) == "Khonshu" and game.turn == 1 and not table.states


@with_rig("Excalibur", TRAINING, bot="hellboy", human="moon-knight")
def test_a_forgotten_key_is_corrected_by_the_bot_at_the_start_of_their_turn(rig):
    session, table, game, fake, cfg = rig
    guids = piece_guids(cfg)
    msgs = bot_turn(session, table, [])                        # the human never pressed 2: card and miniature still show Moon Knight
    assert game.form(1) == "Khonshu"
    assert card(table) == [(CARD[0], 2)] and mini(table) == [(guids[0], 2)]
    assert said(msgs, "Tu carta ID mostraba Moon Knight pero eres Khonshu") and said(msgs, "Tu miniatura mostraba Moon Knight")


@with_rig("Excalibur", TRAINING, bot="hellboy", human="moon-knight")
def test_the_id_card_is_the_source_the_miniature_alone_is_not_enough(rig):
    """The card says Moon Knight while the miniature already shows Khonshu: the card is wrong, the miniature is left."""
    session, table, game, fake, cfg = rig
    show_state(table, cfg, 1, id_card=False)
    msgs = bot_turn(session, table, [])
    assert card(table) == [(CARD[0], 2)] and not mini(table)
    assert said(msgs, "Tu carta ID mostraba Moon Knight") and not said(msgs, "Tu miniatura mostraba")


@with_rig("Excalibur", TRAINING, bot="hellboy", human="moon-knight")
def test_without_the_id_card_on_the_table_the_miniature_is_read_instead(rig):
    session, table, game, fake, cfg = rig
    guids = piece_guids(cfg)
    table.card_missing = True
    msgs = bot_turn(session, table, [])
    assert mini(table) == [(guids[0], 2)] and not card(table)
    assert said(msgs, "Tu miniatura mostraba Moon Knight") and not said(msgs, "Tu carta ID")


@with_rig("Excalibur", TRAINING, bot="hellboy", human="moon-knight")
def test_the_card_is_turned_from_the_state_it_really_has(rig):
    """The table's card is already in Mr. Knight's state: it is turned from there (a state change by GUID, not a guess from the cycle)."""
    session, table, game, fake, cfg = rig
    table.card_at = 2
    msgs = bot_turn(session, table, [])
    assert card(table) == [(CARD[2], 2)] and table.card_at == 1
    assert said(msgs, "Tu carta ID mostraba Mr. Knight pero eres Khonshu")


# ================================================================ That's The Part I Like against the human's real deck

class DeckLookTable(JillTable, StrangeTable):
    """Reads the human's top three (Jill's table) and lays a card of their deck on their pile (Strange's)."""


@pytest.fixture
def deck_rig(tmp_path):
    session, table, game, fake, cfg, client = build(tmp_path, "moon-knight", "hellboy", ("That's The Part I Like", "Feint"),
                                                    table_cls=DeckLookTable, **SPOTS)
    table.human_card_spot = tuple(cfg.session_config().human_card_spot)
    table.human_deck, table.hand_returns, table.top_discards = [], [], []
    yield session, table, game, fake, cfg
    client.close()
    fake.close()


def test_the_bot_discards_one_of_your_top_three_and_reorders_the_other_two_blind(deck_rig):
    """The discarded card goes face up onto the human's pile (the card names it); the order of the rest is the bot's secret."""
    session, table, game, fake, cfg = deck_rig
    mk_, hb = game.fighters["moonknight"], game.fighters["hellboy"]
    hb.pos = next(s for s in sorted(game.board.adj[mk_.pos]) if all(f.pos != s for f in game.fighters.values() if f.alive))
    table.positions[cfg.nicknames["hellboy"]] = hb.pos
    table.human_deck = [c.card_id for c in game.players[1].deck[5:9]]
    human_hand(table, game, "On Earth As It Is In Hell")
    card = next(c for c in game.players[0].hand if c.title == "That's The Part I Like")
    bot_turn(session, table, [Act("attack", fid="moonknight", target="hellboy", card=card)])
    cid = card_ids(game, 1, "On Earth As It Is In Hell")[0]
    table.face_down = [{"id": cid, "guid": f"h{cid}"}]
    table.human_hand.remove(cid)
    table.human_count -= 1
    before = list(table.human_deck)
    click(session, table, Event.REVEAL)
    msgs = click(session, table, Event.END_ACTION)
    assert len(table.human_discard) == 1 and table.human_discard[0] in before[:3] and table.top_discards == [1], msgs
    gone, (seen, order, bottom, _) = table.human_discard[0], table.reorders[0]
    assert seen == before[:3] and order[0] == gone and sorted(order) == sorted(seen) and bottom == [], "the discarded card is put on top first"
    assert table.human_deck == order[1:] + [before[3]], "then it leaves: the other two on top in the bot's order, the rest as it was"
    assert not said(msgs, "Hazlo a mano") and not said(msgs, "no he podido")
