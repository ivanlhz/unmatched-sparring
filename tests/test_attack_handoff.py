from random import Random
import pytest

from sparring.board import Board
from sparring.search.adapter import EngineState, EvalWeights, RESOLUTION
from sparring.search.controller import IsmctsMedusa
from sparring.state import Game


@pytest.mark.parametrize('regular',('Out Of The Mirror','Ghostly Touch'))
def test_reserved_speak_three_times_is_not_substituted_at_handoff(regular):
    b=Board.load("bprd-hq")
    g=Game.new(b,120,controllers={},bot_player=0,heroes=("bloody-mary","bigfoot"))
    g.turn,g.actions_left = 0,3
    g.fx.taken=0
    hero,victim=g.hero(0),g.hero(1)
    hero.pos,victim.pos=next((x,y) for x in sorted(b.spaces) for y in sorted(b.adj[x]))
    for f in g.own(1):
        if not f.hero:
            f.pos=next(x for x in sorted(b.spaces) if x not in (hero.pos,victim.pos))
    own=g.players[0]
    own.hand=[next(c for c in own.full_set if c.title==name) for name in ('Speak Three Times',regular)]
    own.deck=[c for c in own.full_set if c not in own.hand]
    ai=IsmctsMedusa(0,weights=EvalWeights(**RESOLUTION))
    root=EngineState(g,observer=0,knowledge=ai.knowledge(g),weights=ai.weights)
    line=[("attack",hero.fid,victim.fid)]
    assert root._attack_titles(0,root.game.fighters[hero.fid],root.game.fighters[victim.fid])==[regular]
    shadow=root.clone()
    shadow.determinize(0,Random(9))
    shadow.apply(line[0])
    assert not shadow.decision_pending(), "singleton attack-card step was correctly auto-resolved"
    assert ai.to_act(g,line).card.title==regular
    assert own.hand[0].title=="Speak Three Times"
