"""Shredder's Foot soldiers on the table, run on the Lua stub: a token from the stack laid at the middle of a path (`place_foot`), every Foot soldier
read with the path whose middle is nearest (`read_foot`) and one taken off the table (`remove_foot`)."""
import pytest

from sparring.board import Board
from sparring.tts import lua, lua_foot
from test_effects_bridge import rt, run  # noqa: F401  (rt is a fixture)

BOARD = Board.load("bprd-hq")
KEY = "6E20BFA79EB6D556A2B065FFE550FDDCA62C3E25"
EDGE = (0, sorted(BOARD.adj[0])[0])
OTHER = (EDGE[1], sorted(BOARD.adj[EDGE[1]] - {0})[0])


def setup_board(rt):
    rt.execute(f"mkobj({{guid = '{lua.board_guid(BOARD)}', type = 'Board', locked = true}})")


def middle(edge):
    (ax, az), (bx, bz) = BOARD.spaces[edge[0]].local, BOARD.spaces[edge[1]].local
    return (ax + bx) / 2, (az + bz) / 2


def token(rt, guid, edge, key=KEY, dx=0.0, qty=None):
    x, z = middle(edge)
    extra = f"o.getQuantity = function() return {qty} end;" if qty else ""
    rt.execute(f"local o = mkobj({{guid = '{guid}', type = 'Tile', pos = Vector({x + dx}, 1, {z})}});"
               f"o.getCustomObject = function() return {{image = 'https://x.test/ugc/1/{key}/'}} end; {extra}")


def test_a_soldier_from_the_stack_is_laid_at_the_middle_of_the_path(rt):
    setup_board(rt)
    rt.execute("mkobj({guid = 'ac5973', type = 'Bag', items = {{guid = 'f1'}}, pos = Vector(50, 1, 50)})")
    out = run(rt, lua_foot.place_foot(BOARD, "ac5973", EDGE))
    assert out["taken"] == "f1" and out["via"] == "takeObject"
    pos = rt.eval("getObjectFromGUID('f1').getPosition()")
    x, z = middle(EDGE)
    assert abs(pos.x - x) < 1e-6 and abs(pos.z - z) < 1e-6 and pos.y > 1


def test_a_single_token_is_cloned_and_a_missing_source_gives_nothing(rt):
    setup_board(rt)
    rt.execute("mkobj({guid = 'ac5973', type = 'Tile', pos = Vector(50, 1, 50)})")
    assert run(rt, lua_foot.place_foot(BOARD, "ac5973", EDGE))["via"] == "clone"
    assert run(rt, lua_foot.place_foot(BOARD, "zzz", EDGE)) == {"taken": False}


def test_two_spaces_that_are_not_a_path_are_refused():
    far = next(s for s in BOARD.spaces if s != 0 and s not in BOARD.adj[0])
    for bad in ((0, 999), (0, far)):
        with pytest.raises(ValueError):
            lua_foot.place_foot(BOARD, "ac5973", bad)


def test_every_soldier_is_read_with_the_path_it_lies_on(rt):
    setup_board(rt)
    token(rt, "a1", EDGE)
    token(rt, "a2", OTHER, dx=0.05)
    out = run(rt, lua_foot.read_foot(BOARD, KEY))
    got = {t["guid"]: tuple(sorted((t["a"], t["b"]))) for t in out["tokens"]}
    assert got == {"a1": tuple(sorted(EDGE)), "a2": tuple(sorted(OTHER))} and out["stacks"] == 0
    assert all(t["dist"] < 0.1 for t in out["tokens"])


def test_the_supply_stack_is_counted_and_not_read_as_a_soldier(rt):
    setup_board(rt)
    token(rt, "supply", EDGE, qty=20)
    token(rt, "t1", OTHER)
    out = run(rt, lua_foot.read_foot(BOARD, KEY))
    assert [t["guid"] for t in out["tokens"]] == ["t1"] and out["stacks"] == 1


def test_other_pictures_cards_and_bags_are_ignored(rt):
    setup_board(rt)
    token(rt, "other", EDGE, key="A" * 40)
    rt.execute("mkobj({guid = 'bag1', type = 'Bag', pos = Vector(1, 1, 1)})")
    assert run(rt, lua_foot.read_foot(BOARD, KEY)) == {"tokens": [], "stacks": 0}


def test_no_board_on_the_table_reads_nothing(rt):
    assert run(rt, lua_foot.read_foot(BOARD, KEY)) == {"no_board": True}


def test_the_soldier_on_a_path_goes_back_into_the_stack_and_the_others_stay(rt):
    setup_board(rt)
    rt.execute("""local stack = mkobj({guid = 'ac5973', type = 'Bag', pos = Vector(50, 1, 50)})
stack.putObject = function(x)
  PUT = x.guid
  for i, y in ipairs(OBJECTS) do if y == x then table.remove(OBJECTS, i) break end end
end""")
    token(rt, "a1", EDGE)
    token(rt, "a2", OTHER)
    assert run(rt, lua_foot.remove_foot(BOARD, KEY, EDGE, "ac5973")) == {"removed": "a1"}
    assert rt.eval("PUT") == "a1", "put back in the stack, not destroyed"
    assert [t["guid"] for t in run(rt, lua_foot.read_foot(BOARD, KEY))["tokens"]] == ["a2"]


def test_no_soldier_near_the_path_removes_nothing(rt):
    setup_board(rt)
    token(rt, "a2", OTHER)
    assert run(rt, lua_foot.remove_foot(BOARD, KEY, EDGE)) == {"removed": False}


def test_without_a_stack_the_soldier_is_destroyed(rt):
    setup_board(rt)
    token(rt, "a1", EDGE)
    assert run(rt, lua_foot.remove_foot(BOARD, KEY, EDGE)) == {"removed": "a1"}
    assert run(rt, lua_foot.read_foot(BOARD, KEY))["tokens"] == []


def test_the_image_key_is_validated():
    for bad in ("", "xyz", KEY[:-1], KEY + "0", "G" * 40):
        for build in (lambda k: lua_foot.read_foot(BOARD, k), lambda k: lua_foot.remove_foot(BOARD, k, EDGE)):
            with pytest.raises(ValueError):
                build(bad)


def test_the_scripts_are_sendable():
    for script in (lua_foot.read_foot(BOARD, KEY), lua_foot.place_foot(BOARD, "ac5973", EDGE), lua_foot.remove_foot(BOARD, KEY, EDGE, "ac5973")):
        assert lua.is_sendable(script)
