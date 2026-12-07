from random import Random

from sparring.search.adapter import EngineState, EvalWeights, RESOLUTION
from sparring.search.controller import IsmctsMedusa
from sparring.search.ismcts import SearchConfig
from sparring.board import Board
from sparring.state import Game


class Opaque:
    def __getattribute__(self, _): raise AssertionError("private card read")
    def __eq__(self, other): raise AssertionError("private card comparison")


def test_no_hidden_card_preview_before_sampling():
    g = Game.new(Board.load("bprd-hq"), 56, controllers={}, bot_player=0, heroes=("sherlock-holmes","achilles"))
    g.turn, g.actions_left = 0, 2
    mine = g.players[0]
    own = next(c for c in mine.full_set if c.title == "Eliminate the Impossible")
    mine.hand[:] = [own]
    mine.deck[:] = [c for c in mine.full_set if c != own]
    search = IsmctsMedusa(0,SearchConfig(iterations=96,seed=421),EvalWeights(**RESOLUTION))
    signatures = []
    for opaque in (True, False):
        sample = g.clone()
        if opaque:
            sample.players[1].hand = [Opaque() for _ in sample.players[1].hand]
            sample.players[1].deck = [Opaque() for _ in sample.players[1].deck]
        root = EngineState(sample, observer=0, knowledge=search.knowledge(sample), weights=search.weights)
        legal = root.legal_moves()
        assert any(m[0]=="scheme" for m in legal)
        rollout = root.clone()
        rollout.determinize(0,Random(1117))
        signatures.append((legal,rollout.legal_moves(),search.plan(sample).kind,search.last_report.values))
        assert sample.players[0].hand == [own]
    assert signatures[0] == signatures[1]
    assert search.fallbacks == 0


def test_confirm_suspicion_remains_available_regardless_of_hidden_answer():
    g = Game.new(Board.load("hanging-gardens"), 520, controllers={}, bot_player=0, heroes=("sherlock-holmes","luke-cage"))
    g.turn, g.actions_left = 0, 2
    mine = g.players[0]
    confirm = next(c for c in mine.full_set if c.title=="Confirm Suspicion")
    mine.hand[:] = [confirm]
    mine.deck[:] = [c for c in mine.full_set if c != confirm]
    rival = g.players[1]
    observed=[]
    weights = EvalWeights(**RESOLUTION)
    for value in (1, 2, 3, 4, 5, 6):
        card = next((c for c in rival.full_set if c.value == value),None)
        if card is None:
            continue
        rival.hand[:] = [card]
        rival.deck[:] = [c for c in rival.full_set if c != card]
        root = EngineState(g, observer=0, weights=weights)
        observed.append(root.legal_moves())
    assert len(observed)>=4
    assert all(legal == observed[0] for legal in observed)
    assert ("scheme","Confirm Suspicion",None,None) in observed[0]
