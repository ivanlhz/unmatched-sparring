"""Every place the bot sets a miniature down passes `upright` (`Session._stands`) to `lua.place_piece` / `lua.move_piece`: the restart's fallen
slots, a fallen piece set aside (at once and deferred), the bot's own move, and a bot effect that moves the human's piece (the translator and
`effects_bridge.move_human_piece`). Each test spies on the builders the session calls, so dropping the flag at any one site fails one of them."""
from __future__ import annotations

import dataclasses

import pytest

from sparring.tts import effects_bridge, lua
from sparring.tts.ui import Event
from test_batch import brig, click  # noqa: F401  (brig is a fixture)
from test_d3_table_effects import answers, bot_turn, hellboy_rig, rig  # noqa: F401  (rig is a fixture)
from sparring.ai_medusa import Act


def spy(monkeypatch):
    """[(builder, GUID, upright)] of every `place_piece` / `move_piece` the session builds."""
    calls = []
    real_place, real_move = lua.place_piece, lua.move_piece

    def place(guid, x, y, z, upright=False):
        calls.append(("place_piece", guid, upright))
        return real_place(guid, x, y, z, upright)

    def move(board, guid, space, board_guid=None, upright=False):
        calls.append(("move_piece", guid, upright))
        return real_move(board, guid, space, board_guid, upright)
    monkeypatch.setattr(lua, "place_piece", place)
    monkeypatch.setattr(lua, "move_piece", move)
    return calls


def upright_of(calls, session, fid, builder):
    guids = set(session._guids(fid))
    return [up for name, guid, up in calls if name == builder and guid in guids]


def with_dead_spots(session):
    session.cfg = dataclasses.replace(session.cfg, dead_spot=(24.0, 2.5, -20.0), human_dead_spot=(-30.0, 3.0, 10.0))


def test_the_restart_sets_the_miniatures_aside_asking_the_heroes_to_stand(brig, monkeypatch, tmp_path):  # noqa: F811
    session, table, game, fake = brig
    with_dead_spots(session)
    session.cfg = dataclasses.replace(session.cfg, setup=False)
    session.state_path = tmp_path / "session.json"
    calls = spy(monkeypatch)
    from test_panel_restart import Clock
    session.clock = Clock()
    click(session, table, Event.RESTART)
    click(session, table, Event.RESTART)
    assert upright_of(calls, session, "medusa", "place_piece") == [True] and upright_of(calls, session, "hellboy", "place_piece") == [True]
    assert upright_of(calls, session, "harpy1", "place_piece") == [session._stands("harpy1")]


@pytest.mark.parametrize("defer", [False, True])
def test_a_fallen_hero_is_set_aside_asking_it_to_stand(brig, monkeypatch, defer):  # noqa: F811
    session, table, game, fake = brig
    with_dead_spots(session)
    calls = spy(monkeypatch)
    session._bury("hellboy", "Hellboy", defer=defer)
    assert upright_of(calls, session, "hellboy", "place_piece") == [True]


def test_the_bots_move_of_a_hero_asks_it_to_stand(brig, monkeypatch):  # noqa: F811
    session, table, game, fake = brig
    calls = spy(monkeypatch)
    session._move_piece("medusa", sorted(game.board.spaces)[0])
    assert upright_of(calls, session, "medusa", "move_piece") == [True]


@hellboy_rig
def test_a_bot_effect_that_moves_the_humans_piece_asks_it_to_stand(rig, monkeypatch):  # noqa: F811
    session, table, game, fake, cfg = rig
    abe = game.fighters["abe"]
    dest = next(s for s in sorted(game.board.adj[abe.pos]) if all(f.pos != s for f in game.fighters.values()))
    monkeypatch.setattr(session.ai, "choose_effect", answers(
        fighter=["abe"], space=lambda req: [dest] if req.extra.get("fighter") == "abe" else []))
    rhod = next(c for c in game.players[0].hand if c.title == "Right Hand Of Doom")
    calls = spy(monkeypatch)
    bot_turn(session, table, [Act("attack", fid="hellboy", target="abe", card=rhod)])
    click(session, table, Event.REVEAL)
    assert abe.pos == dest and session._stands("abe")
    assert upright_of(calls, session, "abe", "move_piece") == [True]


def test_the_bridge_forwards_the_flag(brig):  # noqa: F811
    session, table, game, fake = brig
    space = sorted(game.board.spaces)[0]
    assert "standUp(obj)" in effects_bridge.move_human_piece(game.board, "e33604", space, upright=True)
    assert "standUp(obj)" not in effects_bridge.move_human_piece(game.board, "e33604", space)
