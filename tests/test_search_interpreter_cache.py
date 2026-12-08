"""Loading a save without a hero's interpreter must not reuse a DSL menu."""
import pytest

from conftest import give
from sparring.board import Board
from sparring.search.adapter import EngineState, EvalWeights, RESOLUTION, _moves_cache
from sparring.state import Game


@pytest.mark.parametrize("enabled_first",[False,True])
def test_action_cache_separates_enabled_hero_interpreter_from_legacy_save(enabled_first):
    game=Game.new(Board.load("bprd-hq"),61,controllers={},bot_player=0,
                  heroes=("bigfoot","medusa"))
    game.turn,game.actions_left=0,2
    own=game.players[0]
    own.deck.extend(own.hand)
    own.hand.clear()
    give(game,0,"Crash Through the Trees")
    assert game.fx.interprets(0)
    legacy=game.clone()
    legacy.fx.dsl_heroes.remove("bigfoot")
    weights=EvalWeights(**RESOLUTION)

    def moves(g):
        return EngineState(g,observer=0,weights=weights).legal_moves()

    def has_scheme(g):
        return any(move[:2]==("scheme","Crash Through the Trees") for move in moves(g))

    _moves_cache.clear()
    if enabled_first:
        assert has_scheme(game)
        assert not has_scheme(legacy)
    else:
        assert not has_scheme(legacy)
        assert has_scheme(game)
