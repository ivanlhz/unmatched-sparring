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
def free_spaces(game):
    taken = {f.pos for f in game.fighters.values() if f.alive}
    return [s for s in sorted(game.board.spaces) if s not in taken]


def reachable(game, fid, steps=3):
    return [s for s in sorted(game.legal_moves(game.fighters[fid], steps, False, False)) if s != game.fighters[fid].pos]


@with_rig("hellboy", "the-ancient-leshen", *HAND)
def test_primeval_slam_for_the_human_asks_for_the_wolf_then_for_each_wolf_and_measures_each_from_its_own_space(rig, monkeypatch):
    """Ivan LS7: summon a Wolf, THEN move each Wolf up to 3 spaces from the space THAT Wolf is on; the bot waits for Done each time."""
    session, table, game, fake, cfg = rig
    put_adjacent(game, table, cfg, "leshen", "hellboy")
    bot_defends_with_nothing(session, monkeypatch)
    game.defeat(game.fighters["wolf2"])
    human_hand(table, game, "Primeval Slam")
    msgs = attack(session, table, game, "Primeval Slam")
    assert session.effect_run is not None and session.effect_run.awaiting.extra["fighter"] == "wolf2", msgs      # waiting for the human: nothing is read yet
    assert said(msgs, "Pon en el tablero a Wolf 2") and said(msgs, "pulsa Hecho") and game.placing == set()
    spot = next(s for s in free_in_zone(game, "leshen") if game.board.distance(s, game.fighters["leshen"].pos) >= 2)
    msgs = by_hand(session, table, cfg, "wolf2", spot)
    assert game.fighters["wolf2"].alive and game.fighters["wolf2"].pos == spot, msgs
    wolves = [fid for fid in WOLVES if session.effect_run is not None and session.effect_run.awaiting.extra["fighter"] == fid]
    assert wolves, "the next request asks the human to move a Wolf"
    first = session.effect_run.awaiting.extra["fighter"]
    start = {fid: game.fighters[fid].pos for fid in WOLVES}
    dest = reachable(game, first)[-1]
    msgs = by_hand(session, table, cfg, first, dest)
    second = session.effect_run.awaiting.extra["fighter"]
    assert second != first and game.fighters[second].pos == start[second]      # each Wolf is asked on its own, from where it stands
    dest2 = next(s for s in reachable(game, second) if game.board.distance(start[second], s) >= 1)
    msgs = by_hand(session, table, cfg, second, dest2)
    assert session.effect_run is None or session.effect_run.awaiting is None, (msgs, first, second, start, dest, dest2)
    assert game.fighters[second].pos == dest2 and game.fighters[first].pos == dest and start[first] != dest


@with_rig("hellboy", "the-ancient-leshen", *HAND)
def test_a_wolf_walked_more_than_three_spaces_from_its_own_space_is_refused_and_the_panel_keeps_waiting(rig, monkeypatch):
    session, table, game, fake, cfg = rig
    put_adjacent(game, table, cfg, "leshen", "hellboy")
    bot_defends_with_nothing(session, monkeypatch)
    game.defeat(game.fighters["wolf2"])
    human_hand(table, game, "Primeval Slam")
    attack(session, table, game, "Primeval Slam")
    by_hand(session, table, cfg, "wolf2", next(s for s in free_in_zone(game, "leshen")))
    mover = session.effect_run.awaiting.extra["fighter"]
    here = game.fighters[mover].pos
    far = next(s for s in sorted(game.board.spaces, reverse=True) if game.board.distance(here, s) > 3 and s in free_spaces(game))
    msgs = by_hand(session, table, cfg, mover, far)
    assert said(msgs, "el maximo es 3") and game.fighters[mover].pos == here, msgs
    assert session.effect_run.awaiting.extra["fighter"] == mover


@with_rig("hellboy", "the-ancient-leshen", *HAND)
def test_a_maneuver_the_human_makes_on_the_table_counts_as_leaving_his_space_for_planted_feet(rig, monkeypatch):
    """Ivan LS6, read from the table: the Maneuver walks him off his space, so Planted Feet draws nothing for him afterwards even if he walks back
    (the away-and-back case itself is in tests/test_leshen_effects.py: the record is made when the walk is read, not when the turn ends)."""
    session, table, game, fake, cfg = rig
    me = game.fighters["leshen"]
    home = me.pos
    bot_defends_with_nothing(session, monkeypatch)
    human_hand(table, game, "Planted Feet")
    assert "leshen" not in game.fx.left_space
    taken = {f.pos for f in game.fighters.values() if f.alive}
    away = next(s for s in sorted(game.board.adj[home]) if s not in taken)
    click(session, table, Event.MANEUVER)
    table.positions[cfg.nicknames["leshen"]] = away
    click(session, table, Event.END_ACTION)
    assert me.pos == away and "leshen" in game.fx.left_space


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
