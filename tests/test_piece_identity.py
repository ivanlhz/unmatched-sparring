"""Piece identity: a miniature is found by GUID and checked by name (docs/card-identity.md, "Piece identity").

The tournament save gives Abe Sapien's and Donatello's miniatures the same GUID (4fdf31). TTS keeps GUIDs unique: the second
one out of its bag gets a new one. `build` models that (tests/test_d3_table_effects.py, `reassigned_guid`): the data still
says 4fdf31 for both, the table has one of them under another GUID."""
from __future__ import annotations

import json
from collections import defaultdict

import pytest

from sparring import session_pieces as piece_id
from sparring.tts.hero_table import TTS_DIR, load_hero_table
from test_d3_table_effects import build
from test_donatello_session import SPOTS, AsideTable

SHARED = "4fdf31"
PAIR = [("abe-sapien", "donatello"), ("donatello", "abe-sapien")]


def reassigned_fid(session, table, cfg) -> str:
    """The fighter whose piece TTS gave a new GUID: its configured GUID is the other's."""
    return next(fid for fid, v in table.pieces.items() if v != session.cfg.pieces[fid])


def make(tmp_path, bot, human, **kw):
    return build(tmp_path, bot, human, (), table_cls=AsideTable, **SPOTS, **kw)


def check(session) -> None:
    """What start / resume / adopt do: arm the check; the step's first table read carries it out."""
    session._check_pieces()
    session._table_pieces()


def swap_reassignment(session, table) -> str:
    """The other way round: TTS gave the new GUID to the fighter that is first in the config (the bot's). Returns its fid."""
    first, second = [f for f in table.pieces if session.cfg.pieces[f] == SHARED]
    new = table.pieces[second]
    table.pieces[first], table.pieces[second] = new, SHARED
    table.guid_name[new], table.guid_name[SHARED] = table.guid_name[SHARED], table.guid_name[new]
    return first


def test_every_guid_in_the_hero_data_belongs_to_one_hero_except_the_known_collisions():
    """Pieces, dials, decks, tokens and counter dials of all the heroes. The second collision is a dial: the save gives Lobster
    Johnson's life dial (in Hellboy's bag) and The Jackalope's (in Bigfoot's) the GUID 18c384. The third is a miniature: Daisy's token
    (Jill Trent's bag) and Abe Sapien's agent Carla are both 0bf463. The fourth is a dial too: Tomoe Gozen's life dial has Donatello's
    GUID ca8e35 (the save reuses it for Chupacabra's and Little Red's as well; each dial is named after its hero; Little Red's deck, miniature, Huntsman and Basket are her own). The fifth is John Henry's dial, 887823, also Raphael's. The sixth is Rosie the Riveter's life dial, facfe3, also Wyatt Earp's (the save reuses it; each dial is named after its hero). The seventh is Loki's life dial, bcd809, also Medusa's (a Custom_Model named after its hero). The eighth is Robin Hood's life dial, 1fc8df, also Yennenga's (a Custom_Model named after its hero; Nikola Tesla's life dial is the same object). The ninth and tenth are Sherlock Holmes' life dial, feaa22, which is Achilles' (a Custom_Model named after its fighter), and Dr. Watson's, ec605e, which is Patroclus'. The eleventh and twelfth are Shredder's life dial, facfe3 (also Rosie's and Wyatt Earp's), and Bebop & Rocksteady's, 45adc0 (also Rosie's): each dial is named after its fighter."""
    owners = defaultdict(set)
    for path in TTS_DIR.glob("*.json"):
        for g in load_hero_table(path.stem).all_guids():
            owners[g].add(path.stem)
    shared = {g: sorted(s) for g, s in owners.items() if len(s) > 1}
    assert shared == {SHARED: ["abe-sapien", "donatello"], "18c384": ["bigfoot", "hellboy"], "0bf463": ["abe-sapien", "jill-trent"], "ca8e35": ["chupacabra", "donatello", "little-red-riding-hood", "tomoe-gozen"], "7b2a33": ["triss-yennefer", "yennefer-triss"], "887823": ["john-henry", "raphael"], "166320": ["bullseye", "george-washington"], "facfe3": ["rosie-the-riveter", "shredder", "wyatt-earp"], "45adc0": ["rosie-the-riveter", "shredder"], "3ec3d1": ["houdini", "yennenga"], "bcd809": ["loki", "medusa"], "1fc8df": ["nikola-tesla", "robin-hood", "yennenga"], "feaa22": ["achilles", "sherlock-holmes"], "ec605e": ["achilles", "sherlock-holmes"]}


def test_plain_name_strips_tts_colour_tags():
    assert piece_id.plain_name("[6f2176]Donatello") == "donatello"
    assert piece_id.plain_name("[b][ff0000]Abe  Sapien[-][/b]") == "abe sapien"
    assert piece_id.plain_name(None) == ""


@pytest.mark.parametrize("bot,human", PAIR)
def test_the_start_up_check_follows_the_piece_that_carries_the_name(tmp_path, bot, human):
    session, table, game, fake, cfg, client = make(tmp_path, bot, human)
    try:
        table.name_prefix = "[6f2176]"
        other = reassigned_fid(session, table, cfg)
        wrong = session.cfg.pieces[other]
        assert wrong == SHARED and table.pieces[other] != SHARED
        owner = next(f for f in session.cfg.pieces if f != other and session.cfg.pieces[f] == SHARED)
        assert piece_id.problems(session, piece_id.read(session)) == {other: owner}
        session.messages = []
        check(session)
        assert session.cfg.pieces[other] == table.pieces[other] != SHARED
        assert session.cfg.pieces[owner] == SHARED
        assert session.resolved_pieces == {other: [table.pieces[other]]}
        said = [str(m) for m in session.messages]
        assert sum(table.pieces[other] in m for m in said) == 1, said                     # one line for the resolution
        assert sum(SHARED in m and "piece" not in m.lower() for m in said) >= 1           # and the shared-GUID warning
        assert piece_id.problems(session, piece_id.read(session)) == {}
        # both pieces are tracked apart: moving one never moves the other
        session.sync_positions()
        assert {f: game.fighters[f].pos for f in (other, owner)} == {f: table.positions[cfg.nicknames[f]] for f in (other, owner)}
        free = sorted(game.board.spaces)[7]
        table.positions[cfg.nicknames[other]] = free
        session.snap = None
        session.sync_positions()
        assert game.fighters[other].pos == free and game.fighters[owner].pos != free
        assert session.configured_pieces[other] == [SHARED]                               # the data side is untouched
    finally:
        client.close()
        fake.close()


def test_a_collision_met_in_mid_game_is_resolved_on_the_first_table_read(tmp_path):
    session, table, game, fake, cfg, client = make(tmp_path, "abe-sapien", "donatello")
    try:
        other = reassigned_fid(session, table, cfg)
        found = session._table_pieces()
        assert found[other]["guid"] == table.pieces[other] and found[other]["name"] == cfg.nicknames[other]
        assert table.count("find_pieces_by_name") == 1
        session._table_pieces()
        assert table.count("find_pieces_by_name") == 1, "a resolved piece is not looked for again"
        assert any(table.pieces[other] in str(m) for m in session.messages)
    finally:
        client.close()
        fake.close()


def test_a_piece_nobody_can_name_is_not_guessed(tmp_path):
    """The other hero's miniature sits at the GUID and no loose object carries this hero's name (still in its bag):
    the GUID stays, one warning, no second search."""
    session, table, game, fake, cfg, client = make(tmp_path, "abe-sapien", "donatello")
    try:
        other = reassigned_fid(session, table, cfg)
        table.positions.pop(cfg.nicknames[other])                                          # not out of its bag yet
        check(session)
        assert session.cfg.pieces[other] == SHARED and session.resolved_pieces == {}
        assert sum("candidat" in str(m) for m in session.messages) == 1
        session.messages = []
        session._table_pieces()
        session._table_pieces()
        assert table.count("find_pieces_by_name") == 1 and not session.messages
    finally:
        client.close()
        fake.close()


@pytest.mark.parametrize("bot,human", PAIR)
def test_resume_keeps_the_resolved_guid(tmp_path, bot, human):
    first, table, game, fake, cfg, client = make(tmp_path, bot, human)
    try:
        other = reassigned_fid(first, table, cfg)
        check(first)
        saved = json.loads(json.dumps(first._to_dict(None)))
        assert saved["resolved_pieces"] == {other: [table.pieces[other]]}
        (tmp_path / "again").mkdir()
        resumed, table2, _, fake2, cfg2, client2 = make(tmp_path / "again", bot, human)
        try:
            table2.pieces, table2.guid_name = table.pieces, table.guid_name
            table2.positions = table.positions
            assert resumed.cfg.pieces[other] == SHARED
            resumed.load_dict(saved)                                  # same table (configured GUIDs), so the fingerprint matches
            assert resumed.cfg.pieces[other] == table.pieces[other]
            searches = table2.count("find_pieces_by_name")
            check(resumed)
            assert table2.count("find_pieces_by_name") == searches, "the saved GUID already holds the right piece"
            assert resumed.resolved_pieces == {other: [table.pieces[other]]}
            assert resumed.fingerprint()["config_hash"] == first.fingerprint()["config_hash"]
        finally:
            client2.close()
            fake2.close()
    finally:
        client.close()
        fake.close()


def test_an_untouched_pair_is_not_searched_for(tmp_path):
    session, table, game, fake, cfg, client = make(tmp_path, "medusa", "donatello")
    try:
        check(session)
        assert table.count("find_pieces_by_name") == 0 and session.resolved_pieces == {}
        assert not any(SHARED in str(m) for m in session.messages)
    finally:
        client.close()
        fake.close()


def test_the_name_search_builder_is_read_only_and_safe():
    from sparring import play
    from sparring.tts import lua
    s = lua.find_pieces_by_name(["abe sapien", "donatello"])
    assert lua.is_sendable(s) and s.startswith("-- sparring:find_pieces_by_name") and "find_pieces_by_name" in play.READ_ONLY_TAGS
    with pytest.raises(ValueError):
        lua.find_pieces_by_name(['x"]=true} os.exit() --'])


@pytest.mark.parametrize("bot,human", PAIR)
@pytest.mark.parametrize("bot_is_reassigned", [False, True])
def test_naming_the_pieces_never_renames_a_shared_guid(tmp_path, bot, human, bot_is_reassigned):
    session, table, game, fake, cfg, client = make(tmp_path, bot, human)
    try:
        other = swap_reassignment(session, table) if bot_is_reassigned else reassigned_fid(session, table, cfg)
        session._name_pieces()
        session.snap = None
        session.flush() if hasattr(session, "flush") else session._flush()
        assert SHARED not in table.piece_names
        assert table.pieces[other] in table.piece_names or session.cfg.pieces[other] == SHARED
        check(session)
        assert session.cfg.pieces[other] == table.pieces[other] != SHARED
        assert piece_id.problems(session, piece_id.read(session)) == {}
        session._name_pieces()
        session._flush()
        assert table.guid_name[session.cfg.pieces[other]] == cfg.nicknames[other]
    finally:
        client.close()
        fake.close()


@pytest.mark.parametrize("kind", ["Custom_Tile", "Bag", "Infinite_Bag", "Tile_Square"])
def test_only_a_miniature_or_token_type_is_taken_for_a_piece(tmp_path, kind):
    session, table, game, fake, cfg, client = make(tmp_path, "abe-sapien", "donatello")
    try:
        other = reassigned_fid(session, table, cfg)
        table.found_type = kind
        check(session)
        assert session.cfg.pieces[other] == SHARED and session.resolved_pieces == {}
    finally:
        client.close()
        fake.close()


def test_the_name_is_normalised_the_same_way_on_both_sides():
    assert piece_id.plain_name("  [E77204]Abe 	 Sapien[-]  ") == "abe sapien"
    from sparring.tts import lua
    s = lua.find_pieces_by_name(["abe sapien"])
    assert '"%s+", " "' in s and '"%[[%w%-/]*%]"' in s
