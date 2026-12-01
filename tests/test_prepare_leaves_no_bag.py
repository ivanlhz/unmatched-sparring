"""Prepare unpacks the heroes out of the bag copies the player dropped and destroys each copy once it holds nothing of the hero's that the
bot places. Blackbeard's roster bag (`af6cfa` > `541533`) also holds his loose rules card `d0e886` (an `ignored_tokens` entry the bot never
uses); live 28/11/2026 the copy stayed on the table because that card was still inside. Real Lua through lupa, the real bag contents."""
from __future__ import annotations

import pytest

from sparring import play
from sparring.tts.hero_table import load_hero_table
from test_multihero_bridge import config_for
from test_official_save_setup import tts  # noqa: F401
from test_player_setup import run

lupa = pytest.importorskip("lupa")


def real_bag(tts, slug, guid):  # noqa: F811
    """The roster bag's whole content: every object of the hero and every one the bot ignores, as the save lists them."""
    table = load_hero_table(slug)
    held = list(dict.fromkeys([*table.all_guids(), *table.ignored_tokens]))
    items = ", ".join(f"{{guid = '{g}', type = 'Custom_Model'}}" for g in held)
    tts.execute(f"mkobj({{guid = '{guid}', type = 'Bag', pos = Vector(7, 1.6, 30), items = {{{items}}}}})")


def bag_left(tts, guid):  # noqa: F811
    bag = tts.globals().getObjectFromGUID(guid)
    return None if bag is None else sorted(bag["items"][i]["guid"] for i in range(1, len(bag["items"]) + 1))


class LuaClient:
    def __init__(self, runtime):
        self.runtime = runtime

    def call_lua(self, script):
        return run(self.runtime, script)


@pytest.mark.parametrize("slug", ["blackbeard", "rosie-the-riveter"])
def test_the_dropped_bag_goes_even_when_it_holds_an_object_the_bot_ignores(tts, tmp_path, slug):  # noqa: F811
    table = load_hero_table(slug)
    assert table.ignored_tokens, "the hero's bag carries an object the bot never uses"
    real_bag(tts, slug, "copyhero")
    real_bag(tts, "bigfoot", "copyother")
    cfg = config_for(tmp_path, slug, "bigfoot")
    problems = play.prepare_heroes(LuaClient(tts), cfg, lambda line: None, dropped={slug: "copyhero", "bigfoot": "copyother"})
    assert problems == []
    for g in table.all_guids():
        assert tts.globals().getObjectFromGUID(g) is not None, f"{g} is out on the table"
    assert bag_left(tts, "copyhero") is None, "the copy of the bag is destroyed: only the ignored object was left in it"


def test_a_dropped_bag_with_something_foreign_left_stays(tts, tmp_path):  # noqa: F811
    real_bag(tts, "blackbeard", "copyhero")
    tts.execute("getObjectFromGUID('copyhero').items[#getObjectFromGUID('copyhero').items + 1] = {guid = 'keepme', type = 'Custom_Model'}")
    play.prepare_heroes(LuaClient(tts), config_for(tmp_path, "blackbeard", "bigfoot"), lambda line: None, dropped={"blackbeard": "copyhero"})
    assert "keepme" in bag_left(tts, "copyhero")
