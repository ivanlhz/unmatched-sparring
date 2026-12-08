"""The public upper bound on a boost does not inspect a rival card."""

import pytest

from sparring.guard import _boosts_cache, boost_reach
from sparring.state import Game


class Opaque:
    def __getattribute__(self, field):
        raise AssertionError(f"BOOST forecast read a hidden card: {field}")


@pytest.mark.parametrize("seat", [0, 1])
def test_loki_public_boost_bound_does_not_read_rival_hand(bprd, seat):
    game = Game.new(bprd, 88, controllers={}, bot_player=seat, heroes=("loki","bigfoot"))
    hidden = game.clone()
    st = hidden.players[1-seat]
    st.hand[:] = [Opaque() for _ in st.hand]
    _boosts_cache.clear()
    expected = boost_reach(game, seat)
    assert expected > 0
    _boosts_cache.clear()  # a warm cache would hide that the first call reads it
    assert boost_reach(hidden, seat) == expected
