"""Little Red's Basket on the table without a session: the loose card of her bag is a token the pre-game gate lays down with her other
objects, and its resting place on each side is INSIDE that side's discard zone (the Basket starts in her discard pile). The spots are estimates
from config/table.json (verify live, docs/live-checklist.md)."""
from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from sparring import box_layout, table_layout
from sparring.tts import lua
from sparring.tts.hero_table import load_hero_table

ROOT = Path(__file__).resolve().parent.parent
RAW = json.loads((ROOT / "config" / "table.json").read_text(encoding="utf-8"))
LITTLE_RED = load_hero_table("little-red-riding-hood")
BASKET = "51f3b8"
ZONES = {"bot": RAW["bot_discard_bounds"], "human": RAW["human_discard_bounds"]}


def inside(bounds, x: float, z: float) -> bool:
    """The same test as `Session._in_discard_zone`: the centre falls inside the rotated rectangle."""
    cx, cz, sx, sz, rot = bounds
    t = math.radians(rot)
    dx, dz = x - cx, z - cz
    lx, lz = dx * math.cos(t) - dz * math.sin(t), dx * math.sin(t) + dz * math.cos(t)
    return abs(lx) <= sx / 2 and abs(lz) <= sz / 2


def test_the_basket_is_a_token_of_her_bag_and_not_a_card_of_her_deck():
    assert LITTLE_RED.tokens == {"basket": BASKET}
    assert BASKET not in {g for g in (LITTLE_RED.deck_guid, *(p for f in LITTLE_RED.fighters.values() for p in f.pieces))}
    assert LITTLE_RED.card_ids == (17700, 17729)            # the Basket is CardID 17600 of a one-image sheet: outside her range


@pytest.mark.parametrize("side", ["bot", "human"])
def test_the_gate_lays_the_basket_down_on_its_slot_next_to_her_deck_and_outside_the_discard_zone(side):
    plan = table_layout.plan(RAW, side, LITTLE_RED)
    placed = [p for p in plan.placements if BASKET in p.guids]
    assert len(placed) == 1 and placed[0].role == "tokens" and BASKET not in plan.unplaced
    x, y, z = placed[0].slot.pos
    kx, kz = RAW[f"{side}_deck_spot"]
    assert 2.0 <= math.hypot(x - kx, z - kz) <= 3.5, (side, x, z)                 # next to the deck, not a zone's corner away
    assert not inside(ZONES[side], x, z), (side, x, z)                             # the card on it is read from the slot, not from the zone


def grid_slots():
    """The slots of the bot's discard grid, as `Session._grid_slots` lays them out."""
    x0, _, z0 = RAW["bot_discard_spot"]
    dx, dz = RAW["bot_discard_step"]
    kx, kz = RAW["bot_deck_spot"]
    cols = 8
    return [(x0 + col * dx, z0 + row * dz) for i in range(cols * RAW["bot_discard_rows"]) for col, row in [divmod(i, RAW["bot_discard_rows"])]
            if inside(ZONES["bot"], x0 + col * dx, z0 + row * dz) and (x0 + col * dx - kx) ** 2 + (z0 + row * dz - kz) ** 2 > 9.0]


def test_the_bots_basket_lies_off_every_slot_of_its_discard_grid():
    slot, = table_layout.own_token_slots("bot", LITTLE_RED, "basket")
    assert min(math.hypot(slot.pos[0] - x, slot.pos[2] - z) for x, z in grid_slots()) >= 3.0


@pytest.mark.parametrize("side", ["bot", "human"])
def test_the_basket_overlaps_nothing_of_her_layout_and_stays_on_the_table_and_off_the_hand_zones(side):
    """Her character card, her life dial, her two miniatures and the Huntsman's dial are where the layout lays them: the card that rests on the Basket
    must not hang over any of them, nor over a hand zone or the table's edge."""
    slot, = table_layout.own_token_slots(side, LITTLE_RED, "basket")
    geo = box_layout.seat_geo(RAW, side, pieces=2)
    rect = (slot.pos[0], slot.pos[2], *box_layout.card_half(slot.rot[1]))
    dials = [(s["pos"][0], s["pos"][2], box_layout.DIAL_HALF, box_layout.DIAL_HALF) for s in RAW["layout"][side]["sidekick_dials"]]
    for other in (*geo.keep, *dials):
        assert box_layout._overlap(rect, other) == 0.0, (side, other)
    assert box_layout._crowd(rect, [(RAW["hand_edge"] + 40, 0.0, 40.0, 80.0), (-RAW["hand_edge"] - 40, 0.0, 40.0, 80.0)], box_layout.TABLE_LIMITS) == 0.0


def test_the_basket_is_beyond_the_draw_decks_search_radius():
    """The deck is found (and its last loose card) within `deck_radius` of its spot: the Basket's slot is beyond it, so a card on the Basket is never taken for the deck."""
    for side in ("bot", "human"):
        slot, = table_layout.own_token_slots(side, LITTLE_RED, "basket")
        kx, kz = RAW[f"{side}_deck_spot"]
        assert math.hypot(slot.pos[0] - kx, slot.pos[2] - kz) > lua.DECK_RADIUS


def test_every_object_of_her_bag_has_a_place_on_both_sides():
    for side in ("bot", "human"):
        plan = table_layout.plan(RAW, side, LITTLE_RED)
        assert plan.unplaced == [], side
        placed = {g for p in plan.placements for g in p.guids}
        assert {BASKET, "eb1971", "83d1f2", "ca8e35", "091f30"} <= placed


# ---------------------------------------------------------------- the Lua that puts the Basket back on its own spot (the lupa stub of TTS)

from sparring.tts import lua_little_red                              # noqa: E402
from test_effects_bridge import rt, run, table_py                    # noqa: E402,F401  (rt is a fixture)

SPOT = (5.13, 2.0, 20.8)
ROT = (0, 90, 0)
HERS = (("https://img.test/lr/face", "https://img.test/lr/back"),)
RANGE = (17700, 17729)
PILE = (17.5, 2.0, -14.0)                                          # where the bot's pile lies (the first slot of its grid)


def basket_on_table(rt, x, z):
    rt.execute(f"mkobj({{guid = '{BASKET}', type = 'Card', owner = 'basket', cid = 17600, pos = Vector({x}, 2.0, {z})}})")


def aside(rt, dump_zone=None):
    return run(rt, lua_little_red.basket_aside(BASKET, SPOT, ROT, dump_zone))


def where(rt, guid=BASKET):
    return table_py(rt, f"""(function() local o = getObjectFromGUID('{guid}'); return {{o.pos.x, o.pos.y, o.pos.z, o.moved_count or 0}} end)()""")


def card(rt, cid, x, z, y=2.0, owner="lr"):
    rt.execute(f"mkobj({{guid = 'c{cid}', type = 'Card', owner = '{owner}', cid = {cid}, pos = Vector({x}, {y}, {z})}})")


def merged(rt, *cids, x=SPOT[0], z=SPOT[2]):
    """What TTS may make of a card that comes to rest on the Basket: ONE Deck at the slot that holds the Basket and the cards (GUIDs kept in its data)."""
    cards = [f"{{cid = 17600, guid = '{BASKET}', owner = 'basket'}}"] + [f"{{cid = {c}, guid = 'c{c}', owner = 'lr'}}" for c in cids]
    rt.execute(f"mkobj({{guid = 'merged1', type = 'Deck', pos = Vector({x}, 2.0, {z}), is_face_down = false, cards = {{{', '.join(cards)}}}}})")


def settle(rt, top, evict=None, lift=None, dump_zone=None, dump_ids=()):
    return run(rt, lua_little_red.basket_settle(BASKET, SPOT, ROT, top, evict or {}, identity=HERS, id_range=RANGE, evict_rot_y=90.0, lift=lift, dump_zone=dump_zone, dump_ids=dump_ids))


def read(rt):
    return run(rt, lua_little_red.basket_read(BASKET, SPOT))


def ids_of(rows):
    return sorted(r["id"] for r in rows)


def test_a_loose_basket_lying_elsewhere_is_laid_on_its_own_spot(rt):
    basket_on_table(rt, 17.5, -14.0)                                  # on the first slot of the grid
    assert aside(rt) == {"found": True, "taken": False, "moved": True}
    x, y, z, _ = where(rt)
    assert (round(x, 2), round(y, 2), round(z, 2)) == SPOT


def test_a_basket_already_on_its_spot_is_left_alone(rt):
    basket_on_table(rt, 5.2, 20.1)
    assert aside(rt) == {"found": True, "taken": False, "moved": False}
    assert where(rt)[3] == 0


def test_a_basket_inside_the_pile_deck_is_taken_out_onto_its_spot(rt):
    rt.execute(f"""
local deck = mkobj({{guid = 'pile01', type = 'Deck', pos = Vector({PILE[0]}, 2.0, {PILE[2]}),
  data = {{ContainedObjects = {{{{GUID = 'c1'}}, {{GUID = '{BASKET}'}}, {{GUID = 'c2'}}}}}}}})
deck.takeObject = function(t)
  assert(t.guid == '{BASKET}')
  return mkobj({{guid = t.guid, type = 'Card', pos = Vector(t.position)}})
end""")
    assert aside(rt) == {"found": True, "taken": True, "moved": True}
    x, y, z, _ = where(rt)
    assert (round(x, 2), round(z, 2)) == (SPOT[0], SPOT[2])


def test_a_basket_that_is_nowhere_is_reported_not_invented(rt):
    rt.execute("mkobj({guid = 'pile01', type = 'Deck', data = {ContainedObjects = {{GUID = 'c1'}}}})")
    assert aside(rt) == {"found": False, "taken": False, "moved": False}


# ---------------------------------------------------------------- a card on the Basket: loose, or merged by TTS into a Deck that holds the Basket

def test_the_read_sees_a_card_lying_loose_on_the_basket_and_never_the_basket_itself(rt):
    basket_on_table(rt, SPOT[0], SPOT[2])
    card(rt, 17705, SPOT[0], SPOT[2], y=2.3)
    assert ids_of(read(rt)["rows"]) == [17705] and read(rt)["found"] is True


def test_the_read_sees_the_cards_of_a_deck_that_holds_the_basket_by_their_entries(rt):
    merged(rt, 17705, 17706)
    got = read(rt)
    assert got["found"] is True and sorted((r["id"], r["guid"]) for r in got["rows"]) == [(17705, "c17705"), (17706, "c17706")]


def test_the_read_says_the_basket_is_not_there_when_it_lies_elsewhere_and_ignores_cards_far_from_the_slot(rt):
    basket_on_table(rt, 17.5, -14.0)
    card(rt, 17705, PILE[0], PILE[2])
    assert read(rt) == {"found": False, "rows": []}


def test_the_card_on_the_basket_goes_to_the_pile_and_the_new_top_comes_onto_it_loose(rt):
    basket_on_table(rt, SPOT[0], SPOT[2])
    card(rt, 17705, SPOT[0], SPOT[2], y=2.3)                          # the card that was on it
    card(rt, 17706, PILE[0], PILE[2])                                 # the new top, lying in the pile
    got = settle(rt, 17706, {17705: PILE}, lift=("c17706", 17706))
    assert got == {"found": True, "moved": [17705], "left": [], "lifted": True}
    assert where(rt, "c17705")[:3] == list(PILE)
    x, y, z, _ = where(rt, "c17706")
    assert (round(x, 2), round(y, 2), round(z, 2)) == (SPOT[0], round(SPOT[1] + lua_little_red.LIFT, 2), SPOT[2])      # raised: it falls onto the Basket


def test_the_same_when_tts_merged_the_card_into_a_deck_with_the_basket(rt):
    merged(rt, 17705)
    card(rt, 17706, PILE[0], PILE[2])
    got = settle(rt, 17706, {17705: PILE}, lift=("c17706", 17706))
    assert got == {"found": True, "moved": [17705], "left": [], "lifted": True}
    assert where(rt, "c17705")[:3] == list(PILE)                      # taken out of the Deck by its entry
    assert rt.eval(f"getObjectFromGUID('{BASKET}').type") == "Card"   # the Deck is the Basket alone again


def test_two_old_cards_in_one_deck_with_the_basket_both_leave_and_the_top_stays(rt):
    merged(rt, 17704, 17705, 17706)
    got = settle(rt, 17706, {17704: PILE, 17705: PILE})
    assert got == {"found": True, "moved": [17704, 17705], "left": [], "lifted": False}
    assert ids_of(read(rt)["rows"]) == [17706]


def test_when_the_top_already_lies_on_the_basket_nothing_moves(rt):
    merged(rt, 17706)
    assert settle(rt, 17706, {17705: PILE}, lift=("c17706", 17706)) == {"found": True, "moved": [], "left": [], "lifted": False}
    assert ids_of(read(rt)["rows"]) == [17706]


def test_a_card_nobody_said_where_to_put_is_left_and_a_foreign_card_is_never_touched(rt):
    basket_on_table(rt, SPOT[0], SPOT[2])
    card(rt, 17705, SPOT[0], SPOT[2], y=2.3)
    card(rt, 17600, SPOT[0] + 0.2, SPOT[2], y=2.4, owner="medusa")      # a card of another deck of the sheet-176 family
    got = settle(rt, 17706, {})
    assert got == {"found": True, "moved": [], "left": [17705], "lifted": False}
    assert where(rt, "c17705")[3] == 0 and where(rt, "c17600")[3] == 0


def test_without_a_grid_the_old_card_goes_to_the_centre_of_the_zone_given(rt):
    rt.execute("mkobj({guid = 'b7a0b8', type = 'Scripting', pos = Vector(-15.0, 1, 0.5), scale = Vector(10, 1, 30)})")
    merged(rt, 17705)
    assert settle(rt, None, dump_zone="b7a0b8", dump_ids=(17705,))["moved"] == [17705]
    x, y, z, _ = where(rt, "c17705")
    assert (round(x, 2), round(z, 2)) == (-15.0, 0.5) and y > 2.0


def test_a_card_the_engine_has_not_landed_yet_stays_on_the_basket_even_with_a_zone_to_dump_in(rt):
    rt.execute("mkobj({guid = 'b7a0b8', type = 'Scripting', pos = Vector(-15.0, 1, 0.5), scale = Vector(10, 1, 30)})")
    merged(rt, 17705, 17706)                                           # 17705 is the old top, 17706 was just put there and is not landed
    got = settle(rt, 17705, dump_zone="b7a0b8", dump_ids=())
    assert got["moved"] == [] and got["left"] == [17706]
    got = settle(rt, 17705, dump_zone="b7a0b8", dump_ids=(17706,))
    assert got["moved"] == [17706]


def test_nothing_moves_when_the_basket_is_not_on_its_slot(rt):
    basket_on_table(rt, 17.5, -14.0)
    card(rt, 17705, SPOT[0], SPOT[2], y=2.3)
    card(rt, 17706, PILE[0], PILE[2])
    assert settle(rt, 17706, {17705: PILE}, lift=("c17706", 17706)) == {"found": False, "moved": [], "left": [], "lifted": False}
    assert where(rt, "c17705")[3] == 0 and where(rt, "c17706")[3] == 0


def test_the_new_top_is_taken_out_of_the_pile_deck_by_its_entry_when_it_lies_inside_one(rt):
    basket_on_table(rt, SPOT[0], SPOT[2])
    rt.execute(f"""mkobj({{guid = 'pile01', type = 'Deck', pos = Vector({PILE[0]}, 2.0, {PILE[2]}), is_face_down = false,
  cards = {{{{cid = 17701, guid = 'c17701', owner = 'lr'}}, {{cid = 17706, guid = 'c17706', owner = 'lr'}}, {{cid = 17702, guid = 'c17702', owner = 'lr'}}}}}})""")
    assert settle(rt, 17706, {}, lift=("c17706", 17706))["lifted"] is True
    x, y, z, _ = where(rt, "c17706")
    assert (round(x, 2), round(z, 2)) == (SPOT[0], SPOT[2])


# ---------------------------------------------------------------- the restart: the Basket freed of the Deck that holds it

def test_a_deck_at_the_slot_that_holds_the_basket_gives_up_its_other_cards_and_the_basket_stays(rt):
    rt.execute("mkobj({guid = '906a7a', type = 'Scripting', pos = Vector(17.5, 1, 0.7), scale = Vector(8.5, 1, 35.4)})")
    merged(rt, 17705, 17706)
    assert aside(rt, "906a7a") == {"found": True, "taken": True, "moved": True}
    assert read(rt) == {"found": True, "rows": []}                                 # the Basket alone on its slot
    assert where(rt, "c17705")[0] == 17.5 and where(rt, "c17706")[0] == 17.5       # the cards went to the zone, where the restart gathers them
