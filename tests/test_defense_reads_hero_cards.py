"""Defending, what the bot reads from the table (Ivan 26/11/2026, live):

* Elektra: Snakeroot Clan with a Hand to swap with is the defense against a big blow: the Hand dies and takes the damage, and she answers "swap?" yes
  whenever the blow would hurt her (`ai_elektra`).
* Against Pandora: Hera's Curiosity is worth +1 per revealed MISERY (public: the pile is face up), a cancel-effects defense (Feint) takes that bonus
  away with Aphrodite's heal (`ai_hazards.during_bonus`, `after_heal`), so the number of Miseries out decides between a strong defense and Feint."""
from __future__ import annotations

import pytest

from conftest import give
from sparring.ai_hazards import after_heal, during_bonus
from sparring.ai_medusa import MedusaAI, Model
from sparring.search.controller import make_bot_ai
from sparring.state import Game
from test_bigfoot_effects import Answers
from test_effects_combat import pair
from test_elektra_effects import HANDS


def elektra_table(bprd, ai, hp, hand):
    """Elektra (player 0, the bot) at `hp` with `hand`, Leonardo next to her, the four Hand one to a zone."""
    g = Game.new(bprd, 3, controllers={0: ai, 1: Answers()}, heroes=("elektra", "leonardo"), bot_player=0)
    g.turn, g.turn_no = 1, 2
    g.begin_turn()
    for p in g.players:
        p.hand.clear()
    foe, e = pair(g, "leonardo", "elektra")
    far = [s for s in sorted(g.board.spaces, reverse=True) if not g.board.share_zone(s, e.pos) and all(f.pos != s for f in g.fighters.values() if f.alive)]
    for h, s in zip(HANDS, far):
        g.fighters[h].pos = s
    e.hp = hp
    for title in hand:
        give(g, 0, title)
    return g, foe, e


@pytest.mark.parametrize("hp", [7, 5])
def test_against_a_big_blow_the_heuristic_defends_with_snakeroot_clan(bprd, hp):
    ai = MedusaAI(0)
    g, foe, e = elektra_table(bprd, ai, hp, ["Snakeroot Clan", "Intercept", "Sai"])
    assert ai.choose_defense(g, foe, e, give(g, 1, "Katana")).title == "Snakeroot Clan"


def test_the_search_defends_with_snakeroot_clan_against_a_big_blow_the_hand_takes(bprd):
    ai = make_bot_ai({"ai": "ismcts", "ai_iterations": 150, "ai_seed": 1})
    ai.me = 0
    g, foe, e = elektra_table(bprd, ai, 7, ["Snakeroot Clan", "Intercept", "Sai"])
    assert ai.choose_defense(g, foe, e, give(g, 1, "Katana")).title == "Snakeroot Clan"


def test_the_bot_swaps_a_hand_in_for_any_blow_that_would_hurt_her_even_a_small_one(bprd):
    g, foe, e = elektra_table(bprd, MedusaAI(0), 7, [])
    res = g.attack(foe, e, give(g, 1, "Turtle power!"), give(g, 0, "Snakeroot Clan"))       # 3 against 1: two points she would take
    assert res.target in HANDS and e.hp == 7


def test_with_no_hand_left_snakeroot_clan_is_not_a_defense_and_the_bot_falls_back_on_the_others(bprd):
    ai = MedusaAI(0)
    g, foe, e = elektra_table(bprd, ai, 7, ["Snakeroot Clan", "Intercept"])
    for h in HANDS:
        g.defeat(g.fighters[h])
    assert ai.choose_defense(g, foe, e, give(g, 1, "Katana")).title == "Intercept"


# ---------------------------------------------------------------- Pandora's Miseries

def pandora_table(bprd, ai, revealed, hand, hp=8):
    """Bullseye (player 1, the bot) at `hp`, next to Pandora (her turn) with `revealed` Miseries out and Hera's Curiosity, Aphrodite's Beauty
    and Hindsight in her hand; Pandora is missing 4 hit points."""
    g = Game.new(bprd, 3, controllers={0: Answers(), 1: ai}, heroes=("bullseye", "pandora"), bot_player=1)
    g.turn, g.turn_no = 0, 2
    g.begin_turn(emit=False)
    for p in g.players:
        p.hand.clear()
    pandora, bullseye = pair(g, "pandora", "bullseye")
    g.fx.set_counter(0, "revealed", revealed)
    bullseye.hp = hp
    pandora.hp = pandora.max_hp - 4
    for title in hand:
        give(g, 1, title)
    for title in ("Hera's Curiosity", "Aphrodite's Beauty", "Hindsight"):
        give(g, 0, title)
    return g, pandora, bullseye


@pytest.mark.parametrize("revealed", [0, 2, 4])
def test_hera_curiosity_is_worth_three_plus_one_per_revealed_misery_in_the_attack_the_bot_expects(bprd, revealed):
    g, pandora, bullseye = pandora_table(bprd, MedusaAI(1), revealed, [])
    hera = next(c for c in g.players[0].full_set if c.title == "Hera's Curiosity")
    assert during_bonus(g, 0, hera) == revealed
    dist = Model(g, 1).committed_attack_dist(pandora, bullseye)
    assert max(v for _, v in dist) == 3 + revealed


def test_the_heal_of_aphrodites_beauty_is_what_a_cancel_defense_stops(bprd):
    g, pandora, _ = pandora_table(bprd, MedusaAI(1), 3, [])
    aphrodite = next(c for c in g.players[0].full_set if c.title == "Aphrodite's Beauty")
    assert after_heal(g, 0, aphrodite) == 3                  # one per revealed Misery, she is missing four
    g.fx.set_counter(0, "revealed", 6)
    assert after_heal(g, 0, aphrodite) == 4                  # never more than the health she is missing


def test_with_many_miseries_out_the_heuristic_cancels_the_effects_and_with_none_it_defends_strong(bprd):
    for revealed, expected in ((0, "Tactical Retreat"), (4, "Feint")):
        ai = MedusaAI(1)
        g, pandora, bullseye = pandora_table(bprd, ai, revealed, ["Feint", "Tactical Retreat"])
        assert ai.choose_defense(g, pandora, bullseye).title == expected, revealed


@pytest.mark.parametrize("seed", [1, 2])
def test_with_many_miseries_out_the_search_cancels_the_effects_too(bprd, seed):
    ai = make_bot_ai({"ai": "ismcts", "ai_iterations": 150, "ai_seed": seed})
    ai.me = 1
    g, pandora, bullseye = pandora_table(bprd, ai, 4, ["Feint", "Tactical Retreat"])
    assert ai.choose_defense(g, pandora, bullseye).title == "Feint"
