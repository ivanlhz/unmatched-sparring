import pytest

from conftest import give
from sparring.effects import ongoing
from sparring.search.adapter import EngineState, _moves_cache
from sparring.state import Game


@pytest.mark.parametrize("pact_first", (False, True))
def test_public_baba_pact_does_not_inherit_the_wrong_attack_menu(bprd, pact_first):
    game = Game.new(bprd, 19, controllers={}, bot_player=0, heroes=("bigfoot", "baba-yaga"))
    game.turn, game.actions_left = 0, 2
    hero, rival = game.hero(0), game.hero(1)
    occupied = game.occupied(0) | game.occupied(1)
    hero.pos, rival.pos = next((p, q) for p in sorted(bprd.spaces) for q in sorted(bprd.adj[p])
                              if p not in occupied and q not in occupied)
    card = give(game, 0, "Larger Than Life")
    free = EngineState(game, observer=0)
    ongoing.enter_play(game, 1, give(game, 1, "Pact Of Freedom"))
    barred = EngineState(game, observer=0)
    assert free.game.can_declare_attack(free.game.hero(0), free.game.hero(1))
    assert not barred.game.can_declare_attack(barred.game.hero(0), barred.game.hero(1))
    target = ("attack", hero.fid, rival.fid)
    cases = [(free, True), (barred, False)]
    _moves_cache.clear()
    try:
        for state, legal in reversed(cases) if pact_first else cases:
            assert (target in state.legal_moves()) == legal
        # A real paid maneuver re-enables the attack while the Pact remains.
        game.maneuver(0, {})
        assert game.fx.ongoing[1] and game.players[0].hand.count(card) == 1
        assert target in EngineState(game, observer=0).legal_moves()
    finally:
        _moves_cache.clear()
