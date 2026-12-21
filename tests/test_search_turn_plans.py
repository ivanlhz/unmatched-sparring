"""Hard ISMCTS turn decisions reconstructed from the 18 November table journal."""
import random
from dataclasses import replace

from ai_positions import build, make_ai
from sparring.decision_log import describe_act
from sparring.guard import free_steps, reach_from, strike_spots
from sparring.search.adapter import EngineState
from sparring.search.plans import apply_line, best_blow, compare_plans, pressure_actions


def test_sinbad_can_engage_and_attack_in_one_turn():
    ai = make_ai("ismcts", new_eval=True)
    game = build("sinbad_liz_t17", ai)
    first = ai.plan(game)
    assert first.kind == "maneuver" and first.boost is None
    ai.execute(game, first)
    second = ai.plan(game)
    assert second.kind == "attack" and second.target == "liz"
    assert not ai.fallbacks


def test_pressure_compares_distinct_approaches_with_and_without_boost():
    ai = make_ai("ismcts", new_eval=True)
    game = build("sinbad_liz_t17", ai)
    root = EngineState(game, observer=0, knowledge=ai.knowledge(game), weights=ai.weights)
    routes = pressure_actions(root, ai.config.seed, deadline=None)
    assert len({route[1][1] for route in routes}) >= 2
    assert {route[0][1] is None for route in routes} == {False, True}
    for route in routes:
        trial = root.clone()
        trial.determinize(0, random.Random(1))
        apply_line(trial, route)
        assert best_blow(trial)[0]
    _, report = compare_plans(root, [("maneuver", None), ("place", game.hero(0).pos, "stay")], ai.config, deadline=None)
    assert list(report["pressure_lines"].values()) == routes
    assert all(name in report["gains"] for name in report["pressure_lines"])


def test_ciri_escapes_sinbads_six_space_reply():
    ai = make_ai("ismcts", new_eval=True)
    game = build("ciri_sinbad_t15_flee", ai)
    for _ in range(2):
        ai.execute(game, ai.plan(game))
    enemy = game.hero(1)
    spots = strike_spots(game.board, game.hero(0).pos, enemy.ranged, enemy.reach)
    reach = reach_from(game.board, enemy.pos, enemy.move + free_steps(game, enemy),
                       frozenset(game.occupied(1) - {enemy.pos}), frozenset(game.occupied(0)))
    assert enemy.pos not in spots and not reach.intersection(spots)
    assert not ai.fallbacks


def test_compared_plans_use_only_public_information_and_keep_live_state():
    ai = make_ai("ismcts", new_eval=True)
    game = build("sinbad_liz_t17", ai)
    before = game.rng.getstate()
    first = describe_act(ai.plan(game))
    scores = ai.last_report.plans
    assert scores and scores["samples"] == 16
    enemy = game.players[1]
    enemy.hand, enemy.deck = enemy.deck[:len(enemy.hand)], enemy.hand + enemy.deck[len(enemy.hand):]
    random.Random(123).shuffle(game.players[0].deck)
    assert describe_act(ai.plan(game)) == first
    assert ai.last_report.plans == scores
    assert game.rng.getstate() == before


def test_hellboy_compares_lobsters_attack_with_stalling_on_the_shorter_deck():
    ai = make_ai("ismcts", new_eval=True)
    game = build("hellboy_wyatt_t15", ai)
    assert (game.form(0), len(game.players[0].deck), game.hero(0).hp) == ("ANUNG UN RAMA", 7, 1)
    root = EngineState(game, observer=0, knowledge=ai.knowledge(game), weights=ai.weights)
    walk = [("maneuver", None), ("place", 23, "stay")]
    _, result = compare_plans(root, walk, ai.config, deadline=None)
    assert result["turns"] == 4 and result["samples"] == 16
    assert result["pressure_line"][0] == ("attack", "lobster", "wyatt")


# Root values of the live tree at 18/11 22:48:53 (decisions.jsonl, game 20261118-223509-dcd5, seq 22).
CIRI_T15_TREE = {("scheme", "Child of the Elder Blood", None, None): 0.4666, ("maneuver", None): 0.4507,
                 ("maneuver", "Channel the source"): 0.4303, ("attack", "ciri", "strange"): 0.425,
                 ("maneuver", "The lady of space and time"): 0.4191}


def test_plans_keep_the_scheme_in_the_live_ciri_regression():
    # The concrete rollout scores changed when search learned to play Dark
    # Pact. The regression is the harmful swap, not the historical scores.
    scheme = [("scheme", "Child of the Elder Blood", None, None)]
    ai = make_ai("ismcts", new_eval=True)
    game = build("ciri_strange_t15_hit_and_withdraw", ai)
    root = EngineState(game, observer=0, knowledge=ai.knowledge(game), weights=ai.weights)
    line, result = compare_plans(root, scheme, ai.config, deadline=None, tree_values=CIRI_T15_TREE)
    assert result["samples"] == 16
    assert result["pressure_line"][0] == ("attack", "ciri", "strange")
    assert result["gains"]["hit_and_withdraw"]["tree_preference"] == 0.0416
    assert (result["selected"], line) == ("tree", scheme)


def test_plans_keep_the_action_the_tree_clearly_preferred(monkeypatch):
    scheme = [("scheme", "Child of the Elder Blood", None, None)]
    ai = make_ai("ismcts", new_eval=True)
    game = build("ciri_strange_t15_hit_and_withdraw", ai)
    root = EngineState(game, observer=0, knowledge=ai.knowledge(game), weights=ai.weights)

    def fixed_outcome(sample, line, rng, turns, withdraw=False, staging=False):
        if line[0] == scheme[0]:
            return 0.365
        return 0.405 if withdraw else 0.30

    # Isolate the comparator's margin from changes to the game simulator:
    # this positive, low-variance gain is smaller than the tree preference.
    monkeypatch.setattr("sparring.search.plans.continuation", fixed_outcome)
    loose, accepted = compare_plans(root, scheme, ai.config, deadline=None)
    kept, rejected = compare_plans(root, scheme, ai.config, deadline=None, tree_values=CIRI_T15_TREE)
    assert accepted["selected"] == "hit_and_withdraw"
    assert loose[0] == ("attack", "ciri", "strange")
    assert (rejected["selected"], kept) == ("tree", scheme)
    assert accepted["samples"] == rejected["samples"] == 16


def test_tree_preference_is_zero_when_the_tree_did_not_weigh_the_plans_first_action():
    from sparring.search.plans import tree_preference
    scheme = [("scheme", "Child of the Elder Blood", None, None)]
    assert tree_preference(CIRI_T15_TREE, scheme, [("attack", "ciri", "strange"), ("attack_card", "ciri", "Blink")]) == 0.4666 - 0.425
    assert tree_preference(CIRI_T15_TREE, scheme, [("attack", "ihuarraquax", "strange")]) == 0.0
    assert tree_preference(None, scheme, [("attack", "ciri", "strange")]) == 0.0
    assert tree_preference(CIRI_T15_TREE, [("attack", "ciri", "strange")], scheme) == 0.0


def _next_turn_position(name, enabled):
    ai = make_ai("ismcts", new_eval=True)
    game = build(name, ai)
    game.actions_left = 1  # neither fighter can attack now; approach cannot pay for an attack this turn
    root = EngineState(game, observer=0, knowledge=ai.knowledge(game),
                       weights=replace(ai.weights, next_turn_pressure=enabled))
    tree = [("maneuver", None), ("place", game.hero(0).pos, "stay")]
    assert pressure_actions(root, ai.config.seed, None) == []
    return ai, game, root, tree


def test_next_turn_pressure_is_opt_in_and_can_choose_to_close():
    name = "raptors_hellboy_t2_pure_movement"
    ai, _, root, tree = _next_turn_position(name, enabled=0)
    assert compare_plans(root, tree, ai.config, None) == (tree, None)

    ai, game, root, tree = _next_turn_position(name, enabled=1)
    line, report = compare_plans(root, tree, ai.config, None)
    assert report["selected"] == "stage"
    assert line == list(report["staging_lines"]["stage"])
    assert line[0] == ("maneuver", None)
    assert line[1][1] != game.hero(0).pos


def test_next_turn_pressure_can_keep_the_tree_and_never_uses_hidden_cards():
    ai, game, root, tree = _next_turn_position("sinbad_liz_t17", enabled=1)
    live_rng = game.rng.getstate()
    line, report = compare_plans(root, tree, ai.config, None)
    assert report["selected"] == "tree" and line == tree
    assert set(report["staging_lines"]) == {"stage", "cover"}

    enemy = game.players[1]
    enemy.hand, enemy.deck = enemy.deck[:len(enemy.hand)], enemy.hand + enemy.deck[len(enemy.hand):]
    random.Random(123).shuffle(game.players[0].deck)
    rebuilt = EngineState(game, observer=0, knowledge=ai.knowledge(game), weights=root.weights)
    assert compare_plans(rebuilt, tree, ai.config, None) == (line, report)
    assert game.rng.getstate() == live_rng
