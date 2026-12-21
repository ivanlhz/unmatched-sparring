"""The rollouts see the same own-hand costs as the bot playing Pyrotechnics."""
from random import Random

import pytest

from sparring.board import Board
from sparring.search.adapter import EngineState
from sparring.search.controller import IsmctsMedusa
from sparring.search.ismcts import SearchConfig
from sparring.state import Game


def give(g, player, title):
    pile = g.players[player]
    card = next(c for c in pile.deck if c.title == title)
    pile.deck.remove(card)
    pile.hand.append(card)
    return card


@pytest.mark.parametrize("acting", [0, 1])
@pytest.mark.parametrize("observer", [0, 1])
@pytest.mark.parametrize("cards", [
    ("Evade", "Feint"),                 # no burning cards: give up neither
    ("Evade", "Rekindle", "Fireball"),   # give back only the card Wildfire returns
    ("Feint", "Flame Lash", "Fireball"), # the two burning cards go back in live order
])
def test_pyrotechnics_simulates_live_payment_and_wildfire(acting, observer, cards):
    g = Game.new(Board.load("bprd-hq"), 16, {},
                 heroes=("liz-sherman", "hellboy"), bot_player=0)
    for pile in g.players:
        pile.deck.extend(pile.hand)
        pile.hand.clear()
    pyro = give(g, 0, "Pyrotechnics")
    held = [give(g, 0, c) for c in cards]
    pistol = give(g, 1, "Service Pistol")
    liz, hellboy = g.hero(0), g.hero(1)
    occupied = {f.pos for f in g.fighters.values() if f.alive}
    hellboy.pos = next(s for s in sorted(g.board.adj[liz.pos]) if s not in occupied)
    g.turn, g.actions_left = acting, 2
    g.rng = Random(54141)
    saved = g.rng.getstate(), tuple(g.players[0].hand), tuple(g.players[0].deck)

    trial = EngineState(g, observer=observer)
    trial.determinize(observer, Random(6927))
    # Fix the same cards this legal world was dealt, as if both arms reached
    # combat with the tested hand. No hidden live identities enter the test.
    state = trial.game
    for p, original in enumerate(g.players):
        state.players[p].hand[:] = original.hand
        state.players[p].deck[:] = original.deck
    reference = state.clone()
    reference.controllers = {p: IsmctsMedusa(p, SearchConfig(iterations=12)) for p in (0, 1)}
    state.rng, reference.rng = Random(36432), Random(36432)
    for world in (state, reference):
        att, dfn = world.hero(acting), world.hero(1 - acting)
        if acting == 0:
            world.attack(att, dfn, pyro, def_card=None)
        else:
            world.attack(att, dfn, pistol, def_card=pyro)
    live, rollout = reference.players[0], state.players[0]
    assert all(c in live.hand for c in held if "burning" not in c.tags)
    assert set(rollout.hand) == set(live.hand)
    assert rollout.deck == live.deck
    returned = live.deck[-1] if live.deck[-1] in held else None
    if acting == 1:
        state.end_turn(); reference.end_turn()
    else:
        for world in (state, reference):
            world.end_turn(); world.begin_turn(); world.end_turn()
    for world in (state, reference):
        world.begin_turn()
    assert set(state.players[0].hand) == set(reference.players[0].hand)
    if returned is not None:
        assert returned in live.hand
    assert saved == (g.rng.getstate(), tuple(g.players[0].hand), tuple(g.players[0].deck))


def test_pyrotechnics_orders_the_same_card_to_return_next_turn():
    from sparring.effects.choose import ChoiceRequest, ControllerChooser

    game = Game.new(Board.load("bprd-hq"), 18, {},
                    heroes=("liz-sherman", "hellboy"), bot_player=0)
    pyro = next(c for c in game.players[0].full_set if c.title == "Pyrotechnics")
    burning = next(c for c in game.players[0].full_set if c.title == "Fireball")
    plain = next(c for c in game.players[0].full_set if c.title == "Evade")
    req = ChoiceRequest("order", 0, [burning.card_id, plain.card_id], 2, 2,
                        card_id=pyro.card_id, card_owner=0,
                        extra={"zone": "deck", "purpose": "order", "position": "bottom"})
    assert ControllerChooser().choose(EngineState(game, 0).game, req) == [plain.card_id, burning.card_id]
