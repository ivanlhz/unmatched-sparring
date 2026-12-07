"""Public BOOST inventory is keyed by the deck numbering on this table."""
import pytest

from sparring.guard import _boosts_cache, boost_reach
from sparring.state import Game


@pytest.mark.parametrize("warm_shift, own_shift", [(0, 900000), (900000, 0)])
def test_public_boost_bound_counts_discarded_copies_in_this_numbering(bprd, warm_shift, own_shift):
    def hellboy(shift):
        return Game.new(bprd, 128, controllers={}, bot_player=0,
                        heroes=("hellboy", "bigfoot"), card_shifts=(shift, 0))

    warm, g = hellboy(warm_shift), hellboy(own_shift)
    st = g.players[0]
    values = sorted({c.boost for c in st.full_set}, reverse=True)
    public = [c for c in st.full_set if c.boost == values[0]]
    st.hand[:] = [c for c in st.hand if c not in public]
    st.deck[:] = [c for c in st.deck if c not in public]
    st.discard.extend(public)

    _boosts_cache.clear()
    assert boost_reach(warm, 0) == values[0]
    assert boost_reach(g, 0) == values[1]

    # Reversing the warm-up order should not change this table, or the
    # other table where the same card titles have not been played.
    _boosts_cache.clear()
    assert boost_reach(g, 0) == values[1]
    assert boost_reach(warm, 0) == values[0]
