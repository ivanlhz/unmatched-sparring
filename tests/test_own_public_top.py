from random import Random

from sparring.board import Board
from sparring.search.adapter import EngineState, EvalWeights, RESOLUTION
from sparring.state import Game, KnownHand


def test_only_public_own_top_survives_determinization_and_deck_reordering():
    g=Game.new(Board.load("soho"),123,controllers={},bot_player=0,heroes=("doctor-strange","luke-cage"))
    g.turn=0
    known=g.players[1].known
    deck=g.players[0].deck
    marked=deck[5]
    known.set_top([marked.card_id])
    results=[]
    for seed in range(8):
        s=EngineState(g,observer=0,weights=EvalWeights(**RESOLUTION))
        s.determinize(0,Random(seed))
        results.append(s.game.players[0].deck[0].card_id)
    assert len(set(results))>1     # the rival's private look is not granted to the bot
    known.set_top([marked.card_id],visible_to_holder=True)
    for seed in range(8):
        x=g.clone()
        Random(seed).shuffle(x.players[0].deck)
        s=EngineState(x,observer=0,weights=EvalWeights(**RESOLUTION))
        s.determinize(0,Random(seed))
        assert s.game.players[0].deck[0]==marked
    known.set_top([deck[-1].card_id])
    assert known.public_top_to_holder is None


def test_shared_reveal_stamp_serializes_but_clears_after_reordering():
    k=KnownHand()
    k.set_top([4],visible_to_holder=True)
    back=KnownHand.from_dict(k.to_dict())
    assert back.public_top_to_holder==4 and back.copy().public_top_to_holder==4
    k.push_top([9])
    assert k.public_top_to_holder is None
    back.clear_top()
    assert back.public_top_to_holder is None
