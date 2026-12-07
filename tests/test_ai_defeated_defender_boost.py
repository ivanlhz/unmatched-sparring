"""Ox Form's late BOOST can involve a defender who fell in DURING."""
import pytest

from conftest import give
from sparring.ai_medusa import MedusaAI
from sparring.state import Game


class PaySacrifice(MedusaAI):
    def choose_effect(self, game, req):
        if req.kind == "optional":
            return [True]
        return super().choose_effect(game, req)


@pytest.mark.parametrize("seat",[0,1])
def test_icy_guile_sacrificed_last_rider_does_not_break_late_boost(bprd, seat):
    bot=PaySacrifice(seat)
    game=Game.new(bprd,43,controllers={seat:bot,1-seat:MedusaAI(1-seat)},
                  bot_player=seat,heroes=("eredin","sun-wukong"))
    game.turn,game.actions_left=1-seat,2
    eredin,wukong=game.hero(seat),game.hero(1-seat)
    riders=[f for f in game.own(seat) if not f.hero]
    for f in riders[1:]:
        game.defeat(f)
    rider=riders[0]
    eredin.pos,wukong.pos,rider.pos=3,1,2
    for f in game.own(1-seat):
        if not f.hero:
            game.defeat(f)
    for st in game.players:
        st.deck.extend(st.hand)
        st.hand.clear()
    ox=give(game,1-seat,"Ox Form")
    guile=give(game,seat,"Icy Guile")
    spare=give(game,seat,"Foul Purpose")
    result=game.attack(wukong,rider,ox,guile)
    assert not rider.alive and eredin.alive and game.winner is None
    assert result.damage==0
    assert spare in game.players[seat].hand    # no reason to spend on a lost fighter
