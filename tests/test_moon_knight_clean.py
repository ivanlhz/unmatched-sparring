"""Clean table and Moon Knight's ID card (the real `lua.clear_setup` on the Lua runtime): the card is removed in every state. States 2 and 3 of the card
have CardID 55000, the first playing card of his sheet, and their own 1x1 images, so neither the CardID range nor the deck image finds them: the
GUIDs of `HeroTable.identity_card` do. A Card of CardID 55000 that is not his ID card and not his deck's is left alone."""
from __future__ import annotations

import json
from pathlib import Path

from sparring.player_setup import clear_script
from sparring.tts import lua
from sparring.tts.hero_table import load_hero_table
from test_review9 import rt, run  # noqa: F401

MK = load_hero_table("moon-knight")
STATE_IMAGES = {"FaceURL": "https://steamusercontent-a.akamaihd.net/ugc/x/7811CCB06C64665D91013F14DCD5BF9FEC7BD2DA/",
                "BackURL": "https://steamusercontent-a.akamaihd.net/ugc/x/C86A3F40D46D8E654D00B472DA031F58CF7977BC/", "NumWidth": 1, "NumHeight": 1}


def clean(rt, id_cards=True):
    return run(rt, lua.clear_setup([(MK.card_ids, MK.identity, MK.character_card_id, MK.extra_character_card_ids)], sorted(MK.all_guids()), [], [],
                                   (26.0, 36.0), id_cards=MK.identity_card if id_cards else ()))


def lay(rt, guid, card_id, custom=None):
    rt.globals().mkobj(rt.table_from({"guid": guid, "type": "Card", "cid": card_id, "owner": "x",
                                       "pos": rt.table_from({"x": 3.0, "y": 1.0, "z": 3.0})}))
    if custom:
        rt.globals().getObjectFromGUID(guid).custom = rt.table_from({"550": rt.table_from(custom)})


def left(rt, guid) -> bool:
    return rt.globals().getObjectFromGUID(guid) is not None


def test_the_id_card_is_removed_in_each_of_its_states(rt):
    for guid, card_id, custom in (("d85f35", MK.character_card_id, None), ("0923ca", 55000, STATE_IMAGES), ("a8fbae", 55000, STATE_IMAGES)):
        lay(rt, guid, card_id, custom)
        res = clean(rt)
        assert not left(rt, guid) and res["cards"] == 1, guid


def test_a_card_of_the_same_card_id_that_is_not_the_id_card_is_left_alone(rt):
    lay(rt, "stray1", 55000, STATE_IMAGES)
    clean(rt)
    assert left(rt, "stray1")


def test_the_data_lists_the_id_card_among_the_guids_of_the_hero_and_the_gate_script_carries_it():
    assert set(MK.identity_card) <= set(MK.all_guids())
    raw = json.loads((Path(__file__).resolve().parent.parent / "config" / "table.json").read_text(encoding="utf-8"))
    script = clear_script(raw)
    assert "local ID_CARDS = {" + ", ".join(f'["{g}"] = true' for g in sorted(MK.identity_card)) + "}" in script


def test_the_positional_card_reads_never_take_the_id_card_for_a_playing_card(rt):
    """State 2 and 3 of the ID card have CardID 55000, the first card of his sheet (I'm Not Real): at a spot where a card is read it must not be one."""
    for name, face_down in (("ID - Khonshu", False), ("ID - Mr. Knight", True)):
        rt.globals().mkobj(rt.table_from({"guid": "idc", "type": "Card", "cid": 55000, "owner": "x", "name": name, "is_face_down": face_down,
                                           "pos": rt.table_from({"x": 3.0, "y": 1.0, "z": 3.0})}))
        rt.globals().mkobj(rt.table_from({"guid": "real", "type": "Card", "cid": 55000, "owner": "x", "is_face_down": face_down,
                                           "pos": rt.table_from({"x": 3.1, "y": 1.0, "z": 3.0})}))
        read = lua.read_face_down_cards(3.0, 3.0) if face_down else lua.read_cards_at(3.0, 3.0)
        assert [row["guid"] for row in run(rt, read)] == ["real"], name
        rt.globals().getObjectFromGUID("idc").destruct()
        rt.globals().getObjectFromGUID("real").destruct()
