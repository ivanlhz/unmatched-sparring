"""Shredder on the table through the panel (FakeTTS, batch mode), both seats: the human's start-of-turn Foot soldier (laid by hand, read from the
table), the tokens that are not on the board, the bot's Shredder laying its own tokens at the middle of the path the engine chose, the human who
takes soldiers off after a boosted Maneuver, and the bot's boosted Maneuver that takes them off. The bot's side of the same cards is in
tests/test_shredder_effects.py.

The Foot soldiers are Custom_Tokens taken from a stack of 24: the table scan recognises them by the picture they carry (`lua_foot.read_foot`) and
reads the path whose middle is nearest."""
from __future__ import annotations

import re

import pytest

from sparring import foot
from sparring.ai_medusa import Act
from sparring.board import edge_key
from sparring.tts.ui import Event
from test_batch import click
from test_d3_table_effects import FxTable, bot_turn, build, human_hand, said, set_hand
from test_human_pile_to_hand import HandTable
from test_e2_human_cards import put_adjacent  # noqa: F401


class FootTable(HandTable):
    """The fake table plus Shredder's tokens: the ones on the board (what a scan finds), the copies the bot takes out of the stack and the ones
    the bot takes off."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.on_board: list[dict] = []             # tokens on the table: {"guid", "a", "b", "dist"}
        self.laid: list[tuple[int, int]] = []      # paths the bot's tokens were laid on
        self.removed: list[tuple[int, int]] = []   # paths the bot took a token off
        self.stack_empty = False

    def do_read_foot(self, s):
        return {"tokens": [dict(t) for t in self.on_board], "stacks": 1}

    def do_place_foot(self, s):
        if self.stack_empty:
            return {"taken": False}
        a, b = (int(n) for n in re.search(r"spaceWorld\((\d+)\), spaceWorld\((\d+)\)", s).groups())
        edge = edge_key(a, b)
        self.laid.append(edge)
        guid = f"foot{len(self.laid)}"
        self.on_board.append({"guid": guid, "a": edge[0], "b": edge[1], "dist": 0.0})
        return {"taken": guid, "moved": guid, "via": "takeObject"}

    def do_remove_foot(self, s):
        a, b = (int(n) for n in re.search(r"spaceWorld\((\d+)\), spaceWorld\((\d+)\)", s).groups())
        edge = edge_key(a, b)
        for t in self.on_board:
            if (t["a"], t["b"]) == edge:
                self.on_board.remove(t)
                self.removed.append(edge)
                return {"removed": t["guid"]}
        return {"removed": False}

    def lay(self, edge, guid=None, dist=0.0):
        edge = edge_key(*edge)
        self.on_board.append({"guid": guid or f"h{len(self.on_board)}", "a": edge[0], "b": edge[1], "dist": dist})


def human_rig(tmp_path, bot="hellboy", hand=()):
    return build(tmp_path, bot, "shredder", hand, table_cls=FootTable)


@pytest.fixture
def mine(tmp_path):
    session, table, game, fake, cfg, client = human_rig(tmp_path)
    yield session, table, game, fake, cfg
    client.close()
    fake.close()


@pytest.fixture
def bots(tmp_path):
    session, table, game, fake, cfg, client = build(tmp_path, "shredder", "hellboy", (), table_cls=FootTable)
    yield session, table, game, fake, cfg
    client.close()
    fake.close()


def a_path(game, near):
    return edge_key(near, sorted(game.board.adj[near])[0])


def end_turn_by_hand(session, table):
    """The human ends the turn (two maneuvers) and the bot maneuvers: everything the chat said meanwhile."""
    session.ai.plan = lambda g: Act("maneuver", moves={})
    session.ai.pick_ability_target = lambda g: None
    out = []
    for event in (Event.MANEUVER, Event.END_ACTION, Event.MANEUVER, Event.END_ACTION):
        out += click(session, table, event)
    return out


# ---------------------------------------------------------------- the human's soldiers

def test_the_start_of_turn_asks_the_human_to_lay_a_foot_soldier_and_waits_for_end_action(mine):
    session, table, game, fake, cfg = mine
    msgs = bot_turn(session, table, [])
    assert game.turn == 1 and session.ability_wait is not None
    assert said(msgs, "MASTER OF THE CLAN: despliega un soldado del Clan del Pie")
    assert game.fx.foot[1] == [], "the engine does not deploy the human's soldier: the table is the source"


def test_the_soldier_the_human_lays_is_read_from_the_table_at_end_action(mine):
    session, table, game, fake, cfg = mine
    bot_turn(session, table, [])
    edge = a_path(game, game.fighters["shredder"].pos)
    table.lay(edge)
    msgs = click(session, table, Event.END_ACTION)
    assert game.fx.foot[1] == [edge] and session.ability_wait is None
    assert said(msgs, "Soldado del Clan del Pie de Shredder") and said(msgs, "quedan 23 por desplegar")


def test_a_rival_next_to_the_soldier_the_human_laid_can_be_attacked_from_afar(mine):
    session, table, game, fake, cfg = mine
    shredder, foe = game.fighters["shredder"], game.fighters["hellboy"]
    far = next(s for s in sorted(game.board.spaces, reverse=True) if not game.board.share_zone(shredder.pos, s) and s != foe.pos)
    foe.pos = far
    table.positions[cfg.nicknames["hellboy"]] = far
    assert not game.can_attack(shredder, foe)
    table.lay(a_path(game, far))
    click(session, table, Event.MANEUVER)
    click(session, table, Event.END_ACTION)
    assert game.can_attack(shredder, foe)


def test_tokens_that_are_not_on_the_board_are_not_soldiers(mine):
    session, table, game, fake, cfg = mine
    table.lay((0, sorted(game.board.adj[0])[0]), guid="far", dist=40.0)
    click(session, table, Event.MANEUVER)
    click(session, table, Event.END_ACTION)
    assert game.fx.foot[1] == []


def test_a_soldier_the_human_takes_off_the_table_is_forgotten_and_two_on_a_path_count_once(mine):
    session, table, game, fake, cfg = mine
    one, two = a_path(game, 4), a_path(game, 9)
    table.lay(one)
    table.lay(one)
    table.lay(two)
    click(session, table, Event.MANEUVER)
    click(session, table, Event.END_ACTION)
    assert sorted(game.fx.foot[1]) == sorted({one, two})
    table.on_board = [t for t in table.on_board if (t["a"], t["b"]) != one]
    click(session, table, Event.MANEUVER)
    click(session, table, Event.END_ACTION)
    assert game.fx.foot[1] == [two]


def test_a_table_that_cannot_be_read_leaves_the_engines_soldiers_alone(mine, monkeypatch):
    session, table, game, fake, cfg = mine
    edge = a_path(game, 4)
    game.fx.foot[1] = [edge]
    monkeypatch.setattr(FootTable, "do_read_foot", lambda self, s: {"no_board": True})
    click(session, table, Event.MANEUVER)
    click(session, table, Event.END_ACTION)
    assert game.fx.foot[1] == [edge]


def test_more_soldiers_than_the_supply_on_the_board_are_warned_and_never_deleted(mine):
    session, table, game, fake, cfg = mine
    for edge in foot.paths(game)[:26]:
        table.lay(edge)
    msgs = click(session, table, Event.MANEUVER) + click(session, table, Event.END_ACTION)
    assert said(msgs, "26 soldados del Clan del Pie") and len(table.on_board) == 26
    assert len(game.fx.foot[1]) == foot.SUPPLY


def test_several_soldiers_on_the_first_turn_are_warned_as_left_over(mine):
    session, table, game, fake, cfg = mine
    game.turn_no = 2
    table.lay(a_path(game, 3))
    table.lay(a_path(game, 8))
    msgs = click(session, table, Event.MANEUVER) + click(session, table, Event.END_ACTION)
    assert said(msgs, "sobras de otra partida") and len(game.fx.foot[1]) == 2


def test_gruff_escort_by_the_human_says_to_lay_the_soldiers_by_hand(tmp_path):
    session, table, game, fake, cfg, client = human_rig(tmp_path, "hellboy")
    try:
        game.turn, game.actions_left = 1, 2
        human_hand(table, game, "Gruff Escort", "Savagery")
        bebop, foe = game.fighters["bebop"], game.fighters["hellboy"]
        put_adjacent(game, table, cfg, "bebop", "hellboy")
        from test_d3_table_effects import human_attack
        human_attack(session, table, game, "bebop", "hellboy", "Gruff Escort")
        msgs = click(session, table, Event.REVEAL)
        assert said(msgs, "Despliega 2 soldado(s) del Clan del Pie en cualquier camino"), msgs
        assert game.fx.foot[1] == []
    finally:
        client.close()
        fake.close()


# ---------------------------------------------------------------- the bot's Shredder

def test_the_bots_soldier_goes_where_the_engine_chose_and_is_laid_on_the_table(bots):
    session, table, game, fake, cfg = bots
    session.ai.plan = lambda g: Act("maneuver", moves={})
    session.ai.pick_ability_target = lambda g: None
    click(session, table, Event.MANEUVER)
    click(session, table, Event.END_ACTION)
    click(session, table, Event.MANEUVER)
    msgs = click(session, table, Event.END_ACTION)
    assert game.turn == 1 and len(game.fx.foot[0]) == 1
    assert table.laid == game.fx.foot[0], "the table got the token on the path the engine chose"
    assert said(msgs, "Shredder despliega un soldado del Clan del Pie") and session.token_copies["foot"] == ["foot1"]


def test_a_stack_that_gives_nothing_makes_the_bot_ask_the_human_for_the_soldier(bots):
    session, table, game, fake, cfg = bots
    table.stack_empty = True
    session.ai.plan = lambda g: Act("maneuver", moves={})
    session.ai.pick_ability_target = lambda g: None
    click(session, table, Event.MANEUVER)
    click(session, table, Event.END_ACTION)
    click(session, table, Event.MANEUVER)
    msgs = click(session, table, Event.END_ACTION)
    assert said(msgs, "No he podido sacar un soldado del Clan del Pie") and len(game.fx.foot[0]) == 1


def test_a_soldier_the_human_takes_off_after_a_boosted_maneuver_is_forgotten_by_the_bots_shredder(bots):
    session, table, game, fake, cfg = bots
    edge = a_path(game, 4)
    foot.add(game, 0, edge)
    table.lay(edge)
    end_turn_by_hand(session, table)                    # the table shows it: the engine knows it was on the table
    assert edge in game.fx.foot[0]
    table.on_board.clear()
    msgs = end_turn_by_hand(session, table)
    assert game.fx.foot[0] == [] and said(msgs, "ya no esta en la mesa")


def test_a_soldier_the_bot_has_just_laid_is_not_forgotten_before_the_table_shows_it(bots):
    session, table, game, fake, cfg = bots
    foot.add(game, 0, a_path(game, 4))                  # in the engine, not on the table yet (the write is still queued)
    end_turn_by_hand(session, table)
    assert a_path(game, 4) in game.fx.foot[0]


def test_a_token_the_bot_did_not_lay_is_ignored_and_said_once(bots):
    session, table, game, fake, cfg = bots
    table.lay(a_path(game, 12))
    first = end_turn_by_hand(session, table)
    second = end_turn_by_hand(session, table)
    assert said(first, "no desplego") and not said(second, "no desplego")
    assert foot.deployed(game, 0) <= 1 and a_path(game, 12) not in game.fx.foot[0]


def test_the_human_is_told_once_how_to_remove_soldiers_when_a_boosted_maneuver_could(bots):
    session, table, game, fake, cfg = bots
    foot.add(game, 0, a_path(game, 4))
    table.lay(a_path(game, 4))
    first = bot_turn(session, table, [])
    assert said(first, "si potencias tu Maniobra puedes retirar")
    second = bot_turn(session, table, [])
    assert not said(second, "si potencias tu Maniobra puedes retirar")


def test_the_bots_boosted_maneuver_takes_the_soldier_it_crossed_off_the_table(tmp_path):
    session, table, game, fake, cfg, client = human_rig(tmp_path, "hellboy", ())
    try:
        row = _row(game, 4)
        hellboy, shredder = game.fighters["hellboy"], game.fighters["shredder"]
        hellboy.pos, shredder.pos = row[0], row[3]
        table.positions[cfg.nicknames["hellboy"]], table.positions[cfg.nicknames["shredder"]] = row[0], row[3]
        edge = edge_key(row[0], row[1])
        foot.add(game, 1, edge)
        table.lay(edge)
        title = next(c.title for c in game.players[0].full_set if c.boost > 0)
        set_hand(session, table, game, title)      # on the table too: the session reads the bot's hand back before it acts
        boost = game.players[0].hand[0]
        game.turn, game.actions_left = 0, 2
        plan = [Act("maneuver", fid="hellboy", moves={"hellboy": row[1]}, boost=boost)]
        session.ai.plan = lambda g: plan.pop(0) if plan else Act("maneuver", moves={})
        session.ai.pick_ability_target = lambda g: None
        msgs = []
        session._bot_continue()
        assert game.fx.foot[1] == [] and table.removed == [edge]
    finally:
        client.close()
        fake.close()


def _row(game, n):
    from test_shredder_effects import _row as row
    return row(game, n)
