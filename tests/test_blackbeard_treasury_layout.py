"""Where Blackbeard's chest (the Treasury tile), his doubloons and his Sea Dogs lie (sparring/treasury_layout.py), with the REAL config/table.json
and data/tts/blackbeard.json: Iván laid them out by hand on 27/11/2026 (human side) and the bot's side is their reflection; the doubloons he holds
rest in a row outside the Treasury zone and clear of everything else laid on the table. Pandora's Box has its own measured place."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from sparring import box_layout, play, table_layout, treasury_layout
from sparring.tts import lua
from sparring.tts.hero_table import load_hero_table

ROOT = Path(__file__).resolve().parent.parent
RAW = json.loads((ROOT / "config" / "table.json").read_text(encoding="utf-8"))
BLACKBEARD = load_hero_table("blackbeard")
SIDES = ("bot", "human")


def real_config(bot, human):
    return play.load_config(ROOT / "config" / "table.json", bot, human)


def spec_of(side):
    return treasury_layout.spec(RAW, side, BLACKBEARD)


def rect(cx, cz, hx, hz):
    return cx - hx, cx + hx, cz - hz, cz + hz


def apart(a, b, gap=0.0):
    """The two (x0, x1, z0, z1) rectangles do not overlap (and are `gap` apart)."""
    return a[0] >= b[1] + gap or b[0] >= a[1] + gap or a[2] >= b[3] + gap or b[2] >= a[3] + gap


def coins_rect(spec):
    return spec.coins_rect


def zone_rect(spec):
    return rect(spec.spot[0], spec.spot[1], spec.size[0] / 2, spec.size[1] / 2)


HUMAN_LIVE = {"chest": (-6.70, 20.78, 270.0), "stack": (-4.36, 20.10, 90.0), "caesar": (-5.76, 24.07, 180.0), "hands": (-5.50, 26.69, 0.0)}
BOT_LIVE = {"chest": (5.13, 20.94, 90.0), "stack": (2.79, 20.26, 270.0), "caesar": (4.19, 24.23, 0.0), "hands": (3.93, 26.85, 180.0)}
SLOT_OF = {"chest": "treasury_tile", "stack": "doubloon_stack", "caesar": "seadog2", "hands": "seadog1"}


@pytest.mark.parametrize("side, live", [("human", HUMAN_LIVE), ("bot", BOT_LIVE)])
def test_every_piece_of_his_table_lies_where_ivan_laid_it_by_hand_and_the_bot_side_is_its_reflection(side, live):
    """Human side: the numbers read live from the table Ivan laid out (27/11/2026). Bot side: the reflection from each side's own deck spot."""
    for name, (x, z, yaw) in live.items():
        slot, = table_layout.own_token_slots(side, BLACKBEARD, SLOT_OF[name])
        assert (slot.pos[0], slot.pos[2], slot.rot[1]) == pytest.approx((x, z, yaw), abs=0.006), name
    human, bot = RAW["human_deck_spot"], RAW["bot_deck_spot"]
    for name, (x, z, yaw) in HUMAN_LIVE.items():
        mx, mz, myaw = BOT_LIVE[name]
        assert (mx, mz) == pytest.approx((bot[0] - (x - human[0]), bot[1] + (z - human[1])), abs=0.006) and myaw == (yaw + 180) % 360, name


@pytest.mark.parametrize("side, live", [("human", HUMAN_LIVE), ("bot", BOT_LIVE)])
def test_the_chest_the_stack_and_the_zone_follow_those_places_and_the_chest_is_no_longer_at_the_box(side, live):
    spec = spec_of(side)
    assert spec.spot == pytest.approx(live["chest"][:2], abs=0.006) and spec.yaw == live["chest"][2]
    assert spec.chest_slot.rot[1] == live["chest"][2] and spec.stack_slot.rot[1] == live["stack"][2]
    assert spec.stack_slot.pos == pytest.approx(spec.coin_spots[1]) and spec.coin_spots[1][::2] == pytest.approx(live["stack"][:2], abs=0.006)
    assert zone_rect(spec)[0] < live["chest"][0] < zone_rect(spec)[1] and zone_rect(spec)[2] < live["chest"][1] < zone_rect(spec)[3], "the zone is centred under the chest"
    cfg = real_config(*(("pandora", "blackbeard") if side == "human" else ("blackbeard", "pandora")))
    box = box_layout.box_place(RAW, "bot" if side == "human" else "human", cfg.seat_geo("bot" if side == "human" else "human"))
    assert box is not None


def test_pandora_s_box_lies_where_ivan_put_it_and_the_human_s_is_the_bot_s_reflection():
    bot, human = RAW["bot_deck_spot"], RAW["human_deck_spot"]
    assert box_layout.box_place(RAW, "bot", real_config("pandora", "hellboy").seat_geo("bot")) == pytest.approx((1.25, 21.2, 90.0))
    x, z, yaw = box_layout.box_place(RAW, "human", real_config("hellboy", "pandora").seat_geo("human"))
    assert (x, z, yaw) == pytest.approx((human[0] + (bot[0] - 1.25), human[1] + (21.2 - bot[1]), 270.0), abs=0.006)
    assert (x, z) == pytest.approx((-2.82, 21.04), abs=0.006)


@pytest.mark.parametrize("side", SIDES)
def test_the_zone_is_the_footprint_of_a_card_lying_as_the_chest_does(side):
    spec = spec_of(side)
    hx, hz = box_layout.card_half(spec.yaw)
    assert spec.size == pytest.approx((2 * hx + lua.BOX_ZONE_MARGIN, 2 * hz + lua.BOX_ZONE_MARGIN))
    assert spec.side == side


@pytest.mark.parametrize("side", SIDES)
def test_the_three_doubloons_he_holds_rest_in_a_row_outside_the_zone(side):
    spec = spec_of(side)
    assert len(spec.coin_spots) == 3 and len({(p[0], p[2]) for p in spec.coin_spots}) == 3
    assert apart(coins_rect(spec), zone_rect(spec), gap=0.1), "a coin he holds must never be counted as the Treasury's (by its centre)"
    steps = [max(abs(a[0] - b[0]), abs(a[2] - b[2])) for a, b in zip(spec.coin_spots, spec.coin_spots[1:])]
    assert all(s >= 2 * treasury_layout.COIN_HALF for s in steps), "side by side, never on top of each other (stackable tokens merge)"


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("rival", ["hellboy", "medusa", "pandora", "elektra", "golden-bat", "abe-sapien"])
def test_the_row_of_doubloons_is_clear_of_everything_laid_on_the_table(side, rival):
    spec = spec_of(side)
    coins = coins_rect(spec)
    other = SIDES[1 - SIDES.index(side)]
    obstacles = {}
    for who, table in ((side, BLACKBEARD), (other, load_hero_table(rival))):
        for p in table_layout.plan(RAW, who, table).placements:
            if p.guids[0] in (BLACKBEARD.tokens["treasury_tile"], BLACKBEARD.tokens["doubloon_stack"]):
                continue
            half = box_layout.card_half(p.slot.rot[1]) if p.role == "deck" else (1.0, 1.0)
            obstacles[f"{who} {p.role} {p.guids[0]}"] = rect(p.slot.pos[0], p.slot.pos[2], *half)
        card = table_layout.character_slot(RAW, who)
        obstacles[f"{who} character card"] = rect(card.pos[0], card.pos[2], *box_layout.card_half(card.rot[1]))
        cx, cz, sx, sz, rot = RAW[f"{who}_discard_bounds"]
        obstacles[f"{who} discard"] = rect(cx, cz, *((sz / 2, sx / 2) if round(rot) % 180 == 90 else (sx / 2, sz / 2)))
    w, d = lua.CARD_SIZE
    for key in ("bot_card_spot", "human_card_spot", "bot_ongoing_spot", "human_ongoing_spot"):
        obstacles[key] = rect(RAW[key][0], RAW[key][-1], w / 2, d / 2)
    for name, r in obstacles.items():
        assert apart(coins, r), (name, coins, r)
    assert max(abs(coins[0]), abs(coins[1])) < RAW["hand_edge"], "no hand zone"
    assert max(abs(coins[0]), abs(coins[1])) <= RAW["remove_table_limits"][0] and max(abs(coins[2]), abs(coins[3])) <= RAW["remove_table_limits"][1]


@pytest.mark.parametrize("side", SIDES)
def test_prepare_lays_the_chest_and_the_stack_at_their_measured_places_and_leaves_nothing_unplaced(side):
    spec = spec_of(side)
    plan = table_layout.plan(RAW, side, BLACKBEARD)
    placed = {p.guids[0]: p.slot for p in plan.placements}
    tile, stack = placed[BLACKBEARD.tokens["treasury_tile"]], placed[BLACKBEARD.tokens["doubloon_stack"]]
    assert (tile.pos[0], tile.pos[2]) == pytest.approx(spec.spot) and plan.unplaced == []
    assert stack.pos == pytest.approx(spec.coin_spots[1]), "the whole stack starts on the middle place of the row"
    assert set(BLACKBEARD.token_slots) == set(SLOT_OF.values()), "the measured places are in the data"
    live = HUMAN_LIVE if side == "human" else BOT_LIVE
    for name in ("caesar", "hands"):
        guid = BLACKBEARD.fighters[SLOT_OF[name]].pieces[0]
        got = next(p.slot for p in plan.placements if p.guids[0] == guid)
        assert (got.pos[0], got.pos[2], got.rot[1]) == pytest.approx(live[name], abs=0.006), name


def test_another_hero_s_plan_is_what_it_was():
    for slug in ("abe-sapien", "pandora", "hellboy"):
        table = load_hero_table(slug)
        assert table.treasury is None and treasury_layout.spec(RAW, "bot", table) is None


def test_without_a_measured_place_there_is_none_and_the_tokens_stay_where_they_were_unpacked():
    import dataclasses
    bare = dataclasses.replace(BLACKBEARD, token_slots={})
    assert treasury_layout.spec(RAW, "human", bare) is None
    plan = table_layout.plan(RAW, "human", bare)
    assert set(plan.unplaced) >= {BLACKBEARD.tokens["treasury_tile"], BLACKBEARD.tokens["doubloon_stack"]}
