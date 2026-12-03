"""Moon Knight on the table through the panel (FakeTTS, batch mode), both seats. The table story of the identity (docs/heroes/moon-knight.md): the
identity is the state of the miniature (three GUIDs, 1 Moon Knight, 2 Khonshu, 3 Mr. Knight).

The bot's Moon Knight: at the end of its turn the bot turns its own miniature to the next identity and pings it; its start-of-turn move is written
on the table. The human's Moon Knight: the chat says which identity they become and which key turns the miniature (the number of its state), the
bot reads the miniature back at the start of their next turn and turns it itself, saying so, when it does not show the right identity; their
start-of-turn move is theirs by hand; I'm Not Real asks Yes / No. The bot's side of the same cards is in tests/test_moon_knight_effects.py."""
from __future__ import annotations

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


@pytest.fixture
def rig(request, tmp_path):
    bot, human, hand = request.param
    session, table, game, fake, cfg, client = build(tmp_path, bot, human, hand, table_cls=StrangeTable, **SPOTS)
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
def test_the_bot_turns_its_miniature_to_khonshu_at_the_end_of_its_turn(rig):
    session, table, game, fake, cfg = rig
    guids = piece_guids(cfg)
    assert len(guids) == 3 and game.form(0) == "Moon Knight"
    msgs = bot_turn(session, table, [])
    assert game.form(0) == "Khonshu" and game.turn == 1
    assert table.states == [(guids[0], 2)]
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
    assert table.states == [(guids[0], 2), (guids[1], 3)]


@with_rig("Feint", "I'm Not Real")
def test_the_bots_miniature_is_found_under_its_new_guid_afterwards(rig):
    session, table, game, fake, cfg = rig
    bot_turn(session, table, [])
    click(session, table, Event.END_ACTION)
    assert not said(session.messages, "No encuentro la pieza") and game.fighters["moonknight"].alive


# ================================================================ the human plays Moon Knight

@with_rig("Excalibur", TRAINING, bot="hellboy", human="moon-knight")
def test_the_chat_tells_the_human_which_identity_they_become_and_which_key_turns_the_miniature(rig):
    session, table, game, fake, cfg = rig
    assert game.turn == 1 and game.form(1) == "Moon Knight"
    click(session, table, Event.MANEUVER)
    click(session, table, Event.END_ACTION)
    click(session, table, Event.MANEUVER)
    msgs = click(session, table, Event.END_ACTION)
    assert game.form(1) == "Khonshu"
    assert said(msgs, "Moon Knight pasa a ser Khonshu: gira tu miniatura a esa identidad (pulsa 2 sobre ella)")
    assert not table.states                                    # the human's miniature is theirs: the bot only turns its own here


def show_state(table, cfg, n):
    """The table shows state n of the human's miniature (what they get when they press the key)."""
    guids = piece_guids(cfg)
    table.missing_pieces.update(guids)
    table.missing_pieces.discard(guids[n])


@with_rig("Excalibur", TRAINING, bot="hellboy", human="moon-knight")
def test_a_miniature_that_shows_the_right_identity_is_left_alone(rig):
    session, table, game, fake, cfg = rig
    show_state(table, cfg, 1)                                  # the human turns the miniature to Khonshu (key 2) when told
    bot_turn(session, table, [])                               # their turn ends, the bot maneuvers and their next turn starts
    assert game.form(1) == "Khonshu" and game.turn == 1 and not table.states


@with_rig("Excalibur", TRAINING, bot="hellboy", human="moon-knight")
def test_a_forgotten_key_is_corrected_by_the_bot_at_the_start_of_their_turn(rig):
    session, table, game, fake, cfg = rig
    guids = piece_guids(cfg)
    msgs = bot_turn(session, table, [])                        # the human never pressed 2: the miniature still shows Moon Knight
    assert game.form(1) == "Khonshu"
    assert table.states == [(guids[0], 2)]
    assert said(msgs, "Tu miniatura mostraba Moon Knight") and said(msgs, "Khonshu")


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
