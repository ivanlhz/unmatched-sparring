"""Normal must be able to value a revived former leader as a team member."""
import pytest

from conftest import give
from sparring.ai_medusa import MedusaAI
from sparring.state import Game


@pytest.mark.parametrize("seat", [0,1])
def test_baba_yaga_can_plan_mortality_after_raptor_succession(bprd, seat):
    ai=MedusaAI(seat)
    game=Game.new(bprd,41,controllers={seat:ai},bot_player=seat,
                  heroes=("baba-yaga","raptors"))
    game.turn,game.actions_left=seat,2
    former=game.hero(1-seat)
    game.defeat(former)
    successor=game.hero(1-seat)
    assert former.fid!=successor.fid and not former.hero
    assert game.winner is None
    own=game.players[seat]
    own.deck.extend(own.hand)
    own.hand.clear()
    pact=give(game,seat,"Pact Of Mortality")
    act=ai.scheme_act(game,pact)
    assert act.sim is not None
    assert not former.alive and game.hero(1-seat).fid==successor.fid
    assert act.sim.fighters[former.fid].alive and not act.sim.fighters[former.fid].hero
    assert act.sim.hero(1-seat).fid==successor.fid
    assert pact in own.hand
