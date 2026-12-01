"""Pandora's bot miniature rests where Ivan laid it by hand (29/11/2026, read live: 8603fa at (5.302, 1.591, 20.876), rot 0): from the generic bot
slot (4.9, 25.91) she was dropped 0.85 from Olethros and toppled. The human side is laid by hand too (29/11/2026, read live: 8603fa at
(-3.617, 1.591, 26.335), Thanatos (-1.88, 24.79) yaw 275.5, Olethros (-2.60, 23.32) yaw 268.5), not a reflection of the bot's: the reflection
(-6.87, 20.72) lay on the pile column below the human's Box. Every other hero keeps the generic slots."""
from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from sparring import box_layout, table_layout
from sparring.tts.hero_table import load_hero_table

RAW = json.loads((Path(__file__).resolve().parents[1] / "config" / "table.json").read_text(encoding="utf-8"))
MINIATURE = "8603fa"


def placed(slug, side):
    return {p.guids[0]: p.slot for p in table_layout.plan(RAW, side, load_hero_table(slug)).placements}


def test_the_bots_pandora_lies_where_ivan_laid_her_standing():
    slot = placed("pandora", "bot")[MINIATURE]
    assert slot.pos == (5.3, 1.59, 20.88) and slot.rot == (0.0, 0.0, 0.0)


def test_her_places_keep_clear_of_everything_of_hers_on_the_bot_side():
    spots = placed("pandora", "bot")
    mine = spots.pop(MINIATURE).pos
    spots = {**{g: s.pos for g, s in spots.items()}, "character card": RAW["layout"]["bot"]["character_card"]["pos"],
             "box": (RAW["bot_box_place"][0], 0, RAW["bot_box_place"][1])}
    near = {name: round(math.hypot(p[0] - mine[0], p[2] - mine[2]), 2) for name, p in spots.items()}
    assert min(near.values()) > 2 * box_layout.PIECE_HALF, near


def test_the_humans_pandora_and_her_kakodaemons_lie_where_ivan_laid_them():
    got = placed("pandora", "human")
    assert got[MINIATURE].pos == (-3.62, 1.59, 26.34) and got[MINIATURE].rot == (0.0, 0.0, 0.0)
    assert (got["7cd57e"].pos, got["7cd57e"].rot) == ((-1.88, 1.72, 24.79), (0.0, 276.0, 0.0))
    assert (got["fed318"].pos, got["fed318"].rot) == ((-2.6, 1.72, 23.32), (0.0, 269.0, 0.0))


def test_the_human_side_places_keep_clear_of_the_box_the_deck_the_dial_and_each_other():
    got = placed("pandora", "human")
    spots = {"miniature": got[MINIATURE].pos, "Thanatos": got["7cd57e"].pos, "Olethros": got["fed318"].pos}
    box_x, box_z = RAW["human_box_place"][:2]
    hx, hz = box_layout.card_half(RAW["human_box_place"][2])
    for name, p in spots.items():
        assert not box_layout._overlap((p[0], p[2], box_layout.PIECE_HALF, box_layout.PIECE_HALF), (box_x, box_z, hx, hz)), name
        for other, (x, _, z) in {"deck": RAW["layout"]["human"]["deck"]["pos"], "dial": RAW["layout"]["human"]["dial"]["pos"],
                                 "character card": RAW["layout"]["human"]["character_card"]["pos"]}.items():
            assert math.hypot(p[0] - x, p[2] - z) > 2 * box_layout.PIECE_HALF, (name, other)
    between = {(a, b): math.hypot(spots[a][0] - spots[b][0], spots[a][2] - spots[b][2]) for a, b in (("miniature", "Thanatos"), ("miniature", "Olethros"))}
    assert min(between.values()) > 2 * box_layout.PIECE_HALF, between
    assert math.hypot(spots["Thanatos"][0] - spots["Olethros"][0], spots["Thanatos"][2] - spots["Olethros"][2]) > 1.5, "the two tokens as Ivan laid them (1.64 apart)"


@pytest.mark.parametrize("slug, guid", [("medusa", "04b2c9"), ("hellboy", "f9789a"), ("blackbeard", "8841d2")])
def test_other_heroes_keep_the_generic_bot_slot_or_their_own(slug, guid):
    want = (2.0, 1.6, 25.49) if slug == "blackbeard" else tuple(RAW["layout"]["bot"]["pieces"][0]["pos"])
    assert placed(slug, "bot")[guid].pos == want
