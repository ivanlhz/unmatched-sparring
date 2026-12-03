"""Moon Knight's data: overlay, generated HeroDef, structured effects (DSL v1) and table data agree with each other and with the real
cards of sheet 550 of the tournament save (read from the image on 2026-12-03), and the three identities are one miniature with three
GUIDs (its states). No engine, no TTS, no sockets."""
import json

import pytest

from sparring.hero_catalog import load_catalog
from sparring.hero_detect import detect_heroes
from sparring.heroes import HEROES_DIR, load_hero
from sparring.tts.hero_table import load_hero_table
from tools.validate_effects import validate_file
from test_hero_detect import BOT_SPOT, HUMAN_SPOT, at_bot, at_human, reading

OVERLAY = HEROES_DIR / "overlay" / "moon-knight.json"
EFFECTS = HEROES_DIR / "effects" / "moon-knight.json"
TTS = HEROES_DIR.parent / "tts" / "moon-knight.json"
MOMENTS = ("immediately", "during", "after", "scheme", "boost")

# (copies, type, value, boost) as printed on the cards; every card is band ANY.
REAL_CARDS = {
    "I'm Not Real": (3, "attack", 4, 2),
    "That's Why I Always Win": (3, "attack", 3, 2),
    "That's The Part I Like": (2, "versatile", 3, 2),
    "Let Your Insanity Guide You": (2, "versatile", 1, 2),
    "A Totally Sane Thing To Do": (3, "versatile", 2, 1),
    "Feint": (3, "versatile", 2, 1),
    "Fist of Khonshu": (2, "versatile", 3, 2),
    "Good Enough For Us": (2, "versatile", 4, 1),
    "Past and Present Intermingle": (3, "versatile", 2, 2),
    "We're All In This Together": (3, "defense", 3, 2),
    "Madness Will Keep You Alive": (2, "scheme", None, 3),
    "Travelers of The Night": (2, "scheme", None, 3),
}
SHEET_ORDER = [t for t, (n, *_) in REAL_CARDS.items() for _ in range(n)]


@pytest.fixture(scope="module")
def effects():
    return json.loads(EFFECTS.read_text(encoding="utf-8"))


def test_overlay_sheet_matches_the_real_cards_and_the_save_numbering():
    overlay = json.loads(OVERLAY.read_text(encoding="utf-8"))
    deck = overlay["deck"]
    assert (deck["card_base"], deck["sheet_id"], deck["hero_card_id"]) == (55000, 550, 18300)
    assert [e["idx"] for e in deck["sheet"]] == list(range(30))
    assert [e["title"] for e in deck["sheet"]] == SHEET_ORDER and {e["fighter"] for e in deck["sheet"]} == {"any"}
    assert sum(n for n, *_ in REAL_CARDS.values()) == 30 and overlay["sidekicks"] == []


def test_generated_herodef_has_one_fighter_the_cycle_and_the_four_passives():
    h = load_hero("moon-knight")
    assert (h.name, h.fid, h.hp, h.move, h.ranged, h.sidekicks) == ("Moon Knight", "moonknight", 16, 3, False, ())
    assert h.forms.cycle == ("Moon Knight", "Khonshu", "Mr. Knight") and h.forms.counter == "identity"
    assert [h.forms.of(i) for i in range(5)] == ["Moon Knight", "Khonshu", "Mr. Knight", "Moon Knight", "Khonshu"]
    assert h.attack_bonus("Khonshu", True) == 2 and h.attack_bonus("Moon Knight", True) == 0 and h.attack_bonus("Mr. Knight", True) == 0
    assert h.attack_bonus("Khonshu", False) == 0
    assert h.defense_bonuses("Mr. Knight") == [(1, "Mr. Knight")] and not h.defense_bonuses("Khonshu") and not h.defense_bonuses("Moon Knight")
    assert h.effect_immune("Khonshu") and not h.effect_immune("Moon Knight") and not h.effect_immune("Mr. Knight")
    assert h.start_steps("Moon Knight") == 2 and not h.start_steps("Khonshu") and not h.start_steps("Mr. Knight")
    assert not h.counters
    deck = h.deck()
    assert [c.card_id for c in deck] == list(range(55000, 55030)) and [c.title for c in deck] == SHEET_ORDER
    for c in deck:
        _, kind, value, boost = REAL_CARDS[c.title]
        assert (c.fighter, c.type, c.value, c.boost) == ("any", kind, value, boost), c.title
    assert next(c for c in deck if c.title == "I'm Not Real").text == "AFTER COMBAT: You may change to your next identity."
    assert next(c for c in deck if c.title == "Madness Will Keep You Alive").text == (
        "Recover 2 health. If you started your turn in a different space, gain 1 action.")


def test_the_ai_profile_comes_from_the_data():
    profile = load_hero("moon-knight").ai_profile
    assert set(profile) == {"moonknight"} and profile["moonknight"]["role"] == "hero" and not profile["moonknight"]["ranged"]


def test_effects_validate_and_every_card_has_ops(effects):
    assert validate_file(EFFECTS) == []
    assert effects["schema"] == 1 and effects["hero"] == "moon-knight"
    titles = [c["title"] for c in effects["cards"]]
    assert sorted(titles) == sorted(REAL_CARDS) and len(titles) == len(set(titles))
    for card in effects["cards"]:
        assert card["copies"] == REAL_CARDS[card["title"]][0]
        assert any(card["effects"].get(m) for m in MOMENTS) or card.get("may_boost"), card["title"]
        assert (REAL_CARDS[card["title"]][1] == "scheme") == bool(card["effects"]["scheme"])
    assert [c["title"] for c in effects["cards"] if c.get("may_boost")] == ["That's Why I Always Win"]
    assert sorted(p["id"] for p in effects["plugins"]) == ["moonknight:insanity", "moonknight:next_identity",
                                                           "moonknight:part_i_like", "moonknight:past_and_present"]


def test_the_ability_moves_2_as_moon_knight_and_changes_identity_at_the_end_of_every_turn(effects):
    triggers = {t["id"]: t for t in effects["ability"]["triggers"]}
    assert triggers["moon_knight_move"]["when"] == {"event": "start_of_turn", "player": "owner"}
    assert triggers["moon_knight_move"]["condition"] == {"test": "form_is", "form": "Moon Knight"}
    assert triggers["moon_knight_move"]["ops"] == [{"op": "move", "target": "hero", "amount": 2, "up_to": True, "chooser": "owner"}]
    assert triggers["next_identity"]["when"] == {"event": "end_of_turn", "player": "owner"} and "condition" not in triggers["next_identity"]
    assert triggers["next_identity"]["ops"] == [{"op": "plugin", "id": "moonknight:next_identity"}]


def test_card_effects_say_what_the_real_cards_say(effects):
    by = {c["title"]: c["effects"] for c in effects["cards"]}
    change = {"op": "plugin", "id": "moonknight:next_identity"}
    assert by["I'm Not Real"]["after"] == [{"op": "optional", "chooser": "owner", "ops": [change]}]
    assert by["Feint"]["immediately"] == [{"op": "cancel_effects", "card": "opponent_card"}]
    assert by["Let Your Insanity Guide You"]["after"][1] == {"op": "draw", "player": "owner", "amount": {"attr": "boost", "of": "$insanity"}}
    assert by["A Totally Sane Thing To Do"]["after"] == [
        {"op": "optional", "chooser": "owner", "ops": [{"op": "damage", "target": {"role": "combatant", "pick": "all"}, "amount": 2}]}]
    won = {"test": "combat_result", "result": "won"}
    assert by["Fist of Khonshu"]["after"][0]["condition"] == won
    assert by["Fist of Khonshu"]["after"][0]["then"] == [{"op": "move", "target": "opposing", "amount": 4, "up_to": True, "chooser": "owner"}]
    assert by["We're All In This Together"]["after"][0]["condition"] == won
    assert by["We're All In This Together"]["after"][0]["then"] == [{"op": "draw", "player": "owner", "amount": 1}]
    assert by["That's The Part I Like"]["after"][0]["condition"] == won
    assert by["Good Enough For Us"]["after"][0]["ops"] == [{"op": "draw", "player": "owner", "amount": 2},
                                                           {"op": "damage", "target": "hero", "amount": 2}]
    assert by["Madness Will Keep You Alive"]["scheme"][0] == {"op": "heal", "target": "hero", "amount": 2}
    assert by["Madness Will Keep You Alive"]["scheme"][1]["condition"] == {"test": "moved_this_turn", "fighter": "hero"}
    assert by["Travelers of The Night"]["scheme"] == [
        {"op": "move", "target": "hero", "amount": 4, "up_to": True, "through_enemies": True, "chooser": "owner"},
        {"op": "gain_action", "amount": 1}]


def test_table_data_the_identity_is_one_miniature_with_three_guids_one_per_state():
    tts = json.loads(TTS.read_text(encoding="utf-8"))
    assert tts["slug"] == "moon-knight" and tts["deck"]["card_ids"] == [55000, 55029] and tts["deck"]["character_card_id"] == 18300
    assert tts["bag"]["guid"] == "b840b3" and tts["deck"]["guid"] == "01ff30"
    assert set(tts["fighters"]) == {"moonknight"} and tts["fighters"]["moonknight"]["dial_max"] == 16
    assert tts["fighters"]["moonknight"]["piece"] == ["9b9a07", "d8b363", "ad857b"]      # state 1 Moon Knight, 2 Khonshu, 3 Mr. Knight
    assert tts["tokens"] == {} and tts["counter_dials"] == {}
    table = load_hero_table("moon-knight")
    assert list(table.fighters["moonknight"].pieces) == tts["fighters"]["moonknight"]["piece"]
    assert table.identity_card == ("d85f35", "0923ca", "a8fbae")       # the ID card's three states, in the order of the cycle (MK7)


def test_the_sheets_images_are_his_own_and_no_other_deck_shares_them():
    mine = set(load_hero_table("moon-knight").identity)
    for path in HEROES_DIR.parent.joinpath("tts").glob("*.json"):
        if path.stem != "moon-knight":
            assert not mine & set(load_hero_table(path.stem).identity), path.stem


def test_moon_knight_is_detected_on_either_side():
    for other in ("hellboy", "abe-sapien", "medusa", "robin-hood", "houdini"):
        assert detect_heroes(reading(at_bot("moon-knight"), at_human(other)), BOT_SPOT, HUMAN_SPOT) == ("moon-knight", other)
        assert detect_heroes(reading(at_bot(other), at_human("moon-knight")), BOT_SPOT, HUMAN_SPOT) == (other, "moon-knight")


def test_the_catalog_names_moon_knight_and_his_deck_is_his_own():
    catalog = load_catalog()
    assert catalog.name_of("moon-knight") == "Moon Knight"
    assert catalog.identify([f"{f}|{b}" for f, b in load_hero_table("moon-knight").identity]).slug == "moon-knight"
