"""T. Rex's data: overlay, generated HeroDef, structured effects (DSL v1) and table data agree with each other and with the real cards
(the hero card 327 and sheet 176 of the tournament save, read from the images on 2026-12-03), and her deck is told apart from the other
decks of the same CardID range (17600-17629) by image and owner. No engine, no TTS, no sockets."""
import json

import pytest

from sparring.hero_catalog import load_catalog
from sparring.hero_detect import detect_heroes
from sparring.heroes import HEROES_DIR, load_hero
from sparring.tts.hero_table import HeroTableError, load_hero_table, table_defaults
from tools.validate_effects import validate_file
from test_hero_detect import BOT_SPOT, HUMAN_SPOT, at_bot, at_human, reading

OVERLAY = HEROES_DIR / "overlay" / "t-rex.json"
EFFECTS = HEROES_DIR / "effects" / "t-rex.json"
TTS = HEROES_DIR.parent / "tts" / "t-rex.json"
MOMENTS = ("immediately", "during", "after", "scheme", "boost")
SHARING = ["medusa", "leonardo", "donatello", "michelangelo", "raphael", "doctor-strange", "bigfoot", "daredevil", "luke-cage", "bullseye",
           "golden-bat", "jill-trent", "she-hulk", "tomoe-gozen"]
EVERYONE = SHARING + ["hellboy", "abe-sapien", "baba-yaga", "liz-sherman", "houdini"]

# (copies, type, value, boost) as printed on the cards; every one carries the T. REX band.
REAL_CARDS = {
    "When Dinosaurs Ruled the Earth": (4, "attack", 2, 3),
    "Reckless Lunge": (3, "attack", 3, 4),
    "Commanding Impact": (3, "attack", 5, 2),
    "15,000 Pounds of Muscle": (2, "attack", 3, 3),
    "Momentous Shift": (3, "versatile", 3, 2),
    "Terrifying Roar": (2, "versatile", 3, 3),
    "Thrash": (3, "versatile", 2, 2),
    "You're Just Making Her Angry": (2, "defense", 1, 1),
    "Closer Than She Appears": (3, "scheme", None, 2),
    "65 Million Years of Gut Instinct": (2, "scheme", None, 3),
    "Ripples in the Water": (3, "scheme", None, 2),
}
SHEET_ORDER = (["When Dinosaurs Ruled the Earth"] * 4 + ["Reckless Lunge"] * 3 + ["Commanding Impact"] * 3 + ["15,000 Pounds of Muscle"] * 2
               + ["Momentous Shift"] * 3 + ["Terrifying Roar"] * 2 + ["Thrash"] * 3 + ["You're Just Making Her Angry"] * 2
               + ["Closer Than She Appears"] * 3 + ["65 Million Years of Gut Instinct"] * 2 + ["Ripples in the Water"] * 3)


@pytest.fixture(scope="module")
def overlay():
    return json.loads(OVERLAY.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def effects():
    return json.loads(EFFECTS.read_text(encoding="utf-8"))


def test_overlay_sheet_matches_the_cards_and_the_save_numbering(overlay):
    deck = overlay["deck"]
    assert (deck["card_base"], deck["sheet_id"], deck["hero_card_id"]) == (17600, 176, 327)
    sheet = deck["sheet"]
    assert [e["idx"] for e in sheet] == list(range(30))
    assert [e["title"] for e in sheet] == SHEET_ORDER
    assert {e["fighter"] for e in sheet} == {"T. Rex"}
    assert sum(c for c, *_ in REAL_CARDS.values()) == 30
    assert (overlay["name"], overlay["fid"], overlay["large"], overlay["reach_spaces"]) == ("T. Rex", "trex", True, 2)
    assert overlay["sidekicks"] == [] and overlay["forms"] is None and overlay["counters"] == {}
    assert overlay["triggers"] == [] and overlay["passives"] == []


def test_generated_herodef_is_a_large_melee_hero_with_27_health_and_a_real_deck():
    h = load_hero("t-rex")
    assert (h.name, h.fid, h.hp, h.move, h.ranged, h.reach_spaces, h.large) == ("T. Rex", "trex", 27, 1, False, 2, True)
    assert h.sidekicks == () and [(f.fid, f.large, f.reach) for f in h.fighters()] == [("trex", True, 2)]
    assert h.ability.startswith("T-Rex is a large fighter.") and "draw a card" in h.ability
    deck = h.deck()
    assert [c.card_id for c in deck] == list(range(17600, 17630))
    for c in deck:
        copies, kind, value, boost = REAL_CARDS[c.title]
        assert (c.fighter, c.type, c.value, c.boost) == ("T. Rex", kind, value, boost), c.title
    assert next(c for c in deck if c.title == "Reckless Lunge").text == "AFTER COMBAT: Deal 3 damage to the opposing fighter. Take 3 damage."


def test_no_other_hero_is_large():
    from sparring.heroes import available_heroes
    assert [s for s in available_heroes() if load_hero(s).large] == ["t-rex"]


def test_the_ai_profile_comes_from_the_data():
    profile = load_hero("t-rex").ai_profile
    assert set(profile) == {"trex"} and profile["trex"]["role"] == "hero" and not profile["trex"]["ranged"]
    assert {e["title"] for e in profile["trex"]["exclusive"]} == set(REAL_CARDS)


def test_effects_validate_and_every_card_has_ops(effects):
    assert validate_file(EFFECTS) == []
    assert effects["schema"] == 1 and effects["hero"] == "t-rex"
    titles = [c["title"] for c in effects["cards"]]
    assert sorted(titles) == sorted(REAL_CARDS) and len(titles) == len(set(titles))
    for card in effects["cards"]:
        assert card["copies"] == REAL_CARDS[card["title"]][0]
        assert any(card["effects"].get(m) for m in MOMENTS), card["title"]
        assert (REAL_CARDS[card["title"]][1] == "scheme") == bool(card["effects"]["scheme"])
    assert {c["title"] for c in effects["cards"] if c.get("may_boost")} == {"When Dinosaurs Ruled the Earth", "Thrash", "You're Just Making Her Angry"}
    assert effects["plugins"] == [] and effects["ability"]["passives"] == []


def test_card_effects_say_what_the_real_cards_say(effects):
    by = {c["title"]: c["effects"] for c in effects["cards"]}
    won = {"test": "combat_result", "result": "won"}
    assert by["Reckless Lunge"]["after"] == [{"op": "damage", "target": "opposing", "amount": 3}, {"op": "damage", "target": "this", "amount": 3}]
    assert by["15,000 Pounds of Muscle"]["during"] == [{"op": "set_value", "card": "opponent_card", "ignore": True}]
    assert by["15,000 Pounds of Muscle"]["after"] == [{"op": "damage", "target": "this", "amount": 2}]
    assert by["Commanding Impact"]["after"] == [{"op": "draw", "player": "owner", "amount": 1}]
    dinos, = by["When Dinosaurs Ruled the Earth"]["after"]
    assert dinos["condition"] == won and [o["op"] for o in dinos["then"]] == ["draw", "gain_action", "damage"] and dinos["then"][2]["amount"] == 2
    thrash, = by["Thrash"]["after"]
    assert thrash["condition"] == won
    assert thrash["then"] == [{"op": "damage", "target": {"side": "enemy", "where": {"zone_of": "this"}, "pick": "all"}, "amount": 1}]
    angry, = by["You're Just Making Her Angry"]["after"]
    assert angry["condition"] == won and angry["then"] == [{"op": "put_in_hand", "cards": "this"}]
    assert by["Terrifying Roar"]["immediately"] == [{"op": "status", "name": "cannot_leave_space", "target": {"side": "any", "pick": "all"},
                                                     "until": {"event": "end_of_turn"}}]
    assert [o["op"] for o in by["Closer Than She Appears"]["scheme"]] == ["move", "draw", "gain_action"]
    assert by["Closer Than She Appears"]["scheme"][0]["amount"] == 1 and by["Closer Than She Appears"]["scheme"][0]["up_to"] is True
    gut, = by["65 Million Years of Gut Instinct"]["scheme"]
    assert gut["op"] == "put_in_hand" and gut["cards"]["except"] == "this" and gut["cards"]["zone"] == "discard"
    place, discard = by["Ripples in the Water"]["scheme"]
    assert place["where"] == {"zone_of": "hero"} and place["target"] == "hero"
    assert discard["condition"] == {"test": "exists", "fighters": {"side": "enemy", "where": {"adjacent_to": "hero"}}}
    assert discard["then"] == [{"op": "discard", "cards": {"zone": "hand", "player": "opponent", "pick": "random", "amount": 1}}]


def test_the_ability_draws_a_card_at_the_end_of_her_turn_and_asks_nothing(effects):
    trig, = effects["ability"]["triggers"]
    assert trig["when"] == {"event": "end_of_turn", "player": "owner"} and "condition" not in trig
    assert trig["ops"] == [{"op": "draw", "player": "owner", "amount": 1}]


def test_table_data_names_the_piece_the_dial_the_deck_range_and_its_own_images():
    tts = json.loads(TTS.read_text(encoding="utf-8"))
    assert tts["slug"] == "t-rex" and tts["deck"]["card_ids"] == [17600, 17629] and tts["deck"]["character_card_id"] == 327
    assert set(tts["fighters"]) == {"trex"} and tts["fighters"]["trex"]["dial_max"] == 27
    assert (tts["bag"]["guid"], tts["deck"]["guid"], tts["fighters"]["trex"]["piece"], tts["fighters"]["trex"]["dial"]) == (
        "6a32c2", "9053ee", "66036b", "14f5f9")
    assert tts["tokens"] == {} and tts["counter_dials"] == {}


# ---------------------------------------------------------------- the shared CardID range

@pytest.mark.parametrize("other", SHARING)
def test_t_rex_shares_the_card_range_but_not_the_images_with_the_other_sheet_176_decks(other):
    rex, theirs = load_hero_table("t-rex"), load_hero_table(other)
    top = 17621 if other == "daredevil" else 17629                 # Daredevil's deck has 22 cards
    assert rex.card_ids == (17600, 17629) and theirs.card_ids == (17600, top)
    assert not set(rex.identity) & set(theirs.identity)
    for bot, human in (("t-rex", other), (other, "t-rex")):
        defaults = table_defaults(bot, human)
        assert defaults["bot_card_ids"] == list(load_hero_table(bot).card_ids) and defaults["human_card_ids"] == list(load_hero_table(human).card_ids)
        assert defaults["bot_identity"] != defaults["human_identity"]


@pytest.mark.parametrize("other", SHARING)
def test_no_card_of_t_rex_equals_a_card_of_the_other_decks_of_the_range(other):
    assert not set(load_hero("t-rex").deck()) & set(load_hero(other).deck())


def test_two_decks_with_the_same_images_are_still_refused():
    with pytest.raises(HeroTableError):
        table_defaults("t-rex", "t-rex")


def test_t_rex_is_detected_on_either_side_against_any_hero():
    for other in EVERYONE:
        assert detect_heroes(reading(at_bot("t-rex"), at_human(other)), BOT_SPOT, HUMAN_SPOT) == ("t-rex", other)
        assert detect_heroes(reading(at_bot(other), at_human("t-rex")), BOT_SPOT, HUMAN_SPOT) == (other, "t-rex")


def test_the_catalog_names_t_rex_and_her_deck_is_her_own():
    catalog = load_catalog()
    assert catalog.name_of("t-rex") == "T. Rex"
    assert catalog.identify([f"{f}|{b}" for f, b in load_hero_table("t-rex").identity]).slug == "t-rex"


def test_no_piece_guid_of_t_rex_is_shared_with_another_hero():
    mine = set(load_hero_table("t-rex").all_guids())
    for slug in [p.stem for p in HEROES_DIR.parent.joinpath("tts").glob("*.json") if p.stem != "t-rex"]:
        assert not mine & set(load_hero_table(slug).all_guids()), slug
