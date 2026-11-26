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


# ---------------------------------------------------------------- live game 20261126-193643: a Hand lost in the first life is free

def elektra_vs_pandora(bprd, ai, hand, hp=2, revealed=5):
    """Elektra (player 0, the bot, first life) at `hp`, the four Hand one to a zone, Pandora (human seat, her turn) next to her with `revealed`
    Miseries out and Hera's Curiosity in her hand."""
    g = Game.new(bprd, 3, controllers={0: ai, 1: Answers()}, heroes=("elektra", "pandora"), bot_player=0)
    g.turn, g.turn_no = 1, 2
    g.begin_turn(emit=False)
    for p in g.players:
        p.hand.clear()
    pandora, e = pair(g, "pandora", "elektra")
    far = [s for s in sorted(g.board.spaces, reverse=True) if not g.board.share_zone(s, e.pos) and all(f.pos != s for f in g.fighters.values() if f.alive)]
    for h, s in zip(HANDS, far):
        g.fighters[h].pos = s
    g.fx.set_counter(1, "revealed", revealed)
    e.hp = hp
    for title in hand:
        give(g, 0, title)
    for title in ("Hera's Curiosity", "Hindsight"):
        give(g, 1, title)
    return g, pandora, e


LIVE_HAND = ["Snakeroot Clan", "Whirlwind", "Cloaked In Shadow", "Ninjitsu"]


def test_the_heuristic_defends_with_snakeroot_clan_at_two_health_against_hera_with_five_miseries_out(bprd):
    ai = MedusaAI(0)
    g, pandora, e = elektra_vs_pandora(bprd, ai, LIVE_HAND)
    assert ai.choose_defense(g, pandora, e).title == "Snakeroot Clan"
    assert ai.choose_defense(g, pandora, e, give(g, 1, "Hera's Curiosity", 1)).title == "Snakeroot Clan"


@pytest.mark.parametrize("seed", [1, 2])
def test_the_search_defends_with_snakeroot_clan_in_the_live_situation(bprd, seed):
    ai = make_bot_ai({"ai": "ismcts", "ai_iterations": 150, "ai_seed": seed})
    ai.me = 0
    g, pandora, e = elektra_vs_pandora(bprd, ai, LIVE_HAND)
    assert ai.choose_defense(g, pandora, e, give(g, 1, "Hera's Curiosity", 1)).title == "Snakeroot Clan"


def test_and_the_bot_swaps_so_a_hand_takes_the_blow_and_she_stays_on_the_board(bprd):
    g, pandora, e = elektra_vs_pandora(bprd, MedusaAI(0), LIVE_HAND)
    res = g.attack(pandora, e, give(g, 1, "Hera's Curiosity", 1), give(g, 0, "Snakeroot Clan"))
    assert res.target in HANDS and e.alive and e.hp == 2 and g.fx.counter_value(0, "life") == 0


def test_the_hands_lost_before_her_first_fall_come_back_with_her_all_four(bprd):
    from test_elektra_effects import mk, remove_elektra, resurrect
    g = mk(bprd)
    g.defeat(g.fighters["hand2"])
    g.defeat(g.fighters["hand4"])
    remove_elektra(g)
    resurrect(g, [lambda r: [r.options[0]]] * 8)
    assert all(g.fighters[h].alive and g.fighters[h].pos is not None for h in HANDS)


def test_a_hand_is_free_in_the_first_life_and_costs_a_hit_point_once_resurrected(bprd):
    from sparring.ai_elektra import hand_price
    g, _, e = elektra_vs_pandora(bprd, MedusaAI(0), [])
    hand = g.fighters["hand1"]
    assert hand_price(g, hand, 1.0, 0.9) == 0.0
    g.fx.set_counter(0, "life", 2)
    assert hand_price(g, hand, 1.0, 0.9) == -0.9


def test_with_no_hand_to_swap_with_the_bot_does_not_pick_snakeroot_clan_for_its_value_one(bprd):
    ai = MedusaAI(0)
    g, pandora, e = elektra_vs_pandora(bprd, ai, LIVE_HAND, hp=7)
    for h in HANDS:
        g.defeat(g.fighters[h])
    assert ai.choose_defense(g, pandora, e, give(g, 1, "Hera's Curiosity", 1)).title != "Snakeroot Clan"


# ---------------------------------------------------------------- review of 7564ea8

def resurrected_table(bprd, ai, hp, hand, hands=4):
    """Elektra resurrected (nine health dial, `life` 2) at `hp` with `hand` and `hands` Hand left on the board, Leonardo next to her."""
    g, foe, e = elektra_table(bprd, ai, hp, hand)
    g.fx.set_counter(0, "life", 2)
    e.max_hp = 9
    e.hp = hp
    for h in HANDS[hands:]:
        g.defeat(g.fighters[h])
    return g, foe, e


def pin(g, fid):
    from sparring.effects import modifiers
    modifiers.add_status(g.fx, "cannot_leave_space", owner=1, until={"event": "end_of_turn"}, fid=fid)


def test_a_pinned_elektra_cannot_swap_so_snakeroot_clan_is_a_defense_of_one_and_the_bot_picks_the_better_card(bprd):
    from sparring import ai_elektra
    ai = MedusaAI(0)
    g, foe, e = resurrected_table(bprd, ai, 5, ["Snakeroot Clan", "Sai"])
    pin(g, "elektra")
    assert ai_elektra.snakeroot_hand(g, 0) is None and not ai_elektra.swap_pays(g, e, 5)
    assert ai.choose_defense(g, foe, e, give(g, 1, "Katana")).title == "Sai"


def test_when_every_hand_is_pinned_there_is_nobody_to_swap_with(bprd):
    from sparring import ai_elektra
    ai = MedusaAI(0)
    g, foe, e = resurrected_table(bprd, ai, 5, ["Snakeroot Clan", "Sai"])
    for h in HANDS:
        pin(g, h)
    assert ai_elektra.snakeroot_hand(g, 0) is None
    assert ai.choose_defense(g, foe, e, give(g, 1, "Katana")).title == "Sai"


def test_one_pinned_hand_is_skipped_for_a_free_one(bprd):
    from sparring import ai_elektra
    g, foe, e = resurrected_table(bprd, MedusaAI(0), 5, [])
    pin(g, "hand1")
    assert ai_elektra.snakeroot_hand(g, 0).fid != "hand1"


def test_resurrected_the_last_hand_is_not_spent_to_save_two_hit_points(bprd):
    from sparring import ai_elektra
    ai = MedusaAI(0)
    g, foe, e = resurrected_table(bprd, ai, 9, ["Mesmerize", "Mesmerize", "The Fist", "Snakeroot Clan"], hands=1)
    res = g.attack(foe, e, give(g, 1, "Turtle power!"), give(g, 0, "Snakeroot Clan"))
    assert res.target == "elektra" and g.fighters["hand1"].alive          # played as a plain 1 at most: the last Hand stays
    assert not ai_elektra.swap_pays(g, e, 2) and not ai_elektra.swap_pays(g, e, 4)
    assert ai_elektra.swap_pays(g, e, 5)
    e.hp = 2
    assert ai_elektra.swap_pays(g, e, 2)                      # a blow that would defeat her: the Hand goes
    assert ai_elektra.hand_price(g, g.fighters["hand1"], 1.0, 0.9) == -ai_elektra.LAST_HAND


def test_resurrected_with_several_hands_the_swap_still_pays_for_any_blow(bprd):
    from sparring import ai_elektra
    g, foe, e = resurrected_table(bprd, MedusaAI(0), 9, [], hands=2)
    assert ai_elektra.swap_pays(g, e, 2) and ai_elektra.hand_price(g, g.fighters["hand1"], 1.0, 0.9) == -0.9


def test_a_tie_does_not_throw_a_hand_away_in_the_first_life():
    from sparring.ai_elektra import prefer_snakeroot
    tie = [{"move": ["defend", "Snakeroot Clan"], "score": -1.7}, {"move": ["defend", "Ninjitsu"], "score": -1.7}]
    assert not prefer_snakeroot(tie, "Ninjitsu", True)
    live = [{"move": ["defend", "Snakeroot Clan"], "score": -0.5}, {"move": ["defend", "Cloaked In Shadow"], "score": -1.7}]
    assert prefer_snakeroot(live, "Cloaked In Shadow", True)


def test_the_search_journal_says_when_the_heuristic_overrode_it(bprd):
    ai = make_bot_ai({"ai": "ismcts", "ai_iterations": 150, "ai_seed": 1})
    ai.me = 0
    g, pandora, e = elektra_vs_pandora(bprd, ai, LIVE_HAND)
    hera = give(g, 1, "Hera's Curiosity", 1)
    card = ai.choose_defense(g, pandora, e, hera)
    assert card.title == "Snakeroot Clan"
    assert ai._defense_search_journal(g, pandora, e, hera, card, None)["chosen"].get("via") == "snakeroot override (heuristic)"


def test_a_face_up_aphrodite_counts_her_heal_so_the_bot_cancels_it_with_feint(bprd):
    ai = MedusaAI(1)
    g, pandora, bullseye = pandora_table(bprd, ai, 4, ["Feint", "Tactical Retreat"])
    assert ai.choose_defense(g, pandora, bullseye, give(g, 0, "Aphrodite's Beauty")).title == "Feint"


def test_a_face_up_card_that_cannot_be_canceled_keeps_its_during_bonus(bprd, monkeypatch):
    ai = MedusaAI(1)
    g, pandora, bullseye = pandora_table(bprd, ai, 4, ["Feint", "Tactical Retreat"])
    hera = give(g, 0, "Hera's Curiosity", 1)
    assert ai.choose_defense(g, pandora, bullseye, hera).title == "Feint"               # canceled: a 3 against a 2
    monkeypatch.setattr("sparring.ai_medusa.is_uncancelable", lambda *a, **k: True)
    assert ai.choose_defense(g, pandora, bullseye, hera).title == "Tactical Retreat"    # the 7 stands: Feint is only a 2


def test_resurrected_intercept_reveals_a_sai_for_its_five(bprd):
    g, foe, e = resurrected_table(bprd, MedusaAI(0), 9, ["Intercept", "Sai"])
    res = g.attack(foe, e, give(g, 1, "Katana"), next(c for c in g.players[0].hand if c.title == "Intercept"))
    assert res.def_value == 5 and res.damage == 1


def test_first_life_intercept_asks_nothing_and_stays_a_three(bprd):
    g, foe, e = elektra_table(bprd, MedusaAI(0), 9, ["Intercept", "Sai"])
    res = g.attack(foe, e, give(g, 1, "Katana"), next(c for c in g.players[0].hand if c.title == "Intercept"))
    assert res.def_value == 3


def test_sinbads_voyage_is_counted_once_not_twice(bprd):
    from sparring import ai_sinbad
    from test_sinbad_effects import VOYAGES, mk, to_discard
    g = mk(bprd)
    to_discard(g, 0, *VOYAGES[:3])
    card = next(c for c in g.players[0].full_set if c.title == VOYAGES[-1])
    assert during_bonus(g, 0, card) == 0
    fn = Model(g, 1).attack_value_fn(g.hero(0), 0)
    assert fn(card) == card.value + ai_sinbad.voyage_count(g, 0)


def test_rosies_full_metal_adds_one_per_active_upgrade_as_its_text_says(bprd):
    from test_rosie_the_riveter_effects import mk
    g = mk(bprd)
    card = next(c for c in g.players[0].full_set if c.title == "Full Metal")
    g.fx.set_counter(0, "upgrades", 3)
    assert during_bonus(g, 0, card) == 3
    assert Model(g, 1).attack_value_fn(g.hero(0), 0)(card) == card.value + 3
