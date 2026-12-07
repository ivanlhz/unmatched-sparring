from random import Random

from conftest import give
from sparring.ai_medusa import Act, MedusaAI
from sparring.search.adapter import EngineState, reach
from sparring.state import Game


def exhausted_achilles(board, n=2):
    g=Game.new(board,19,controllers={},bot_player=0,heroes=("achilles","bloody-mary"))
    g.controllers={0:MedusaAI(0),1:MedusaAI(1)}
    g.turn,g.actions_left=0,2
    hero,ally=g.hero(0),g.fighters["patroclus"]
    ally.hp=1
    st=g.players[0]
    st.deck=list(st.full_set)
    st.hand=[]
    boost=give(g,0,"Under Achilles' Helm")
    if n==2:
        give(g,0,"Spear Throw")
    st.discard=st.deck
    st.deck=[]
    eligible=sorted(board.spaces.keys()-(g.occupied(0)|g.occupied(1)))
    for start in eligible:
        hero.pos=start
        before=reach(g,hero,hero.move)
        after=reach(g,hero,hero.move+boost.boost)
        if after-before:
            return g,boost,min(before-{start}),min(after-before)
    raise AssertionError("map must give a legal boosted destination")


def test_a_boost_discarded_by_patroclus_exhaustion_is_not_spent_twice(bprd):
    g,boost,_,far=exhausted_achilles(bprd)
    hero=g.hero(0)
    start=hero.pos
    act=Act("maneuver",moves={hero.fid:far},boost=boost)
    scrap=len(g.players[0].discard)
    MedusaAI(0).execute(g,act)
    assert act.boost is None and hero.pos==start
    assert g.actions_left==1 and hero.hp==hero.max_hp-2
    assert not g.fighters["patroclus"].alive and not g.players[0].hand
    assert len(g.players[0].discard)==scrap+2 and g.players[0].discard.count(boost)==1


def test_a_sample_can_keep_the_move_if_its_destination_is_still_legal(bprd):
    g,boost,near,_=exhausted_achilles(bprd)
    simulated=EngineState(g,observer=0)
    simulated.determinize(0,Random(9))
    simulated.phase,simulated.partial="maneuver_place",(boost.title,)
    simulated.apply(("place",near,"stay"))
    assert simulated.game.hero(0).pos==near
    assert not simulated.game.fighters["patroclus"].alive
    assert g.fighters["patroclus"].alive and boost in g.players[0].hand
