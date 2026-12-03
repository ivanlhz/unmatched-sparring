"""A large fighter's miniature on the Lua stub: the read says head and tail from the two nearest spaces and the way the model faces
(`piece_spaces_by_guid(large=)`, the snapshot) and the move puts it on the middle of its two spaces turned to the head."""
import math

from sparring.board import Board
from sparring.tts import lua
from test_effects_bridge import rt, run  # noqa: F401  (rt is a fixture)

BOARD = Board.load("bprd-hq")


def anchor(space):
    return BOARD.spaces[space].local


def pair():
    for a in sorted(BOARD.spaces):
        for b in sorted(BOARD.adj[a]):
            return a, b


def put(rt, guid, x, z, yaw):
    rt.execute(f"mkobj({{guid = '{lua.board_guid(BOARD)}', type = 'Board', locked = true}});"
               f"mkobj({{guid = '{guid}', type = 'Figurine', pos = Vector({x}, 1, {z}), rot = Vector(0, {yaw}, 0)}})")


def facing(a, b):
    """The yaw that makes the model look from b towards a."""
    (ax, az), (bx, bz) = anchor(a), anchor(b)
    return math.degrees(math.atan2(ax - bx, az - bz))


def test_read_and_move_agree(rt):
    head, tail = pair()
    (hx, hz), (tx, tz) = anchor(head), anchor(tail)
    put(rt, "rex", (hx + tx) / 2, (hz + tz) / 2, facing(head, tail))
    got = run(rt, lua.piece_spaces_by_guid(BOARD, ["rex"], large=("rex",)))["rex"]
    assert (got["space"], got["tail"]) == (head, tail) and got["dist"] < 0.01
    put_back = run(rt, lua.move_large_piece(BOARD, "rex", tail, head))
    assert put_back["moved"] == "rex"
    got = run(rt, lua.piece_spaces_by_guid(BOARD, ["rex"], large=("rex",)))["rex"]
    assert (got["space"], got["tail"]) == (tail, head) and got["dist"] < 0.01
    plain = run(rt, lua.piece_spaces_by_guid(BOARD, ["rex"]))["rex"]
    assert "tail" not in plain


def test_a_one_space_piece_is_read_as_before(rt):
    x, z = anchor(3)
    put(rt, "p", x, z, 0)
    assert run(rt, lua.piece_spaces_by_guid(BOARD, ["p"]))["p"]["space"] == 3


def test_an_unknown_space_is_refused():
    import pytest
    with pytest.raises(ValueError):
        lua.move_large_piece(BOARD, "rex", 999, 0)
