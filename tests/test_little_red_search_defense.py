import pytest

from sparring import ai_double
from sparring.ai_medusa import MedusaAI
from sparring.board import Board
from sparring.search.adapter import EngineState, _moves_cache
from sparring.search.controller import IsmctsMedusa
from sparring.search.ismcts import SearchConfig
from sparring.state import Game


EARS = "What Big Ears You Have"
AXE = "The Wolf's Skin"
WOLF = "Never Leave the Path"


def setup():
    board = Board.load("bprd-hq")
    game = Game.new(board, 4, controllers={}, bot_player=0, heroes=("little-red-riding-hood", "bigfoot"))
    game.turn, game.actions_left = 1, 1
    red, foe = game.hero(0), game.hero(1)
    red.pos, foe.pos = next((x, y) for x in sorted(board.spaces) for y in sorted(board.adj[x]))
    red.hp = 3
    for p, title in ((0, EARS), (1, "Larger Than Life")):
        st = game.players[p]
        st.hand = [next(c for c in st.full_set if c.title == title)]
        st.deck = [c for c in st.full_set if c not in st.hand]
    return game, red, foe


def set_pile(game, title):
    st = game.players[0]
    card = next(c for c in st.full_set if c.title == title)
    st.discard = [card]
    st.deck = [c for c in st.full_set if c not in st.hand + st.discard]


@pytest.mark.parametrize("axe_first", (True, False))
def test_little_red_defense_cache_accounts_for_the_public_basket(axe_first):
    game, red, foe = setup()
    set_pile(game, AXE)
    aye = EngineState(game.clone(), observer=0, pending=(foe.fid, red.fid, None))
    set_pile(game, WOLF)
    nay = EngineState(game.clone(), observer=0, pending=(foe.fid, red.fid, None))
    states = ((aye, True), (nay, False))
    _moves_cache.clear()
    try:
        for st, legal in states if axe_first else reversed(states):
            assert (("defend", EARS) in st.legal_moves()) == legal
    finally:
        _moves_cache.clear()


@pytest.mark.parametrize("use_hard", (True, False))
def test_bot_uses_a_legal_four_defense_to_survive(use_hard):
    game, red, foe = setup()
    set_pile(game, AXE)
    ctrl = IsmctsMedusa(0, config=SearchConfig(iterations=96, seed=4)) if use_hard else MedusaAI(0)
    attack = game.players[1].hand[0]
    defense = ctrl.choose_defense(game, foe, red, attack_card=attack)
    assert defense is not None and defense.title == EARS
    game.check_defense_card(red, defense)
    game.attack(foe, red, attack, defense)
    assert red.hp == 1


def test_second_defense_picker_uses_the_basket():
    game, red, foe = setup()
    set_pile(game, AXE)
    answer = ai_double.greedy_defense(game, game.players[0].hand, foe, red, 5, lambda c: c.value)
    assert answer is not None and answer.title == EARS
    set_pile(game, WOLF)
    assert ai_double.greedy_defense(game, game.players[0].hand, foe, red, 5, lambda c: c.value) is None
