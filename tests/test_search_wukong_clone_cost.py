"""One real start trigger, identical live and planning payment decisions."""
from dataclasses import replace
from random import Random

import pytest

from sparring.ai_medusa import MedusaAI
from sparring.board import Board
from sparring.effects.choose import ChoiceRequest
from sparring.persist import game_to_dict
from sparring.search.adapter import EngineState
from sparring.search.controller import IsmctsMedusa
from sparring.search.ismcts import SearchConfig
from sparring.state import Game

def fixture(p,hp):
    q=1-p
    g=Game.new(Board.load('bprd-hq'),15473,{},bot_player=p,heroes=('sun-wukong','bigfoot'))
    g.turn=p
    g.actions_left=2
    g.hero(p).hp=hp
    # One distant melee rival; no extraneous effects or choice from another
    # start-of-turn trigger. Wukong has an adjacent legal Clone space.
    for f in g.own(q):
        if not f.hero:
            f.alive=False;f.pos=None;f.hp=0
    g.hero(q).pos=max((s for s in g.board.spaces if s!=g.hero(p).pos),
                     key=lambda s:g.board.distance(g.hero(p).pos,s))
    return g

def outcome(g,p):
    return (g.hero(p).hp,g.winner,len([f for f in g.own(p) if f.name=='Clone']))

def start(p,observer,hp,risk,monkeypatch):
    g=fixture(p,hp)
    q=1-p
    # Put the comparison on the concrete safety rule rather than on how far
    # Bigfoot can approach on this specific map. Test both sides of the
    # condition using the REAL choice request and engine lifecycle.
    monkeypatch.setattr(MedusaAI,'death_risk',lambda self,game,model,target,hp:float(risk))
    before=game_to_dict(g)
    state=EngineState(g,observer=observer)
    state.determinize(observer,Random(878172))
    simulated=state.game
    live=simulated.clone()
    live.controllers={x:IsmctsMedusa(x,SearchConfig(iterations=24,seed=1829)) for x in (0,1)}
    assert game_to_dict(live)==game_to_dict(simulated)
    live.begin_turn()
    simulated.begin_turn()
    assert game_to_dict(g)==before
    return outcome(live,p),outcome(simulated,p)

@pytest.mark.parametrize('p',[0,1])
@pytest.mark.parametrize('own_observer',[False,True])
@pytest.mark.parametrize('hp,risk,expected',[(1,False,(1,None,0)),(5,False,(5,None,0)),
                                            (12,True,(12,None,0)),(16,False,(15,None,1))])
def test_clone_payment_live_and_sampled(p,own_observer,hp,risk,expected,monkeypatch):
    live,simulated=start(p,p if own_observer else 1-p,hp,risk,monkeypatch)
    assert live==expected
    assert simulated==live

@pytest.mark.parametrize('p',[0,1])
def test_unsampled_opponent_hand_is_not_used(p,monkeypatch):
    q=1-p
    g=fixture(p,16)
    state=EngineState(g,observer=q)
    w=state.game
    w.players[p].hand=[object() for _ in w.players[p].hand]
    w.players[p].deck=[object() for _ in w.players[p].deck]
    monkeypatch.setattr(MedusaAI,'death_risk',lambda *args,**kw:pytest.fail('unsampled private answer'))
    w.begin_turn()
    assert outcome(w,p)==(16,None,0)

@pytest.mark.parametrize('p',[0,1])
def test_observer_own_decision_does_not_read_rival_opaque_allocation(p):
    q=1-p
    g=fixture(p,16)
    state=EngineState(g,observer=p)
    s=state.game
    expected=g.clone();expected.rng=Random(471)
    s.rng=Random(471)
    ctl=IsmctsMedusa(p,SearchConfig(iterations=24,seed=1829))
    req=ChoiceRequest('optional',p,[True,False],key='clone_summon/0:0',card_owner=p)
    expected_pick=ctl.choose_effect(expected,req)
    s.players[q].hand=[object() for _ in s.players[q].hand]
    s.players[q].deck=[object() for _ in s.players[q].deck]
    s.players[p].deck.reverse()
    rng=s.rng.getstate()
    assert s.controllers[p].choose_effect(s,req)==expected_pick
    assert s.rng.getstate()==rng
    # Context scope: unrelated optional effects remain delegated normally.
    assert s.controllers[p].choose_effect(s,replace(req,key='clone_summon_fake/0:0')) is None

@pytest.mark.parametrize('p',[0,1])
def test_finishing_a_rival_action_does_not_make_wukong_die_to_own_trigger(p):
    q=1-p
    g=fixture(p,1)
    g.turn=q
    g.actions_left=1
    before=game_to_dict(g)
    state=EngineState(g,observer=q)
    state.determinize(q,Random(4182))
    state.apply(('maneuver',None))
    if state.phase=='maneuver_place':
        state.apply(next(move for move in state.legal_moves() if move[2]=='stay'))
    assert state.game.turn==p
    assert outcome(state.game,p)==(1,None,0)
    assert game_to_dict(g)==before
