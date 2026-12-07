"""Price the real optional cost, not the damage printed on Dark Pact."""
import pytest
from random import Random
from sparring.board import Board
from sparring.state import Game
from sparring.effects.ongoing import enter_play, rule_total
from sparring.persist import game_to_dict
from sparring.search.adapter import EngineState, Knowledge
from sparring.search.controller import IsmctsMedusa
from sparring.search.ismcts import SearchConfig

def scene(p,hp,mortality,shield=False,short=False):
    q=1-p
    g=Game.new(Board.load('bprd-hq'),9811,{},bot_player=p,heroes=('doctor-strange','baba-yaga'))
    g.turn=p
    g.turn_no=6
    g.actions_left=2
    hero,foe=g.hero(p),g.hero(q)
    r=g.fighters['koschei']
    hero.pos,foe.pos,r.pos=1,12,2
    g.fighters['wong'].pos=11
    hero.hp=hp
    if shield:g.effect_shield[p]=g.turn_no
    own,other=g.players[p],g.players[q]
    feint=next(c for c in own.full_set if c.title=='Feint')
    own.hand=[feint]+[c for c in own.full_set if c!=feint and c.can_defend and c.usable_by(hero.name)][:4]
    own.deck=[c for c in own.full_set if c not in own.hand]
    if short:
        own.discard, own.deck = own.deck[1:], own.deck[:1]
    g.observe_hand(q,own.hand)
    pact=next(c for c in other.full_set if c.title=='Pact Of Mortality')
    other.hand=[pact] if mortality else []
    other.deck=[c for c in other.full_set if c not in other.hand]
    if mortality:enter_play(g,q,pact)
    return g,feint,r.fid


@pytest.mark.parametrize("seat", [0,1])
@pytest.mark.parametrize("observer_strange", [False,True])
@pytest.mark.parametrize(("hp","mortality","shield","short","paid","cost"), [
    (7, False, False, False, True, 1),
    (7, True, False, False, False, 2),
    (4, True, True, False, True, 0),
    (14, True, False, True, True, 2),
    (4, True, False, False, False, 2),
])
def test_dark_pact_prices_the_actual_public_cost(seat, observer_strange, hp, mortality, shield, short, paid, cost):
    original,c,target=scene(seat,hp,mortality,shield,short)
    before=game_to_dict(original)
    obs=seat if observer_strange else 1-seat
    state=EngineState(original,observer=obs,knowledge=Knowledge.from_game(original,obs))
    state.determinize(obs,Random(488105))
    sim=state.game
    live=sim.clone()
    live.rng,sim.rng=Random(55421),Random(55421)
    live.controllers={q:IsmctsMedusa(q,SearchConfig(iterations=24)) for q in (0,1)}
    decide=live.controllers[seat].choose_effect
    seen=[]
    def record(game,req):
        x=decide(game,req)
        if "pact" in req.extra:
            assert req.extra["pact"]["damage"]==1
            assert rule_total(game,"effect_damage_bonus")==int(mortality)
            seen.append(x)
            # Piles are public; hidden identities and the unknown draw
            # order are irrelevant when computing the effect damage.
            fresh=game.clone()
            fresh.players[1-seat].hand=[object() for _ in fresh.players[1-seat].hand]
            for z in fresh.players:z.deck=[object() for _ in z.deck]
            rng=fresh.rng.getstate()
            assert sim.controllers[seat].choose_effect(fresh,req)==x
            assert fresh.rng.getstate()==rng
        return x
    live.controllers[seat].choose_effect=record
    for g in (live,sim):
        own=g.players[seat]
        n=len(own.hand)
        g.attack(g.hero(seat),g.fighters[target],c,None)
        assert g.winner is None
        assert rule_total(g,"effect_damage_bonus")==int(mortality)
        assert g.hero(seat).hp==hp-(cost if paid else 0)
        assert (c in own.discard)==(not paid)
        assert len(own.hand)==n-(not paid)
        if paid:assert own.deck[-1]==c
    assert seen==[[paid]]
    assert live.rng.getstate()==sim.rng.getstate()
    assert game_to_dict(original)==before


@pytest.mark.parametrize("p",[0,1])
def test_accepting_human_price_remains_two_under_mortality(p):
    g,c,target=scene(p,7,True)
    # A direct acceptance of the offered human choice still resolves
    # at the engine rate. No restriction is added to the option itself.
    ctl=IsmctsMedusa(p,SearchConfig(iterations=24))
    decide=ctl.choose_effect
    ctl.choose_effect=lambda game, req: [True] if "pact" in req.extra else decide(game,req)
    g.controllers={p:ctl,1-p:IsmctsMedusa(1-p,SearchConfig(iterations=24))}
    g.attack(g.hero(p),g.fighters[target],c,None)
    assert g.hero(p).hp==5 and g.players[p].deck[-1]==c
