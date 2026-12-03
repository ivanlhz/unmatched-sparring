"""T. Rex on the real table (FakeTTS, batch mode): the one miniature that covers two spaces. The bot puts its own on the middle of its two
spaces (`move_large_piece`) and the table's reading of the human's says head and tail; a move by hand is read with its tail, a tail that
is not next to the head is not trusted, and a setup places the tail on a free neighbouring space. The engine side is in
tests/test_large_fighter.py and tests/test_t_rex_effects.py."""
from __future__ import annotations

import pytest

from sparring.ai_medusa import Act
from sparring.tts.ui import Event
from test_batch import click
from test_d3_table_effects import bot_turn, build
from test_donatello_session import SPOTS


@pytest.fixture
def rig(request, tmp_path):
    bot, human = request.param
    session, table, game, fake, cfg, client = build(tmp_path, bot, human, (), **SPOTS)
    yield session, table, game, cfg
    client.close()
    fake.close()


def as_bot():
    return pytest.mark.parametrize("rig", [("t-rex", "she-hulk")], indirect=True)


def as_human():
    return pytest.mark.parametrize("rig", [("she-hulk", "t-rex")], indirect=True)


def two_spaces(game, rex):
    """A head and a free tail next to it, far from the other fighter."""
    foe = next(f for f in game.fighters.values() if f.owner != rex.owner)
    for head in sorted(game.board.spaces, reverse=True):
        if game.board.span(head, foe.pos) >= 3:
            for tail in sorted(game.board.adj[head]):
                if game.board.span(tail, foe.pos) >= 3:
                    return head, tail
    raise AssertionError("no room")


def put(game, table, cfg, rex, head, tail):
    rex.pos, rex.tail = head, tail
    name = cfg.nicknames[rex.fid]
    table.positions[name], table.tails[name] = head, tail


# ---------------------------------------------------------------- the bot's T. Rex

@as_bot()
def test_the_table_reads_the_bots_rex_with_both_spaces(rig):
    session, table, game, cfg = rig
    rex = game.hero(0)
    head, tail = two_spaces(game, rex)
    put(game, table, cfg, rex, head, tail)
    info = session._table_pieces()[rex.fid]
    assert (info["space"], info["tail"]) == (head, tail)
    assert session._large_guids() == [g for g in session._guids(rex.fid)]


@as_bot()
def test_the_bot_moves_its_rex_onto_both_spaces(rig):
    session, table, game, cfg = rig
    rex = game.hero(0)
    head, tail = two_spaces(game, rex)
    rex.pos, rex.tail = head, tail
    assert session._move_piece(rex.fid, head) is True
    assert table.large_moves[-1] == (cfg.nicknames[rex.fid], head, tail)
    assert (table.positions[cfg.nicknames[rex.fid]], table.tails[cfg.nicknames[rex.fid]]) == (head, tail)


@as_bot()
def test_a_one_space_piece_is_moved_as_before(rig):
    session, table, game, cfg = rig
    foe = game.hero(1)
    assert session._move_piece(foe.fid, game.board.adj[foe.pos].copy().pop()) is True
    assert table.large_moves == [] and cfg.nicknames[foe.fid] not in table.tails


@as_bot()
def test_the_bot_maneuver_projects_the_head_and_the_tail_the_engine_chose(rig):
    session, table, game, cfg = rig
    rex = game.hero(0)
    head, tail = two_spaces(game, rex)
    put(game, table, cfg, rex, head, tail)
    dest = sorted(game.legal_moves(rex, 1))[0]
    bot_turn(session, table, [Act("maneuver", moves={rex.fid: dest})])
    assert (rex.pos, rex.tail) != (head, tail)
    name = cfg.nicknames[rex.fid]
    assert (table.positions[name], table.tails.get(name)) == (rex.pos, rex.tail)
    assert game.board.adjacent(rex.pos, rex.tail)


@as_bot()
def test_a_move_the_bot_could_not_make_on_the_table_is_reported(rig):
    session, table, game, cfg = rig
    rex = game.hero(0)
    head, tail = two_spaces(game, rex)
    rex.pos, rex.tail = head, tail
    table.move_fails.add(session._guids(rex.fid)[0])
    assert session._move_piece(rex.fid, head) is False


# ---------------------------------------------------------------- the human's T. Rex

@as_human()
def test_a_move_by_hand_is_read_with_its_tail(rig):
    session, table, game, cfg = rig
    rex = game.hero(1)
    head, tail = two_spaces(game, rex)
    put(game, table, cfg, rex, head, tail)
    session.sync_positions()
    new_head = sorted(end[0] for end, origin in game.large_moves(rex, 1).items() if origin == rex.pos)[0]
    name = cfg.nicknames[rex.fid]
    old = (rex.pos, rex.tail)
    table.positions[name], table.tails[name] = new_head, rex.pos          # set off from the head: the tail takes the space it left
    session.sync_positions()
    assert (rex.pos, rex.tail) == (new_head, old[0]) and game.board.adjacent(rex.pos, rex.tail)


@as_human()
def test_a_tail_the_table_shows_in_the_wrong_place_is_not_trusted(rig):
    session, table, game, cfg = rig
    rex = game.hero(1)
    head, tail = two_spaces(game, rex)
    put(game, table, cfg, rex, head, tail)
    session.sync_positions()
    name = cfg.nicknames[rex.fid]
    far = next(s for s in sorted(game.board.spaces) if s not in game.board.adj[head] and s not in (head, tail) and s != game.hero(0).pos)
    table.tails[name] = far                                              # not next to the head: the engine keeps its own tail
    session.sync_positions()
    assert (rex.pos, rex.tail) == (head, tail)


@as_human()
def test_the_tail_alone_moved_by_hand_is_a_placement_of_the_tail(rig):
    session, table, game, cfg = rig
    rex = game.hero(1)
    head, tail = two_spaces(game, rex)
    put(game, table, cfg, rex, head, tail)
    session.sync_positions()
    other = next(s for s in sorted(game.board.adj[head]) if s != tail and s != game.hero(0).pos)
    table.tails[cfg.nicknames[rex.fid]] = other
    session.sync_positions()
    assert (rex.pos, rex.tail) == (head, other)


# ---------------------------------------------------------------- setup

@as_bot()
def test_a_large_fighter_put_on_a_starting_space_takes_a_free_neighbour_as_its_tail(rig):
    session, table, game, cfg = rig
    rex = game.hero(0)
    rex.pos, rex.tail = game.start_spaces[0], None
    session._seat_tail(rex)
    assert rex.tail is not None and game.board.adjacent(rex.pos, rex.tail) and rex.tail not in game.cells(game.hero(1))
    foe = game.hero(1)
    old = foe.tail
    session._seat_tail(foe)
    assert foe.tail == old                                               # one-space fighters never get one


@as_human()
def test_a_head_that_moved_with_no_readable_tail_gets_a_tail_next_to_it(rig):
    session, table, game, cfg = rig
    rex = game.hero(1)
    head, tail = two_spaces(game, rex)
    put(game, table, cfg, rex, head, tail)
    session.sync_positions()
    name = cfg.nicknames[rex.fid]
    new_head = sorted(end[0] for end, origin in game.large_moves(rex, 1).items() if origin == rex.pos)[0]
    table.positions[name] = new_head
    table.tails.pop(name)                                    # the table shows no tail at all
    session.sync_positions()
    assert rex.pos == new_head and rex.tail is not None and game.board.adjacent(rex.pos, rex.tail)
    far = next(s for s in sorted(game.board.spaces) if game.board.span(s, rex.pos) >= 2 and s != game.hero(0).pos
               and game.board.span(s, rex.tail) >= 1)
    table.tails[name] = far                                  # a tail nowhere near the new head
    new2 = sorted(end[0] for end, origin in game.large_moves(rex, 1).items() if origin == rex.pos)[0]
    table.positions[name] = new2
    session.sync_positions()
    assert rex.pos == new2 and game.board.adjacent(rex.pos, rex.tail)


@pytest.mark.parametrize("rig", [("the-ancient-leshen", "she-hulk")], indirect=True)
def test_the_dial_of_a_fighter_away_from_the_board_keeps_its_health(rig, monkeypatch):
    from sparring.tts import lua
    session, table, game, cfg = rig
    leshen = game.hero(0)
    leshen.hp = 9
    leshen.alive, leshen.off_board, leshen.pos = False, True, None          # Vanish into Murder: off the board, not defeated
    written = {}
    real = lua.set_health_dials
    monkeypatch.setattr(lua, "set_health_dials", lambda want: written.update(want) or real(want))
    session._put_dials(False)
    assert written[session.cfg.dials[leshen.fid]] == 9
