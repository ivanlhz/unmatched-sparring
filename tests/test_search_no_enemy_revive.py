"""The bot does not even receive enemy revive targets; card rules stay intact."""
from random import Random

import pytest

from conftest import give
from sparring.ai_medusa import MedusaAI
from sparring.search.adapter import EngineState
from sparring.search.controller import IsmctsMedusa
from sparring.search.ismcts import SearchConfig
from sparring.state import Game, RuleError


def setup(bprd, seat, ally_down, controller):
    g=Game.new(bprd,32,controllers={seat:controller},bot_player=seat,heroes=("baba-yaga","raptors"))
    g.turn,g.actions_left=seat,2
    enemies=g.own(1-seat)[:2]
    for f in enemies:
        g.defeat(f)
    ally=next(f for f in g.own(seat) if not f.hero)
    if ally_down:
        g.defeat(ally)
    return g,ally,enemies,give(g,seat,"Pact Of Mortality")


@pytest.mark.parametrize("seat",[0,1])
@pytest.mark.parametrize("ally_down",[False,True])
def test_normal_preview_and_execution_offer_only_ally(bprd, seat, ally_down):
    ai=MedusaAI(seat)
    g,ally,enemies,pact=setup(bprd,seat,ally_down,ai)
    before=g.rng.getstate()
    act=ai.scheme_act(g,pact)
    assert g.rng.getstate()==before
    assert act.sim is not None
    assert act.sim.fighters[ally.fid].alive
    assert all(not act.sim.fighters[f.fid].alive for f in enemies)
    if not ally_down:
        assert ally.alive and act.sim.fighters[ally.fid].pos==ally.pos
    else:
        assert not ally.alive    # preview doesn't bring it back on the actual table
    assert all(not f.alive for f in enemies)
    ai.execute(g,act)
    assert ally.alive and all(not f.alive for f in enemies)
    assert g.fx.ongoing_card_id(seat)==pact.card_id


@pytest.mark.parametrize("ally_down",[False,True])
def test_hard_rollout_and_committed_variant_skip_enemy_revives(bprd, ally_down):
    ai=IsmctsMedusa(0,SearchConfig(iterations=12,seed=12))
    g,ally,enemies,pact=setup(bprd,0,ally_down,ai)
    root=EngineState(g,observer=0,knowledge=ai.knowledge(g),weights=ai.weights)
    line=("scheme",pact.title,None,"greedy")
    assert line in root.legal_moves()
    world=root.clone()
    world.determinize(0,Random(9))
    world.apply(line)
    assert world.game.fighters[ally.fid].alive
    assert all(not world.game.fighters[f.fid].alive for f in enemies)
    assert g.fx.ongoing_card_id(0) is None
    act=ai.to_act(g,[line])
    ai.execute(g,act)
    assert ally.alive and all(not f.alive for f in enemies)
    assert g.fx.ongoing_card_id(0)==pact.card_id


def test_ai_cannot_supply_a_preset_enemy_for_mortality(bprd):
    ai=MedusaAI(0)
    g,_,enemies,pact=setup(bprd,0,False,ai)
    with pytest.raises(RuleError):
        g.play_scheme(0,g.hero(0),pact,target=enemies[0])
    assert g.actions_left==2 and pact in g.players[0].hand
    assert all(not f.alive for f in enemies)
