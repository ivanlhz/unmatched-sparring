"""T. Rex on the engine, bot side (player 0 plays T. Rex against She-Hulk, the controllers answer): the large fighter's two spaces,
reach of 2, the end-of-turn draw and every card with the numbers printed on it. The human side (panel, FakeTTS) is in
tests/test_t_rex_human.py. The generic large-fighter rules are tested on their own in tests/test_large_fighter.py."""
from __future__ import annotations

from conftest import give
from sparring.state import Game
from test_bigfoot_effects import Answers, start_turn
from test_effects_combat import hand_filler


def mk(bprd, seed=3, turn=0):
    """T. Rex = player 0 (the bot), She-Hulk = player 1; the turn is `turn`'s, empty hands."""
    ctl = {0: Answers(), 1: Answers()}
    g = Game.new(bprd, seed, controllers=ctl, heroes=("t-rex", "she-hulk"), bot_player=0)
    g.turn, g.turn_no = turn, 2
    g.begin_turn()
    for p in g.players:
        p.hand.clear()
    return g


def stand(g, head, tail, foe):
    """T. Rex on (head, tail), She-Hulk on `foe`."""
    rex, sh = g.fighters["trex"], g.fighters["shehulk"]
    rex.pos, rex.tail, sh.pos = head, tail, foe
    return rex, sh


def scene(g, gap=1):
    """T. Rex on a head with a free neighbour as tail, She-Hulk `gap` spaces beyond the head (1: adjacent to the head only)."""
    b = g.board
    for head in sorted(b.spaces):
        for tail in sorted(b.adj[head]):
            for foe in sorted(b.adj[head]):
                if foe == tail or tail in b.adj[foe] or foe in b.adj[tail] or head in (foe,):
                    continue
                if gap == 1 and not b.adjacent(head, foe):
                    continue
                return stand(g, head, tail, foe)
    raise AssertionError("no scene")


def far_from(g, rex, foe_space, n=2):
    """A free space `n` along the adjacency from the head, not touching the tail."""
    b = g.board
    return next(s for s in sorted(b.spaces) if b.spaces_apart(rex.pos, s) == n and s not in b.adj[rex.pos] and s != rex.tail
                and b.spaces_apart(rex.tail, s) >= 2 and s != foe_space)


# ---------------------------------------------------------------- the hero

def test_t_rex_is_a_large_melee_fighter_with_27_health_reach_two_and_a_deck_of_thirty(bprd):
    g = mk(bprd)
    rex = g.fighters["trex"]
    assert (rex.name, rex.hp, rex.move, rex.ranged, rex.reach, rex.large) == ("T. Rex", 27, 1, False, 2, True)
    assert rex.tail is not None and g.board.adjacent(rex.pos, rex.tail) and g.cells(rex) == (rex.pos, rex.tail)
    assert [f.fid for f in g.own(0)] == ["trex"] and g.fighters["shehulk"].tail is None
    deck = g.players[0].full_set
    assert len(deck) == 30 and deck[0].card_id == 17600 and deck[-1].card_id == 17629
    assert "t-rex" in g.fx.dsl_heroes


def test_she_hulk_stands_on_one_space_and_the_rex_on_two(bprd):
    g = mk(bprd)
    assert len(g.occupied(0)) == 2 and len(g.occupied(1)) == 1


# ---------------------------------------------------------------- reach and the end-of-turn draw

def test_she_attacks_over_a_fighter_up_to_two_spaces_away_and_not_three(bprd):
    g = mk(bprd)
    rex, sh = scene(g, gap=2)
    b = g.board
    sh.pos = next(s for s in sorted(b.spaces) if min(b.spaces_apart(c, s) for c in g.cells(rex)) == 2 and s not in g.cells(rex))
    assert g.can_attack(rex, sh) and g.can_attack(sh, rex) is False        # melee She-Hulk (reach 0) is two spaces away
    sh.pos = next(s for s in sorted(b.spaces) if min(b.spaces_apart(c, s) for c in g.cells(rex)) == 3)
    assert not g.can_attack(rex, sh)


def test_an_opponent_next_to_the_tail_alone_can_hit_her(bprd):
    g = mk(bprd)
    rex, sh = scene(g)
    sh.pos = next(s for s in sorted(g.board.adj[rex.tail]) if s != rex.pos and not g.board.adjacent(s, rex.pos) and s not in g.cells(rex))
    assert g.next_to(sh, rex) and g.can_attack(sh, rex)


def test_at_the_end_of_her_turn_she_draws_a_card(bprd):
    g = mk(bprd)
    scene(g)
    before = len(g.players[0].hand)
    g.end_turn()
    assert len(g.players[0].hand) == before + 1


def test_the_rival_does_not_draw_at_the_end_of_the_rex_turn_nor_she_at_theirs(bprd):
    g = mk(bprd, turn=1)
    scene(g)
    before = len(g.players[0].hand)
    g.end_turn()
    assert len(g.players[0].hand) == before


# ---------------------------------------------------------------- attacks

def attack(g, title, defense=None, nth=0):
    rex, sh = g.fighters["trex"], g.fighters["shehulk"]
    return g.attack(rex, sh, give(g, 0, title, nth), None if defense is None else give(g, 1, defense))


def test_commanding_impact_draws_a_card_after_the_combat(bprd):
    g = mk(bprd)
    scene(g)
    before = len(g.players[0].hand)
    res = attack(g, "Commanding Impact")
    assert res.atk_value == 5 and len(g.players[0].hand) == before + 1 - 1 + 1     # the card left, one was drawn


def test_reckless_lunge_deals_three_more_and_costs_three(bprd):
    g = mk(bprd)
    rex, sh = scene(g)
    res = attack(g, "Reckless Lunge")
    assert res.damage == 3 and sh.hp == 20 - 3 - 3 and rex.hp == 27 - 3


def test_15000_pounds_ignores_the_value_of_the_defense_and_costs_two(bprd):
    g = mk(bprd)
    rex, sh = scene(g)
    res = attack(g, "15,000 Pounds of Muscle", defense="Lady Justice")
    assert sh.hp == 20 - 3 and rex.hp == 27 - 2 and res.attacker_won


def test_when_dinosaurs_ruled_the_earth_draws_gains_an_action_and_costs_two_when_won(bprd):
    g = mk(bprd)
    rex, sh = scene(g)
    g.actions_left = 2
    hand = len(g.players[0].hand)
    attack(g, "When Dinosaurs Ruled the Earth")
    assert rex.hp == 25 and len(g.players[0].hand) == hand + 1 and g.actions_left == 2     # the attack cost one action, one is gained


def test_when_dinosaurs_ruled_the_earth_does_nothing_when_the_combat_is_not_won(bprd):
    g = mk(bprd)
    rex, sh = scene(g)
    g.actions_left = 2
    attack(g, "When Dinosaurs Ruled the Earth", defense="Lady Justice")
    assert rex.hp == 27 and g.actions_left == 1


def test_thrash_hits_every_opposing_fighter_in_her_zone_when_it_wins(bprd):
    g = mk(bprd)
    rex, sh = scene(g)
    res = attack(g, "Thrash")
    assert res.attacker_won and sh.hp == 20 - 2 - 1


def test_thrash_hits_nobody_when_it_loses(bprd):
    g = mk(bprd)
    rex, sh = scene(g)
    attack(g, "Thrash", defense="Lady Justice")
    assert sh.hp == 20


def test_youre_just_making_her_angry_returns_to_the_hand_when_the_defense_wins(bprd):
    g = mk(bprd, turn=1)
    rex, sh = scene(g)
    mine = give(g, 0, "You're Just Making Her Angry")
    plain = give(g, 1, "Legalese")                                       # 2 against her 1 + 5 of boost: she wins the combat
    g.actions_left = 2
    res = g.attack(sh, rex, plain, mine, values=(0, 5))
    assert not res.attacker_won and mine in g.players[0].hand


def test_youre_just_making_her_angry_stays_discarded_when_the_defense_loses(bprd):
    g = mk(bprd, turn=1)
    rex, sh = scene(g)
    mine = give(g, 0, "You're Just Making Her Angry")
    strong = next(c for c in g.players[1].deck if c.can_attack and (c.value or 0) >= 5)
    g.players[1].deck.remove(strong)
    g.players[1].hand.append(strong)
    g.actions_left = 2
    res = g.attack(sh, rex, strong, mine)
    assert res.attacker_won and mine in g.players[0].discard and mine not in g.players[0].hand


def test_momentous_shift_is_three_in_place_and_five_after_a_move(bprd):
    g = mk(bprd)
    rex, sh = scene(g)
    start_turn(g)
    assert attack(g, "Momentous Shift").atk_value == 3
    g2 = mk(bprd)
    rex2, sh2 = scene(g2)
    start_turn(g2)
    g2.move_fighter(rex2, next(iter(sorted(g2.legal_moves(rex2, 1)))), 1)
    sh2.pos = next(s for s in g2.board.adj[rex2.pos] if s not in g2.cells(rex2) and s not in g2.board.adj[rex2.tail] | {rex2.tail}) \
        if any(s not in g2.cells(rex2) for s in g2.board.adj[rex2.pos]) else sh2.pos
    assert g2.can_attack(rex2, sh2)
    assert g2.attack(rex2, sh2, give(g2, 0, "Momentous Shift"), None).atk_value == 5


def test_terrifying_roar_pins_every_fighter_including_her(bprd):
    g = mk(bprd)
    rex, sh = scene(g)
    g.attack(rex, sh, give(g, 0, "Terrifying Roar"), None)
    assert not g.fx.can_move(rex) and not g.fx.can_move(sh)
    assert g.legal_moves(rex, 1) == {rex.pos}


# ---------------------------------------------------------------- schemes

def test_closer_than_she_appears_moves_her_a_space_draws_and_gains_an_action(bprd):
    g = mk(bprd)
    rex, sh = scene(g)
    sh.pos = far_from(g, rex, sh.pos, 3)
    old = g.cells(rex)
    dest = next(iter(sorted(g.legal_moves(rex, 1))))
    g.controllers[0].queue = [[dest]]
    g.actions_left = 2
    hand = len(g.players[0].hand)
    g.play_scheme(0, rex, give(g, 0, "Closer Than She Appears"))
    assert rex.pos == dest and rex.tail in old and g.board.adjacent(rex.pos, rex.tail)
    assert len(g.players[0].hand) == hand + 1 and g.actions_left == 2


def test_65_million_years_returns_another_card_of_the_discard_but_not_itself(bprd):
    g = mk(bprd)
    rex, sh = scene(g)
    lost, other = give(g, 0, "Commanding Impact"), give(g, 0, "Thrash")
    for c in (lost, other):
        g.players[0].hand.remove(c)
        g.players[0].discard.append(c)
    g.controllers[0].queue = [[lost.card_id]]
    g.actions_left = 2
    scheme = give(g, 0, "65 Million Years of Gut Instinct")
    g.play_scheme(0, rex, scheme)
    assert lost in g.players[0].hand and scheme in g.players[0].discard
    assert sorted(g.controllers[0].requests[-1].options) == sorted([lost.card_id, other.card_id])      # a choice between the two, never the scheme itself


def test_ripples_places_her_in_her_zone_and_the_rival_discards_when_one_is_next_to_her(bprd):
    g = mk(bprd)
    rex, sh = scene(g)
    hand_filler(g, 1, 3, avoid=("Lady Justice",))
    spot = next(s for s in sorted(g.board.adj[sh.pos]) if s not in g.cells(rex) and g.shares_zone(rex, rex) and
                any(g.board.share_zone(c, s) for c in g.cells(rex)))
    g.controllers[0].queue = [[spot]]
    g.actions_left = 2
    g.play_scheme(0, rex, give(g, 0, "Ripples in the Water"))
    assert rex.pos == spot and g.board.adjacent(rex.pos, rex.tail) and g.next_to(rex, sh)
    assert len(g.players[1].hand) == 2 and len(g.players[1].discard) == 1


def test_ripples_costs_the_rival_nothing_when_nobody_is_next_to_her(bprd):
    g = mk(bprd)
    rex, sh = scene(g)
    hand_filler(g, 1, 3)
    sh.pos = far_from(g, rex, sh.pos, 3)
    spot = next(s for s in sorted(g.board.spaces) if s not in g.cells(rex) and s != sh.pos
                and any(g.board.share_zone(c, s) for c in g.cells(rex)) and not any(g.board.adjacent(s, o) or s == o for o in [sh.pos]))
    g.controllers[0].queue = [[spot]]
    g.actions_left = 2
    g.play_scheme(0, rex, give(g, 0, "Ripples in the Water"))
    if not g.next_to(rex, sh):
        assert len(g.players[1].hand) == 3 and g.players[1].discard == []
