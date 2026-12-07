import pytest

from sparring import ai_elektra
from sparring.board import Board
from sparring.search.adapter import EngineState, EvalWeights, RESOLUTION, _moves_cache
from sparring.state import Game


@pytest.mark.parametrize("ready_first", (True, False))
def test_cached_attack_matches_elektra_remaining_combo_pieces(ready_first):
    board = Board.load("bprd-hq")
    game = Game.new(board, 120, controllers={}, bot_player=0, heroes=("elektra", "bigfoot"))
    game.turn, game.actions_left = 0, 2
    game.fx.set_counter(0, "life", ai_elektra.RESURRECTED)
    victim = game.hero(1)
    attackers = ai_elektra.hands_on_board(game, 0)
    hand = attackers[0]
    hand.pos, victim.pos = next((x, y) for x in sorted(board.spaces) for y in sorted(board.adj[x]))
    other_spaces = iter(x for x in sorted(board.spaces) if x not in (hand.pos, victim.pos))
    for fighter in game.fighters.values():
        if fighter.alive and fighter not in (hand, victim):
            fighter.pos = next(other_spaces)

    player = game.players[0]
    player.hand = [next(c for c in player.full_set if c.title == title)
                   for title in ("The Fist", "Snakeroot Clan")]
    player.deck = [c for c in player.full_set if c not in player.hand and c.title != "Mesmerize"]
    player.discard = [c for c in player.full_set if c.title == "Mesmerize"]
    assert ai_elektra.combo_ready(game, 0)
    weights = EvalWeights(**RESOLUTION)
    ready = EngineState(game.clone(), observer=0, weights=weights)
    # This identity is known: both of the missing cards now sit in the public discard.
    # Reserve The Fist in the other state, where one of them is still to be drawn.
    replacement = player.deck.pop()
    player.deck.append(player.discard.pop())
    player.discard.append(replacement)
    assert not ai_elektra.combo_ready(game, 0)
    waiting = EngineState(game.clone(), observer=0, weights=weights)
    target = ("attack", hand.fid, victim.fid)
    assert ready._attack_titles(0, ready.game.fighters[hand.fid], ready.game.hero(1)) == ["The Fist"]
    assert not waiting._attack_titles(0, waiting.game.fighters[hand.fid], waiting.game.hero(1))
    assert len(ready.game.players[0].deck) == len(waiting.game.players[0].deck)
    same = ready.clone()
    same.game.players[0].deck.reverse()
    assert same._signature() == ready._signature()
    _moves_cache.clear()
    try:
        if ready_first:
            assert target in ready.legal_moves()
            assert target not in waiting.legal_moves()
        else:
            assert target not in waiting.legal_moves()
            assert target in ready.legal_moves()
    finally:
        _moves_cache.clear()
