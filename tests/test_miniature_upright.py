"""Live 29/11/2026 (TS_AutoSave): Pandora's miniature (8603fa, Custom_Assetbundle, saved standing at 0 210 0) was found lying on the board at
rotation (0, 2.6, 270) once the bot had set her on the table. A miniature the bot sets down is stood upright (X and Z to 0, the yaw it has
kept); a token keeps its Z (a flipped token is a face, not a fall)."""
from __future__ import annotations

import pytest

from sparring.tts import lua
from test_official_save_setup import tts  # noqa: F401
from test_player_setup import run

lupa = pytest.importorskip("lupa")


def rotation(tts, guid):  # noqa: F811
    r = tts.globals().getObjectFromGUID(guid).rot
    return (r.x, r.y, r.z)


def lay(tts, guid, kind, rot):  # noqa: F811
    tts.execute(f"mkobj({{guid = '{guid}', type = '{kind}', pos = Vector(0.9, 2.8, 7.3), rot = Vector({rot[0]}, {rot[1]}, {rot[2]})}})")


def test_a_miniature_lying_on_its_side_is_stood_up_when_the_bot_sets_it_down(tts):  # noqa: F811
    lay(tts, "8603fa", "Custom_Assetbundle", (0, 2.6, 270))
    assert run(tts, lua.place_piece("8603fa", 4.9, 1.9, 25.9)) == {"moved": "8603fa"}
    assert rotation(tts, "8603fa") == (0, 2.6, 0)


def test_a_token_keeps_its_face(tts):  # noqa: F811
    lay(tts, "7cd57e", "Custom_Token", (0, 0, 180))
    run(tts, lua.place_piece("7cd57e", 4.9, 1.9, 25.9))
    assert rotation(tts, "7cd57e") == (0, 0, 180)
