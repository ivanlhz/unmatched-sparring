"""One public CardID can denote different cards after changing table."""
import pytest

from sparring.search.adapter import _unseen_values_cache, unseen_values
from sparring.state import Game


@pytest.mark.parametrize("reverse", [False, True])
def test_unseen_attack_cache_distinguishes_shifted_id_with_different_title(bprd, reverse):
    def deck(shift):
        game = Game.new(bprd, 128, controllers={}, bot_player=0,
                        heroes=("bigfoot", "medusa"), card_shifts=(shift, 0))
        return game.players[0]

    a, b = deck(0), deck(1)
    ca, cb = next((ca,cb) for ca in a.full_set for cb in b.full_set
                  if ca.card_id == cb.card_id and ca.title != cb.title
                  and ca.can_attack and cb.can_attack and ca.value != cb.value)
    for st,card in ((a,ca),(b,cb)):
        st.hand[:] = [c for c in st.hand if c != card]
        st.deck[:] = [c for c in st.deck if c != card]
        st.discard.append(card)
    _unseen_values_cache.clear()
    fresh_a = unseen_values(a, "Bigfoot")
    _unseen_values_cache.clear()
    fresh_b = unseen_values(b, "Bigfoot")
    assert fresh_a != fresh_b
    _unseen_values_cache.clear()
    if reverse:
        assert unseen_values(b, "Bigfoot") == fresh_b
        assert unseen_values(a, "Bigfoot") == fresh_a
    else:
        assert unseen_values(a, "Bigfoot") == fresh_a
        assert unseen_values(b, "Bigfoot") == fresh_b
