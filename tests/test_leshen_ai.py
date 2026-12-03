"""How the bot plays the Ancient Leshen (sparring/ai_leshen.py): the +3 of a second attack is priced by both AIs (a blow that kills only with HEART OF
THE FOREST is found once he has attacked and is not before), the Vanish into Murder policy (last action of the turn only), and whole games with the
search AI on both sides of the table."""
from __future__ import annotations

import pytest

from conftest import give
from sparring import ai_leshen, sim
from sparring.ai_medusa import MedusaAI, scheme_fighter
from sparring.search.controller import make_bot_ai
from sparring.state import Game
from test_effects_combat import pair
from test_leshen_effects import away_from_leshen, put_adjacent

FOE = "leonardo"


def lethal_only_with_the_bonus(bprd, armed: bool, ai):
    """The Leshen (player 0, the bot) holds a Primeval Slam (4); the rival has 7 health and no card: the blow kills only with the +3."""
    g = Game.new(bprd, 3, controllers={0: ai, 1: MedusaAI(1)}, heroes=("the-ancient-leshen", FOE), bot_player=0)
    g.turn, g.turn_no = 0, 2
    g.begin_turn()
    for p in g.players:
        p.hand.clear()
    me, foe = pair(g, "leshen", FOE)
    foe.hp = 7
    give(g, 0, "Primeval Slam")
    if armed:
        g.fx.set_counter(0, "attacked", 1)
    g.actions_left = 1
    return g


@pytest.mark.parametrize("kind", ["heuristic", "ismcts"])
def test_the_blow_that_kills_only_with_the_second_attack_bonus_is_played_once_he_has_attacked(bprd, kind):
    cfg = {"ai": kind, "ai_iterations": 60, "ai_seed": 1}
    g = lethal_only_with_the_bonus(bprd, True, make_bot_ai(cfg))
    g.controllers[0].take_turn(g)
    assert g.winner == 0, g.log


@pytest.mark.parametrize("kind", ["heuristic", "ismcts"])
def test_the_same_blow_does_not_kill_before_he_has_attacked(bprd, kind):
    cfg = {"ai": kind, "ai_iterations": 60, "ai_seed": 1}
    g = lethal_only_with_the_bonus(bprd, False, make_bot_ai(cfg))
    g.controllers[0].take_turn(g)
    assert g.winner is None


def a_wolf_then_the_leshen_kills(bprd, ai):
    """Two actions: Disturbing Howls (1, only a Wolf plays it) then Primeval Slam (4): 7 health fall only if the Wolf's attack arms the Leshen (1 + 4 + 3 = 8; the other way round 5)."""
    g = lethal_only_with_the_bonus(bprd, False, ai)
    away_from_leshen(g)
    put_adjacent(g, "wolf1", FOE)
    g.fighters[FOE].hp = 7
    give(g, 0, "Disturbing Howls")
    g.actions_left = 2
    return g


@pytest.mark.parametrize("kind", ["heuristic", "ismcts"])
def test_a_wolf_attacking_first_makes_the_leshens_blow_worth_three_more_and_both_ais_see_it(bprd, kind):
    """Ivan LS3: the Wolf's attack arms the Leshen, so the two-card turn kills."""
    g = a_wolf_then_the_leshen_kills(bprd, make_bot_ai({"ai": kind, "ai_iterations": 80, "ai_seed": 1}))
    g.controllers[0].take_turn(g)
    assert g.winner == 0, g.log


def test_the_heuristic_estimate_of_the_next_attack_includes_the_bonus(bprd):
    g = lethal_only_with_the_bonus(bprd, True, MedusaAI(0))
    assert g.attack_bonus(g.fighters["leshen"], g.fighters[FOE]) == 3 and g.attack_bonus(g.fighters["wolf1"], g.fighters[FOE]) == 0


# ---------------------------------------------------------------- Vanish into Murder

def test_vanish_into_murder_is_held_back_while_actions_are_left_to_plan(bprd):
    g = lethal_only_with_the_bonus(bprd, False, MedusaAI(0))
    vanish = give(g, 0, "Vanish into Murder")
    g.actions_left = 2
    assert ai_leshen.holds_back(g, vanish) and scheme_fighter(g, 0, vanish) is None
    g.actions_left = 1
    assert not ai_leshen.holds_back(g, vanish) and scheme_fighter(g, 0, vanish) is g.fighters["leshen"]


def test_only_the_card_that_takes_the_hero_away_is_held_back(bprd):
    g = lethal_only_with_the_bonus(bprd, False, MedusaAI(0))
    g.actions_left = 2
    pack = give(g, 0, "Strength of the Pack")
    assert not ai_leshen.holds_back(g, pack) and scheme_fighter(g, 0, pack) is g.fighters["leshen"]


# ---------------------------------------------------------------- whole games

@pytest.mark.parametrize("foe", ["medusa", "hellboy", "blackbeard", "sun-wukong"])
@pytest.mark.parametrize("seat", ["bot", "human"])
def test_the_search_plays_whole_games_with_the_leshen_in_either_seat(foe, seat):
    ai = sim.make_bot("ismcts", iterations=8, seed=2)
    bot, human = ("the-ancient-leshen", foe) if seat == "bot" else (foe, "the-ancient-leshen")
    out = sim.play(2, bot_hero=bot, human_hero=human, medusa=ai, max_turns=30)
    assert out.turns >= 1 and ai.fallbacks == 0

