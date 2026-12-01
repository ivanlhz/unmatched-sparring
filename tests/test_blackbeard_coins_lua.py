"""Blackbeard's Treasury on the table: the Lua builders of `lua_blackbeard` on the lupa stub, with the REAL places of config/table.json.

The stub's doubloons behave like the ones of TTS, not like the kind ones a fake would give:
  - the three start as ONE object, a Custom_Token_Stack whose `getQuantity()` is 3 (a loose doubloon answers -1);
  - `takeObject` gives a new object with a new GUID that is still SPAWNING: it cannot be moved until a later message (`settle`), and taking the
    last-but-one leaves a stack object that may have changed its GUID (`RENAME_LAST`);
  - doubloons a player drops on each other are one stack with another GUID (`stack(..., guid="merged")`);
  - a doubloon a player holds has `held_by_color`;
  - TTS reports a Custom_Token as "Tile" or "Generic", so nothing may depend on the type."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from sparring import treasury_layout
from sparring.tts import lua, lua_blackbeard
from sparring.tts.hero_table import load_hero_table
from test_effects_bridge import rt, run, table_py  # noqa: F401  (rt is a fixture)

ROOT = Path(__file__).resolve().parent.parent
RAW = json.loads((ROOT / "config" / "table.json").read_text(encoding="utf-8"))
TABLE = load_hero_table("blackbeard")
TILE, STACK = TABLE.tokens["treasury_tile"], TABLE.tokens["doubloon_stack"]
COIN_URL = "https://steamusercontent-a.akamaihd.net/ugc/10375419225551068512/" + TABLE.treasury.coin_image + "/"
TILE_URL = "https://steamusercontent-a.akamaihd.net/ugc/17564413148377392152/" + TABLE.treasury.tile_image + "/"
SIDES = ("bot", "human")

COIN_LUA = """
COIN_SERIAL = 0
function mkcoin(t)
  local c = mkobj({guid = t.guid, type = t.type or 'Tile', name = t.name or 'Doubloon', pos = Vector(t.x, t.y or 1.8, t.z)})
  c.qty = t.qty or 1
  c.image = t.image or COIN_URL
  c.getQuantity = function() return c.qty > 1 and c.qty or -1 end
  c.getCustomObject = function() return {image = c.image} end
  local set = c.setPosition
  c.setPosition = function(p) assert(not c.spawning, 'an object that is still spawning cannot be moved') set(p) end
  c.takeObject = function(p)
    assert(c.qty > 1, 'takeObject: not a stack')
    assert(p.guid == nil and p.index == nil, 'a stack gives its top object: no guid, no index')
    c.qty = c.qty - 1
    COIN_SERIAL = COIN_SERIAL + 1
    local n = mkcoin({guid = 'taken' .. COIN_SERIAL, x = p.position.x, y = p.position.y, z = p.position.z, image = c.image})
    n.spawning = true
    if c.qty == 1 and RENAME_LAST then c.guid = 'last' .. COIN_SERIAL end
    return n
  end
  return c
end
function settle() for _, o in ipairs(OBJECTS) do o.spawning = nil end end
"""


def spec_of(side):
    return treasury_layout.spec(RAW, side, TABLE)


def stub(rt, side="human", tile=True, stack=3):
    """The table as Prepare leaves it: the chest in the Box's slot and the whole stack on the middle place of the row."""
    spec = spec_of(side)
    rt.execute(f"COIN_URL = '{COIN_URL}'\n" + COIN_LUA)
    rt.execute("SEATED = {White = true}")
    if tile:
        rt.execute(f"local t = mkobj({{guid = '{TILE}', type = 'Tile', name = 'Treasury', pos = Vector({spec.spot[0]}, 1.76, {spec.spot[1]})}})\n"
                   f"t.getCustomObject = function() return {{image = '{TILE_URL}'}} end")
    if stack:
        coin(rt, STACK, spec.coin_spots[1], qty=stack)
    return spec


def coin(rt, guid, at, qty=1, **kw):
    extra = "".join(f", {k} = '{v}'" for k, v in kw.items())
    rt.execute(f"mkcoin({{guid = '{guid}', x = {at[0]}, z = {at[-1]}, qty = {qty}{extra}}})")


def make_zone(rt, spec, candidates=(), recenter=False, avoid=()):
    return run(rt, lua_blackbeard.treasury_zone(list(candidates), TILE, tile_name=TABLE.treasury.tile_name, tile_image=TABLE.treasury.tile_image,
                                                spot=spec.spot, size=spec.size, recenter=recenter, avoid=list(avoid)))


def coins_of(spec, zone):
    return lua_blackbeard.Coins(TABLE.treasury.coin_name, STACK, TABLE.treasury.coin_image, zone, spec.rect)


def put(rt, spec, zone, treasury):
    out = run(rt, lua_blackbeard.set_doubloons(coins_of(spec, zone), treasury, spec.coin_spots, ["White", "Green"]))
    rt.execute("settle()")                      # the next message finds what `takeObject` spawned
    return out


def read(rt, spec, zone):
    return run(rt, lua_blackbeard.read_treasury(coins_of(spec, zone)))


def doubloons(rt):
    """(GUID, x, z, quantity) of every doubloon object on the table."""
    rows = table_py(rt, """(function()
  local out = {}
  for _, o in ipairs(getObjects()) do
    if o.image == COIN_URL then out[#out + 1] = {o.guid, o.pos.x, o.pos.z, o.qty} end
  end
  return out
end)()""")
    return [tuple(r) for r in rows] if rows else []


def inside(spec, x, z):
    cx, cz, hx, hz = spec.rect
    return abs(x - cx) <= hx and abs(z - cz) <= hz


def ready(rt, side="human", **kw):
    spec = stub(rt, side, **kw)
    return spec, make_zone(rt, spec)["guid"]


# ---------------------------------------------------------------- the zone under the chest

@pytest.mark.parametrize("side", SIDES)
def test_the_zone_is_made_under_the_chest_where_it_lies_with_the_footprint_of_the_box_s_slot_and_carries_its_name(rt, side):  # noqa: F811
    spec = stub(rt, side)
    out = make_zone(rt, spec)
    zone = rt.globals().getObjectFromGUID(out["guid"])
    assert (out["status"], out["tile"]) == ("created", True) and zone.type == "Scripting" and zone.name == lua_blackbeard.ZONE_NAME
    assert (zone.pos.x, zone.pos.z) == pytest.approx(spec.spot) and (zone.scale.x, zone.scale.z) == pytest.approx(spec.size)
    assert (zone.pos.y, zone.scale.y) == (lua.BOX_ZONE_Y, lua.BOX_ZONE_HEIGHT)


def test_a_chest_that_was_never_laid_out_gets_its_zone_where_it_lies_and_one_still_in_the_bag_where_prepare_lays_it(rt):  # noqa: F811
    spec = stub(rt)
    rt.execute(f"getObjectFromGUID('{TILE}').pos = Vector(3.0, 1.7, -4.0)")
    out = make_zone(rt, spec)
    assert (out["x"], out["z"], out["tile"]) == (3.0, -4.0, True)
    rt.execute(f"getObjectFromGUID('{TILE}').destruct(); getObjectFromGUID('{out['guid']}').destruct()")
    out = make_zone(rt, spec)
    assert (out["x"], out["z"]) == pytest.approx(spec.spot) and out["tile"] is False and out["status"] == "created"


def test_the_chest_is_found_by_its_nickname_or_image_when_its_guid_is_another(rt):  # noqa: F811
    spec = stub(rt)
    rt.execute(f"local t = getObjectFromGUID('{TILE}'); t.guid = 'copy01'; t.pos = Vector(2.0, 1.7, 9.0)")
    assert (make_zone(rt, spec)["x"], ) == (2.0, )
    rt.execute("getObjectFromGUID('copy01').name = ''")
    out = make_zone(rt, spec, recenter=True)
    assert out["tile"] is True and out["x"] == 2.0, "the image alone still tells it"


def test_a_saved_zone_is_used_one_of_an_earlier_run_is_adopted_by_its_name_and_none_is_duplicated(rt):  # noqa: F811
    spec = stub(rt)
    first = make_zone(rt, spec)["guid"]
    assert make_zone(rt, spec, candidates=[first])["status"] == "found"
    assert make_zone(rt, spec) == {"guid": first, "status": "adopted", "tile": True, "x": pytest.approx(spec.spot[0]), "z": pytest.approx(spec.spot[1])}
    assert len(rt.globals().SPAWNS) == 1
    other = make_zone(rt, spec, avoid=[first])
    assert other["status"] == "created" and other["guid"] != first, "a zone that is somebody else's is never taken"


def test_a_new_game_moves_the_zone_under_a_chest_that_lies_elsewhere_and_a_resume_leaves_it(rt):  # noqa: F811
    spec = stub(rt)
    guid = make_zone(rt, spec)["guid"]
    rt.execute(f"getObjectFromGUID('{TILE}').pos = Vector(-2.0, 1.7, 9.0)")
    kept = make_zone(rt, spec, candidates=[guid])
    assert (kept["status"], kept["tile"]) == ("found", False) and kept["x"] == pytest.approx(spec.spot[0])
    moved = make_zone(rt, spec, candidates=[guid], recenter=True)
    assert (moved["status"], moved["tile"], moved["x"], moved["z"]) == ("moved", True, -2.0, 9.0)


def test_a_chest_larger_than_the_slot_s_footprint_gets_a_zone_that_covers_it(rt):  # noqa: F811
    spec = stub(rt)
    rt.execute(f"getObjectFromGUID('{TILE}').getBounds = function() return {{size = Vector(5.0, 0.2, 1.0)}} end")
    zone = rt.globals().getObjectFromGUID(make_zone(rt, spec)["guid"])
    assert zone.scale.x == pytest.approx(5.0 + lua.BOX_ZONE_MARGIN) and zone.scale.z == pytest.approx(spec.size[1])


# ---------------------------------------------------------------- the bot moves the doubloons

@pytest.mark.parametrize("side", SIDES)
def test_the_start_of_a_game_takes_one_doubloon_out_of_the_whole_stack_into_the_zone(rt, side):  # noqa: F811
    spec, zone = ready(rt, side)
    out = put(rt, spec, zone, 1)
    assert (out["zone"], out["total"], out["treasury"], out["held"], out["moved"]) == (True, 3, 1, 2, 1)
    coins = doubloons(rt)
    assert sorted(q for *_, q in coins) == [1, 2], "ONE object left the stack; the stack keeps the two he holds"
    taken = next(c for c in coins if c[3] == 1)
    assert taken[0] != STACK and inside(spec, taken[1], taken[2])
    assert read(rt, spec, zone)["treasury"] == 1 and read(rt, spec, zone)["total"] == 3


def test_a_doubloon_taken_out_of_the_stack_is_laid_by_take_object_and_never_moved_while_it_spawns(rt):  # noqa: F811
    spec, zone = ready(rt)
    out = run(rt, lua_blackbeard.set_doubloons(coins_of(spec, zone), 2, spec.coin_spots, ["White"]))        # no settle: the same message
    assert out["moved"] == 2 and all(o.spawning for o in rt.globals().getObjects().values() if str(o.guid).startswith("taken"))
    places = [(x, z) for g, x, z, q in doubloons(rt) if g.startswith("taken")]
    assert len(set(places)) == 2 and all(inside(spec, x, z) for x, z in places), "side by side on the chest, never on each other"


def test_the_table_already_showing_the_count_moves_nothing_and_pings_nothing(rt):  # noqa: F811
    spec, zone = ready(rt)
    put(rt, spec, zone, 1)
    before = doubloons(rt)
    rt.execute("TIMERS = {}; PINGS = {}")
    out = put(rt, spec, zone, 1)
    rt.execute("for _, f in ipairs(TIMERS) do f() end")
    assert out["moved"] == 0 and doubloons(rt) == before and not table_py(rt, "PINGS")


def test_a_doubloon_leaves_the_treasury_for_a_free_place_of_his_row_not_onto_the_stack(rt):  # noqa: F811
    spec, zone = ready(rt)
    put(rt, spec, zone, 1)
    out = put(rt, spec, zone, 0)
    assert (out["treasury"], out["held"], out["moved"]) == (0, 3, 1) and read(rt, spec, zone)["treasury"] == 0
    loose = next(c for c in doubloons(rt) if c[3] == 1)
    row = {(round(p[0], 2), round(p[2], 2)) for p in spec.coin_spots}
    assert (round(loose[1], 2), round(loose[2], 2)) in row - {(round(spec.coin_spots[1][0], 2), round(spec.coin_spots[1][2], 2))}


def test_the_treasury_takes_all_three_a_stack_that_goes_whole_moves_as_one_object(rt):  # noqa: F811
    spec, zone = ready(rt)
    put(rt, spec, zone, 1)
    spawned = rt.eval("COIN_SERIAL")
    out = put(rt, spec, zone, 3)
    assert (out["treasury"], out["moved"]) == (3, 2) and rt.eval("COIN_SERIAL") == spawned, "the two left in the stack go together: nothing is taken apart"
    assert all(inside(spec, x, z) for _, x, z, _ in doubloons(rt)) and read(rt, spec, zone) == {
        "zone": True, "total": 3, "treasury": 3, "held": 0, "in_hand": 0, "at": {"x": pytest.approx(spec.spot[0]), "z": pytest.approx(spec.spot[1])}}
    back = put(rt, spec, zone, 0)
    assert back["moved"] == 3 and not any(inside(spec, x, z) for _, x, z, _ in doubloons(rt))
    assert len({(round(x, 2), round(z, 2)) for _, x, z, _ in doubloons(rt)}) == 2, "the loose one and the stack on two places of his row"


def test_the_last_of_a_stack_with_another_guid_is_still_a_doubloon(rt):  # noqa: F811
    spec, zone = ready(rt)
    rt.execute("RENAME_LAST = true")
    put(rt, spec, zone, 2)
    assert STACK not in {g for g, *_ in doubloons(rt)}, "the stack's GUID is gone with its last-but-one doubloon"
    assert read(rt, spec, zone)["treasury"] == 2 and put(rt, spec, zone, 0)["treasury"] == 0 and read(rt, spec, zone)["total"] == 3


def test_doubloons_the_player_dropped_on_each_other_inside_the_zone_are_a_stack_that_counts_by_its_quantity(rt):  # noqa: F811
    spec, zone = ready(rt, stack=0)
    coin(rt, "merged", spec.spot, qty=2)                         # two dropped on each other on the chest: one object, another GUID
    coin(rt, "loose1", spec.coin_spots[0])
    assert read(rt, spec, zone)["treasury"] == 2
    out = put(rt, spec, zone, 1)                                 # one of the two has to come out: the stack is taken apart
    assert (out["treasury"], out["moved"]) == (1, 1) and read(rt, spec, zone) | {"at": None} == {
        "zone": True, "total": 3, "treasury": 1, "held": 2, "in_hand": 0, "at": None}
    places = {(round(x, 2), round(z, 2)) for g, x, z, _ in doubloons(rt) if not inside(spec, x, z)}
    assert len(places) == 2, "the one that came out did not land on the one already there"


def test_a_doubloon_is_told_by_its_image_when_somebody_renamed_it_and_nothing_else_named_like_it_counts(rt):  # noqa: F811
    spec, zone = ready(rt, stack=0)
    coin(rt, "c1", spec.spot, name="")
    coin(rt, "c2", spec.coin_spots[0])
    coin(rt, "c3", spec.coin_spots[2])
    rt.execute(f"mkobj({{guid = 'card01', type = 'Card', name = 'Doubloon', cid = 205, pos = Vector({spec.spot[0]}, 2, {spec.spot[1]})}})")
    coin(rt, "other", spec.spot, name="Treasury", image="https://img.test/other")
    assert read(rt, spec, zone) | {"at": None} == {"zone": True, "total": 3, "treasury": 1, "held": 2, "in_hand": 0, "at": None}


def test_a_doubloon_in_the_player_s_hand_is_not_counted_and_the_bot_moves_nothing(rt):  # noqa: F811
    spec, zone = ready(rt, stack=0)
    coin(rt, "c1", spec.spot)
    coin(rt, "c2", spec.coin_spots[0])
    coin(rt, "c3", spec.spot)
    rt.execute("getObjectFromGUID('c3').held_by_color = 'White'")
    assert read(rt, spec, zone) | {"at": None} == {"zone": True, "total": 2, "treasury": 1, "held": 1, "in_hand": 1, "at": None}
    before = doubloons(rt)
    out = put(rt, spec, zone, 0)
    assert out["refused"] is True and out["moved"] == 0 and doubloons(rt) == before


def test_a_fourth_doubloon_on_the_table_is_reported_and_nothing_is_moved(rt):  # noqa: F811
    spec, zone = ready(rt)
    coin(rt, "extra1", (0.0, 0.0))
    out = put(rt, spec, zone, 1)
    assert (out["refused"], out["total"], out["moved"]) == (True, 4, 0) and read(rt, spec, zone)["total"] == 4


def test_no_doubloon_on_the_table_changes_nothing(rt):  # noqa: F811
    spec, zone = ready(rt, stack=0)
    out = put(rt, spec, zone, 1)
    assert (out["total"], out["moved"], out["refused"]) == (0, 0, True)


def test_the_chest_is_pinged_once_when_doubloons_moved(rt):  # noqa: F811
    spec, zone = ready(rt)
    put(rt, spec, zone, 2)
    rt.execute("for _, f in ipairs(TIMERS) do f() end TIMERS = {}")
    pings = table_py(rt, "PINGS")
    assert len(pings) == 1 and pings[0]["color"] == "White" and (pings[0]["x"], pings[0]["z"]) == pytest.approx(spec.spot)


def test_the_zone_is_where_the_doubloons_count_wherever_it_was_made(rt):  # noqa: F811
    spec = stub(rt)
    rt.execute(f"getObjectFromGUID('{TILE}').pos = Vector(3.0, 1.7, -4.0)")       # never laid out: the zone follows the chest
    zone = make_zone(rt, spec)["guid"]
    put(rt, spec, zone, 1)
    taken = next(c for c in doubloons(rt) if c[3] == 1)
    assert abs(taken[1] - 3.0) <= spec.size[0] / 2 and abs(taken[2] + 4.0) <= spec.size[1] / 2 and read(rt, spec, zone)["treasury"] == 1
    assert read(rt, spec, zone)["at"] == {"x": 3.0, "z": -4.0}


def test_with_no_zone_on_the_table_the_planned_rectangle_counts_and_the_reply_says_so(rt):  # noqa: F811
    spec, zone = ready(rt)
    rt.execute(f"getObjectFromGUID('{zone}').destruct()")
    for known in (zone, None):
        out = put(rt, spec, known, 1)
        assert (out["zone"], out["treasury"], out["total"]) == (False, 1, 3)
        assert read(rt, spec, known) | {"at": None} == {"zone": False, "total": 3, "treasury": 1, "held": 2, "in_hand": 0, "at": None}


def test_a_doubloon_on_the_edge_counts_by_its_centre(rt):  # noqa: F811
    spec, zone = ready(rt, stack=0)
    cx, cz, hx, hz = spec.rect
    coin(rt, "c1", (cx + hx - 0.01, cz))
    coin(rt, "c2", (cx + hx + 0.01, cz))
    coin(rt, "c3", spec.coin_spots[0])
    assert read(rt, spec, zone)["treasury"] == 1


def test_the_treasury_is_between_zero_and_three_and_the_row_has_three_places():
    spec = spec_of("human")
    coins = coins_of(spec, None)
    for bad in (-1, 4, True, 1.5):
        with pytest.raises(ValueError):
            lua_blackbeard.set_doubloons(coins, bad, spec.coin_spots, ["Blue"])
    with pytest.raises(ValueError):
        lua_blackbeard.set_doubloons(coins, 1, spec.coin_spots[:2], ["Blue"])
    with pytest.raises(ValueError):
        lua_blackbeard.read_treasury(lua_blackbeard.Coins("Doubloon", STACK, "not-a-key", None, spec.rect))


def test_no_script_of_the_treasury_uses_what_exists_only_from_lua_5_3():
    """TTS runs MoonSharp (Lua 5.2): no two-argument math.atan, no integer division `//`, math.tointeger, utf8 or goto."""
    spec = spec_of("bot")
    coins = coins_of(spec, "abc123")
    scripts = [lua_blackbeard.treasury_zone([], TILE, tile_name="Treasury", tile_image=TABLE.treasury.tile_image, spot=spec.spot, size=spec.size),
               lua_blackbeard.set_doubloons(coins, 1, spec.coin_spots, ["Blue"]), lua_blackbeard.read_treasury(coins)]
    for script in scripts:
        assert lua.is_sendable(script)
        code = re.sub(r'"[^"\\\n]*"', '""', script)
        assert not re.search(r"math\.atan\s*\([^()]*,", code) and not re.search(r"//|math\.tointeger|utf8|\bgoto\b", code)


# ---------------------------------------------------------------- Clean table

def test_clean_table_removes_the_treasury_zone_the_chest_and_every_doubloon_whatever_its_guid_and_no_other_zone(rt):  # noqa: F811
    from sparring import player_setup
    spec, zone = ready(rt)
    put(rt, spec, zone, 2)                                       # two doubloons out of the stack: new GUIDs, found by nickname
    rt.execute("mkobj({guid = 'otherz', type = 'Scripting', name = '', cx = 9, cz = 9, hw = 1, hd = 1, pos = Vector(9, 4, 9)})")
    res = run(rt, player_setup.clear_script(RAW))
    left = {o.guid for o in rt.globals().getObjects().values()}
    assert left == {"otherz"} and res["zones"] == 1 and res["objects"] == 4, "the chest and three doubloon objects; the bot's own zone only"
