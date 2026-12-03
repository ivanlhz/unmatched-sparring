"""Nikola Tesla's data: overlay, generated HeroDef, structured effects (DSL v1) and table data agree with each other and with the real
cards of sheet 176 of the tournament save (read from the card images on 2026-12-03), and his deck is told apart from the other decks of the
sheet (same CardIDs 17600-17629) by image and owner. No engine, no TTS, no sockets."""
import json

import pytest

from sparring.combat import is_medusa_card
from sparring.hero_catalog import load_catalog
from sparring.hero_detect import detect_heroes
from sparring.heroes import HEROES_DIR, load_hero
from sparring.tts.hero_table import HeroTableError, load_hero_table, table_defaults
from tools.validate_effects import validate_file
from test_card_identity import SHARING as SHARING_ALL
from test_hero_detect import BOT_SPOT, HUMAN_SPOT, at_bot, at_human, reading

OVERLAY = HEROES_DIR / "overlay" / "nikola-tesla.json"
EFFECTS = HEROES_DIR / "effects" / "nikola-tesla.json"
TTS = HEROES_DIR.parent / "tts" / "nikola-tesla.json"
MOMENTS = ("immediately", "during", "after", "scheme", "boost")
SHARING = [s for s in SHARING_ALL if s != "nikola-tesla"]
EVERYONE = SHARING + ["hellboy", "abe-sapien", "baba-yaga", "liz-sherman", "houdini"]
SHARED_DIAL = "1fc8df"        # the save reuses this Custom_Model GUID for the life dials of Robin Hood, Yennenga and Nikola Tesla

# (copies, type, value, boost) as printed on the cards; every card carries the TESLA band.
REAL_CARDS = {
    "The Alternating Current": (2, "attack", 5, 3), "Death Ray": (3, "attack", 3, 4), "7 Hertz": (3, "attack", 4, 3),
    "Repulsion Blast": (3, "versatile", 2, 2), "X-Ray Radiation": (3, "versatile", 4, 1), "Polyphase Coils": (3, "versatile", 3, 1),
    "Lightning Storm": (3, "versatile", 3, 1), "Kinetic Induction": (3, "versatile", 2, 1), "Intense Experimentation": (3, "defense", 3, 2),
    "Fully Charged": (2, "scheme", None, 1), "Remote Control": (2, "scheme", None, 3),
}
SHEET_ORDER = [t for t, (n, *_) in REAL_CARDS.items() for _ in range(n)]       # the order of the image: the dict is written in it
DISCHARGE_CARDS = ("Death Ray", "7 Hertz", "Repulsion Blast", "X-Ray Radiation", "Polyphase Coils", "Lightning Storm", "Intense Experimentation")


@pytest.fixture(scope="module")
def overlay():
    return json.loads(OVERLAY.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def effects():
    return json.loads(EFFECTS.read_text(encoding="utf-8"))


def test_overlay_sheet_matches_the_real_cards_and_the_save_numbering(overlay):
    deck = overlay["deck"]
    assert (deck["card_base"], deck["sheet_id"], deck["hero_card_id"]) == (17600, 176, 347)
    sheet = deck["sheet"]
    assert [e["idx"] for e in sheet] == list(range(30))
    assert [e["title"] for e in sheet] == SHEET_ORDER and len(SHEET_ORDER) == 30
    assert {e["fighter"] for e in sheet} == {"Nikola Tesla"}
    assert overlay["sidekicks"] == [] and overlay["forms"] is None and overlay["counters"] == {} and overlay["triggers"] == []


def test_generated_herodef_is_a_ranged_hero_alone_and_deals_a_real_deck():
    h = load_hero("nikola-tesla")
    assert (h.name, h.fid, h.hp, h.move, h.ranged, h.reach_spaces) == ("Nikola Tesla", "tesla", 14, 2, True, 0)
    assert not h.sidekicks and [(f.fid, f.on_board) for f in h.fighters()] == [("tesla", True)]
    assert h.ability.startswith("ELECTRICAL OVERFLOW")
    deck = h.deck()
    assert [c.card_id for c in deck] == list(range(17600, 17630)) and [c.title for c in deck] == SHEET_ORDER
    for c in deck:
        _, kind, value, boost = REAL_CARDS[c.title]
        assert (c.fighter, c.type, c.value, c.boost) == ("Nikola Tesla", kind, value, boost), c.title
    text = {c.title: c.text for c in deck}
    assert text["Death Ray"] == "DURING COMBAT: You may discharge coils: - 1 Coil: This card's value is 5. - 2 Coils: Instead, this card's value is 7."
    assert text["Kinetic Induction"] == "AFTER COMBAT: Charge one coil. If you won the combat, charge both."
    assert text["Fully Charged"] == "Charge both coils. Gain 1 action."


def test_the_ai_profile_comes_from_the_data():
    profile = load_hero("nikola-tesla").ai_profile
    assert set(profile) == {"tesla"} and profile["tesla"]["role"] == "hero" and profile["tesla"]["ranged"]


def test_effects_validate_and_every_card_has_ops(effects):
    assert validate_file(EFFECTS) == []
    assert effects["schema"] == 1 and effects["hero"] == "nikola-tesla"
    titles = [c["title"] for c in effects["cards"]]
    assert sorted(titles) == sorted(REAL_CARDS) and len(titles) == len(set(titles))
    for card in effects["cards"]:
        assert card["copies"] == REAL_CARDS[card["title"]][0]
        assert any(card["effects"].get(m) for m in MOMENTS), card["title"]
        assert (REAL_CARDS[card["title"]][1] == "scheme") == bool(card["effects"]["scheme"])
    assert [p["id"] for p in effects["plugins"]] == ["tesla:reveal_top", "tesla:mill"]


def test_the_two_coils_are_one_counter_that_starts_at_one(effects):
    assert effects["ability"]["counters"] == {"coils": {"min": 0, "max": 2, "start": 1}}


def test_the_ability_charges_at_the_end_and_discharges_the_neighbours_at_the_start(effects):
    triggers = {t["id"]: t for t in effects["ability"]["triggers"]}
    assert triggers["coil_charge"]["when"] == {"event": "end_of_turn", "player": "owner"}
    assert triggers["coil_charge"]["ops"] == [{"op": "counter", "name": "coils", "delta": 1}]
    over = triggers["electrical_overflow"]
    assert over["when"] == {"event": "start_of_turn", "player": "owner"} and over["condition"] == {"test": "counter", "name": "coils", "min": 2}
    adjacent = {"side": "enemy", "where": {"adjacent_to": "hero"}, "pick": "all"}
    assert over["ops"] == [{"op": "damage", "target": adjacent, "amount": 1},
                           {"op": "move", "target": adjacent, "amount": 1, "up_to": True, "chooser": "owner"}]


@pytest.mark.parametrize("title", DISCHARGE_CARDS)
def test_every_discharge_card_is_one_choice_of_tiers_paid_from_the_counter(effects, title):
    card = next(c for c in effects["cards"] if c["title"] == title)
    (moment,) = [m for m in MOMENTS if card["effects"][m] and m != "scheme"] if title != "Repulsion Blast" else ["after"]
    (ask,) = [o for o in card["effects"][moment] if o["op"] == "choose_effect"]
    assert ask["tag"] == "discharge" and ask["amount"] == 1
    paid = [next((o["delta"] for o in opt["ops"] if o["op"] == "counter"), 0) for opt in ask["options"]]
    needs = [opt.get("condition", {}).get("min", 0) for opt in ask["options"]]
    assert paid == [0, -1, -2] and needs == [0, 1, 2]


def test_the_numbers_of_the_tiers_are_the_printed_ones(effects):
    by = {c["title"]: c["effects"] for c in effects["cards"]}
    ray = by["Death Ray"]["during"][0]["options"]
    assert [o["ops"][-1] for o in ray[1:]] == [{"op": "set_value", "card": "this", "amount": 5}, {"op": "set_value", "card": "this", "amount": 7}]
    storm = by["Lightning Storm"]["after"][0]["options"]
    assert [o["ops"][-1]["amount"] for o in storm[1:]] == [1, 2]
    draw = by["Intense Experimentation"]["after"][0]["options"]
    assert [[o["amount"] for o in opt["ops"] if o["op"] == "draw"] for opt in draw] == [[1], [2], [3]]
    assert draw[2]["ops"][-1] == {"op": "heal", "target": "hero", "amount": 1}
    assert by["Fully Charged"]["scheme"] == [{"op": "counter", "name": "coils", "set": 2}, {"op": "gain_action", "amount": 1}]
    assert by["Remote Control"]["scheme"] == [{"op": "move", "target": {"side": "enemy", "pick": "all"}, "amount": 2, "up_to": True, "chooser": "owner"},
                                              {"op": "gain_action", "amount": 1}]
    alt = by["The Alternating Current"]["after"][0]["options"]
    assert alt[0]["ops"] == [{"op": "counter", "name": "coils", "set": 2}] and alt[1]["condition"]["min"] == 2
    assert {"op": "heal", "target": "hero", "amount": 2} in alt[1]["ops"]


def test_table_data_names_the_pieces_the_dial_the_deck_range_the_coils_and_its_own_images():
    tts = json.loads(TTS.read_text(encoding="utf-8"))
    assert tts["slug"] == "nikola-tesla" and tts["deck"]["card_ids"] == [17600, 17629] and tts["deck"]["character_card_id"] == 347
    assert (tts["bag"]["guid"], tts["bag"]["inner"], tts["deck"]["guid"]) == ("3ac954", "a0844d", "14d3c9")
    assert tts["fighters"] == {"tesla": {"piece": "22a14b", "dial": SHARED_DIAL, "dial_max": 14}}
    assert tts["tokens"] == {"coil1": "7b524a", "coil2": "9925c7"} and tts["counter_dials"] == {}
    for name in ("coil1", "coil2"):
        assert tts["token_faces"][name]["faces"] == {"discharged": 0, "charged": 180}


# ---------------------------------------------------------------- the shared CardID range

@pytest.mark.parametrize("other", SHARING)
def test_tesla_shares_the_card_range_but_not_the_images_with_the_other_decks_of_the_sheet(other):
    mine, theirs = load_hero_table("nikola-tesla"), load_hero_table(other)
    assert mine.card_ids == (17600, 17629) and theirs.card_ids[0] in (17600, 18700)
    if theirs.card_ids[0] == 17600:
        assert not set(mine.identity) & set(theirs.identity)
        for bot, human in (("nikola-tesla", other), (other, "nikola-tesla")):
            defaults = table_defaults(bot, human)
            assert defaults["bot_card_ids"] == list(load_hero_table(bot).card_ids) and defaults["human_card_ids"] == list(load_hero_table(human).card_ids)
            assert defaults["bot_identity"] != defaults["human_identity"]


@pytest.mark.parametrize("other", SHARING)
def test_no_card_of_tesla_equals_a_card_of_the_other_decks(other):
    assert not set(load_hero("nikola-tesla").deck()) & set(load_hero(other).deck())


def test_tesla_cards_are_never_medusas_and_medusas_never_his():
    assert not any(is_medusa_card(c) for c in load_hero("nikola-tesla").deck())
    assert all(c not in set(load_hero("nikola-tesla").deck()) for c in load_hero("medusa").deck())


def test_two_decks_with_the_same_images_are_still_refused():
    with pytest.raises(HeroTableError):
        table_defaults("nikola-tesla", "nikola-tesla")


def test_tesla_is_detected_on_either_side_against_any_hero():
    for other in EVERYONE:
        assert detect_heroes(reading(at_bot("nikola-tesla"), at_human(other)), BOT_SPOT, HUMAN_SPOT) == ("nikola-tesla", other)
        assert detect_heroes(reading(at_bot(other), at_human("nikola-tesla")), BOT_SPOT, HUMAN_SPOT) == (other, "nikola-tesla")


def test_the_catalog_names_tesla_and_his_deck_is_his_own():
    catalog = load_catalog()
    assert catalog.name_of("nikola-tesla") == "Nikola Tesla"
    assert catalog.identify([f"{f}|{b}" for f, b in load_hero_table("nikola-tesla").identity]).slug == "nikola-tesla"


def test_only_the_life_dial_guid_is_shared_with_other_heroes_and_only_with_robin_hood_and_yennenga():
    mine = set(load_hero_table("nikola-tesla").all_guids())
    for slug in [p.stem for p in HEROES_DIR.parent.joinpath("tts").glob("*.json") if p.stem != "nikola-tesla"]:
        common = mine & set(load_hero_table(slug).all_guids())
        assert common == ({SHARED_DIAL} if slug in ("robin-hood", "yennenga") else set()), slug
