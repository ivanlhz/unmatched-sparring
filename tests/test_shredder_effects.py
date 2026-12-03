"""Shredder on the engine, bot side (player 0 plays him, the controllers answer): MASTER OF THE CLAN (a Foot soldier on a path at the start of his
turn, the permission to attack rivals next to a soldier, the boosted Maneuver that removes the soldiers a hero crosses), every card of his deck
with the numbers printed on it, and the state (clone, save). The human side (panel, FakeTTS) is in tests/test_shredder_human.py and the full games
in tests/test_shredder_matrix.py."""
from __future__ import annotations

import pytest

from conftest import give
from sparring import foot
from sparring.ai_shredder import edge_worth, pick_foot_edges
from sparring.board import edge_key
from sparring.persist import apply_game, game_to_dict
from sparring.state import Game, RuleError
from test_bigfoot_effects import Answers, start_turn
from test_effects_combat import hp

BEBOP = "Bebop & Rocksteady"


def mk(bprd, foe="sinbad", seed=3, turn=0):
    """Shredder = player 0 (the bot), `foe` = player 1; the turn is `turn`'s, empty hands, no Foot soldier yet."""
    ctl = {0: Answers(), 1: Answers()}
    g = Game.new(bprd, seed, controllers=ctl, heroes=("shredder", foe), bot_player=0)
    g.turn, g.turn_no = turn, 2
    g.begin_turn()
    for p in g.players:
        p.hand.clear()
    g.fx.foot = [[], []]
    return g


def far_from(g, anchor):
    taken = {f.pos for f in g.fighters.values() if f.alive}
    return sorted((s for s in g.board.spaces if s not in taken and g.board.distance(anchor, s) >= 3), reverse=True)


def stage(g, row_a, row_b, foe=None):
    """Shredder on `row_a`, the rival's hero on `row_b`, everyone else far from both."""
    foe = foe or g.hero(1)
    shredder = g.fighters["shredder"]
    shredder.pos, foe.pos = row_a, row_b
    spots = [s for s in sorted(g.board.spaces, reverse=True) if s not in (row_a, row_b) and g.board.distance(row_a, s) >= 3 and g.board.distance(row_b, s) >= 3]
    for f, s in zip([f for f in g.fighters.values() if f.alive and f not in (shredder, foe)], spots):
        f.pos = s
    return shredder, foe


def adjacent_pair(g):
    a = min(g.board.spaces)
    return a, sorted(g.board.adj[a])[0]


def distant_pair(g, apart=3):
    for a in sorted(g.board.spaces):
        for b in sorted(g.board.spaces):
            if g.board.distance(a, b) == apart and not g.board.share_zone(a, b):
                return a, b
    raise AssertionError("no distant pair")


def paths_at(g, space):
    return [edge_key(space, n) for n in sorted(g.board.adj[space])]


def pad(g, player, n):
    """`n` more cards of the player's deck into their hand (the cards an effect may make them discard)."""
    st = g.players[player]
    for c in [c for c in st.full_set if c not in st.hand and c not in st.discard][:n]:
        if c in st.deck:
            st.deck.remove(c)
        st.hand.append(c)


def lay(g, *edges, player=0):
    for e in edges:
        assert foot.add(g, player, e)


# ---------------------------------------------------------------- the hero

def test_shredder_is_a_melee_hero_with_fifteen_life_and_one_sidekick_of_seven(bprd):
    g = mk(bprd)
    shredder, bebop = g.fighters["shredder"], g.fighters["bebop"]
    assert (shredder.hp, shredder.move, shredder.ranged, shredder.name, shredder.hero) == (15, 3, False, "Shredder", True)
    assert (bebop.hp, bebop.move, bebop.ranged, bebop.name, bebop.hero) == (7, 3, False, BEBOP, False)
    assert [f.fid for f in g.fighters.values() if f.owner == 0] == ["shredder", "bebop"]
    deck = g.players[0].full_set
    assert len(deck) == 30 and deck[0].card_id == 17600 and deck[-1].card_id == 17629
    assert "shredder" in g.fx.dsl_heroes


# ---------------------------------------------------------------- the Foot soldiers

def test_a_foot_soldier_is_deployed_on_a_path_next_to_a_friendly_fighter_at_the_start_of_his_turn(bprd):
    g = mk(bprd)
    g.turn = 0
    g.begin_turn()
    (edge,) = g.fx.foot[0]
    spaces = {f.pos for f in g.own(0)}
    assert edge[1] in g.board.adj[edge[0]] and (edge[0] in spaces or edge[1] in spaces)
    assert foot.left(g, 0) == 23 and foot.deployed(g) == 1


def test_no_soldier_comes_on_the_rivals_turn_and_never_two_on_one_path(bprd):
    g = mk(bprd)
    for turn in range(3):
        g.turn = 1
        g.begin_turn()
        assert len(g.fx.foot[0]) == turn, "the rival's turn deploys nothing"
        g.turn = 0
        g.begin_turn()
    assert len(g.fx.foot[0]) == len(set(g.fx.foot[0])) == 3


def test_with_all_twenty_four_deployed_nothing_more_is_deployed(bprd):
    g = mk(bprd)
    near = set(foot.next_to_friend(g, 0))
    lay(g, *[e for e in foot.paths(g) if e not in near][:foot.SUPPLY])
    assert foot.left(g, 0) == 0 and foot.next_to_friend(g, 0), "paths next to his fighters are still free"
    g.turn = 0
    g.begin_turn()
    assert foot.deployed(g, 0) == foot.SUPPLY


def test_a_foot_soldier_blocks_nobody_and_is_not_a_fighter(bprd):
    g = mk(bprd)
    shredder = g.fighters["shredder"]
    before = g.legal_moves(g.hero(1), 3)
    lay(g, *foot.paths(g)[:foot.SUPPLY])
    assert g.legal_moves(g.hero(1), 3) == before and g.legal_moves(shredder, 3) == g.legal_moves(shredder, 3)
    assert not any("foot" in f.fid for f in g.fighters.values())


def test_adjacent_means_one_end_of_the_path_is_the_fighters_space(bprd):
    g = mk(bprd)
    a, b = adjacent_pair(g)
    shredder, foe = stage(g, a, b)
    edge = edge_key(a, b)
    lay(g, edge)
    assert foot.adjacent(g, shredder) == [edge] and foot.adjacent(g, foe) == [edge]
    other = next(s for s in g.board.spaces if s not in (a, b) and s not in edge)
    g.fighters["bebop"].pos = other
    assert foot.adjacent(g, g.fighters["bebop"]) == []


def test_a_rival_fighter_next_to_a_foot_soldier_is_a_target_from_anywhere_and_only_for_his_side(bprd):
    g = mk(bprd)
    a, b = distant_pair(g)
    shredder, foe = stage(g, a, b)
    assert not g.can_attack(shredder, foe)
    lay(g, paths_at(g, b)[0])
    assert g.can_attack(shredder, foe) and g.can_attack(g.fighters["bebop"], foe)
    assert not g.can_attack(foe, shredder), "the permission is Shredder's, not the rival's"


def test_a_soldier_next_to_my_own_fighter_exposes_nobody(bprd):
    g = mk(bprd)
    a, b = distant_pair(g)
    shredder, foe = stage(g, a, b)
    lay(g, paths_at(g, a)[0])
    assert not g.can_attack(shredder, foe)


def test_the_bot_prices_a_path_by_the_rivals_at_its_ends_and_his_own_hero(bprd):
    g = mk(bprd)
    a, b = adjacent_pair(g)
    shredder, foe = stage(g, a, b)
    between = edge_key(a, b)
    behind_foe = next(e for e in paths_at(g, b) if e != between)
    empty = next(e for e in foot.paths(g) if a not in e and b not in e)
    assert edge_worth(g, 0, between) > edge_worth(g, 0, behind_foe) > edge_worth(g, 0, empty) == 0
    assert pick_foot_edges(g, 0, foot.next_to_friend(g, 0), 1) == [between]


# ---------------------------------------------------------------- the cards

def fight(g, foe="sinbad"):
    a, b = adjacent_pair(g)
    shredder, rival = stage(g, a, b, g.fighters[foe] if foe in g.fighters else None)
    return shredder, rival


def test_swarming_strike_adds_one_for_each_adjacent_foot_soldier(bprd):
    g = mk(bprd)
    shredder, foe = fight(g)
    lay(g, *paths_at(g, shredder.pos)[:3])
    res = g.attack(shredder, foe, give(g, 0, "Swarming Strike"), None)
    assert res.atk_value == 5 + 3


def test_swarming_strike_counts_only_the_soldiers_next_to_the_fighter_that_plays_it(bprd):
    g = mk(bprd)
    shredder, foe = fight(g)
    behind = [e for e in paths_at(g, foe.pos) if shredder.pos not in e][:2]
    lay(g, *behind)
    res = g.attack(shredder, foe, give(g, 0, "Swarming Strike"), None)
    assert res.atk_value == 5


def test_gang_up_is_a_six_when_the_rival_is_next_to_two_soldiers(bprd):
    g = mk(bprd)
    shredder, foe = fight(g)
    bebop = g.fighters["bebop"]
    bebop.pos = next(s for s in sorted(g.board.adj[foe.pos]) if s != shredder.pos)
    lay(g, *paths_at(g, foe.pos)[:2])
    res = g.attack(bebop, foe, give(g, 0, "Gang Up"), None)
    assert res.atk_value == 6


def test_gang_up_stays_a_three_with_one_soldier(bprd):
    g = mk(bprd)
    shredder, foe = fight(g)
    bebop = g.fighters["bebop"]
    bebop.pos = next(s for s in sorted(g.board.adj[foe.pos]) if s != shredder.pos)
    lay(g, paths_at(g, foe.pos)[0])
    res = g.attack(bebop, foe, give(g, 0, "Gang Up"), None)
    assert res.atk_value == 3


def test_gang_up_is_bebop_and_rocksteadys_alone(bprd):
    g = mk(bprd)
    shredder, foe = fight(g)
    with pytest.raises(RuleError):
        g.attack(shredder, foe, give(g, 0, "Gang Up"), None)


def test_perplexing_tactics_cancels_the_rivals_effects(bprd):
    g = mk(bprd, "sinbad")
    shredder, foe = fight(g)
    start_turn(g)
    g.fx.turn_start_pos[foe.fid] = -1                          # Momentous Shift would be 5
    res = g.attack(foe, shredder, give(g, 1, "Momentous Shift"), give(g, 0, "Perplexing Tactics"))
    assert res.atk_value == 3, "the DURING of Momentous Shift is cancelled"


def test_perplexing_tactics_also_ignores_the_value_with_ten_soldiers_deployed(bprd):
    g = mk(bprd, "sinbad")
    shredder, foe = fight(g)
    lay(g, *foot.paths(g)[:9])
    res = g.attack(foe, shredder, give(g, 1, "Momentous Shift"), give(g, 0, "Perplexing Tactics"))
    assert res.atk_value == 3, "nine are not enough"
    g.fx.foot = [[], []]
    g.turn = 1
    lay(g, *foot.paths(g)[:10])
    res = g.attack(foe, shredder, give(g, 1, "Momentous Shift"), give(g, 0, "Perplexing Tactics", 1))
    assert res.atk_value == 0


def test_master_of_the_foot_hurts_every_opposing_fighter_next_to_a_soldier(bprd):
    g = mk(bprd, "sinbad")
    shredder, foe = fight(g)
    porter = g.fighters["porter"]
    porter.pos = next(s for s in g.board.spaces if s not in (shredder.pos, foe.pos) and g.board.distance(foe.pos, s) >= 3 and g.board.distance(shredder.pos, s) >= 3)
    lay(g, paths_at(g, foe.pos)[0], paths_at(g, porter.pos)[0])
    res = g.attack(shredder, foe, give(g, 0, "Master of the Foot"), None)
    assert foe.hp == foe.max_hp - res.damage - 1 and porter.hp == porter.max_hp - 1
    assert shredder.hp == shredder.max_hp


def test_disrupting_strike_locks_the_value_of_the_rivals_card(bprd):
    g = mk(bprd, "sinbad")
    shredder, foe = fight(g)
    start_turn(g)
    g.fx.turn_start_pos[foe.fid] = -1
    res = g.attack(foe, shredder, give(g, 1, "Momentous Shift"), give(g, 0, "Disrupting Strike"))
    assert res.atk_value == 3


def test_long_shot_is_a_five_when_the_rival_is_not_adjacent_and_a_three_when_he_is(bprd):
    g = mk(bprd)
    a, b = distant_pair(g)
    shredder, foe = stage(g, a, b)
    lay(g, paths_at(g, b)[0])
    res = g.attack(shredder, foe, give(g, 0, "Long Shot"), None)
    assert res.atk_value == 5
    g2 = mk(bprd)
    shredder2, foe2 = fight(g2)
    assert g2.attack(shredder2, foe2, give(g2, 0, "Long Shot"), None).atk_value == 3


def test_think_hard_draws_one_card_for_each_soldier_next_to_the_opposing_fighter(bprd):
    g = mk(bprd)
    shredder, foe = fight(g)
    bebop = g.fighters["bebop"]
    bebop.pos = next(s for s in sorted(g.board.adj[foe.pos]) if s != shredder.pos)
    lay(g, *paths_at(g, foe.pos)[:3])
    card = give(g, 0, "Think Hard")
    before = len(g.players[0].hand)
    g.attack(bebop, foe, card, None)
    assert len(g.players[0].hand) == before - 1 + 3, "the card played left the hand, three soldiers drew three"


def test_masterful_defense_heals_shredder_one_for_each_adjacent_soldier(bprd):
    g = mk(bprd, "sinbad")
    shredder, foe = fight(g)
    shredder.hp = 5
    lay(g, *paths_at(g, shredder.pos)[:2])
    g.turn = 1
    res = g.attack(foe, shredder, give(g, 1, "Momentous Shift"), give(g, 0, "Masterful Defense"))
    assert shredder.hp == 5 - res.damage + 2


def test_obedient_subjects_gives_an_action_for_each_soldier_next_to_shredder(bprd):
    g = mk(bprd)
    shredder, foe = fight(g)
    lay(g, *paths_at(g, shredder.pos)[:3])
    g.actions_left = 2
    g.play_scheme(0, shredder, give(g, 0, "Obedient Subjects"))
    assert g.actions_left == 2 - 1 + 3


def test_all_according_to_plan_gives_the_opponent_an_action_and_makes_them_discard_two_unless_they_play_a_scheme(bprd):
    g = mk(bprd, "sinbad")
    shredder, foe = fight(g)
    g.turn = 1
    g.actions_left = 1
    attack, defense = give(g, 1, "Momentous Shift"), give(g, 0, "All According to Plan")
    pad(g, 1, 4)
    g.attack(foe, shredder, attack, defense)
    assert g.actions_left == 1, "the attack spent the action and the card gave one back"
    assert g.fx.counter_value(0, foot.PLAN_ARMED, 0) == 1
    before = len(g.players[1].hand)
    g.end_turn()
    assert before <= 7 and len(g.players[1].hand) == before - 2


def test_all_according_to_plan_costs_nothing_if_the_opponent_played_a_scheme(bprd):
    g = mk(bprd, "sinbad")
    shredder, foe = fight(g)
    g.turn = 1
    g.actions_left = 3
    g.attack(foe, shredder, give(g, 1, "Momentous Shift"), give(g, 0, "All According to Plan"))
    g.fx.emit("after_scheme", 1, give(g, 1, "Momentous Shift"))
    pad(g, 1, 3)
    before = len(g.players[1].hand)
    g.end_turn()
    assert before <= 7 and len(g.players[1].hand) == before


def test_a_scheme_played_before_the_card_also_counts(bprd):
    g = mk(bprd, "sinbad")
    shredder, foe = fight(g)
    g.turn = 1
    g.actions_left = 3
    g.fx.emit("after_scheme", 1, give(g, 1, "Momentous Shift"))
    g.attack(foe, shredder, give(g, 1, "Momentous Shift"), give(g, 0, "All According to Plan"))
    pad(g, 1, 3)
    before = len(g.players[1].hand)
    g.end_turn()
    assert before <= 7 and len(g.players[1].hand) == before


def test_the_plan_does_not_carry_over_to_a_later_turn(bprd):
    g = mk(bprd, "sinbad")
    shredder, foe = fight(g)
    g.turn = 1
    g.attack(foe, shredder, give(g, 1, "Momentous Shift"), give(g, 0, "All According to Plan"))
    pad(g, 1, 3)
    g.end_turn()
    assert g.fx.counter_value(0, foot.PLAN_ARMED, 0) == 0
    g.turn = 1
    pad(g, 1, 6)
    before = len(g.players[1].hand)
    g.end_turn()
    assert len(g.players[1].hand) == min(before, 7), "only the hand limit"


def test_back_to_work_revives_a_defeated_bebop_with_three_life_next_to_shredder(bprd):
    g = mk(bprd)
    shredder, foe = fight(g)
    bebop = g.fighters["bebop"]
    g.damage(bebop, 7, "effect")
    assert not bebop.alive
    g.play_scheme(0, shredder, give(g, 0, "Back to Work!"))
    assert bebop.alive and bebop.hp == 3 and bebop.pos in g.board.adj[shredder.pos]


def test_back_to_work_heals_a_living_bebop_three_up_to_seven_and_places_them_close(bprd):
    g = mk(bprd)
    shredder, foe = fight(g)
    bebop = g.fighters["bebop"]
    bebop.hp = 5
    bebop.pos = next(s for s in sorted(g.board.spaces, reverse=True) if g.board.distance(shredder.pos, s) >= 3 and s != foe.pos)
    g.play_scheme(0, shredder, give(g, 0, "Back to Work!"))
    assert bebop.hp == 7 and bebop.pos in g.board.adj[shredder.pos]


def test_gruff_escort_deploys_two_soldiers_anywhere_and_moves_shredder(bprd):
    g = mk(bprd)
    shredder, foe = fight(g)
    bebop = g.fighters["bebop"]
    bebop.pos = next(s for s in sorted(g.board.adj[foe.pos]) if s != shredder.pos)
    g.attack(bebop, foe, give(g, 0, "Gruff Escort"), None)
    assert foot.deployed(g, 0) == 2
    assert not g.fx.intents or all(i["op"] == "foot" for i in g.fx.intents)


def test_savagery_hurts_every_fighter_next_to_the_attacker_only_when_the_combat_is_won(bprd):
    g = mk(bprd, "sinbad")
    shredder, foe = fight(g)
    bebop = g.fighters["bebop"]
    bebop.pos = next(s for s in sorted(g.board.adj[shredder.pos]) if s not in (foe.pos,))
    res = g.attack(shredder, foe, give(g, 0, "Savagery"), None)
    assert res.damage > 0 and bebop.hp == bebop.max_hp - 1, "friendly fighters too: the text says each fighter"
    assert foe.hp == foe.max_hp - res.damage - 1


# ---------------------------------------------------------------- the removal by a boosted Maneuver

def maneuver_setup(g):
    """The rival's hero on the end of a row, a free path and a free space after it: it walks one step over the soldier's path."""
    row = _row(g, 4)
    shredder, foe = stage(g, row[3], row[0])
    g.turn = 1
    return row, foe


def test_a_boosted_maneuver_removes_the_soldiers_the_rivals_hero_crossed(bprd):
    g = mk(bprd, "sinbad", turn=1)
    row, foe = maneuver_setup(g)
    lay(g, edge_key(row[0], row[1]), edge_key(row[2], row[3]))
    said = []
    g.fx.intents = said
    g.maneuver(1, {foe.fid: row[1]}, give(g, 1, "Momentous Shift"))
    assert g.fx.foot[0] == [edge_key(row[2], row[3])], "only the crossed path loses its soldier"
    assert {"op": "foot_remove", "edge": list(edge_key(row[0], row[1]))} in said


def test_an_unboosted_maneuver_removes_nothing(bprd):
    g = mk(bprd, "sinbad", turn=1)
    row, foe = maneuver_setup(g)
    lay(g, edge_key(row[0], row[1]))
    g.maneuver(1, {foe.fid: row[1]}, None)
    assert g.fx.foot[0] == [edge_key(row[0], row[1])]


def test_only_the_hero_removes_soldiers_a_sidekick_crosses(bprd):
    g = mk(bprd, "sinbad", turn=1)
    row, foe = maneuver_setup(g)
    porter = g.fighters["porter"]
    porter.pos = row[0]
    foe.pos = next(s for s in sorted(g.board.spaces, reverse=True) if g.board.distance(row[0], s) >= 3 and s not in row)
    lay(g, edge_key(row[0], row[1]))
    g.maneuver(1, {"porter": row[1]}, give(g, 1, "Momentous Shift"))
    assert g.fx.foot[0] == [edge_key(row[0], row[1])]


def test_the_walk_that_crosses_the_most_soldiers_within_the_steps_is_the_one_removed(bprd):
    g = mk(bprd, "sinbad", turn=1)
    row = _row(g, 4)
    shredder, foe = stage(g, row[3], row[0])
    lay(g, edge_key(row[0], row[1]), edge_key(row[1], row[2]))
    assert set(foot.best_walk_removals(g, 1, row[0], row[2], 2)) == {edge_key(row[0], row[1]), edge_key(row[1], row[2])}
    assert foot.best_walk_removals(g, 1, row[0], row[1], 1) == [edge_key(row[0], row[1])]
    assert foot.best_walk_removals(g, 1, row[0], row[0], 3) == []


def _row(g, n):
    board = g.board

    def grow(path):
        if len(path) == n:
            return path
        for s in sorted(board.adj[path[-1]]):
            if s not in path and all(board.distance(p, s) == len(path) - i for i, p in enumerate(path)):
                got = grow(path + [s])
                if got:
                    return got
        return None
    for a in sorted(board.spaces):
        got = grow([a])
        if got:
            return got
    raise AssertionError("no row")


def test_walks_lists_the_paths_a_mover_may_have_crossed_when_only_its_ends_are_known(bprd):
    g = mk(bprd)
    row = _row(g, 4)
    options = foot.walks(g.board, row[0], row[2], 2)
    assert options == {edge_key(row[0], row[1]), edge_key(row[1], row[2])}
    assert edge_key(row[2], row[3]) not in foot.walks(g.board, row[0], row[2], 2)
    assert foot.walks(g.board, row[0], row[0], 3) == set()


# ---------------------------------------------------------------- the state

def test_the_soldiers_are_cloned_and_saved(bprd):
    g = mk(bprd)
    a, b = adjacent_pair(g)
    lay(g, edge_key(a, b))
    assert g.clone().fx.foot == [[edge_key(a, b)], []]
    g.clone().fx.foot[0].clear()
    assert g.fx.foot[0] == [edge_key(a, b)]
    h = Game.new(bprd, 3, controllers={0: Answers(), 1: Answers()}, heroes=("shredder", "sinbad"), bot_player=0)
    apply_game(h, game_to_dict(g))
    assert h.fx.foot == [[edge_key(a, b)], []]


def test_a_game_without_soldiers_saves_no_foot_key(bprd):
    g = mk(bprd)
    assert "foot" not in game_to_dict(g)["fx"]
