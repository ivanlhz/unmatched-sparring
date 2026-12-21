"""Houdini's search must recompute the BOOST menu when the last finisher is spent."""
import pytest

from sparring.ai_medusa import MAGICIAN, SLEIGHT
from sparring.board import Board
from sparring.search.adapter import EngineState, _moves_cache
from sparring.state import Game


@pytest.mark.parametrize("title", (SLEIGHT, MAGICIAN))
@pytest.mark.parametrize("spent_first", (True, False))
def test_houdini_maneuver_cache_distinguishes_public_finishers(title, spent_first):
    game = Game.new(Board.load("bprd-hq"), 120, controllers={}, bot_player=0,
                    heroes=("houdini", "bigfoot"))
    game.turn, game.actions_left = 0, 2
    mine = game.players[0]
    setup = next(c for c in mine.full_set if c.title == title)
    first, last = [c for c in mine.full_set if c.title == "The Big Reveal"]
    filler = next(c for c in mine.full_set if c.title == "Grand Escape")
    mine.hand = [setup]
    mine.discard = [first, filler]
    mine.deck = [c for c in mine.full_set if c not in mine.hand + mine.discard]
    ready = EngineState(game.clone(), observer=0)
    mine.discard[-1] = last
    mine.deck[mine.deck.index(last)] = filler
    spent = EngineState(game.clone(), observer=0)
    boost = ("maneuver", title)

    # Fresh move generation already follows the intended policy. Changing
    # only which card is public must also give the same answer when cached.
    assert boost not in ready._generate_moves()
    assert boost in spent._generate_moves()
    assert len(ready.game.players[0].deck) == len(spent.game.players[0].deck)
    reordered = ready.clone()
    reordered.game.players[0].deck.reverse()
    assert reordered._signature() == ready._signature()

    # The rival's hidden cards and the contents of either deck are not
    # needed to reserve the setup. The changed public discard is enough.
    obscured = ready.clone()
    player = obscured.game.players[1]
    player.hand = [object() for _ in player.hand]
    for player in obscured.game.players:
        player.deck = [object() for _ in player.deck]
    assert obscured._signature() == ready._signature()
    assert boost not in obscured._generate_moves()

    _moves_cache.clear()
    try:
        cases = [(spent, True), (ready, False)] if spent_first else [(ready, False), (spent, True)]
        for node, expected in cases:
            assert (boost in node.legal_moves()) == expected
    finally:
        _moves_cache.clear()
