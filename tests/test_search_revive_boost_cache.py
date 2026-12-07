"""Public revivers change the price of an exclusive BOOST card."""
import pytest

from sparring.ai_medusa import can_return, revivers
from sparring.board import Board
from sparring.search.adapter import EngineState, _moves_cache
from sparring.state import Game


@pytest.mark.parametrize("slug,hand,offered", (
    ("yennenga", ("Rain of Arrows", "Rain of Arrows", "Pin the Prey"), "Pin the Prey"),
    ("baba-yaga", ("The Time For Deals Is Done", "Iron Teeth", "Death's Release"), "Death's Release"),
    ("medusa", ("Second Shot", "Second Shot", "The Hounds of Mighty Zeus"), "The Hounds of Mighty Zeus"),
))
@pytest.mark.parametrize("spent_first", (True, False))
def test_public_reviver_changes_the_cached_boost_menu(slug, hand, offered, spent_first):
    game = Game.new(Board.load("bprd-hq"), 1, controllers={}, bot_player=0, heroes=(slug, "bigfoot"))
    game.turn, game.actions_left = 0, 2
    for f in game.own(0):
        if not f.hero:
            game.defeat(f)
    sidekick = next(f for f in game.own(0, alive_only=False) if not f.hero)
    mine = game.players[0]
    stock = list(mine.full_set)
    mine.hand = []
    for title in hand:
        card = next(c for c in stock if c.title == title)
        mine.hand.append(card)
        stock.remove(card)
    heals = [c for c,*_ in revivers(game, 0)]
    spares = [c for c in stock if c not in heals][:len(heals)]
    mine.discard, mine.deck = spares, [c for c in stock if c not in spares]
    assert can_return(game, 0, sidekick)
    ready = EngineState(game, 0)
    mine.discard, mine.deck = heals, [c for c in stock if c not in heals]
    assert not can_return(game, 0, sidekick)
    spent = EngineState(game, 0)
    boost = ("maneuver", offered)
    assert boost not in ready._generate_moves()
    assert boost in spent._generate_moves()
    assert len(ready.game.players[0].deck) == len(spent.game.players[0].deck)
    concealed = ready.clone()
    for player in concealed.game.players:
        player.deck = [object() for _ in player.deck]
    rival = concealed.game.players[1]
    rival.hand = [object() for _ in rival.hand]
    assert concealed._signature() == ready._signature()
    assert boost not in concealed._generate_moves()
    _moves_cache.clear()
    try:
        cases = [(spent, True), (ready, False)] if spent_first else [(ready, False), (spent, True)]
        for node, expected in cases:
            assert (boost in node.legal_moves()) == expected
    finally:
        _moves_cache.clear()
