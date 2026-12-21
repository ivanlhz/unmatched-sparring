import pytest
from sparring.board import Board
from sparring.search.adapter import EngineState, EvalWeights, RESOLUTION, _moves_cache
from sparring.state import Game

@pytest.mark.parametrize("eligible_first", (True, False))
def test_cached_attack_matches_mary_current_action(eligible_first):
    b=Board.load("bprd-hq")
    g=Game.new(b,120,controllers={},bot_player=0,heroes=("bloody-mary","bigfoot"))
    g.turn,g.actions_left = 0,1
    g.fx.taken=2
    hero,victim=g.hero(0),g.hero(1)
    hero.pos,victim.pos=next((x,y) for x in sorted(b.spaces) for y in sorted(b.adj[x]))
    for f in g.own(1):
        if not f.hero:
            f.pos=next(x for x in sorted(b.spaces) if x not in (hero.pos,victim.pos))
    p=g.players[0]
    p.hand=[next(c for c in p.full_set if c.title==name) for name in ('Speak Three Times','Evade','Closer Than She Appears')]
    p.deck=[c for c in p.full_set if c not in p.hand]
    w=EvalWeights(**RESOLUTION)
    a=EngineState(g.clone(),observer=0,weights=w)
    g.actions_left,g.fx.taken=3,0
    b=EngineState(g.clone(),observer=0,weights=w)
    target = ("attack", hero.fid, victim.fid)
    _moves_cache.clear()
    assert "Speak Three Times" not in b._attack_titles(0, b.game.hero(0), b.game.hero(1))
    try:
        if eligible_first:
            assert target in a.legal_moves()
            assert target not in b.legal_moves()
        else:
            assert target not in b.legal_moves()
            assert target in a.legal_moves()
    finally:
        _moves_cache.clear()
