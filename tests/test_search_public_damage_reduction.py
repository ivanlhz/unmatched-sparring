"""Public combat reduction belongs to the modeled target, not its team."""
from random import Random

import pytest

from sparring.board import Board
from sparring.persist import game_to_dict
from sparring.search.adapter import EngineState, EvalWeights, RESOLUTION
from sparring.state import Game


def pos(p, case):
    a=1-p
    g=Game.new(Board.load("bprd-hq"),729441,{},bot_player=p,heroes=("luke-cage","bigfoot"))
    g.turn=a;g.turn_no=6;g.actions_left=1
    attacker=g.hero(a)
    target=g.fighters["misty"] if case=="misty" else g.hero(p)
    for f in g.fighters.values():
        if not f.hero and f!=target:f.alive=False;f.pos=None;f.hp=0
    attacker.pos,target.pos=1,2
    if not target.hero:g.hero(p).pos=9
    target.hp=9 if case=="high" else 1
    src=g.players[a]
    hit=next(c for c in src.full_set if c.title==("Larger Than Life" if case in ("high","defended") else "Feint"))
    src.hand=[hit];src.deck=[];src.discard=[c for c in src.full_set if c!=hit]
    own=g.players[p]
    defense=next(c for c in own.full_set if c.title=="Trash Talk") if case=="defended" else None
    own.hand=[] if defense is None else [defense]
    own.deck=[c for c in own.full_set if c!=defense]
    if defense is not None:assert defense.value==2
    return g,target.fid,hit,defense


@pytest.mark.parametrize("p",[0,1])
@pytest.mark.parametrize("observer_victim",[False,True])
@pytest.mark.parametrize("case",["low","high","misty","defended"])
def test_forecast_applies_public_reduction_as_real_combat(p,observer_victim,case):
    live,fid,hit,defense=pos(p,case)
    b=live.clone()
    before=game_to_dict(live)
    observer=p if observer_victim else 1-p
    state=EngineState(b,observer=observer,weights=EvalWeights(**RESOLUTION))
    g=state.game
    # In the public estimate, the attacker may hold whatever is legal
    # given their inventory and counts; identities/order are unnecessary.
    g.players[1-p].hand=[object()]
    g.players[1-p].deck=[object() for _ in g.players[1-p].deck]
    rng=g.rng.getstate()
    forecast=state._blows_on(p,g.fighters[fid])
    assert game_to_dict(live)==before and g.rng.getstate()==rng
    b.rng=Random(5197)
    t=b.fighters[fid]
    hp=t.hp
    b.attack(b.hero(1-p),t,hit,defense)
    actual=hp-t.hp
    # Health can go below zero during the engine resolution; that matches
    # the forecast of uncapped hit points in this single blow.
    assert actual=={"low":0,"high":4,"misty":2,"defended":2}[case]
    assert forecast==(actual+(.75 if defense else 0),float(actual>=hp))


@pytest.mark.parametrize("p",[0,1])
def test_defense_card_cost_is_not_removed_when_hit_points_are_unhurt(p):
    g,fid,_,_=pos(p,"defended")
    src=g.players[1-p]
    card=next(c for c in src.discard if c.title=="Savagery")
    src.discard=[c for c in src.full_set if c!=card]
    src.hand=[card]
    state=EngineState(g,observer=p,weights=EvalWeights(**RESOLUTION))
    assert state._blows_on(p,state.game.fighters[fid])==(.75,0.0)
