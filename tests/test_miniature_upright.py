"""Live 29/11/2026 (TS_AutoSave): Pandora's miniature (8603fa, saved standing at 0 210 0) was found lying on the board at (0, 2.6, 270) after the bot
set her on the table. The bot stands up a hero miniature it sets down, decided from the TABLE DATA (a life dial and no `faces`), never from the
object's type (live `o.type` is the category, "Figurine", not the save's "Custom_Assetbundle") and never for a piece whose Z rotation IS its life
(Yennenga's Archers, Custom_Model, faces {2: 0, 1: 180}) or a piece with no life dial (Pandora's Kakodaemons). A sidekick token that HAS a dial
(Jackalope, Patroclus, Wong...) has no faces and is stood face up like a miniature. Real Lua through lupa, with the live type; FakeTTS rigs for the Python side."""
from __future__ import annotations

import dataclasses

import pytest

from sparring.tts import lua
from sparring.tts.hero_table import load_hero_table
from test_e2_human_cards import rig, with_rig  # noqa: F401
from test_official_save_setup import tts  # noqa: F401
from test_player_setup import run

lupa = pytest.importorskip("lupa")


def rotation(tts, guid):  # noqa: F811
    r = tts.globals().getObjectFromGUID(guid).rot
    return (r.x, r.y, r.z)


def lay(tts, guid, rot, kind="Figurine"):  # noqa: F811
    tts.execute(f"mkobj({{guid = '{guid}', type = '{kind}', pos = Vector(0.9, 2.8, 7.3), rot = Vector({rot[0]}, {rot[1]}, {rot[2]})}})")


def move(tts, bprd, guid, upright):  # noqa: F811
    tts.execute("mkobj({guid = 'ec6f27', type = 'Generic', pos = Vector(0, 1, 0), rot = Vector(0, 0, 0)})")
    return run(tts, lua.move_piece(bprd, guid, sorted(bprd.spaces)[0], "ec6f27", upright))


def place(tts, guid, upright):  # noqa: F811
    return run(tts, lua.place_piece(guid, 4.9, 1.9, 25.9, upright))


# ---------- the Lua: what `upright` does, with the live object type ----------
def test_place_piece_stands_a_toppled_figurine_up_when_asked(tts):  # noqa: F811
    lay(tts, "8603fa", (0, 2.6, 270))
    assert place(tts, "8603fa", True) == {"moved": "8603fa"}
    assert rotation(tts, "8603fa") == (0, 2.6, 0)


def test_move_piece_stands_a_toppled_figurine_up_when_asked(tts, bprd):  # noqa: F811
    lay(tts, "8603fa", (0, 2.6, 270))
    assert move(tts, bprd, "8603fa", True) == {"moved": "8603fa"}
    assert rotation(tts, "8603fa") == (0, 2.6, 0)


@pytest.mark.parametrize("how", ["place", "move"])
def test_a_piece_not_asked_to_stand_keeps_its_rotation_an_archer_at_one_life_keeps_its_face(tts, bprd, how):  # noqa: F811
    lay(tts, "cbb5f5", (0, 90, 180), kind="Figurine")
    (place(tts, "cbb5f5", False) if how == "place" else move(tts, bprd, "cbb5f5", False))
    assert rotation(tts, "cbb5f5") == (0, 90, 180)


def test_a_negative_angle_is_normalised_before_judging_the_tilt(tts):  # noqa: F811
    lay(tts, "8603fa", (0, 2.6, -90))
    place(tts, "8603fa", True)
    assert rotation(tts, "8603fa") == (0, 2.6, 0)


def test_an_angle_that_wraps_round_to_upright_is_not_a_tilt(tts):  # noqa: F811
    lay(tts, "8603fa", (359.99, 40, 0.4))
    place(tts, "8603fa", True)
    assert rotation(tts, "8603fa") == (359.99, 40, 0.4)


# ---------- the Python: which fighters are asked to stand ----------
def spy(monkeypatch):
    calls = []
    for name in ("move_piece", "place_piece"):
        real = getattr(lua, name)

        def wrapped(*a, _real=real, _name=name, **k):
            calls.append((_name, a[1] if _name == "move_piece" else a[0], k.get("upright", False)))
            return _real(*a, **k)
        monkeypatch.setattr(lua, name, wrapped)
    return calls


@with_rig("yennenga", "hellboy")
def test_an_archer_is_never_asked_to_stand_and_a_hero_is(rig):  # noqa: F811
    session, table, game, fake, cfg = rig
    assert not session._stands("archer1") and not session._stands("archer2"), "the Archer's life is the Z rotation of its piece"
    assert session._stands("yennenga") and session._stands("hellboy")


@with_rig("pandora", "hellboy")
def test_pandoras_miniature_stands_and_her_kakodaemons_do_not(rig):  # noqa: F811
    session, table, game, fake, cfg = rig
    table_data = load_hero_table("pandora").fighters
    assert session._stands("pandora") and not any(session._stands(f) for f in table_data if f.startswith("kakodaemon"))


@with_rig("pandora", "hellboy")
def test_the_bots_move_of_a_miniature_goes_out_asking_it_to_stand(rig, monkeypatch):  # noqa: F811
    session, table, game, fake, cfg = rig
    calls = spy(monkeypatch)
    space = sorted(game.board.spaces)[0]
    session._move_piece("pandora", space)
    session._move_piece("kakodaemon1", space)
    by_guid = {g: up for _, g, up in calls}
    assert by_guid[cfg.session_config().pieces["pandora"]] is True
    assert by_guid[cfg.session_config().pieces["kakodaemon1"]] is False


@with_rig("bigfoot", "hellboy")
def test_a_sidekick_token_with_a_life_dial_is_stood_face_up_like_a_miniature(rig):  # noqa: F811
    session, table, game, fake, cfg = rig
    spec = load_hero_table("bigfoot").fighters["jackalope"]
    assert spec.dial is not None and spec.faces is None
    assert session._stands("jackalope")


@with_rig("yennenga", "hellboy")
def test_a_piece_with_a_dial_and_faces_is_not_stood_up(rig, monkeypatch):  # noqa: F811
    """No fighter has both today; the `faces` clause is what keeps a future one from being turned back to its first life."""
    session, table, game, fake, cfg = rig
    real = load_hero_table("yennenga")
    archer = dataclasses.replace(real.fighters["archer1"], dial="d1a1", dial_max=2)
    assert archer.faces is not None and archer.dial is not None
    synthetic = dataclasses.replace(real, fighters={**real.fighters, "archer1": archer})
    monkeypatch.setattr("sparring.session.load_hero_table", lambda slug: synthetic if slug == "yennenga" else load_hero_table(slug))
    assert not session._stands("archer1")
