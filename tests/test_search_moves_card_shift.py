"""A card seen under the same ID on a different table cannot legalise a scheme."""
import pytest

from sparring.search.adapter import EngineState, EvalWeights, RESOLUTION, _moves_cache
from sparring.state import Game


@pytest.mark.parametrize("reverse", [False, True])
def test_action_cache_does_not_replace_a_combat_card_with_a_scheme(bprd, reverse):
    def new(shift):
        game = Game.new(bprd, 128, controllers={}, bot_player=0,
                        heroes=("bigfoot", "medusa"), card_shifts=(shift, 0))
        game.turn, game.actions_left = 0, 2
        return game

    a, b = new(0), new(1)
    ca, cb = next((ca,cb) for ca in a.players[0].full_set for cb in b.players[0].full_set
                  if ca.card_id == cb.card_id and ca.is_scheme != cb.is_scheme)
    for game,card in ((a,ca),(b,cb)):
        mine = game.players[0]
        mine.hand[:] = [card]
        mine.deck[:] = [c for c in mine.full_set if c != card]
    weights = EvalWeights(**RESOLUTION)
    def moves(g):
        return EngineState(g, observer=0, weights=weights).legal_moves()

    _moves_cache.clear()
    fresh_a = moves(a)
    _moves_cache.clear()
    fresh_b = moves(b)
    assert fresh_a != fresh_b
    assert any(m[0]=="scheme" for m in fresh_a) == ca.is_scheme
    assert any(m[0]=="scheme" for m in fresh_b) == cb.is_scheme
    _moves_cache.clear()
    if reverse:
        assert moves(b)==fresh_b
        assert moves(a)==fresh_a
    else:
        assert moves(a)==fresh_a
        assert moves(b)==fresh_b
