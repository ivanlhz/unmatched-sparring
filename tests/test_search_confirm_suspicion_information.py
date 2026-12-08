"""Confirm Suspicion cannot be eliminated by looking at a secret answer."""

import random

import pytest

from sparring.board import Board
from sparring.search.adapter import EngineState, EvalWeights, RESOLUTION, _pure_loss_cache
from sparring.state import Game


MOVE = ("scheme", "Confirm Suspicion", None, None)


@pytest.mark.parametrize("seat", [0, 1])
def test_sampled_scheme_can_buy_information_even_if_no_card_matches(seat):
    heroes = ["sherlock-holmes", "medusa"]
    game = Game.new(Board.load("bprd-hq"), 52, controllers={},
                    bot_player=seat, heroes=tuple(heroes))
    game.turn, game.actions_left = seat, 2
    mine, rival = game.players[seat], game.players[1-seat]
    own = next(c for c in mine.full_set if c.title == "Confirm Suspicion")
    rival_card = next(c for c in rival.full_set if c.title == "Winged Frenzy")
    mine.hand[:] = [own]
    mine.deck[:] = [c for c in mine.full_set if c != own]
    # Sample a legitimate hidden hand. Winged Frenzy cannot match any number.
    rival.hand[:] = [rival_card]
    rival.deck[:] = []
    rival.discard[:] = [c for c in rival.full_set if c != rival_card]
    state = EngineState(game, observer=seat, weights=EvalWeights(**RESOLUTION))
    assert MOVE in state.legal_moves()
    state.determinize(seat, random.Random(12))
    assert not state.game.players[seat].known.seen
    assert MOVE in state.legal_moves()
    state.apply(MOVE)
    assert state.game.players[seat].known.seen == [rival_card.card_id]
    assert state.game.hero(1-seat).hp == game.hero(1-seat).hp
    assert game.players[seat].hand == [own]
    assert not game.players[seat].known.seen


def test_search_can_still_prune_confirm_suspicion_against_empty_hand():
    game = Game.new(Board.load("bprd-hq"), 52, controllers={},
                    bot_player=0, heroes=("sherlock-holmes", "medusa"))
    game.turn, game.actions_left = 0, 2
    mine, rival = game.players
    mine.hand[:] = [next(c for c in mine.full_set if c.title == "Confirm Suspicion")]
    mine.deck[:] = [c for c in mine.full_set if c not in mine.hand]
    rival.deck[:] = list(rival.full_set)
    rival.hand.clear()
    state = EngineState(game, observer=0, weights=EvalWeights(**RESOLUTION))
    state.determinize(0, random.Random(12))
    assert MOVE not in state.legal_moves()


def test_one_public_position_keeps_scheme_across_both_possible_deals():
    game = Game.new(Board.load("bprd-hq"), 52, controllers={},
                    bot_player=0, heroes=("sherlock-holmes", "medusa"))
    game.turn, game.actions_left = 0, 2
    mine, rival = game.players
    mine.hand[:] = [next(c for c in mine.full_set if c.title == "Confirm Suspicion")]
    mine.deck[:] = [c for c in mine.full_set if c not in mine.hand]
    hidden = [next(c for c in rival.full_set if c.title == title)
              for title in ("Winged Frenzy", "Hiss and Slither")]
    rival.hand[:] = [hidden[0]]
    rival.deck[:] = [hidden[1]]
    rival.discard[:] = [c for c in rival.full_set if c not in hidden]
    root = EngineState(game, observer=0, weights=EvalWeights(**RESOLUTION))
    random_state = game.rng.getstate()
    found = set()
    for seed in range(8):
        _pure_loss_cache.clear()
        trial = root.clone()
        trial.determinize(0, random.Random(seed))
        found.add(trial.game.players[1].hand[0].title)
        assert MOVE in trial.legal_moves()
    assert found == {c.title for c in hidden}
    assert (rival.hand, rival.deck) == ([hidden[0]], [hidden[1]])
    assert game.rng.getstate() == random_state
