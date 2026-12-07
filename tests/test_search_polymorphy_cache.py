import pytest

from conftest import give
from sparring.effects import ongoing
from sparring.search.adapter import EngineState, _moves_cache
from sparring.state import Game


@pytest.mark.parametrize("polymorphy_first", (False, True))
def test_public_polymorphy_does_not_inherit_the_wrong_maneuver_menu(bprd, polymorphy_first):
    game = Game.new(bprd, 19, controllers={}, bot_player=0, heroes=("philippa", "bigfoot"))
    game.turn, game.actions_left = 0, 2
    hero = game.hero(0)
    active = game.clone()
    ongoing.enter_play(active, 0, give(active, 0, "Polymorphy"))
    assert hero.move == 2 and active.hero(0).move == 5

    def place_menu(game):
        st = EngineState(game, observer=0)
        st.phase, st.partial = "maneuver_place", (None,)
        return st, set(st._generate_moves())

    taken = game.occupied(0) | game.occupied(1)
    for position in sorted(bprd.spaces.keys() - taken):
        hero.pos = active.hero(0).pos = position
        normal, short = place_menu(game)
        quick, extended = place_menu(active)
        if any(m[1] not in normal._hero_options(normal.game.hero(0)) for m in extended):
            break
    else:
        pytest.fail("fixture must give Polymorphy a placement outside normal reach")
    cases = [(normal, short), (quick, extended)]
    _moves_cache.clear()
    try:
        for st, expected in reversed(cases) if polymorphy_first else cases:
            assert set(st.legal_moves()) == expected
    finally:
        _moves_cache.clear()
