"""Pressure lines must treat Implacable like any other legal attack while enraged."""
from random import Random

from sparring import enraged
from sparring.board import Board
from sparring.search.adapter import EngineState, EvalWeights, Knowledge
from sparring.search.plans import apply_line, best_blow, pressure_actions
from sparring.state import Game


def position(enraged_now):
    board=Board.load("bprd-hq")
    game=Game.new(board, 37, controllers={}, bot_player=0, heroes=("eredin","bigfoot"))
    game.turn, game.actions_left = 0, 2
    hero,rival=game.hero(0),game.hero(1)
    hero.pos,rival.pos=next((x,y) for x in sorted(board.spaces) for y in sorted(board.spaces)
                           if board.distance(x,y)==2)
    spaces=iter(s for s in sorted(board.spaces) if s not in (hero.pos,rival.pos) and board.distance(hero.pos,s)>=2)
    for f in game.fighters.values():
        if f.hero or not f.alive:
            continue
        if enraged_now and f.owner==0:
            game.defeat(f)
        else:
            f.pos=next(spaces)
    mine=game.players[0]
    card=next(c for c in mine.full_set if c.title=="Implacable")
    assert not card.can_attack
    mine.hand=[card]
    mine.deck=[c for c in mine.full_set if c!=card]
    assert enraged.is_enraged(game,0)==enraged_now
    return game


def test_planner_can_maneuver_into_range_with_eredins_legal_conditional_attack():
    g=position(True)
    root=EngineState(g,observer=0,knowledge=Knowledge.from_game(g,0),weights=EvalWeights())
    assert best_blow(root)[0] is None
    original_rng=g.rng.getstate()
    routes=pressure_actions(root,57,None)
    assert routes
    for route in routes:
        assert route[0]==("maneuver",None)
        state=root.clone()
        state.determinize(0,Random(57))
        apply_line(state,route)
        # Restrict the follow-up to what was already in hand, not the sampled draw.
        attack=best_blow(state,{"Implacable"})[0]
        assert attack and attack[1][-1]=="Implacable"

    different=root.clone()
    rival=different.game.players[1]
    rival.hand=[object() for _ in rival.hand]
    rival.deck=[object() for _ in rival.deck]
    different.game.players[0].deck.reverse()
    assert pressure_actions(different,57,None)==routes
    assert g.rng.getstate()==original_rng


def test_implacable_cannot_justify_an_approach_without_rage():
    g=position(False)
    root=EngineState(g,observer=0,knowledge=Knowledge.from_game(g,0),weights=EvalWeights())
    assert pressure_actions(root,57,None)==[]
