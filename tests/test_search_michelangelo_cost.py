"""Combat rollouts simulate the optional hand payment the actual bot takes."""
from random import Random

import pytest

from sparring.board import Board
from sparring.effects.ongoing import enter_play
from sparring.search.adapter import EngineState
from sparring.search.controller import IsmctsMedusa
from sparring.search.ismcts import SearchConfig
from sparring.state import Game


def setup(observer, ally, hand, rival, attack, *, pact=False):
    g = Game.new(Board.load("bprd-hq"), 18, {},
                 heroes=("michelangelo", rival), bot_player=ally)
    for p in g.players:
        p.deck.extend(p.hand)
        p.hand.clear()

    def give(seat, title):
        p = g.players[seat]
        c = next(c for c in p.deck if c.title == title)
        p.deck.remove(c)
        p.hand.append(c)
        return c

    ids = [give(ally, c) for c in hand]
    other = give(1 - ally, attack)
    if pact:
        enter_play(g, 1 - ally, give(1 - ally, "Pact Of Time"))
    placed = {f.pos for f in g.fighters.values() if f.alive}
    g.hero(1 - ally).pos = next(s for s in sorted(g.board.adj[g.hero(ally).pos]) if s not in placed)
    g.turn = ally if hand[0] == "Hi-Yaaaaah!!" else 1 - ally
    g.actions_left = 2
    g.rng = Random(54321)
    state = EngineState(g, observer)
    state.game.rng = Random(54321)
    actual = g.clone()
    actual.rng = Random(54321)
    actual.controllers = {p: IsmctsMedusa(p, SearchConfig(iterations=12)) for p in (0, 1)}
    return state.game, actual, ids, other


@pytest.mark.parametrize("observer,ally", [(0, 0), (1, 0), (0, 1), (1, 1)])
@pytest.mark.parametrize("pact", [False, True])
def test_rollout_pays_for_a_useful_action_but_not_for_a_blocked_gain(observer, ally, pact):
    rival = "baba-yaga" if pact else "hellboy"
    enemy = "Exploit" if pact else "Horseshoes And Hand Grenades"
    state, actual, (attack, junk, keep), _ = setup(
        observer, ally, ("Hi-Yaaaaah!!", "Back For Seconds", "Turtle Power!!"), rival, enemy, pact=pact)
    for g in (state, actual):
        # A defense of four prevents combat damage from expiring the Pact.
        defense = next((c for c in g.players[1 - ally].hand if c.title == "Exploit"), None) if pact else None
        g.attack(g.hero(ally), g.hero(1 - ally), attack, def_card=defense)
        assert g.fx.can_gain_actions(ally) is (not pact)
        assert g.actions_left == (1 if pact else 2)
        assert (len(g.players[ally].hand), keep in g.players[ally].hand) == (3 if pact else 2, True)
        if not pact:
            assert g.players[ally].deck[-1] is junk


@pytest.mark.parametrize("observer,ally", [(0, 0), (1, 0), (0, 1), (1, 1)])
@pytest.mark.parametrize("title,expected", [("Horseshoes And Hand Grenades", True), ("Service Pistol", False)])
def test_rollout_pays_for_a_worthwhile_cancel_not_for_a_card_without_effect(observer, ally, title, expected):
    state, actual, (defense, junk), attack = setup(
        observer, ally, ("Guaranteed Delivery", "Back For Seconds"), "hellboy", title)
    for g in (state, actual):
        combat = g.attack(g.hero(1 - ally), g.hero(ally), attack, def_card=defense)
        assert ("atk" in combat.cancelled) is expected
        if expected:
            assert g.players[ally].deck[-1] is junk
            assert len(g.players[ally].hand) == 2  # draws 2 when the hand is emptied
        else:
            assert junk in g.players[ally].hand
