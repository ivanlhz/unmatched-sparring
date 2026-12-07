"""The simulated Elementary commits before it knows a face-down attack."""
import pytest

from sparring.ai_sherlock import predict_attack_value
from sparring.search import adapter
from sparring.search.adapter import EngineState
from sparring.state import Game


@pytest.mark.parametrize("attack_title,expected_damage", (("Savagery", 0), ("Larger Than Life", 3)))
def test_elementary_guesses_public_value_even_if_hidden_attack_differs(bprd, monkeypatch, attack_title, expected_damage):
    g = Game.new(bprd, 37, controllers={}, bot_player=0, heroes=("bigfoot", "sherlock-holmes"))
    g.turn, g.actions_left = 0, 2
    hero, foe = g.hero(0), g.hero(1)
    hero.pos, foe.pos = 1, 2
    for f in g.fighters.values():
        if not f.hero:
            g.defeat(f)
    attack = next(c for c in g.players[0].full_set if c.title == attack_title)
    elementary = next(c for c in g.players[1].full_set if c.title == "Elementary")
    for p,c in enumerate((attack,elementary)):
        g.players[p].hand=[c]
        g.players[p].deck=[x for x in g.players[p].full_set if x!=c]
    # The sample is synthetic and there is no public peek at the card.
    state = EngineState(g, observer=1, pending=(hero.fid, foe.fid, None))
    from random import Random
    state.determinize(1,Random(55))
    state.game.players[0].hand=[attack]
    state.game.players[0].deck=g.players[0].deck[:]
    state.pending=(hero.fid,foe.fid,attack)
    assert state.defense_observation() is None
    assert predict_attack_value(state.game,1,hero.fid)==4

    results=[]
    resolve=adapter.resolve_combat
    def capture(*args,**kwargs):
        result=resolve(*args,**kwargs)
        results.append(result.damage)
        return result
    monkeypatch.setattr(adapter,"resolve_combat",capture)
    state.apply(("defend","Elementary"))
    assert results == [expected_damage]


def test_elementary_knows_printed_value_of_a_public_far_shot(bprd, monkeypatch):
    g = Game.new(bprd, 37, controllers={}, bot_player=0, heroes=("eredin", "sherlock-holmes"))
    g.turn, g.actions_left = 0, 2
    hero, foe = g.hero(0), g.hero(1)
    hero.pos, foe.pos = next((p,q) for p in sorted(bprd.spaces) for q in sorted(bprd.spaces)
                            if bprd.distance(p,q)==2)
    for f in g.fighters.values():
        if not f.hero:
            g.defeat(f)
    attack = next(c for c in g.players[0].full_set if c.title == "Foul Purpose")
    elementary = next(c for c in g.players[1].full_set if c.title == "Elementary")
    for p,c in enumerate((attack,elementary)):
        g.players[p].hand=[c]
        g.players[p].deck=[x for x in g.players[p].full_set if x!=c]
    state = EngineState(g, observer=0)
    from random import Random
    state.determinize(0,Random(55))
    state.game.players[1].hand = [elementary]
    state.game.players[1].deck = g.players[1].deck[:]
    state.apply(("attack",hero.fid,foe.fid))
    assert state.defense_observation() == "Foul Purpose"
    results=[]
    resolve=adapter.resolve_combat
    def capture(*args,**kwargs):
        result=resolve(*args,**kwargs)
        results.append(result.atk_value)
        return result
    monkeypatch.setattr(adapter,"resolve_combat",capture)
    state.apply(("defend","Elementary"))
    assert results==[0]


def test_elementary_root_search_is_invariant_with_opaque_rival_cards(bprd):
    from sparring.search.controller import IsmctsMedusa
    from sparring.search.ismcts import SearchConfig

    g = Game.new(bprd, 37, controllers={}, bot_player=0, heroes=("bigfoot", "sherlock-holmes"))
    g.turn, g.actions_left = 0, 2
    hero, foe = g.hero(0), g.hero(1)
    hero.pos, foe.pos = 1, 2
    for f in g.fighters.values():
        if not f.hero:
            g.defeat(f)
    own = g.players[1]
    own.hand = [next(c for c in own.full_set if c.title == "Elementary"),
                next(c for c in own.full_set if c.title != "Elementary" and c.can_defend)]
    own.deck = [c for c in own.full_set if c not in own.hand]
    ai = IsmctsMedusa(1, SearchConfig(iterations=96,seed=8))
    before = g.rng.getstate()
    card = ai.choose_defense(g,hero,foe)
    report = ai.last_report
    changed = g.clone()
    changed.players[0].hand=[object() for _ in g.players[0].hand]
    changed.players[0].deck=[object() for _ in g.players[0].deck]
    changed.players[1].deck.reverse()
    assert ai.choose_defense(changed,changed.hero(0),changed.hero(1)) == card
    assert (ai.last_report.visits,ai.last_report.values) == (report.visits,report.values)
    assert ai.fallbacks == 0
    assert g.rng.getstate() == before
