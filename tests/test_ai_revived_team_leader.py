"""When a human revives a former leader, the bot can still value that outcome."""
import pytest

from conftest import give
from sparring.ai_effects import EffectAI
from sparring.state import Game


@pytest.mark.parametrize("seat", [0,1])
def test_baba_yaga_human_can_revive_raptor_and_ai_can_value_the_result(bprd, seat):
    before=Game.new(bprd,41,controllers={},bot_player=seat,
                    heroes=("baba-yaga","raptors"))
    before.turn,before.actions_left=seat,2
    former=before.hero(1-seat)
    before.defeat(former)
    successor=before.hero(1-seat)
    assert former.fid!=successor.fid and not former.hero
    assert before.winner is None
    pact=give(before,seat,"Pact Of Mortality")
    after=before.clone()
    after.play_scheme(seat,after.hero(seat),pact,target=after.fighters[former.fid])
    assert not former.alive and before.hero(1-seat).fid==successor.fid
    assert after.fighters[former.fid].alive and not after.fighters[former.fid].hero
    assert after.hero(1-seat).fid==successor.fid
    assert isinstance(EffectAI.material_delta(before,after,seat),float)
