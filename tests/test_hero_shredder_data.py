"""Shredder's data: overlay, generated HeroDef, structured effects (DSL v1) and table data agree with each other and with the real cards of
sheet 176 of the tournament save (read from the images on 2026-12-03), and his deck is told apart from the other decks of the sheet (same CardIDs
17600-17629) by image and owner. No engine, no TTS, no sockets."""
import json

import pytest

from sparring.heroes import HEROES_DIR, load_hero
from sparring.tts.hero_table import load_hero_table, table_defaults
from tools.validate_effects import validate_file

OVERLAY = HEROES_DIR / "overlay" / "shredder.json"
EFFECTS = HEROES_DIR / "effects" / "shredder.json"
TTS = HEROES_DIR.parent / "tts" / "shredder.json"
MOMENTS = ("immediately", "during", "after", "scheme", "boost")
SHARING = ["medusa", "leonardo", "donatello", "michelangelo", "raphael", "sun-wukong", "doctor-strange", "bigfoot", "luke-cage", "bullseye"]
SHREDDER, BEBOP = "Shredder", "Bebop & Rocksteady"

# (copies, restriction, type, value, boost) as printed on the cards.
REAL_CARDS = {
    "Swarming Strike": (3, SHREDDER, "attack", 5, 3),
    "Savagery": (3, "any", "attack", 4, 2),
    "Gruff Escort": (2, BEBOP, "attack", 4, 2),
    "Gang Up": (2, BEBOP, "attack", 3, 2),
    "Perplexing Tactics": (3, SHREDDER, "versatile", 2, 3),
    "Master of the Foot": (2, SHREDDER, "versatile", 2, 2),
    "Disrupting Strike": (2, SHREDDER, "versatile", 3, 1),
    "Long Shot": (3, "any", "versatile", 3, 1),
    "Think Hard": (2, BEBOP, "versatile", 3, 2),
    "Masterful Defense": (2, SHREDDER, "defense", 2, 3),
    "All According to Plan": (2, SHREDDER, "defense", 3, 2),
    "Obedient Subjects": (2, SHREDDER, "scheme", None, 3),
    "Back to Work!": (2, SHREDDER, "scheme", None, 2),
}
SHEET_ORDER = (["Swarming Strike"] * 3 + ["Savagery"] * 3 + ["Gruff Escort"] * 2 + ["Gang Up"] * 2 + ["Perplexing Tactics"] * 3
               + ["Master of the Foot"] * 2 + ["Disrupting Strike"] * 2 + ["Long Shot"] * 3 + ["Think Hard"] * 2 + ["Masterful Defense"] * 2
               + ["All According to Plan"] * 2 + ["Obedient Subjects"] * 2 + ["Back to Work!"] * 2)


@pytest.fixture(scope="module")
def overlay():
    return json.loads(OVERLAY.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def effects():
    return json.loads(EFFECTS.read_text(encoding="utf-8"))


def test_overlay_sheet_matches_the_real_cards_and_the_save_numbering(overlay):
    deck = overlay["deck"]
    assert (deck["card_base"], deck["sheet_id"], deck["hero_card_id"]) == (17600, 176, 367)
    sheet = deck["sheet"]
    assert [e["idx"] for e in sheet] == list(range(30))
    assert [e["title"] for e in sheet] == SHEET_ORDER
    assert sum(c for c, *_ in REAL_CARDS.values()) == 30


def test_generated_herodef_is_a_melee_hero_with_one_sidekick_fighter():
    h = load_hero("shredder")
    assert (h.name, h.fid, h.hp, h.move, h.ranged) == ("Shredder", "shredder", 15, 3, False)
    side, = h.sidekicks
    assert (side.fid, side.name, side.count, side.hp, side.move, side.ranged) == ("bebop", BEBOP, 1, 7, 3, False)
    assert "At the start of your turn, deploy a Foot soldier" in h.ability
    deck = h.deck()
    assert [c.card_id for c in deck] == list(range(17600, 17630))
    for c in deck:
        copies, fighter, kind, value, boost = REAL_CARDS[c.title]
        assert (c.fighter, c.type, c.value, c.boost) == (fighter, kind, value, boost), c.title


def test_effects_validate_and_every_card_has_ops(effects):
    assert validate_file(EFFECTS) == []
    assert effects["schema"] == 1 and effects["hero"] == "shredder"
    titles = [c["title"] for c in effects["cards"]]
    assert sorted(titles) == sorted(REAL_CARDS) and len(titles) == len(set(titles))
    for card in effects["cards"]:
        assert card["copies"] == REAL_CARDS[card["title"]][0]
        assert any(card["effects"].get(m) for m in MOMENTS), card["title"]
        assert (REAL_CARDS[card["title"]][2] == "scheme") == bool(card["effects"]["scheme"])


def test_the_soldier_counting_cards_go_through_the_plugins(effects):
    text = json.dumps(effects)
    for plugin in ("shredder:deploy", "shredder:swarm", "shredder:obedient", "shredder:master"):
        assert plugin in text, plugin


def test_table_data_names_the_pieces_the_dials_the_stack_and_the_deck_range():
    tts = json.loads(TTS.read_text(encoding="utf-8"))
    assert tts["slug"] == "shredder" and tts["deck"]["card_ids"] == [17600, 17629] and tts["deck"]["character_card_id"] == 367
    assert {k: (v["piece"], v["dial"], v["dial_max"]) for k, v in tts["fighters"].items()} == {
        "shredder": ("0775b2", "facfe3", 15), "bebop": ("819162", "45adc0", 7)}
    assert tts["tokens"] == {"foot": "ac5973"}
    assert tts["token_sources"]["foot"]["image"].rstrip("/").endswith("6E20BFA79EB6D556A2B065FFE550FDDCA62C3E25")


@pytest.mark.parametrize("other", SHARING)
def test_shredder_shares_the_card_range_but_not_the_images_with_the_other_decks_of_the_sheet(other):
    mine, theirs = load_hero_table("shredder"), load_hero_table(other)
    assert mine.card_ids == (17600, 17629)
    assert not set(mine.identity) & set(theirs.identity)
    for bot, human in (("shredder", other), (other, "shredder")):
        defaults = table_defaults(bot, human)
        assert defaults["bot_identity"] != defaults["human_identity"]


@pytest.mark.parametrize("other", SHARING)
def test_no_card_of_shredder_equals_a_card_of_the_other_decks_of_the_range(other):
    assert not set(load_hero("shredder").deck()) & set(load_hero(other).deck())
