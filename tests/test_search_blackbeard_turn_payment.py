"""The Blackbeard turn-start payment costs an actual coin in either view."""
from random import Random

import pytest

from sparring.board import Board
from sparring.effects.select import counter_value
from sparring.effects.choose import ChoiceRequest
from sparring.persist import game_to_dict
from sparring.search.adapter import EngineState
from sparring.search.controller import IsmctsMedusa
from sparring.search.ismcts import SearchConfig
from sparring.state import Game


def position(p, hand):
    h = Game.new(Board.load('bprd-hq'), 3119, {}, bot_player=p, heroes=('blackbeard', 'bigfoot'))
    h.turn=p
    h.actions_left=2
    s=h.players[p]
    if hand=='attack':
        s.hand=[next(c for c in s.full_set if c.can_attack and c.usable_by(h.hero(p).name))]
    elif hand=='defense':
        s.hand=[next(c for c in s.full_set if c.type=='defense')]
    else:
        s.hand=[]
    s.deck=[c for c in s.full_set if c not in s.hand]
    return h


def state(g,p):
    return g.actions_left,counter_value(g,p,'doubloons'),counter_value(g,p,'treasury')


@pytest.mark.parametrize('p',[0,1])
@pytest.mark.parametrize('self_observer',[False,True])
@pytest.mark.parametrize('hand',['empty','defense','attack'])
def test_doubloon_payment_in_real_and_sampled_start(p,self_observer,hand):
    g=position(p,hand)
    before=game_to_dict(g)
    x=EngineState(g,observer=p if self_observer else 1-p)
    x.determinize(x.observer,Random(5271))
    # For rival tests compare the sampled player's ACTUAL modeled usable
    # hand, not the original test allocation hidden from this observer.
    m=x.game
    if not self_observer:
        actor=m.hero(p)
        usable=(c for c in m.players[p].hand if c.can_attack or c.type=='scheme')
        wanted=any(c.usable_by(actor.name) for c in usable)
    else:
        wanted=hand=='attack'
    real=m.clone()
    real.controllers={i:IsmctsMedusa(i,SearchConfig(iterations=24)) for i in (0,1)}
    a=state(real,p)
    real.begin_turn()
    m.begin_turn()
    expected=(a[0]+int(wanted),a[1]-int(wanted),a[2]+int(wanted))
    assert state(real,p)==expected
    assert state(m,p)==expected
    assert game_to_dict(g)==before


@pytest.mark.parametrize('p',[0,1])
def test_pre_sample_no_peek_and_own_actor_reads_only_own_hand(p):
    q=1-p
    g=position(p,'attack')
    for obs in (p,q):
        s=EngineState(g,observer=obs).game
        s.players[1-obs].hand=[object() for _ in s.players[1-obs].hand]
        s.players[1-obs].deck=[object() for _ in s.players[1-obs].deck]
        s.players[obs].deck.reverse()
        before=s.rng.getstate()
        start=state(s,p)
        req=ChoiceRequest('optional', p, [True,False], key='doubloon_action/0:0', card_owner=p,
                          extra={'doubloon_action':1,'held':start[1],'treasury':start[2]})
        assert s.controllers[p].choose_effect(s,req)==[obs==p]
        assert state(s,p)==start and s.rng.getstate()==before


@pytest.mark.parametrize('p',[0,1])
def test_no_coin_is_not_spent_even_with_a_playable_attack(p):
    g=position(p,'attack')
    g.fx.set_counter(p,'doubloons',0)
    g.fx.set_counter(p,'treasury',3)
    x=EngineState(g,observer=p)
    x.determinize(p,Random(77901))
    x.game.begin_turn()
    assert state(x.game,p)==(2,0,3)
