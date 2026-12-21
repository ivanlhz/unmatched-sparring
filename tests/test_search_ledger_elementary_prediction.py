"""Combat-only defense estimates use the same precommit as the search tree."""
import pytest

from sparring.search import defense
from sparring.search.adapter import EngineState, EvalWeights, RESOLUTION
from sparring.state import Game


@pytest.mark.parametrize("attack_title,expected_damage", [
    ("Savagery", 0), ("Larger Than Life", 3)
])
def test_ledger_keeps_sherlocks_public_guess_when_resolving_hidden_attack(
        bprd, monkeypatch, attack_title, expected_damage):
    g=Game.new(bprd,37,controllers={},bot_player=0,heroes=("bigfoot","sherlock-holmes"))
    g.turn,g.actions_left=0,1
    attacker,target=g.hero(0),g.hero(1)
    attacker.pos,target.pos=1,2
    for f in g.fighters.values():
        if not f.hero:
            g.defeat(f)
    attack=next(c for c in g.players[0].full_set if c.title==attack_title)
    elementary=next(c for c in g.players[1].full_set if c.title=="Elementary")
    for s,card in zip(g.players,(attack,elementary)):
        s.hand=[card]
        s.deck=[c for c in s.full_set if c!=card]
    root=EngineState(g,observer=1,weights=EvalWeights(**RESOLUTION),
                     pending=(attacker.fid,target.fid,None))
    # Restrict only the diagnostic's outcome world. The guess must still
    # come from the full public Bigfoot pool, which predicts printed 4.
    monkeypatch.setattr(defense,"beliefs",lambda _: [(attack,1.)])
    before=(g.rng.getstate(),tuple(g.players[0].deck),tuple(g.players[1].hand))
    damages=[]
    actual=defense.resolve_combat

    def trace(*args,**kwargs):
        result=actual(*args,**kwargs)
        if args[4]==elementary:
            damages.append(result.damage)
        return result

    monkeypatch.setattr(defense,"resolve_combat",trace)
    clean=defense.ledger(root,seed=5)
    assert damages==[expected_damage]*defense.WORLDS
    hidden=g.clone()
    hidden.players[0].hand=[object()]
    hidden.players[0].deck=[object() for _ in hidden.players[0].deck]
    altered=EngineState(hidden,observer=1,weights=root.weights,pending=root.pending)
    assert defense.ledger(altered,seed=5)==clean
    assert damages==[expected_damage]*2*defense.WORLDS
    assert before==(g.rng.getstate(),tuple(g.players[0].deck),tuple(g.players[1].hand))
