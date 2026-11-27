"""A RESTART with the Basket merged into her pile's Deck, on the lupa stub of TTS. `reset_plan` and `reset_deck` count a Deck only when EVERY card in it is the
side's, so a pile Deck that holds the Basket (a card that is nobody's) is neither counted nor gathered: the plan says 1 card short and the restart is
refused. `basket_aside` takes the Basket out first, so the same pile is 29 ours and the restart gathers all 30."""
from __future__ import annotations

from sparring.tts import lua, lua_little_red
from sparring.tts import lua
from test_review9 import BOT_ID, SCOPE, rt, run  # noqa: F401  (rt is a fixture)

BASKET = "51f3b8"
SPOT = (5.13, 2.0, 20.2)


def table_with_the_basket_in_the_pile(rt):
    rt.execute(f"""
local pile = {{{{cid = 17600, guid = '{BASKET}', owner = 'basket'}}}}
for i = 1, 29 do table.insert(pile, {{cid = 17600 + i, guid = 'p' .. i, owner = 'medusa'}}) end
mkobj({{guid = 'pile01', type = 'Deck', cards = pile, pos = {{x = 14, y = 1, z = 6}}}})
mkobj({{guid = 'd42056', type = 'Card', cid = 17600, owner = 'medusa', pos = {{x = 11.5, y = 1, z = 12}}}})
""")


def plan(rt):
    return run(rt, lua.reset_plan([("d42056", (11.5, 12.0), lua.BOT_CARD_IDS, BOT_ID)], scope=SCOPE))[0]


def test_with_the_basket_in_the_pile_deck_the_plan_is_short_and_the_pile_is_not_gathered(rt):
    table_with_the_basket_in_the_pile(rt)
    assert plan(rt)["total"] == 1
    res = run(rt, lua.reset_deck("d42056", (11.5, 12.0), lua.BOT_CARD_IDS, identity=BOT_ID, scope=SCOPE))
    assert res["quantity"] == 1


def test_after_the_basket_is_taken_out_the_plan_counts_the_thirty_and_the_reset_gathers_them(rt):
    table_with_the_basket_in_the_pile(rt)
    assert run(rt, lua_little_red.basket_aside(BASKET, SPOT, (0, 90, 0))) == {"found": True, "taken": True, "moved": True}
    assert plan(rt)["total"] == 30
    res = run(rt, lua.reset_deck("d42056", (11.5, 12.0), lua.BOT_CARD_IDS, identity=BOT_ID, scope=SCOPE))
    assert res["quantity"] == 30
    basket = rt.globals().getObjectFromGUID(BASKET)
    assert basket is not None and round(basket.pos.x, 2) == SPOT[0]            # still on its own spot: it did not go into the draw deck


def table_with_the_top_card_merged_into_a_deck_with_the_basket(rt):
    """Her pile is 28 cards in a Deck, the draw deck is one loose card, and the top card (the 30th) rests on the Basket, which TTS merged into a Deck with it."""
    rt.execute(f"""
getObjectFromGUID('906a7a').pos = Vector(15, 1, 0)                 -- the stub's zone holds what lies in cx/cz: its position is the same centre, as in TTS
local pile = {{}}
for i = 1, 28 do table.insert(pile, {{cid = 17600 + i, guid = 'p' .. i, owner = 'medusa'}}) end
mkobj({{guid = 'pile01', type = 'Deck', cards = pile, pos = {{x = 14, y = 1, z = 6}}}})
mkobj({{guid = 'slot01', type = 'Deck', pos = {{x = {SPOT[0]}, y = 2, z = {SPOT[2]}}}, is_face_down = false,
  cards = {{{{cid = 17600, guid = '{BASKET}', owner = 'basket'}}, {{cid = 17629, guid = 'top', owner = 'medusa'}}}}}})
mkobj({{guid = 'd42056', type = 'Card', cid = 17600, owner = 'medusa', pos = {{x = 11.5, y = 1, z = 12}}}})
""")


def test_a_top_card_merged_with_the_basket_is_not_gathered_until_the_basket_is_freed_and_then_the_restart_finds_all_thirty(rt):
    scope = lua.Scope(SCOPE.seats, SCOPE.zones, (*SCOPE.spots, (SPOT[0], SPOT[2])), SCOPE.radius)       # the session adds the slot to its scope
    table_with_the_top_card_merged_into_a_deck_with_the_basket(rt)
    assert run(rt, lua.reset_plan([("d42056", (11.5, 12.0), lua.BOT_CARD_IDS, BOT_ID)], scope=scope))[0]["total"] == 29     # the Deck with a card that is nobody's is skipped
    assert run(rt, lua_little_red.basket_aside(BASKET, SPOT, (0, 90, 0), "906a7a")) == {"found": True, "taken": True, "moved": True}
    assert run(rt, lua.reset_plan([("d42056", (11.5, 12.0), lua.BOT_CARD_IDS, BOT_ID)], scope=scope))[0]["total"] == 30
    res = run(rt, lua.reset_deck("d42056", (11.5, 12.0), lua.BOT_CARD_IDS, identity=BOT_ID, scope=scope))
    assert res["quantity"] == 30
    basket = rt.globals().getObjectFromGUID(BASKET)
    assert basket is not None and round(basket.pos.x, 2) == SPOT[0] and round(basket.pos.z, 2) == SPOT[2]      # the Basket is still on its slot, not in the draw deck
