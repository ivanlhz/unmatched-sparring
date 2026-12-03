"""The Ancient Leshen's data: overlay, generated HeroDef, structured effects (DSL v1) and table data agree with each other and with the real cards
of sheet 176 of the tournament save (read from the images on 2026-12-03), and his deck is told apart from the other decks of the sheet (same CardIDs
17600-17629) by image and owner. No engine, no TTS, no sockets."""
import json

import pytest

from sparring.combat import is_medusa_card
from sparring.hero_catalog import load_catalog
from sparring.hero_detect import detect_heroes
from sparring.heroes import HEROES_DIR, load_hero
from sparring.tts.hero_table import HeroTableError, load_hero_table, table_defaults
from tools.validate_effects import validate_file
from test_card_identity import SHARING as SHEET_176
from test_hero_detect import BOT_SPOT, HUMAN_SPOT, at_bot, at_human, reading

SLUG = "the-ancient-leshen"
OVERLAY = HEROES_DIR / "overlay" / f"{SLUG}.json"
EFFECTS = HEROES_DIR / "effects" / f"{SLUG}.json"
TTS = HEROES_DIR.parent / "tts" / f"{SLUG}.json"
MOMENTS = ("immediately", "during", "after", "scheme", "boost")
SHARING = [s for s in SHEET_176 if s != SLUG]
EVERYONE = SHARING + ["hellboy", "abe-sapien", "baba-yaga", "liz-sherman", "houdini"]
LESHEN, WOLF = "Ancient Leshen", "Wolf"

# (copies, restriction, type, value, boost) as printed on the cards.
REAL_CARDS = {
    "Flock of Birds": (2, LESHEN, "attack", 5, 1),
    "Primeval Slam": (3, LESHEN, "attack", 4, 3),
    "Nature Abounds": (3, "any", "attack", 2, 2),
    "Command the Forest": (2, "any", "attack", 4, 2),
    "Disturbing Howls": (3, WOLF, "attack", 1, 1),
    "Planted Feet": (3, "any", "versatile", 4, 3),
    "Wily Fighting": (3, "any", "versatile", 3, 1),
    "Harrying Strike": (3, WOLF, "versatile", 2, 2),
    "Primeval Guardian": (3, LESHEN, "defense", 5, 2),
    "Strength of the Pack": (3, LESHEN, "scheme", None, 1),
    "Vanish into Murder": (2, LESHEN, "scheme", None, 3),
}
# idx order of the sheet, as read from the image
SHEET_ORDER = (["Flock of Birds"] * 2 + ["Primeval Slam"] * 3 + ["Nature Abounds"] * 3 + ["Command the Forest"] * 2 + ["Disturbing Howls"] * 3
               + ["Planted Feet"] * 3 + ["Wily Fighting"] * 3 + ["Harrying Strike"] * 3 + ["Primeval Guardian"] * 3 + ["Strength of the Pack"] * 3
               + ["Vanish into Murder"] * 2)


@pytest.fixture(scope="module")
def overlay():
    return json.loads(OVERLAY.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def effects():
    return json.loads(EFFECTS.read_text(encoding="utf-8"))


def test_overlay_sheet_matches_the_real_cards_and_the_save_numbering(overlay):
    deck = overlay["deck"]
    assert (deck["card_base"], deck["sheet_id"], deck["hero_card_id"]) == (17600, 176, 342)
    sheet = deck["sheet"]
    assert [e["idx"] for e in sheet] == list(range(30))
    assert [e["title"] for e in sheet] == SHEET_ORDER
    for title, (copies, fighter, *_) in REAL_CARDS.items():
        entries = [e for e in sheet if e["title"] == title]
        assert len(entries) == copies, title
        assert {e["fighter"] for e in entries} == {fighter}, title
    assert sum(c for c, *_ in REAL_CARDS.values()) == 30
    assert overlay["forms"] is None and overlay["counters"] == {} and overlay["triggers"] == []
    assert overlay["passives"] == [{"id": "heart_of_the_forest", "effect": "repeat_attack_bonus", "counter": "attacked", "n": 3}]


def test_only_wily_fighting_carries_a_tag_because_it_is_word_for_word_sun_wukongs(overlay):
    tags = {e["title"]: e["tags"] for e in overlay["deck"]["sheet"] if e.get("tags")}
    assert tags == {"Wily Fighting": ["leshen"]}
    assert load_hero("sun-wukong").deck()[18].text == next(c for c in load_hero(SLUG).deck() if c.title == "Wily Fighting").text


def test_generated_herodef_is_a_ranged_hero_whose_two_wolves_start_on_the_board():
    h = load_hero(SLUG)
    assert (h.name, h.fid, h.hp, h.move, h.ranged, h.reach_spaces) == (LESHEN, "leshen", 13, 1, True, 0)
    wolf, = h.sidekicks
    assert (wolf.fid, wolf.name, wolf.count, wolf.hp, wolf.move, wolf.ranged, wolf.start_on_board) == ("wolf", "Wolf", 2, 1, 3, False, None)     # start_on_board is only set for a reserve (0)
    assert [(f.fid, f.on_board) for f in h.fighters()] == [("leshen", True), ("wolf1", True), ("wolf2", True)]
    assert h.ability.startswith("HEART OF THE FOREST") and "move value of 3" in h.ability
    deck = h.deck()
    assert [c.card_id for c in deck] == list(range(17600, 17630))
    for c in deck:
        copies, fighter, kind, value, boost = REAL_CARDS[c.title]
        assert (c.fighter, c.type, c.value, c.boost) == (fighter, kind, value, boost), c.title
    by = {c.title: c for c in deck}
    assert by["Strength of the Pack"].text.endswith("if there are no Wolves in the Leshen's zone.")      # the card has the ONGOING, unmatched-memory does not
    assert by["Vanish into Murder"].text.count("\n") == 1


def test_the_ai_profile_comes_from_the_data():
    profile = load_hero(SLUG).ai_profile
    assert set(profile) == {"leshen", "wolf"} and profile["leshen"]["role"] == "hero" and profile["leshen"]["ranged"]
    assert profile["wolf"]["count"] == 2 and profile["wolf"]["max_hp"] == 1 and profile["wolf"]["move"] == 3


def test_effects_validate_and_every_card_has_ops(effects):
    assert validate_file(EFFECTS) == []
    assert effects["schema"] == 1 and effects["hero"] == SLUG
    titles = [c["title"] for c in effects["cards"]]
    assert sorted(titles) == sorted(REAL_CARDS) and len(titles) == len(set(titles))
    for card in effects["cards"]:
        assert card["copies"] == REAL_CARDS[card["title"]][0]
        assert any(card["effects"].get(m) for m in MOMENTS), card["title"]
        assert (REAL_CARDS[card["title"]][2] == "scheme") == bool(card["effects"]["scheme"])
    assert sorted(p["id"] for p in effects["plugins"]) == ["leshen:mill", "leshen:return", "leshen:vanish"]
    assert [c["title"] for c in effects["cards"] if c.get("ongoing")] == ["Strength of the Pack"]


def test_the_ability_is_the_attack_counter_and_the_return_of_the_vanished_hero(effects):
    ability = effects["ability"]
    assert set(ability["counters"]) == {"attacked", "vanished", "away_hp"}
    by = {t["id"]: t for t in ability["triggers"]}
    assert set(by) == {"heart_of_the_forest", "heart_rests", "reappear"}
    assert by["heart_of_the_forest"]["when"] == {"event": "after_attack", "fighter": {"side": "own"}}
    assert by["heart_of_the_forest"]["ops"] == [{"op": "counter", "name": "attacked", "set": 1}]
    assert by["heart_rests"]["when"] == {"event": "end_of_turn", "player": "owner"} and by["heart_rests"]["ops"] == [{"op": "counter", "name": "attacked", "set": 0}]
    assert by["reappear"]["when"] == {"event": "start_of_turn", "player": "owner"}
    assert [o["op"] for o in by["reappear"]["ops"]] == ["plugin", "revive", "draw"]


def test_card_effects_say_what_the_real_cards_say(effects):
    by = {c["title"]: c for c in effects["cards"]}
    assert by["Primeval Guardian"]["effects"]["during"][1] == {"op": "modify_value", "card": "opponent_card", "amount": {"attr": "boost", "of": "$milled"}}
    assert by["Harrying Strike"]["effects"]["during"][0]["amount"]["times"] == 2
    assert by["Disturbing Howls"]["effects"]["after"][1] == {"op": "gain_action", "amount": 1}
    assert by["Wily Fighting"]["effects"]["after"] == [{"op": "damage", "target": {"side": "enemy", "where": {"adjacent_to": "this"}, "pick": "all"}, "amount": 1}]
    pack = by["Strength of the Pack"]["ongoing"]
    assert pack["triggers"][0]["ops"] == [{"op": "heal", "target": "hero", "amount": 1}] and pack["until"] == {"event": "end_of_turn", "player": "owner"}
    assert by["Vanish into Murder"]["effects"]["scheme"][1] == {"op": "plugin", "id": "leshen:vanish"}


def test_table_data_names_the_pieces_the_dial_the_deck_range_and_its_own_images():
    tts = json.loads(TTS.read_text(encoding="utf-8"))
    assert tts["slug"] == SLUG and tts["deck"]["card_ids"] == [17600, 17629] and tts["deck"]["character_card_id"] == 342
    assert set(tts["fighters"]) == {"leshen", "wolf1", "wolf2"} and tts["fighters"]["leshen"]["dial_max"] == 13
    assert (tts["bag"]["guid"], tts["deck"]["guid"], tts["fighters"]["leshen"]["piece"], tts["fighters"]["leshen"]["dial"]) == ("16d9b6", "6f6441", "0ce772", "3014f8")
    assert {k: v["piece"] for k, v in tts["fighters"].items() if k != "leshen"} == {"wolf1": "0121c2", "wolf2": "950fed"}
    assert all("dial" not in v for k, v in tts["fighters"].items() if k != "leshen")        # a Wolf has 1 hit point: no dial
    assert tts["tokens"] == {} and tts["counter_dials"] == {}


# ---------------------------------------------------------------- the shared CardID range

@pytest.mark.parametrize("other", SHARING)
def test_he_shares_the_card_range_but_not_the_images_with_the_other_decks_of_the_sheet(other):
    mine, theirs = load_hero_table(SLUG), load_hero_table(other)
    assert mine.card_ids == (17600, 17629)
    assert not set(mine.identity) & set(theirs.identity)
    for bot, human in ((SLUG, other), (other, SLUG)):
        defaults = table_defaults(bot, human)
        assert defaults["bot_card_ids"] == list(load_hero_table(bot).card_ids) and defaults["human_card_ids"] == list(load_hero_table(human).card_ids)
        assert defaults["bot_identity"] != defaults["human_identity"]


@pytest.mark.parametrize("other", SHARING)
def test_no_card_of_his_equals_a_card_of_the_other_decks_of_the_range(other):
    assert not set(load_hero(SLUG).deck()) & set(load_hero(other).deck())


def test_his_cards_are_never_medusas_and_medusas_never_his():
    assert not any(is_medusa_card(c) for c in load_hero(SLUG).deck())
    assert all(c not in set(load_hero(SLUG).deck()) for c in load_hero("medusa").deck())


def test_two_decks_with_the_same_images_are_still_refused():
    with pytest.raises(HeroTableError):
        table_defaults(SLUG, SLUG)


def test_he_is_detected_on_either_side_against_any_hero():
    for other in EVERYONE:
        assert detect_heroes(reading(at_bot(SLUG), at_human(other)), BOT_SPOT, HUMAN_SPOT) == (SLUG, other)
        assert detect_heroes(reading(at_bot(other), at_human(SLUG)), BOT_SPOT, HUMAN_SPOT) == (other, SLUG)


def test_the_catalog_names_him_and_his_deck_is_his_own():
    catalog = load_catalog()
    assert catalog.name_of(SLUG) == "The Ancient Leshen"
    assert catalog.identify([f"{f}|{b}" for f, b in load_hero_table(SLUG).identity]).slug == SLUG


def test_he_shares_no_guid_with_any_other_hero():
    """Deck, miniature, dial and the two Wolf tokens (Custom_Token in the save, which real TTS reports as "Tile") are all his own."""
    mine = set(load_hero_table(SLUG).all_guids())
    assert len(mine) == 5
    for slug in [p.stem for p in HEROES_DIR.parent.joinpath("tts").glob("*.json") if p.stem != SLUG]:
        assert not mine & set(load_hero_table(slug).all_guids()), slug
