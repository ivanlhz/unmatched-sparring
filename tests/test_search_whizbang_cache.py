import pytest

from conftest import give
from sparring import upgrades
from sparring.search.adapter import EngineState, _moves_cache
from sparring.state import Game, RuleError


@pytest.mark.parametrize("ranged_first", (False, True))
def test_public_whizbang_does_not_inherit_the_wrong_attack_menu(bprd, ranged_first):
    game = Game.new(bprd, 19, controllers={}, bot_player=0, heroes=("rosie-the-riveter", "bigfoot"))
    game.turn, game.actions_left = 0, 2
    hero, rival = game.hero(0), game.hero(1)
    occupied = game.occupied(0) | game.occupied(1)
    hero.pos, rival.pos = next((p, q) for p in sorted(bprd.spaces.keys() - occupied)
                              for q in sorted(bprd.spaces.keys() - occupied)
                              if p != q and q not in bprd.adj[p] and bprd.share_zone(p, q))
    title = next(c.title for c in game.players[0].deck if c.can_attack and c.usable_by(hero.name))
    card = give(game, 0, title)
    upgrades.activate(game, 0, 3)  # all upgrades except Whizbang
    melee = EngineState(game, observer=0)
    assert not melee.game.hero(0).ranged
    with pytest.raises(RuleError):
        melee.game.check_attack_target(melee.game.hero(0), melee.game.hero(1), card)
    assert upgrades.activate(game, 0)[0]["id"] == "whizbang"
    ranged = EngineState(game, observer=0)
    assert ranged.game.hero(0).ranged
    ranged.game.check_attack_target(ranged.game.hero(0), ranged.game.hero(1), card)
    target = ("attack", hero.fid, rival.fid)
    cases = [(melee, False), (ranged, True)]
    _moves_cache.clear()
    try:
        for st, legal in reversed(cases) if ranged_first else cases:
            assert (target in st.legal_moves()) == legal
    finally:
        _moves_cache.clear()
