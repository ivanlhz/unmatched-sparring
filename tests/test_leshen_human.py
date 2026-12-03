"""The Ancient Leshen on the table through the panel (FakeTTS, batch mode), both seats. The human as the Leshen: HEART OF THE FOREST on a second
attack, the Wolf a card summons (put on the table by hand and read from it), Vanish into Murder (the miniature leaves the board and comes back at the
start of the next turn where the human puts it) and Primeval Guardian. The bot's Leshen: it sets its own pieces. The bot's side of the same cards is in
tests/test_leshen_effects.py."""
from __future__ import annotations

from sparring.tts.ui import Event
from test_batch import click
from test_d3_table_effects import card_ids, human_attack, human_hand, said
from test_e2_human_cards import bot_defends_with, bot_defends_with_nothing, by_hand, labels, press, put_adjacent, rig, with_rig  # noqa: F401

HAND = ("Excalibur", "B.P.R.D. Training", "Service Pistol", "Right Hand Of Doom")
WOLVES = ["wolf1", "wolf2"]


def attack(session, table, game, title, attacker="leshen", target="hellboy"):
    human_attack(session, table, game, attacker, target, title)
    return click(session, table, Event.REVEAL)


@with_rig("hellboy", "the-ancient-leshen", *HAND)
def test_the_human_leshens_second_attack_of_the_turn_gets_three_more(rig, monkeypatch):
    session, table, game, fake, cfg = rig
    put_adjacent(game, table, cfg, "leshen", "hellboy")
    bot_defends_with_nothing(session, monkeypatch)
    human_hand(table, game, "Flock of Birds", "Command the Forest", "Nature Abounds")
    first = attack(session, table, game, "Flock of Birds")
    assert game.fighters["hellboy"].hp == 18 - 5, first
    press(session, table, False)                      # "you may place the Leshen in any space": no
    click(session, table, Event.END_ACTION)
    second = attack(session, table, game, "Command the Forest")
    assert game.fighters["hellboy"].hp == 18 - 5 - 7, second
    assert said(second, "HEART OF THE FOREST (+3)"), second


def free_in_zone(game, fid):
    taken = {f.pos for f in game.fighters.values() if f.alive}
    me = game.fighters[fid].pos
    return [s for s in sorted(game.board.spaces) if s not in taken and game.board.share_zone(me, s)]
@with_rig("hellboy", "the-ancient-leshen", *HAND)
def test_a_wolf_the_slam_summons_is_put_on_the_table_by_the_human_and_read_from_it(rig, monkeypatch):
    session, table, game, fake, cfg = rig
    put_adjacent(game, table, cfg, "leshen", "hellboy")
    bot_defends_with_nothing(session, monkeypatch)
    game.defeat(game.fighters["wolf2"])
    human_hand(table, game, "Primeval Slam")
    msgs = attack(session, table, game, "Primeval Slam")
    assert said(msgs, "wolf2 vuelve al tablero") and said(msgs, "pon a Wolf 2 en el tablero (la zona de tu heroe") and said(msgs, "mueve a wolf1 hasta 3 casillas"), msgs
    assert game.placing == {"wolf2"}
    spot = next(s for s in free_in_zone(game, "leshen") if s != game.fighters["wolf2"].pos and game.board.distance(game.fighters["wolf2"].pos, s) <= 3)
    table.positions[cfg.nicknames["wolf2"]] = spot            # put down in the zone and walked up to 3 spaces from the spot the chat named
    click(session, table, Event.END_ACTION)
    assert game.fighters["wolf2"].alive and game.fighters["wolf2"].pos == spot and game.placing == set()


@with_rig("hellboy", "the-ancient-leshen", *HAND)
def test_a_wolf_put_more_than_three_spaces_from_the_spot_the_chat_named_is_refused(rig, monkeypatch):
    session, table, game, fake, cfg = rig
    put_adjacent(game, table, cfg, "leshen", "hellboy")
    bot_defends_with_nothing(session, monkeypatch)
    game.defeat(game.fighters["wolf2"])
    human_hand(table, game, "Primeval Slam")
    attack(session, table, game, "Primeval Slam")
    named = game.fighters["wolf2"].pos
    far = next(s for s in sorted(game.board.spaces, reverse=True) if game.board.distance(named, s) > 3 and all(f.pos != s for f in game.fighters.values() if f.alive))
    table.positions[cfg.nicknames["wolf2"]] = far
    msgs = click(session, table, Event.END_ACTION)
    assert said(msgs, "el maximo es 3") and game.fighters["wolf2"].pos == named, msgs


@with_rig("hellboy", "the-ancient-leshen", *HAND)
def test_vanish_into_murder_takes_the_humans_leshen_off_the_board_and_nobody_wins(rig):
    session, table, game, fake, cfg = rig
    put_adjacent(game, table, cfg, "leshen", "hellboy")
    human_hand(table, game, "Vanish into Murder")
    click(session, table, Event.SCHEME)
    cid = card_ids(game, 1, "Vanish into Murder")[0]
    table.human_discard.append(cid)
    table.human_hand.remove(cid)
    table.human_count -= 1
    msgs = click(session, table, Event.END_ACTION)
    me = game.fighters["leshen"]
    assert game.fighters["hellboy"].hp == 18 - 1, msgs
    assert (me.alive, me.pos, me.off_board, game.winner) == (False, None, True, None)
    assert said(msgs, "sale del tablero (no esta derrotado)") or said(msgs, "sale del tablero"), msgs
    assert not said(msgs, "Fin de la partida")


def vanish(session, table, game):
    human_hand(table, game, "Vanish into Murder")
    click(session, table, Event.SCHEME)
    cid = card_ids(game, 1, "Vanish into Murder")[0]
    table.human_discard.append(cid)
    table.human_hand.remove(cid)
    table.human_count -= 1
    return click(session, table, Event.END_ACTION)


@with_rig("hellboy", "the-ancient-leshen", *HAND)
def test_he_comes_back_at_the_start_of_the_humans_next_turn_where_the_human_puts_him_and_a_card_is_drawn(rig):
    from test_d3_table_effects import bot_turn
    session, table, game, fake, cfg = rig
    put_adjacent(game, table, cfg, "leshen", "hellboy")
    vanish(session, table, game)
    me = game.fighters["leshen"]
    assert not me.alive and me.hp == 13
    allsaid = []
    orig = session.say
    session.say = lambda text, *a, **k: (allsaid.append(text), orig(text, *a, **k))[1]
    msgs = bot_turn(session, table, [])
    assert said(allsaid, "Vanish into Murder: el Leshen vuelve") and said(allsaid, "robas 1") and said(allsaid, "pon a Ancient Leshen en el tablero (cualquier casilla) con 13 PV"), allsaid
    assert game.placing == {"leshen"} and me.alive and me.hp == 13
    spot = next(s for s in sorted(game.board.spaces, reverse=True) if all(f.pos != s for f in game.fighters.values() if f.alive))
    table.positions[cfg.nicknames["leshen"]] = spot
    table.piece_dist.pop(cfg.nicknames["leshen"], None)
    click(session, table, Event.END_ACTION)
    assert me.pos == spot and game.placing == set() and not me.off_board


# ---------------------------------------------------------------- the bot as the Leshen

def bot_scheme(session, table, game, title, fid="leshen"):
    from sparring.ai_medusa import Act
    from test_d3_table_effects import bot_turn
    card = next(c for c in game.players[0].hand if c.title == title)
    return bot_turn(session, table, [Act("scheme", fid=fid, card=card)])


LESHEN_HAND = ("Vanish into Murder", "Strength of the Pack", "Primeval Slam", "Flock of Birds", "Planted Feet")


@with_rig("the-ancient-leshen", "hellboy", *LESHEN_HAND)
def test_the_bot_puts_the_wolf_it_summons_on_the_table_itself(rig):
    session, table, game, fake, cfg = rig
    game.defeat(game.fighters["wolf2"])
    msgs = bot_scheme(session, table, game, "Strength of the Pack")
    wolf = game.fighters["wolf2"]
    assert wolf.alive and said(msgs, "Wolf 2 vuelve al juego: la he colocado yo"), msgs
    assert table.positions[cfg.nicknames["wolf2"]] == wolf.pos and game.board.share_zone(game.fighters["leshen"].pos, wolf.pos)
