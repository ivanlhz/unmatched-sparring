"""Loki cannot attack with the copy that is in the defender's own hand."""
import pytest

from conftest import give
from sparring import tricks
from sparring.search.adapter import EngineState, Knowledge
from sparring.search.defense import beliefs
from sparring.state import Game


@pytest.mark.parametrize("seat", [0,1])
def test_beliefs_exclude_an_attack_copy_held_by_the_defender(bprd, seat):
    game=Game.new(bprd,77,controllers={},bot_player=seat,heroes=("loki","bigfoot"))
    game.turn,game.actions_left=seat,1
    attacker,target=game.hero(seat),game.hero(1-seat)
    attacker.pos,target.pos=1,2
    for f in game.fighters.values():
        if not f.hero:
            game.defeat(f)
    mine=game.players[seat]
    title="Trick: Baldr's Downfall"
    loan=give(game,seat,title)
    assert loan.can_attack
    mine.hand.remove(loan)
    assert tricks.settled(game,seat,loan)
    assert loan in game.players[1-seat].hand
    # The other copies of the title have already been spent publicly.
    for card in mine.full_set:
        if card != loan and card.title==title:
            if card in mine.hand:
                mine.hand.remove(card)
            if card in mine.deck:
                mine.deck.remove(card)
            mine.discard.append(card)
    viewer=1-seat
    root=EngineState(game,observer=viewer,knowledge=Knowledge.from_game(game,viewer),
                     pending=(attacker.fid,target.fid,None))
    choices=beliefs(root)
    assert choices
    assert all(c.title!=title for c,_ in choices)
    assert sum(w for _,w in choices)==pytest.approx(1)
    assert loan in game.players[viewer].hand
