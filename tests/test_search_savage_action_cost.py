"""A hypothetical She-Hulk pays her optional action on the same rules as live."""
from random import Random

import pytest

from sparring.board import Board
from sparring.effects.choose import ChoiceRequest
from sparring.persist import game_to_dict
from sparring.search.adapter import EngineState, Knowledge
from sparring.search.controller import IsmctsMedusa
from sparring.search.ismcts import SearchConfig
from sparring.state import Game

SAVAGE="The Savage She-Hulk"

def fixture(p,case):
    q=1-p
    g=Game.new(Board.load('bprd-hq'),19547,{},bot_player=p,heroes=('she-hulk','bigfoot'))
    g.turn=p
    g.actions_left=1 if case=='last' else 2
    own,foe=g.hero(p),g.hero(q)
    h,r=('shehulk','jackalope' if case=='sidekick' else foe.fid)
    dest=g.fighters[r]
    # Both legal neighboring spaces; no irrelevant ally occupies them.
    for f in g.fighters.values():
        if f.fid not in (h,r) and not f.hero:
            f.alive=False;f.pos=None;f.hp=0
    own.pos,dest.pos=1,2
    if r!=foe.fid:
        foe.pos=9
        dest.hp=1
    if case!='sidekick':foe.hp=3 if case=='redundant' else 4
    atk=next(c for c in g.players[p].full_set if c.title==SAVAGE)
    g.players[p].hand=[atk]
    g.players[p].deck=[c for c in g.players[p].full_set if c!=atk]
    g.observe_hand(q,[atk])  # explicit lawful evidence for the reply-side sample
    df=None
    if case=='cancel':
        df=next(c for c in g.players[q].full_set if c.title=='Feint')
        g.players[q].hand=[df]
        g.players[q].deck=[c for c in g.players[q].full_set if c!=df]
        g.observe_hand(p,[df])
    return g,h,r,atk.card_id,None if df is None else df.card_id

def attack(g,p,h,r,atk,df):
    a=next(c for c in g.players[p].hand if c.card_id==atk)
    defense=next((c for c in g.players[1-p].hand if c.card_id==df),None)
    result=g.attack(g.fighters[h],g.fighters[r],a,defense)
    return (result.atk_value,g.actions_left,g.winner,max(0,g.fighters[r].hp),'atk' in result.cancelled)

@pytest.mark.parametrize('p',[0,1])
@pytest.mark.parametrize('mine',[False,True])
@pytest.mark.parametrize('case',['sidekick','redundant','gain','last','cancel'])
def test_savage_live_and_search_pay_the_same_action(p,mine,case):
    g,h,r,a,b=fixture(p,case)
    before=game_to_dict(g)
    obs=p if mine else 1-p
    x=EngineState(g,observer=obs,knowledge=Knowledge.from_game(g,obs))
    x.determinize(x.observer,Random(78129))
    s=x.game
    real=s.clone()
    real.rng=Random(5197);s.rng=Random(5197)
    real.controllers={i:IsmctsMedusa(i,SearchConfig(iterations=24)) for i in (0,1)}
    live=attack(real,p,h,r,a,b)
    simulated=attack(s,p,h,r,a,b)
    expected={
        'sidekick':(3,1,None,0,False),'redundant':(3,1,p,0,False),'gain':(9,0,p,0,False),
        'last':(3,0,None,1,False),'cancel':(3,1,None,3,True)
    }
    assert live==expected[case]
    assert simulated==live
    assert game_to_dict(g)==before

@pytest.mark.parametrize('p',[0,1])
@pytest.mark.parametrize('mine',[False,True])
def test_action_pricing_reads_combat_totals_not_hands_or_order(p,mine):
    g,h,r,a,_=fixture(p,'sidekick')
    obs=p if mine else 1-p
    x=EngineState(g,observer=obs,knowledge=Knowledge.from_game(g,obs))
    s=x.game
    # Deliberately opaque BOTH hands. Public card catalog/values and
    # target's already observed health are sufficient for this price.
    for z in s.players:
        z.hand=[object() for _ in z.hand]
        z.deck=[object() for _ in z.deck]
    antes=s.rng.getstate()
    req=ChoiceRequest('optional',p,[True,False],card_id=a,card_owner=p,
                  extra={'action_buys':{'mine':3,'theirs':0,'gain':6,'attacking':True,'target':r}})
    assert s.controllers[p].choose_effect(s,req)==[False]
    assert s.rng.getstate()==antes

@pytest.mark.parametrize('p',[0,1])
def test_attack_only_credit_is_not_an_option_cost_in_search(p):
    g,h,r,a,_=fixture(p,'gain')
    x=EngineState(g,observer=p)
    s=x.game
    s.actions_left=1
    s.free_attacks=[None]
    req=ChoiceRequest('optional',p,[True,False],card_id=a,card_owner=p,
                  extra={'action_buys':{'mine':3,'theirs':0,'gain':6,'attacking':True,'target':r}})
    assert s.attack_only()
    assert s.controllers[p].choose_effect(s,req)==[False]
    assert s.actions_left==1 and s.free_attacks==[None]
