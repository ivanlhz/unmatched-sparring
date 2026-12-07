"""Perfect Shot's announced number is fixed before a simulated defense."""
from random import Random

import pytest

from sparring.search import adapter
from sparring.search.adapter import EngineState
from sparring.search.controller import IsmctsMedusa
from sparring.search.ismcts import SearchConfig
from sparring.state import Game


def position(board, defense_title):
    game=Game.new(board, 37, controllers={}, bot_player=0, heroes=("abe-sapien","bigfoot"))
    game.turn,game.actions_left=0,2
    hero,rival=game.hero(0),game.hero(1)
    hero.pos,rival.pos=1,2
    for f in game.fighters.values():
        if not f.hero:
            game.defeat(f)
    for p,title in enumerate(("Perfect Shot",defense_title)):
        st=game.players[p]
        st.hand=[next(c for c in st.full_set if c.title==title)]
        st.deck=[c for c in st.full_set if c not in st.hand]
    return game


@pytest.mark.parametrize("defense,hit", (("Skirmish", True), ("Regroup", False)))
def test_future_abe_announces_value_before_the_defender_chooses(bprd, monkeypatch, defense, hit):
    game=position(bprd,defense)
    hero,rival=game.hero(0),game.hero(1)
    state=EngineState(game,observer=0)
    state.determinize(0,Random(85))
    # Fix a different held defense after the prediction's public inputs are
    # established; both worlds must hear the same precommit.
    state.game.players[1].hand=game.players[1].hand[:]
    state.game.players[1].deck=game.players[1].deck[:]
    assert (state.game.players[1].hand[0].value==4) is hit
    state.apply(("attack",hero.fid,rival.fid))
    assert state.defense_observation()==("Perfect Shot",4)
    assert state.clone().defense_observation()==("Perfect Shot",4)

    resolved=[]
    combat=adapter.resolve_combat
    def capture(*args,**kwargs):
        result=combat(*args,**kwargs)
        resolved.append(result.atk_value)
        return result
    monkeypatch.setattr(adapter,"resolve_combat",capture)
    state.apply(("defend",defense))
    assert resolved==[5 if hit else 3]
    assert state.defense_observation() is None


@pytest.mark.parametrize("public_prediction,hit", ((4, True),(3, False),(None,False)))
def test_pending_real_attack_requires_an_announced_number_for_the_bonus(bprd, monkeypatch, public_prediction,hit):
    game=position(bprd,"Skirmish")
    hero,rival=game.hero(0),game.hero(1)
    card=game.players[0].hand[0]
    shown=card if public_prediction is not None else None
    state=EngineState(game,observer=1,pending=(hero.fid,rival.fid,shown),public_prediction=public_prediction)
    state.determinize(1,Random(85))
    state.game.players[0].hand=game.players[0].hand[:]
    state.game.players[0].deck=game.players[0].deck[:]
    if shown is None:
        state.pending=(hero.fid,rival.fid,card)  # one possible hidden draw, never an announcement
        assert state.defense_observation() is None
    resolved=[]
    combat=adapter.resolve_combat
    def capture(*args,**kwargs):
        result=combat(*args,**kwargs)
        resolved.append(result.atk_value)
        return result
    monkeypatch.setattr(adapter,"resolve_combat",capture)
    state.apply(("defend","Skirmish"))
    assert resolved==[5 if hit else 3]


def test_real_hard_defense_gets_only_the_public_attack_and_guess(bprd):
    game=position(bprd,"Skirmish")
    card=game.players[0].hand[0]
    ai=IsmctsMedusa(1,SearchConfig(iterations=96,seed=12))
    rng=game.rng.getstate()
    a=ai.choose_defense_with_prediction(game,game.hero(0),game.hero(1),card,3)
    report=ai.last_report
    changed=game.clone()
    changed.players[0].hand=[object() for _ in game.players[0].hand]
    changed.players[0].deck=[object() for _ in game.players[0].deck]
    changed.players[1].deck.reverse()
    b=ai.choose_defense_with_prediction(changed,changed.hero(0),changed.hero(1),card,3)
    assert a==b
    assert (report.visits,report.values)==(ai.last_report.visits,ai.last_report.values)
    assert ai.fallbacks==0 and rng==game.rng.getstate()
