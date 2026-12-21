"""Simulated defense shares statistics only when the defender sees the same attack."""
from random import Random

from sparring.board import Board
from sparring.search.adapter import EngineState
from sparring.search.ismcts import ISMCTS, SearchConfig
from sparring.state import Game


def position(titles):
    game = Game.new(Board.load("bprd-hq"), 21, controllers={}, bot_player=0,
                    heroes=("tomoe-gozen", "bigfoot"))
    game.turn, game.actions_left = 0, 2
    hero, rival = game.hero(0), game.hero(1)
    hero.pos, rival.pos = 1, 2
    assert game.board.distance(hero.pos, rival.pos) == 1
    for f in game.fighters.values():
        if not f.hero:
            game.defeat(f)
    own, foe = game.players
    own.hand = [next(c for c in own.full_set if c.title == t) for t in titles]
    own.deck = [c for c in own.full_set if c not in own.hand]
    foe.hand = [c for c in foe.full_set if c.can_defend][:4]
    foe.deck = [c for c in foe.full_set if c not in foe.hand]
    return game


def attack_titles():
    game = position(["Witness My Last Battle"])
    return list(dict.fromkeys(c.title for c in game.players[0].full_set
                              if c.can_attack and c.title != "Witness My Last Battle"))[:2]


def test_simulated_attack_splits_face_up_from_face_down_before_defending():
    attack = "Witness My Last Battle"
    for hidden in attack_titles():
        game = position([attack, hidden])
        root = EngineState(game, observer=0)
        rng = game.rng.getstate()
        assert root.defense_observation() is None
        for title, visible in ((attack, attack), (hidden, None)):
            state = root.clone()
            state.determinize(0, Random(5))
            state.game.players[1].hand = game.players[1].hand[:]
            state.apply(("attack", game.hero(0).fid, game.hero(1).fid))
            state.apply(("attack_card", game.hero(0).fid, title))
            assert state.pending[2].title == title
            assert state.defense_observation() == visible
            assert state.clone().defense_observation() == visible
            state.apply(("defend", None))
            assert state.defense_observation() is None
        assert rng == game.rng.getstate()


def test_singleton_face_up_attack_keeps_public_context():
    game = position(["Witness My Last Battle"])
    root = EngineState(game, observer=0)
    root.determinize(0, Random(7))
    root.game.players[1].hand = game.players[1].hand[:]
    root.apply(("attack", game.hero(0).fid, game.hero(1).fid))
    assert root.phase == "action"
    assert root.defense_observation() == "Witness My Last Battle"


def test_public_context_is_used_inside_during_search():
    game = position(["Witness My Last Battle", *attack_titles()])
    root = EngineState(game, observer=0)
    engine = ISMCTS(SearchConfig(iterations=350, seed=7))
    _, before = engine.search(root, 0)
    facedown_edge = ("attack_card", game.hero(0).fid, None)
    root_attack = ("attack", game.hero(0).fid, game.hero(1).fid)
    defender_node = engine.trees[1].edges[root_attack].node.edges[facedown_edge].node
    assert defender_node.edges  # the two hidden card titles share this node
    assert set(defender_node.observations) == {"Witness My Last Battle"}
    assert defender_node.observations["Witness My Last Battle"].edges
    assert before.iterations == 350

    other = game.clone()
    foe = other.players[1]
    foe.hand = [object() for _ in foe.hand]
    foe.deck = [object() for _ in foe.deck]
    other.players[0].deck.reverse()
    rng = other.rng.getstate()
    _, after = ISMCTS(SearchConfig(iterations=350, seed=7)).search(EngineState(other, observer=0), 0)
    assert (before.move, before.visits, before.values) == (after.move, after.visits, after.values)
    assert other.rng.getstate() == rng


def test_abe_public_reveal_is_stamped_before_spending_the_token():
    game = Game.new(Board.load("bprd-hq"), 21, controllers={}, bot_player=0,
                    heroes=("bigfoot", "abe-sapien"))
    game.turn, game.actions_left = 0, 2
    hero, abe = game.hero(0), game.hero(1)
    hero.pos, abe.pos = 1, 2
    for f in game.fighters.values():
        if not f.hero:
            game.defeat(f)
    own, foe = game.players
    card = next(c for c in own.full_set if c.can_attack and c.usable_by(hero.name))
    own.hand = [card]
    own.deck = [c for c in own.full_set if c != card]
    foe.hand = [c for c in foe.full_set if c.can_defend][:4]
    foe.deck = [c for c in foe.full_set if c not in foe.hand]
    for token in (0, 1):
        game.fx.set_counter(1, "intuition", token)
        root = EngineState(game, observer=0)
        root.determinize(0, Random(5))
        root.game.players[1].hand = game.players[1].hand[:]
        root.apply(("attack", hero.fid, abe.fid))
        assert root.game.fx.counter_value(1, "intuition") == 0
        assert root.pending[2] == card
        assert root.defense_observation() == (card.title if token else None)
        assert game.fx.counter_value(1, "intuition") == token


def test_a_determinized_live_face_down_defense_stays_face_down():
    game = position(["Witness My Last Battle", *attack_titles()])
    pending = (game.hero(0).fid, game.hero(1).fid, None)
    root = EngineState(game, observer=1, pending=pending)
    for seed in range(10):
        state = root.clone()
        state.determinize(1, Random(seed))
        assert state.pending[2] is not None
        assert state.defense_observation() is None
