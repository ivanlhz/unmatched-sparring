"""Price Strange's optional DARK PACT only with legally modeled information."""
from random import Random

import pytest

from sparring.board import Board
from sparring.persist import game_to_dict
from sparring.search.adapter import EngineState, Knowledge
from sparring.search.controller import IsmctsMedusa
from sparring.search.ismcts import SearchConfig
from sparring.state import Game


def _scene(seat, case, defending):
    other = 1 - seat
    game = Game.new(Board.load("bprd-hq"), 81721, {}, bot_player=seat,
                    heroes=("doctor-strange", "liz-sherman"))
    game.turn = other if defending else seat
    game.actions_left = 2
    hero, foe = game.hero(seat), game.hero(other)
    hero.pos, foe.pos = 1, 2
    hero.hp = min(hero.max_hp, {"healthy": 14, "low": 4, "empty": 6, "risky": 6}[case] + (2 if defending else 0))
    for fighter in game.fighters.values():
        if not fighter.hero:
            fighter.alive, fighter.hp, fighter.pos = False, 0, None
    own, rival = game.players[seat], game.players[other]
    feint = next(c for c in own.full_set if c.title == "Feint")
    options = [c for c in own.full_set if c != feint and c.can_defend and c.usable_by(hero.name)]
    own.hand = [feint] + (options[:4] if case == "healthy" else [])
    rest = [c for c in own.full_set if c not in own.hand]
    own.deck, own.discard = ([], rest) if case == "empty" else (rest, [])
    game.observe_hand(other, own.hand)
    attack = next(c for c in rival.full_set if c.title == "Fireball")
    if defending:
        rival.hand = [attack]
        rival.deck = [c for c in rival.full_set if c != attack]
        game.observe_hand(seat, rival.hand)
    return game, feint, attack


def _snapshot(game, seat, card):
    own = game.players[seat]
    return (game.hero(seat).hp, game.winner,
            tuple(c.card_id for c in own.hand), tuple(c.card_id for c in own.deck),
            tuple(c.card_id for c in own.discard), card in own.discard)


@pytest.mark.parametrize("seat", [0, 1])
@pytest.mark.parametrize("observe_strange", [False, True])
@pytest.mark.parametrize("defending", [False, True])
@pytest.mark.parametrize("case", ["healthy", "low", "empty", "risky"])
def test_dark_pact_after_actual_combat(seat, observe_strange, defending, case):
    original, feint, attack = _scene(seat, case, defending)
    before = game_to_dict(original)
    observer = seat if observe_strange else 1 - seat
    state = EngineState(original, observer=observer, knowledge=Knowledge.from_game(original, observer))
    state.determinize(observer, Random(2801))
    sim = state.game
    live = sim.clone()
    sim.rng, live.rng = Random(27840), Random(27840)
    live.controllers = {p: IsmctsMedusa(p, SearchConfig(iterations=24)) for p in (0, 1)}
    a, d = (attack, feint) if defending else (feint, None)
    a_fid, d_fid = sim.hero(sim.turn).fid, sim.hero(1 - sim.turn).fid
    reqs = []
    decide = live.controllers[seat].choose_effect

    def record(game, req):
        result = decide(game, req)
        if "pact" in req.extra:
            reqs.append((req, result))
        return result

    live.controllers[seat].choose_effect = record
    live.attack(live.fighters[a_fid], live.fighters[d_fid],
                next(c for c in live.players[live.turn].hand if c == a),
                None if d is None else next(c for c in live.players[1 - live.turn].hand if c == d))
    assert len(reqs) == 1, (live.winner, live.hero(seat).hp, a.title)
    req, answer = reqs[0]
    assert req.key.startswith("dark_pact/")
    assert answer == [case == "healthy"]
    assert (feint in live.players[seat].discard) == (case != "healthy")
    if case == "healthy":
        assert live.hero(seat).hp == (10 if defending else 13) and live.players[seat].deck[-1] == feint

    state.apply(("attack", a_fid, d_fid))
    if state.phase == "attack_card":
        state.apply(("attack_card", a_fid, a.title))
    if state.pending is not None:
        state.apply(("defend", None if d is None else d.title))
    assert game_to_dict(original) == before
    assert _snapshot(sim, seat, feint) == _snapshot(live, seat, feint)
    assert sim.rng.getstate() == live.rng.getstate()


@pytest.mark.parametrize("seat", [0, 1])
@pytest.mark.parametrize("observe_strange", [False, True])
def test_dark_pact_callback_uses_neither_opposing_identities_nor_deck_order(seat, observe_strange):
    original, feint, _ = _scene(seat, "healthy", False)
    obs = seat if observe_strange else 1 - seat
    state = EngineState(original, observer=obs, knowledge=Knowledge.from_game(original, obs))
    state.determinize(obs, Random(2801))
    sim = state.game
    live = sim.clone()
    live.controllers = {p: IsmctsMedusa(p, SearchConfig(iterations=24)) for p in (0, 1)}
    decide = live.controllers[seat].choose_effect
    checked = []

    def opacity(game, req):
        answer = decide(game, req)
        if "pact" not in req.extra:
            return answer
        # The opponent's counts are legitimate; identities aren't. Deck
        # identities and order aren't needed even for the actor's draw.
        shadow = game.clone()
        shadow.players[1 - seat].hand = [object() for _ in shadow.players[1 - seat].hand]
        for player in shadow.players:
            player.deck = [object() for _ in player.deck]
        rng = shadow.rng.getstate()
        assert sim.controllers[seat].choose_effect(shadow, req) == answer == [True]
        assert shadow.rng.getstate() == rng
        unsampled = EngineState(original, observer=1 - seat)
        shadow.players[seat].hand = [object() for _ in shadow.players[seat].hand]
        assert unsampled.game.controllers[seat].choose_effect(shadow, req) == [False]
        assert shadow.rng.getstate() == rng
        checked.append(True)
        return answer

    live.controllers[seat].choose_effect = opacity
    live.attack(live.hero(seat), live.hero(1 - seat),
                next(c for c in live.players[seat].hand if c == feint), None)
    assert checked == [True]
