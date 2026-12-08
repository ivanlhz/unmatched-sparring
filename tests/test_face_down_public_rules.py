from random import Random

import pytest

from sparring import enraged
from sparring.board import Board
from sparring.search import defense
from sparring.search.adapter import EngineState, EvalWeights, Knowledge
from sparring.state import Game


def root_of(hero, adjacent):
    board = Board.load("bprd-hq")
    game = Game.new(board, 4, controllers={}, bot_player=0, heroes=("bigfoot", hero))
    game.turn = 1
    attacker, target = game.hero(1), game.hero(0)
    attacker.pos, target.pos = next(
        (x, y) for x in sorted(board.spaces) for y in sorted(board.spaces)
        if x != y and (y in board.adj[x]) == adjacent and board.share_zone(x, y)
    )
    player = game.players[1]
    forbidden = "Witness My Last Battle" if hero == "tomoe-gozen" else None
    forced = forbidden or "Implacable"
    card = next(c for c in player.full_set if c.title == forced)
    player.hand = [card]
    if forbidden:
        player.hand.append(next(c for c in player.full_set if c.title == "Skirmish"))
    player.deck = [c for c in player.full_set if c not in player.hand]
    if forbidden is None:
        for ally in game.own(1):
            if not ally.hero:
                game.defeat(ally)
        assert enraged.is_enraged(game, 1)
        assert not card.can_attack
    known = Knowledge(known_in_hand={1:(card,)})
    return game, attacker, target, card, known


@pytest.mark.parametrize("adjacent", (False, True))
@pytest.mark.parametrize("hidden_attack", (False, True))
def test_tomoe_always_face_up_card_is_not_a_hidden_candidate(adjacent, hidden_attack):
    game, a, t, forbidden, known = root_of("tomoe-gozen", adjacent)
    root = EngineState(game, observer=0, pending=(a.fid, t.fid, None),
                       knowledge=known, weights=EvalWeights(hidden_attack=hidden_attack))
    assert forbidden.title not in {c.title for c, _ in defense.beliefs(root)}
    outcomes = set()
    for seed in range(10):
        sampled = root.clone()
        sampled.determinize(0, Random(seed))
        outcomes.add(sampled.pending_card().title)
    assert outcomes and forbidden.title not in outcomes
    assert root.pending_card() is None

    # Keep the public reveal and hand size fixed, but swap the other real card.
    other_root = root.clone()
    player = other_root.game.players[1]
    player.hand[1], player.deck[-1] = player.deck[-1], player.hand[1]
    assert defense.beliefs(root) == defense.beliefs(other_root)
    first, second = root.clone(), other_root.clone()
    first.determinize(0, Random(7))
    second.determinize(0, Random(7))
    assert first.pending_card() == second.pending_card()


@pytest.mark.parametrize("hidden_attack", (False, True))
def test_enraged_implacable_is_a_possible_hidden_attack(hidden_attack):
    game, a, t, wanted, known = root_of("eredin", True)
    root = EngineState(game, observer=0, pending=(a.fid, t.fid, None),
                       knowledge=known, weights=EvalWeights(hidden_attack=hidden_attack))
    assert defense.beliefs(root) == [(wanted, 1.0)]
    world = root.clone()
    world.determinize(0, Random(0))
    assert world.pending_card() == wanted
