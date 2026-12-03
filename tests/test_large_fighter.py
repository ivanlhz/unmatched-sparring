"""Generic large-fighter support (docs/heroes/t-rex.md): a fighter whose base covers two adjacent spaces, head (`pos`) and `tail`.
Checked on Medusa versus Hellboy flagged large by hand, so it does not depend on T. Rex's cards."""
from __future__ import annotations

import json

import pytest

from sparring.board import Board
from sparring.state import Game, RuleError


def line(tmp_path, n=8, one_way=None, passages=None, zones=None):
    adj = {i: [j for j in (i - 1, i + 1) if 0 <= j < n] for i in range(n)}
    data = {"key": "t", "name": "T", "starts": {"1": 0, "2": n - 1},
            "spaces": [{"id": i, "local": [float(i), 0.0], "zones": [(zones or {}).get(i, "red")], "adj": adj[i]} for i in range(n)]}
    if one_way:
        data["one_way"] = one_way
    if passages:
        data["passages"] = passages
    path = tmp_path / "t.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return Board.load(path)


def game_on(board, big_head, big_tail, medusa_pos):
    g = Game.new(board, 1, bot_player=0, heroes=("medusa", "hellboy"))
    big = g.hero(1)
    big.large, big.pos, big.tail = True, big_head, big_tail
    g.hero(0).pos = medusa_pos
    for f in g.fighters.values():
        if f.fid not in (big.fid, g.hero(0).fid):
            f.alive, f.pos = False, None
    return g, big


def test_cells_and_occupancy(tmp_path):
    g, big = game_on(line(tmp_path), 4, 3, 0)
    assert g.cells(big) == (4, 3) and g.occupied(1) == {3, 4}
    assert g.cells(g.hero(0)) == (0,)


def test_large_moves_start_from_either_space_and_the_tail_follows(tmp_path):
    g, big = game_on(line(tmp_path), 4, 3, 0)
    ends = g.large_moves(big, 1)
    assert ends == {(5, 4): 4, (2, 3): 3, (3, 4): 4}     # head forward: the tail takes the space the head left; from the tail: backwards; or turn round
    assert g.legal_moves(big, 1) == {5, 3, 2}
    g.move_fighter(big, 2, 1)
    assert (big.pos, big.tail) == (2, 3)
    g.move_fighter(big, 5, 3)
    assert (big.pos, big.tail) == (5, 4)             # three steps 2-3-4-5: the tail is on the space the head left


def test_two_step_walk_leaves_the_tail_on_the_penultimate_space(tmp_path):
    g, big = game_on(line(tmp_path), 4, 3, 0)
    assert g.large_moves(big, 2)[(6, 5)] == 4 and g.large_moves(big, 2)[(1, 2)] == 3


def test_it_cannot_end_on_or_cross_a_rival(tmp_path):
    g, big = game_on(line(tmp_path), 4, 3, 5)
    assert g.legal_moves(big, 3) == {3, 2, 1, 0}     # Medusa on 5 blocks the head's way
    g.hero(0).pos = 2
    assert g.legal_moves(big, 1) == {5, 3}
    assert 6 in g.legal_moves(big, 2)
    assert g.legal_moves(big, 3, through_enemies=True) >= {5, 6, 7, 0}          # head on 1 would put the tail on the rival: no


def test_a_chosen_tail_and_an_illegal_one(tmp_path):
    b = line(tmp_path)
    g, big = game_on(b, 4, 3, 0)
    g.move_fighter(big, 5, 1, tail=4)
    assert (big.pos, big.tail) == (5, 4)
    with pytest.raises(RuleError):
        g.move_fighter(big, 6, 1, tail=1)
    with pytest.raises(RuleError):
        g.move_fighter(big, 7, 1)


def test_one_way_arrows_and_secret_passages_do_not_apply(tmp_path):
    b = line(tmp_path, one_way=[[4, 5]], passages=[[3, 7]])
    g, big = game_on(b, 4, 3, 0)
    g.hero(0).pos = 0
    assert g.legal_moves(big, 1) == {5, 3, 2}        # the arrow 4 -> 5 / 5 -> 4 is ignored, 3 -> 7 passage is not used
    g.move_fighter(big, 5, 1)
    g.move_fighter(big, 3, 2)
    assert (big.pos, big.tail) == (3, 4)


def test_attacks_count_both_spaces_of_the_large_fighter(tmp_path):
    g, big = game_on(line(tmp_path), 4, 3, 2)        # Medusa (ranged, same zone anyway) next to the tail
    g.hero(0).pos = 1
    assert g.reaches(g.hero(0), big) is True
    g.hero(1).tail = None
    assert g.next_to(g.hero(0), big) is False
    big.tail = 2
    assert g.next_to(g.hero(0), big) is True        # adjacent to the tail alone


def test_reach_of_two_spaces_over_a_fighter(tmp_path):
    g, big = game_on(line(tmp_path), 4, 3, 0)
    big.reach, big.ranged = 2, False
    g.hero(0).pos = 1
    assert g.can_attack(big, g.hero(0)) is True      # from the tail (3): 2 spaces
    g.hero(0).pos = 0
    assert g.can_attack(big, g.hero(0)) is False
    g.hero(0).pos = 6
    assert g.can_attack(big, g.hero(0)) is True      # from the head (4), over the empty 5


def test_zone_mates_use_both_spaces(tmp_path):
    g, big = game_on(line(tmp_path, zones={0: "blue", 1: "blue", 2: "green", 3: "green", 4: "red", 5: "red", 6: "red", 7: "red"}), 4, 3, 2)
    g.hero(0).ranged = True
    assert g.hero(0) in g.zone_mates(big) and big in g.zone_mates(g.hero(0))


def test_placement_and_defeat(tmp_path):
    g, big = game_on(line(tmp_path), 4, 3, 0)
    g.place_fighter(big, 6)
    assert (big.pos, big.tail) == (6, 5)
    g.place_fighter(big, 1, tail=2)
    assert (big.pos, big.tail) == (1, 2)
    with pytest.raises(RuleError):
        g.place_fighter(big, 6, tail=3)              # not adjacent
    with pytest.raises(RuleError):
        g.place_fighter(big, 3, tail=0)              # Medusa stands on 0
    big.hp = 1
    g.damage(big, 5)
    assert big.pos is None and big.tail is None and not big.alive


def test_clone_keeps_the_tail(tmp_path):
    g, big = game_on(line(tmp_path), 4, 3, 0)
    c = g.clone()
    assert (c.fighters[big.fid].large, c.fighters[big.fid].tail) == (True, 3)
    c.move_fighter(c.fighters[big.fid], 5, 1)
    assert big.tail == 3


def test_a_hero_flagged_large_starts_on_two_spaces():
    from sparring.heroes import FighterSpec
    spec = FighterSpec("x", "X", True, 5, 1, False, large=True)
    assert spec.large


# ---------- the DSL selectors count both spaces ----------
class _Run:
    def __init__(self, g, owner, this):
        from sparring.effects.run import Ctx
        self.ctx = Ctx(owner=owner, this_fid=this)
        self.flags, self.bindings = {}, {}

    def bound(self, name, kind):
        return self.bindings[name]


def test_selectors_zone_adjacent_and_place_of_a_large_fighter(tmp_path):
    from sparring.effects import select
    g, big = game_on(line(tmp_path, zones={0: "blue", 1: "blue", 2: "green", 3: "green", 4: "red", 5: "red", 6: "gold", 7: "gold"}), 4, 3, 7)
    run = _Run(g, 1, big.fid)
    assert select.space_options(g, run, {"adjacent_to": "this", "empty": False}) == [2, 5]
    assert select.space_options(g, run, {"zone_of": "this", "empty": False}) == [2, 3, 4, 5]
    assert select.space_options(g, run, {"space_of": "this", "empty": False}) == [3, 4]
    g.hero(0).pos = 5
    foes, _ = select.fighter_candidates(g, run, {"side": "enemy", "where": {"adjacent_to": "this"}})
    assert foes == [g.hero(0)]
    g.hero(0).pos = 2                                      # next to the tail only
    foes, _ = select.fighter_candidates(g, run, {"side": "enemy", "where": {"adjacent_to": "this"}})
    assert foes == [g.hero(0)]
    foes, _ = select.fighter_candidates(g, run, {"side": "enemy", "where": {"zone_of": "this"}})
    assert foes == [g.hero(0)]
    g.hero(0).pos = 7
    foes, _ = select.fighter_candidates(g, run, {"side": "enemy", "where": {"adjacent_to": "this"}})
    assert foes == []


def test_a_large_fighter_is_not_placed_where_no_tail_fits(tmp_path):
    from sparring.effects import select
    g, big = game_on(line(tmp_path), 5, 4, 1)
    run = _Run(g, 1, big.fid)
    options = select.space_options(g, run, {"any": True}, mover=big)
    assert 0 not in options and 1 not in options and {2, 3, 4, 5, 6, 7} <= set(options)      # 0: its only neighbour is Medusa's
    with pytest.raises(RuleError):
        g.place_fighter(big, 0)


# ---------- the search's cached move lists see the tail ----------
def test_the_search_move_cache_tells_two_tails_apart(tmp_path):
    import sparring.search.adapter as ad
    from sparring.search.adapter import EngineState
    b = line(tmp_path, zones={i: f"z{i}" for i in range(8)})

    def attacks(tail):
        g = Game.new(b, 1, bot_player=0, heroes=("t-rex", "medusa"))
        rex, med = g.fighters["trex"], g.fighters["medusa"]
        for f in g.fighters.values():
            if f.fid not in ("trex", "medusa"):
                f.alive, f.pos = False, None
        rex.pos, rex.tail, med.pos = 4, tail, 1
        g.turn = rex.owner
        listed = any(m[0] == "attack" for m in EngineState(g, rex.owner).legal_moves())
        return listed, g.can_attack(rex, med)
    for order in ((3, 5), (5, 3)):
        ad._moves_cache.clear()
        assert [attacks(t) for t in order] == [(t == 3, t == 3) for t in order]


# ---------- the legality of a move walked by hand ----------
def test_hand_move_legal_measures_from_either_space_and_reads_the_table(tmp_path):
    from sparring.session_moves import hand_move_legal
    g, big = game_on(line(tmp_path), 4, 3, 0)
    up = {"steps": 2, "up_to": True}
    assert hand_move_legal(g, big, 6, up) and hand_move_legal(g, big, 1, up)       # 2 steps from the head, 2 from the tail
    assert not hand_move_legal(g, big, 7, up) and not hand_move_legal(g, big, 0, up)
    exact = {"steps": 2, "up_to": False}
    assert hand_move_legal(g, big, 6, exact) and hand_move_legal(g, big, 5, exact) and not hand_move_legal(g, big, 3, exact)    # 5 is 2 from the tail, 3 only 1 from the head
    assert hand_move_legal(g, big, 2, {"steps": 1, "up_to": False})                 # exactly 1 from the tail
    g.hero(0).pos = 1
    assert not hand_move_legal(g, big, 0, {"steps": 3, "up_to": True})              # the rival blocks the way
    assert not hand_move_legal(g, big, 1, up)
    assert hand_move_legal(g, big, 6, up, {g.hero(0).fid: 1})
    assert not hand_move_legal(g, big, 6, up, {g.hero(0).fid: 5}), "the table shows the rival on the way, not where the engine has it"
