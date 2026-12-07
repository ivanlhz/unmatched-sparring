from sparring.board import Board
from sparring.search.controller import IsmctsMedusa
from sparring.search.ismcts import SearchConfig
from sparring.state import Game


def test_preview_of_unblockable_public_attack_leaves_real_rng_untouched():
    board = Board.load("bprd-hq")
    g = Game.new(board, 17, controllers={}, bot_player=0, heroes=("abe-sapien", "doctor-strange"))
    g.turn, g.actions_left = 1, 1
    g.fx.set_counter(0, "intuition", 1)
    player = g.players[1]
    card = next(c for c in player.full_set if c.title == "The Winds of Watoomb")
    player.hand = [card]
    player.deck = [c for c in player.full_set if c != card]
    player = g.players[0]
    player.hand = []
    player.deck = list(player.full_set)
    victim, attacker = g.hero(0), g.hero(1)
    victim.pos, attacker.pos = next((x, y) for x in sorted(board.spaces) for y in sorted(board.adj[x]))
    before = g.rng.getstate()
    decks = [tuple(p.deck) for p in g.players]
    ctrl = IsmctsMedusa(0, config=SearchConfig(iterations=12))
    assert ctrl.choose_defense(g, attacker, victim, attack_card=card) is None
    assert ctrl.fallbacks == 0
    assert ctrl.last_report.move == ("defend", None)
    assert ctrl.last_report.iterations == 0
    assert ctrl.last_report.visits == {("defend", None): 0}
    assert ctrl.last_report.values == {}
    assert g.rng.getstate() == before
    assert [tuple(p.deck) for p in g.players] == decks
