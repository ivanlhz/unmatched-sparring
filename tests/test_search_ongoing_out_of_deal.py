"""A public active card cannot be redealt to its owner's hand or deck."""
from random import Random

import pytest

from sparring.ai_medusa import Model
from sparring.board import Board
from sparring.effects import ongoing
from sparring.search.adapter import EngineState, EvalWeights, Knowledge, unseen_values
from sparring.state import Game


@pytest.mark.parametrize("stale", (False, True))
@pytest.mark.parametrize("slug,title", (("philippa", "Polymorphy"), ("baba-yaga", "Pact Of Freedom")))
def test_active_ongoing_card_not_counted_as_an_unknown_card(slug, title, stale):
    g = Game.new(Board.load("bprd-hq"), 7, controllers={}, bot_player=0, heroes=("bigfoot",slug))
    their = g.players[1]
    active = next(c for c in their.full_set if c.title == title)
    their.deck[:] = [c for c in their.deck if c != active]
    ongoing.enter_play(g, 1, active)
    assert active not in their.hand + their.deck + their.gone
    # Guard against a stale table record that formerly saw this very copy.
    if stale:
        g.players[0].known.set_top([active.card_id])
        g.players[0].known.add(active, g.turn_no)
    root = EngineState(g, 0, knowledge=Knowledge.from_game(g,0), weights=EvalWeights(hidden_attack=True))
    obscured = root.clone()
    target = obscured.game.players[1]
    target.hand = [object() for _ in target.hand]
    target.deck = [object() for _ in target.deck]
    for seed in range(10):
        trial = root.clone()
        trial.determinize(0,Random(seed))
        sampled = trial.game.players[1]
        assert active not in sampled.hand + sampled.deck
        assert trial.game.fx.ongoing_card_id(1) == active.card_id
        assert len(sampled.hand) == len(their.hand)
        assert len(sampled.deck) == len(their.deck)
        private = obscured.clone()
        private.determinize(0,Random(seed))
        assert sampled.hand == private.game.players[1].hand
        assert sampled.deck == private.game.players[1].deck
    known, pool, _ = g.hidden_hand(0)
    assert active not in known + pool
    assert active not in Model(g,0).pool
    values = unseen_values(their,g.hero(1).name,active_id=g.fx.ongoing_card_id(1))
    assert len(values) == len(their.hand) + len(their.deck)
    ongoing.leave_play(g,1)
    assert active in their.discard and active not in Model(g,0).pool


@pytest.mark.parametrize("stale", (False, True))
@pytest.mark.parametrize("slug,title", (("philippa", "Polymorphy"), ("baba-yaga", "Pact Of Freedom")))
def test_effect_previews_do_not_redeal_active_ongoing_card(slug, title, stale):
    from sparring.ai_effects import blind_clone

    game = Game.new(Board.load("bprd-hq"), 7, controllers={}, bot_player=0, heroes=("bigfoot",slug))
    their = game.players[1]
    active = next(c for c in their.full_set if c.title == title)
    their.deck[:] = [c for c in their.deck if c != active]
    ongoing.enter_play(game, 1, active)
    if stale:
        game.players[0].known.set_top([active.card_id])
        game.players[0].known.add(active, game.turn_no)

    obscure = game.clone()
    obscure.players[1].hand = [object() for _ in their.hand]
    obscure.players[1].deck = [object() for _ in their.deck]
    obscure.players[0].deck.reverse()
    live_rng = game.rng.getstate()
    for seed in range(10):
        trial = blind_clone(game, 0, Random(seed))
        sampled = trial.players[1]
        assert active not in sampled.hand + sampled.deck
        assert trial.fx.ongoing_card_id(1) == active.card_id
        assert len(sampled.hand) == len(their.hand)
        assert len(sampled.deck) == len(their.deck)
        private = blind_clone(obscure, 0, Random(seed))
        assert sampled.hand == private.players[1].hand
        assert sampled.deck == private.players[1].deck
        assert trial.players[0].deck == private.players[0].deck
    assert game.rng.getstate() == live_rng
