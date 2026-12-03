"""Nikola Tesla on the engine, bot side (player 0 plays him, the controllers answer): ELECTRICAL OVERFLOW (the two coils as the counter
`coils`, the start-of-turn discharge of the neighbours, the end-of-turn charge) and every card with the numbers printed on it, tier by tier.
The human side (panel, FakeTTS) is in tests/test_nikola_tesla_human.py and the full games in tests/test_nikola_tesla_matrix.py."""
from __future__ import annotations

import pytest

from conftest import card, give
from sparring.effects.select import counter_value
from sparring.state import Game
from test_bigfoot_effects import Answers, empty_spaces
from test_effects_combat import pair, put_adjacent

NONE, ONE, TWO = 0, 1, 2          # the printed order of the tiers of every "you may discharge coils" card


def mk(bprd, foe="hellboy", seed=3, turn=0, coils=None):
    """Tesla = player 0 (the bot), `foe` = player 1; the turn is `turn`'s, empty hands."""
    ctl = {0: Answers(), 1: Answers()}
    g = Game.new(bprd, seed, controllers=ctl, heroes=("nikola-tesla", foe), bot_player=0)
    g.turn, g.turn_no = turn, 2
    g.begin_turn()
    for p in g.players:
        p.hand.clear()
    if coils is not None:
        g.fx.set_counter(0, "coils", coils)
    return g


def coils(g, player=0):
    return counter_value(g, player, "coils")


def answer(g, *options, player=0):
    """The tier(s) the owner picks, in the order the requests come."""
    g.controllers[player].queue = [lambda req, k=k: [k] for k in options]


def arena(g, hp=99):
    a, d = pair(g, "tesla", "hellboy")
    d.hp = d.max_hp = hp
    return a, d


def wall(g, player=1, title="Heroes in a half shell"):
    """A defense of 5 for the rival."""
    return give(g, player, title)


# ---------------------------------------------------------------- the hero

def test_tesla_is_a_ranged_hero_alone_with_a_deck_of_thirty_and_one_coil_charged(bprd):
    g = mk(bprd)
    tesla = g.fighters["tesla"]
    assert (tesla.hp, tesla.move, tesla.ranged, tesla.name, tesla.hero) == (14, 2, True, "Nikola Tesla", True)
    assert [f.fid for f in g.fighters.values() if f.owner == 0] == ["tesla"]
    deck = g.players[0].full_set
    assert len(deck) == 30 and deck[0].card_id == 17600 and deck[-1].card_id == 17629
    assert "nikola-tesla" in g.fx.dsl_heroes
    assert coils(g) == 1


def test_the_deck_has_the_printed_values_and_copies(bprd):
    g = mk(bprd)
    seen = {}
    for c in g.players[0].full_set:
        seen.setdefault(c.title, [c, 0])[1] += 1
    printed = {  # title: (copies, type, value, boost)
        "The Alternating Current": (2, "attack", 5, 3), "Death Ray": (3, "attack", 3, 4), "7 Hertz": (3, "attack", 4, 3),
        "Repulsion Blast": (3, "versatile", 2, 2), "X-Ray Radiation": (3, "versatile", 4, 1), "Polyphase Coils": (3, "versatile", 3, 1),
        "Lightning Storm": (3, "versatile", 3, 1), "Kinetic Induction": (3, "versatile", 2, 1),
        "Intense Experimentation": (3, "defense", 3, 2), "Fully Charged": (2, "scheme", None, 1), "Remote Control": (2, "scheme", None, 3)}
    assert {t: (n, c.type, c.value, c.boost) for t, (c, n) in seen.items()} == printed
    assert all(c.fighter == "Nikola Tesla" for c, _ in seen.values())


# ---------------------------------------------------------------- ELECTRICAL OVERFLOW

def test_the_end_of_the_turn_charges_one_coil_and_never_more_than_two(bprd):
    g = mk(bprd, coils=0)
    g.end_turn()
    assert coils(g) == 1
    g.turn = 0
    g.end_turn()
    g.turn = 0
    g.end_turn()
    assert coils(g) == 2


def test_the_rivals_end_of_turn_does_not_charge_his_coils(bprd):
    g = mk(bprd, turn=1, coils=0)
    g.end_turn()
    assert coils(g) == 0


def test_with_both_coils_charged_the_start_of_the_turn_hurts_each_adjacent_rival_and_moves_it(bprd):
    g = mk(bprd, coils=2)
    a, d = arena(g, hp=10)
    g.controllers[0].queue = [lambda req: [req.options[-1]]]
    g.fx.emit("start_of_turn", 0)
    assert d.hp == 9
    assert g.board.distance(a.pos, d.pos) == 2                  # pushed one space away: up to 1, the owner chose the farthest
    assert coils(g) == 2                                        # the text does not discharge them


def test_with_one_coil_the_start_of_the_turn_does_nothing(bprd):
    g = mk(bprd, coils=1)
    a, d = arena(g, hp=10)
    g.fx.emit("start_of_turn", 0)
    assert d.hp == 10 and g.board.distance(a.pos, d.pos) == 1


def test_the_start_of_the_turn_leaves_a_rival_that_is_not_adjacent_alone(bprd):
    g = mk(bprd, coils=2)
    a, d = arena(g, hp=10)
    d.pos = empty_spaces(g, a.pos, 3)[0]
    g.fx.emit("start_of_turn", 0)
    assert d.hp == 10


def test_a_rival_the_discharge_defeats_does_not_move(bprd):
    g = mk(bprd, coils=2)
    a, d = arena(g, hp=1)
    spot = d.pos
    g.fx.emit("start_of_turn", 0)
    assert not d.alive and d.pos != spot


def test_the_rivals_start_of_turn_does_not_discharge_on_teslas_neighbours(bprd):
    g = mk(bprd, turn=1, coils=2)
    a, d = arena(g, hp=10)
    g.fx.emit("start_of_turn", 1)
    assert d.hp == 10


# ---------------------------------------------------------------- the cards

def hit(g, title, defense=None):
    """Tesla attacks Hellboy with `title`; the rival plays `defense` (a Hellboy card title) or nothing. Returns (hp lost by Hellboy, Hellboy)."""
    a, d = arena(g)
    before = d.hp
    g.attack(a, d, give(g, 0, title), give(g, 1, defense) if defense else None)
    return before - d.hp, d


def test_death_ray_values_3_5_or_7_by_the_coils_discharged(bprd):
    g = mk(bprd, coils=2)
    answer(g, NONE)
    assert hit(g, "Death Ray")[0] == 3 and coils(g) == 2
    g = mk(bprd, coils=2)
    answer(g, ONE)
    assert hit(g, "Death Ray")[0] == 5 and coils(g) == 1
    g = mk(bprd, coils=2)
    answer(g, TWO)
    assert hit(g, "Death Ray")[0] == 7 and coils(g) == 0


def test_death_ray_offers_only_the_tiers_the_coils_can_pay(bprd):
    g = mk(bprd, coils=1)
    answer(g, NONE)
    hit(g, "Death Ray")
    (req,) = g.controllers[0].requests
    assert req.options == [NONE, ONE] and req.extra["tag"] == "discharge"
    g = mk(bprd, coils=0)
    assert hit(g, "Death Ray")[0] == 3 and g.controllers[0].requests == []        # nothing to choose: no question


def test_seven_hertz_gains_an_action_for_one_coil_and_draws_too_for_two(bprd):
    g = mk(bprd, coils=2)
    arena(g)
    g.players[0].hand.clear()
    answer(g, ONE)
    hit(g, "7 Hertz")
    assert (g.actions_left, coils(g), len(g.players[0].hand)) == (2, 1, 0)
    g = mk(bprd, coils=2)
    answer(g, TWO)
    hit(g, "7 Hertz")
    assert (g.actions_left, coils(g), len(g.players[0].hand)) == (2, 0, 1)
    g = mk(bprd, coils=2)
    answer(g, NONE)
    hit(g, "7 Hertz")
    assert (g.actions_left, coils(g)) == (1, 2)


def test_repulsion_blast_moves_the_rival_then_tesla_for_one_coil_and_empties_the_hand_for_two(bprd):
    g = mk(bprd, coils=2)
    a, d = arena(g)
    g.players[1].hand.clear()
    for c in list(g.players[1].deck[:3]):
        g.players[1].deck.remove(c)
        g.players[1].hand.append(c)
    far = lambda req: [req.options[-1]]
    g.controllers[0].queue = [far, lambda req: [TWO], far]            # the rival's move, the tier, Tesla's move
    start = a.pos
    hit(g, "Repulsion Blast")
    assert coils(g) == 0 and len(g.players[1].hand) == 2              # one random card of three went
    assert g.board.distance(start, d.pos) == 3 and a.pos != start


def test_repulsion_blast_for_nothing_only_moves_the_rival(bprd):
    g = mk(bprd, coils=2)
    a, d = arena(g)
    start = a.pos
    g.controllers[0].queue = [lambda req: [req.options[-1]], lambda req: [NONE]]
    hit(g, "Repulsion Blast")
    assert a.pos == start and coils(g) == 2 and g.board.distance(start, d.pos) == 3


def test_lightning_storm_hurts_every_rival_in_teslas_zone_for_the_coils_discharged(bprd):
    g = mk(bprd, coils=2)
    answer(g, ONE)
    lost, d = hit(g, "Lightning Storm")
    assert lost == 3 + 1 and coils(g) == 1                           # the attack's 3 and the storm's 1
    g = mk(bprd, coils=2)
    answer(g, TWO)
    assert hit(g, "Lightning Storm")[0] == 3 + 2 and coils(g) == 0


def test_kinetic_induction_charges_one_coil_and_both_when_tesla_won(bprd):
    g = mk(bprd, coils=0)
    hit(g, "Kinetic Induction")
    assert coils(g) == 2                                             # no defense: won
    g = mk(bprd, coils=0)
    hit(g, "Kinetic Induction", defense="Confront Any Demon or God")
    assert coils(g) == 1                                             # lost against a 3


def test_polyphase_coils_cancels_the_rivals_card_for_one_coil_and_ignores_its_value_for_two(bprd):
    g = mk(bprd, coils=2)
    answer(g, NONE)
    assert hit(g, "Polyphase Coils", defense="Confront Any Demon or God")[0] == 0           # 3 against 3
    g = mk(bprd, coils=2)
    answer(g, ONE)
    lost, d = hit(g, "Polyphase Coils", defense="Confront Any Demon or God")
    assert coils(g) == 1 and lost == 0                               # effects cancelled, the value 3 stays
    g = mk(bprd, coils=2)
    answer(g, TWO)
    assert hit(g, "Polyphase Coils", defense="Confront Any Demon or God")[0] == 3 and coils(g) == 0


def test_x_ray_radiation_discards_the_rivals_top_card_for_one_coil_and_adds_its_boost_for_two(bprd):
    g = mk(bprd, coils=2)
    top = g.players[1].deck[0]
    answer(g, ONE)
    lost, d = hit(g, "X-Ray Radiation")
    assert lost == 4 and top in g.players[1].discard and coils(g) == 1
    g = mk(bprd, coils=2)
    top = g.players[1].deck[0]
    answer(g, TWO)
    lost, d = hit(g, "X-Ray Radiation")
    assert lost == 4 + top.boost and top in g.players[1].discard and coils(g) == 0
    g = mk(bprd, coils=2)
    top = g.players[1].deck[0]
    answer(g, NONE)
    assert hit(g, "X-Ray Radiation")[0] == 4 and g.players[1].deck[0] is top      # revealed, kept


def test_the_alternating_current_charges_both_or_discharges_both_to_heal_two(bprd):
    g = mk(bprd, coils=0)
    g.fighters["tesla"].hp = 10
    answer(g, 0)
    hit(g, "The Alternating Current")
    assert coils(g) == 2 and g.fighters["tesla"].hp == 10
    g = mk(bprd, coils=2)
    g.fighters["tesla"].hp = 10
    answer(g, 1)
    hit(g, "The Alternating Current")
    assert coils(g) == 0 and g.fighters["tesla"].hp == 12


def test_the_alternating_current_cannot_discharge_both_with_fewer_than_two_charged(bprd):
    g = mk(bprd, coils=1)
    answer(g, 0)
    hit(g, "The Alternating Current")
    assert g.controllers[0].requests == [] and coils(g) == 2          # only charging is open: nothing to choose


def test_intense_experimentation_draws_one_two_or_three_and_heals_one_for_two_coils(bprd):
    for pick, coils_now, drawn, heal in ((NONE, 2, 1, 0), (ONE, 1, 2, 0), (TWO, 0, 3, 1)):
        g = mk(bprd, turn=1, coils=2)
        a, d = pair(g, "hellboy", "tesla")
        g.fighters["tesla"].hp = 10
        answer(g, pick)
        g.attack(a, d, give(g, 1, "Excalibur"), give(g, 0, "Intense Experimentation"))
        assert coils(g) == coils_now and len(g.players[0].hand) == drawn and g.fighters["tesla"].hp == 10 - max(0, 6 - 3) + heal


def test_fully_charged_charges_both_coils_and_gains_an_action(bprd):
    g = mk(bprd, coils=0)
    g.play_scheme(0, g.fighters["tesla"], give(g, 0, "Fully Charged"))
    assert coils(g) == 2 and g.actions_left == 2


def test_remote_control_moves_every_opposing_fighter_up_to_two_spaces_and_gains_an_action(bprd):
    g = mk(bprd)
    a, d = arena(g)
    start = d.pos
    lobster = g.fighters["lobster"]
    here = lobster.pos
    g.controllers[0].queue = [lambda req: [req.options[-1]], lambda req: [req.options[-1]]]
    g.play_scheme(0, g.fighters["tesla"], give(g, 0, "Remote Control"))
    assert g.board.distance(start, d.pos) == 2 and lobster.pos != here and g.actions_left == 2
