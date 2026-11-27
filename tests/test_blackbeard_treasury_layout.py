"""Where Blackbeard's chest (the Treasury tile) and his loose doubloons lie (sparring/treasury_layout.py), with the REAL config/table.json:
the chest takes the slot of Pandora's Box of its side (Ivan 27/11/2026: "at the same position we had Pandora's Box deck"), the doubloons he
holds rest in a row of their own beside it, outside the Treasury zone and clear of everything else laid on the table."""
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


@pytest.mark.parametrize("side, pandora_pair", [("human", ("hellboy", "pandora")), ("bot", ("pandora", "hellboy"))])
def test_the_chest_lies_exactly_where_pandora_s_box_lies_on_that_side(side, pandora_pair):
    spec = spec_of(side)
    cfg = real_config(*pandora_pair)
    box = box_layout.box_place(RAW, side, cfg.seat_geo(side))
    box_row = next(r for r in play.unpack_plan(cfg) if load_hero_table("pandora").box.guid in r[1])
    assert spec.spot == pytest.approx((box[0], box[1])) and spec.spot == pytest.approx((box_row[3][0], box_row[3][2]))


def test_the_human_s_chest_is_to_the_left_of_their_deck_from_their_seat_and_the_bot_s_beside_its_deck():
    assert spec_of("human").spot == pytest.approx((-6.7, 20.05)), "White sits at -x and looks toward +x: the left is +z"
    assert spec_of("bot").spot == pytest.approx((1.53, 17.71)), "the bot's left holds its character card and dial: the side away from its discard, as the Box"


@pytest.mark.parametrize("side", SIDES)
def test_the_zone_is_the_footprint_the_box_s_zone_has_in_that_slot(side):
    spec = spec_of(side)
    hx, hz = box_layout.card_half(spec.yaw)
    assert spec.size == pytest.approx((2 * hx + lua.BOX_ZONE_MARGIN, 2 * hz + lua.BOX_ZONE_MARGIN))
    assert spec.side == side and spec.yaw == (90.0 if side == "bot" else 270.0)


@pytest.mark.parametrize("side", SIDES)
def test_the_three_doubloons_he_holds_rest_in_a_row_outside_the_zone(side):
    spec = spec_of(side)
    assert len(spec.coin_spots) == 3 and len({(p[0], p[2]) for p in spec.coin_spots}) == 3
    assert apart(coins_rect(spec), zone_rect(spec), gap=0.3), "a coin he holds must never be counted as the Treasury's"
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
def test_prepare_lays_the_chest_in_the_box_s_slot_and_the_stack_on_the_row_and_leaves_nothing_unplaced(side):
    spec = spec_of(side)
    plan = table_layout.plan(RAW, side, BLACKBEARD)
    placed = {p.guids[0]: p.slot for p in plan.placements}
    tile, stack = placed[BLACKBEARD.tokens["treasury_tile"]], placed[BLACKBEARD.tokens["doubloon_stack"]]
    assert (tile.pos[0], tile.pos[2]) == pytest.approx(spec.spot) and plan.unplaced == []
    assert stack.pos == pytest.approx(spec.coin_spots[1]), "the whole stack starts on the middle place of the row"
    assert set(BLACKBEARD.token_slots) == set(), "no measured spot is left in the data: both places come from the table's geometry"


def test_another_hero_s_plan_is_what_it_was():
    for slug in ("abe-sapien", "pandora", "hellboy"):
        table = load_hero_table(slug)
        assert table.treasury is None and treasury_layout.spec(RAW, "bot", table) is None


def test_without_a_deck_spot_there_is_no_place_and_the_tokens_stay_where_they_were_unpacked():
    raw = {k: v for k, v in RAW.items() if k != "human_deck_spot"}
    assert treasury_layout.spec(raw, "human", BLACKBEARD) is None
    plan = table_layout.plan(raw, "human", BLACKBEARD)
    assert set(plan.unplaced) >= {BLACKBEARD.tokens["treasury_tile"], BLACKBEARD.tokens["doubloon_stack"]}


@pytest.mark.parametrize("bot, human, side", [("blackbeard", "hellboy", "bot"), ("hellboy", "blackbeard", "human")])
def test_the_session_configuration_carries_the_place_of_whoever_plays_blackbeard(bot, human, side):
    scfg = real_config(bot, human).session_config()
    assert scfg.treasury == spec_of(side) and scfg.treasury.side == side
    assert real_config("hellboy", "medusa").session_config().treasury is None


def test_a_row_of_doubloons_that_fits_nowhere_is_a_start_up_warning(tmp_path):
    for pair in (("hellboy", "blackbeard"), ("blackbeard", "hellboy"), ("hellboy", "medusa")):
        assert play.treasury_warnings(real_config(*pair)) == []
    path = tmp_path / "table.json"
    path.write_text(json.dumps({**RAW, "hand_edge": 0.0}), encoding="utf-8")
    crowded = play.load_config(path, "hellboy", "blackbeard")
    assert any("doblones de Blackbeard" in w for w in play.treasury_warnings(crowded))
