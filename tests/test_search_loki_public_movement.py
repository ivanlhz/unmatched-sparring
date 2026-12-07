from random import Random

from conftest import give
from sparring import tricks
from sparring.search.adapter import EngineState, Knowledge
from sparring.search.controller import IsmctsMedusa
from sparring.search.ismcts import SearchConfig
from sparring.state import Game


class Opaque:
    """An ordinary unseen enemy card: counting the hand is allowed, reading it isn't."""
    def __getattr__(self, field):
        raise AssertionError(f"search inspected a private rival card field: {field}")


def test_loki_root_and_live_maneuver_forecast_use_public_trick_ledger(bprd):
    g=Game.new(bprd,17,controllers={},bot_player=0,heroes=("loki","bigfoot"))
    g.turn,g.actions_left=0,2
    hero=g.hero(0)
    loan=give(g,0,"Trick: Baldr's Downfall")
    g.players[0].hand.remove(loan)
    assert tricks.settled(g,0,loan)
    assert g.maneuver_bonus(0)==1
    assert g.players[0].known.foreign==[loan.card_id]

    hidden=g.clone()
    hidden.players[1].hand[:]=[Opaque() for _ in hidden.players[1].hand]
    weights=IsmctsMedusa(0,SearchConfig(iterations=96,seed=17)).weights
    a=EngineState(g,observer=0,weights=weights,knowledge=Knowledge.from_game(g,0))
    b=EngineState(hidden,observer=0,weights=weights,knowledge=Knowledge.from_game(hidden,0))
    assert a.legal_moves()==b.legal_moves()
    sig_a,sig_b=a._signature(),b._signature()
    assert sig_a==sig_b
    b.determinize(0,Random(17))
    assert loan in b.game.players[1].hand
    assert b.game.maneuver_bonus(0)==1
    assert hidden.players[1].hand[0].__class__ is Opaque

    ctrl=IsmctsMedusa(0)
    ranks=[("maneuver",None),("place",hero.pos,"stay")]
    prep=ctrl.to_act(hidden,ranks)
    assert prep.moves=={hero.fid:hero.pos}

    # Full entry point: use only the public loan and the opponent's hand size.
    # Rotate the real deck too; fixed-seed decisions and values must match.
    from sparring.search.adapter import _moves_cache, _pure_loss_cache
    hidden.players[1].deck.reverse()
    cfg=SearchConfig(iterations=96,seed=17)
    results=[]
    for game in (g,hidden):
        _moves_cache.clear()
        _pure_loss_cache.clear()
        before=game.rng.getstate()
        cli=IsmctsMedusa(0,cfg)
        act=cli.plan(game)
        assert cli.fallbacks==0 and game.rng.getstate()==before
        results.append((act.kind, act.moves, cli.last_report.visits, cli.last_report.values))
    assert results[0]==results[1]
