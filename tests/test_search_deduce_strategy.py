"""Simulated mid-combat decision must not increase the opponent's value."""
import pytest

from sparring.search.adapter import EngineState
from sparring.state import Game


@pytest.mark.parametrize("title,expected", (("Regroup", 1), ("Hiss and Slither", 3)))
def test_simulated_deduce_strategy_only_accepts_a_lower_revealed_value(bprd, title, expected):
    game=Game.new(bprd,47,controllers={},bot_player=0,heroes=("sherlock-holmes","medusa"))
    game.turn,game.actions_left=0,2
    hero,rival=game.hero(0),game.hero(1)
    hero.pos,rival.pos=1,2
    for f in game.fighters.values():
        if not f.hero:
            game.defeat(f)
    for p,wanted in enumerate(("Deduce Strategy",title)):
        st=game.players[p]
        st.hand=[next(c for c in st.full_set if c.title==wanted)]
        st.deck=[c for c in st.full_set if c not in st.hand]
    model=EngineState(game,observer=0).game
    atk=model.players[0].hand[0]
    defense=model.players[1].hand[0]
    assert min(defense.value,defense.boost)==expected
    flow=model.begin_attack(model.hero(0),model.hero(1),atk,defense)
    flow.drive(lambda choice: None)
    assert flow.result.def_value==expected
