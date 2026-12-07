"""Public attack/retreat phases cannot reuse one another's search menus."""
import pytest

from sparring.search.adapter import EngineState, PACK, PACK_PLANS, PackPlan, _moves_cache
from sparring.state import Game


def position(board):
    g = Game.new(board, 27, controllers={}, bot_player=0, heroes=("raptors", "bigfoot"))
    g.turn, g.actions_left, g.turn_no = 0, 1, 1
    hero, foe = g.hero(0), g.hero(1)
    occupied = g.occupied(0) | g.occupied(1)
    hero.pos, foe.pos = next((p,q) for p in sorted(board.spaces.keys() - occupied)
                           for q in sorted(board.adj[p] - occupied)
                           if len(board.adj[p] - occupied) >= 2)
    mine = g.players[0]
    card = next(c for c in mine.full_set if c.can_attack and c.usable_by(hero.name))
    mine.hand = [card]
    mine.deck = [c for c in mine.full_set if c != card]
    return g


@pytest.mark.parametrize("press_first", (False, True))
@pytest.mark.parametrize("phase", ("action", "maneuver_place"))
def test_pulse_pack_never_reuses_wrong_public_phase_menu(bprd, monkeypatch, press_first, phase):
    monkeypatch.setitem(PACK_PLANS, "raptors", PackPlan(mode="pulse", span=2))
    g = position(bprd)
    press = EngineState(g, observer=0)
    hold = press.clone()
    hold.game.turn_no = 5
    for s in (press, hold):
        s.phase = phase
        if phase == "maneuver_place":
            s.partial = (None,)
    assert press._pack_presses(0)
    assert not hold._pack_presses(0)

    def has_optional_movement(moves):
        if phase == "action":
            return ("maneuver", None) in moves
        return any(move[2] != PACK for move in moves)

    assert not has_optional_movement(press._generate_moves())
    assert has_optional_movement(hold._generate_moves())
    _moves_cache.clear()
    try:
        cases = [(press, False), (hold, True)]
        for s, expected in cases if press_first else reversed(cases):
            assert has_optional_movement(s.legal_moves()) == expected

        rng = g.rng.getstate()
        for s, expected in cases:
            opaque = s.clone()
            rival = opaque.game.players[1]
            rival.hand = [object() for _ in rival.hand]
            rival.deck = [object() for _ in rival.deck]
            opaque.game.players[0].deck.reverse()
            assert opaque.legal_moves() == s.legal_moves()
            assert has_optional_movement(opaque.legal_moves()) == expected
        assert g.rng.getstate() == rng
    finally:
        _moves_cache.clear()
