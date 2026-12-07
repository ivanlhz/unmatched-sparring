"""The search must not invent an optional sacrifice after combat cards are revealed."""
from random import Random

import pytest

from conftest import give
from sparring import enraged
from sparring.search.adapter import EngineState
from sparring.search.controller import IsmctsMedusa
from sparring.search.ismcts import SearchConfig
from sparring.state import Game


@pytest.mark.parametrize("observer,owner", [(0, 0), (1, 0), (0, 1), (1, 1)])
@pytest.mark.parametrize("hero,card,defense,allies,hp,expected_paid", [
    ("eredin", "Icy Guile", None, 4, None, False),
    ("eredin", "Icy Guile", "Hiss and Slither", 4, None, True),
    ("eredin", "Icy Guile", None, 1, None, True),
    ("eredin", "Icy Guile", "Feint", 1, None, False),
    ("eredin", "Foul Purpose", "Hiss and Slither", 4, None, False),
    ("eredin", "Foul Purpose", "Hiss and Slither", 2, None, True),
    ("achilles", "The Day of Your Doom", "Hiss and Slither", 1, 6, False),
    ("achilles", "The Day of Your Doom", None, 1, 6, True),
    ("achilles", "The Day of Your Doom", None, 1, 2, True),
])
def test_combat_search_matches_the_live_sidekick_payment(
    bprd, observer, owner, hero, card, defense, allies, hp, expected_paid,
):
    rival = 1 - owner
    game = Game.new(bprd, 43, controllers={}, heroes=(hero, "medusa"), bot_player=owner)
    for player in game.players:
        player.deck.extend(player.hand)
        player.hand.clear()
    others = [f for f in game.own(owner) if not f.hero]
    for f in others[allies:]:
        game.defeat(f)
    if hp is not None:
        others[0].hp = hp
    attacker, defender = others[0] if hero == "achilles" else game.hero(owner), game.hero(rival)
    occupied = {f.pos for f in game.fighters.values() if f.alive}
    defender.pos = next((s for s in sorted(game.board.adj[attacker.pos]) if s not in occupied), None)
    if defender.pos is None:
        for a in sorted(set(game.board.spaces) - occupied):
            options = sorted(game.board.adj[a] - occupied)
            if options:
                attacker.pos, defender.pos = a, options[0]
                break
        assert defender.pos is not None
    attack = give(game, owner, card)
    guard = give(game, rival, defense) if defense is not None else None
    if hero == "achilles":
        give(game, owner, "Spear Throw")
        give(game, owner, "Battle Hardened")
    game.turn, game.actions_left = owner, 2
    game.rng = Random(54123)
    live = game.clone()
    live.controllers = {p: IsmctsMedusa(p, SearchConfig(iterations=12)) for p in (0, 1)}

    def outcome(g):
        active = [g.fighters[f.fid] for f in others[:allies]]
        spent = any(not f.alive or (hp is not None and f.hp < hp) for f in active)
        return (spent, [(f.alive, f.hp) for f in active], g.hero(rival).hp,
                attack in g.players[owner].hand, enraged.is_enraged(g, owner),
                len(g.players[owner].hand))

    live.attack(live.fighters[attacker.fid], live.hero(rival), attack, guard)
    actual = outcome(live)
    assert actual[0] is expected_paid
    if card == "Foul Purpose":
        assert actual[3] is expected_paid
    if card == "Icy Guile" and allies == 1:
        assert actual[4] is expected_paid

    # Use the same combat adapter and controllers as a tree step, with
    # already fixed cards instead of sampling another combat.
    state = EngineState(game, observer, pending=(attacker.fid, defender.fid, attack))
    state.resolve_pending(guard)
    assert outcome(state.game) == actual
