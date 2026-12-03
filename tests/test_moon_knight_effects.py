"""Moon Knight on the interpreter, bot side (player 0 plays Moon Knight, the controllers answer): the identity cycle, what each identity
changes, and every card of the deck with the numbers printed on it (sheet 550, read from the image on 2026-12-03). The human side
(panel, FakeTTS) is in tests/test_moon_knight_human.py and the full games in tests/test_moon_knight_matrix.py."""
from __future__ import annotations

import pytest

from conftest import give
from sparring.state import Game
from test_bigfoot_effects import Answers
from test_effects_combat import hand_filler, hp, pair, put_adjacent

TRAINING = "B.P.R.D. Training"        # Hellboy's defense of value 3
MK, KHONSHU, MR = "Moon Knight", "Khonshu", "Mr. Knight"


def mk(bprd, foe="hellboy", seed=3, turn=0):
    """Moon Knight = player 0 (the bot), `foe` = player 1; the turn is `turn`'s, empty hands, no start-of-turn trigger fired yet."""
    ctl = {0: Answers(), 1: Answers()}
    g = Game.new(bprd, seed, controllers=ctl, heroes=("moon-knight", foe), bot_player=0)
    g.turn, g.turn_no = turn, 2
    g.begin_turn(emit=False)
    for p in g.players:
        p.hand.clear()
    return g


def become(g, identity, player=0):
    """Sets the identity directly (the counter the cycle advances)."""
    g.fx.set_counter(player, "identity", [MK, KHONSHU, MR].index(identity))


def fight(g, title, foe_card=None):
    mk_, rival = pair(g, "moonknight", "hellboy")
    attack = give(g, 0, title)
    defense = give(g, 1, foe_card) if foe_card else None
    return g.attack(mk_, rival, attack, defense), mk_, rival


# ---------------------------------------------------------------- the figures and the sheet

def test_moon_knight_is_interpreted_and_has_the_printed_figures(bprd):
    g = mk(bprd)
    assert "moon-knight" in g.fx.dsl_heroes
    assert [f.fid for f in g.own(0)] == ["moonknight"]
    hero = g.fighters["moonknight"]
    assert (hero.hp, hero.move, hero.ranged, hero.name) == (16, 3, False, "Moon Knight")
    deck = g.players[0].full_set
    assert len(deck) == 30 and deck[0].card_id == 55000 and deck[-1].card_id == 55029


def test_the_sheet_follows_the_image(bprd):
    deck = {c.card_id: c for c in mk(bprd).players[0].full_set}
    by_idx = lambda i: deck[55000 + i]
    rows = [(0, "I'm Not Real", "attack", 4, 2), (3, "That's Why I Always Win", "attack", 3, 2), (6, "That's The Part I Like", "versatile", 3, 2),
            (8, "Let Your Insanity Guide You", "versatile", 1, 2), (10, "A Totally Sane Thing To Do", "versatile", 2, 1),
            (13, "Feint", "versatile", 2, 1), (16, "Fist of Khonshu", "versatile", 3, 2), (18, "Good Enough For Us", "versatile", 4, 1),
            (20, "Past and Present Intermingle", "versatile", 2, 2), (23, "We're All In This Together", "defense", 3, 2),
            (26, "Madness Will Keep You Alive", "scheme", None, 3), (28, "Travelers of The Night", "scheme", None, 3)]
    assert [(by_idx(i).title, by_idx(i).type, by_idx(i).value, by_idx(i).boost) for i, *_ in rows] == [r[1:] for r in rows]
    assert {c.fighter for c in deck.values()} == {"any"}


# ---------------------------------------------------------------- the identity cycle

def test_he_starts_as_moon_knight_and_the_cycle_follows_the_order_at_the_end_of_each_turn(bprd):
    g = mk(bprd)
    seen = [g.form(0)]
    for _ in range(4):
        g.turn = 0
        g.end_turn()
        seen.append(g.form(0))
    assert seen == [MK, KHONSHU, MR, MK, KHONSHU]


def test_the_rivals_end_of_turn_does_not_change_his_identity(bprd):
    g = mk(bprd, turn=1)
    g.end_turn()
    assert g.form(0) == MK


def test_the_change_is_the_next_identity_for_the_rivals_turn_too(bprd):
    """He changes at the END of his turn, so the rival fights the identity that follows: after a Khonshu turn, Mr. Knight."""
    g = mk(bprd)
    become(g, KHONSHU)
    g.end_turn()
    assert g.turn == 1 and g.form(0) == MR


def test_the_identity_is_part_of_a_clone_and_of_a_saved_game(bprd):
    g = mk(bprd)
    become(g, MR)
    assert g.clone().form(0) == MR
    assert g.form(1) is None or g.form(1) != MR


# ---------------------------------------------------------------- Moon Knight: move 2 at the start of the turn

def test_as_moon_knight_he_may_move_up_to_2_spaces_at_the_start_of_his_turn(bprd):
    g = mk(bprd)
    hero = g.fighters["moonknight"]
    far = sorted(s for s in g.board.spaces if g.board.distance(hero.pos, s) == 2 and s not in g.occupied(0) | g.occupied(1))
    g.controllers[0].queue = [[far[0]]]
    g.start_first_turn()
    assert hero.pos == far[0]


def test_as_khonshu_or_mr_knight_there_is_no_start_of_turn_move(bprd):
    for identity in (KHONSHU, MR):
        g = mk(bprd)
        become(g, identity)
        start = g.fighters["moonknight"].pos
        g.start_first_turn()
        assert g.fighters["moonknight"].pos == start and not [r for r in g.controllers[0].requests if r.kind == "space"]


# ---------------------------------------------------------------- Khonshu: +2 to his attacks, no effect damage

def test_as_khonshu_every_attack_card_is_worth_2_more(bprd):
    g = mk(bprd)
    become(g, KHONSHU)
    res, _, hellboy = fight(g, "I'm Not Real", TRAINING)             # 4 + 2 against 3: 3 damage
    assert hp(g, "hellboy") == [18 - 3]


def test_as_moon_knight_the_same_attack_is_worth_its_printed_value(bprd):
    g = mk(bprd)
    fight(g, "I'm Not Real", TRAINING)                               # 4 against 3: 1 damage
    assert hp(g, "hellboy") == [17]


def test_khonshus_bonus_reaches_a_versatile_card_played_as_an_attack(bprd):
    g = mk(bprd)
    become(g, KHONSHU)
    fight(g, "Feint", TRAINING)                                      # 2 + 2 against 3: 1 damage
    assert hp(g, "hellboy") == [17]


def test_khonshu_takes_no_effect_damage_but_takes_combat_damage_and_exhaustion(bprd):
    g = mk(bprd)
    hero = g.fighters["moonknight"]
    become(g, KHONSHU)
    assert g.damage(hero, 3, "effect") == 0 and hero.hp == 16
    assert g.damage(hero, 2, "combat") == 2 and hero.hp == 14
    assert g.damage(hero, 1, "exhaustion") == 1 and hero.hp == 13
    become(g, MR)
    assert g.damage(hero, 3, "effect") == 3 and hero.hp == 10


def test_khonshu_does_not_shield_his_rivals_from_his_own_effect_damage(bprd):
    g = mk(bprd)
    become(g, KHONSHU)
    _, hero, hellboy = fight(g, "A Totally Sane Thing To Do")        # no defense: 2 + 2 combat damage, then 2 effect damage to both
    assert hero.hp == 16 and hellboy.hp == 18 - 4 - 2


# ---------------------------------------------------------------- Mr. Knight: +1 to his defense values

def attack_hero(g, foe_card="Right Hand Of Doom"):
    """Hellboy (value 4) hits Moon Knight, who defends with We're All In This Together (3)."""
    hero, rival = pair(g, "moonknight", "hellboy")
    g.turn = 1
    g.actions_left = 2
    defense = give(g, 0, "We're All In This Together")
    return g.attack(rival, hero, give(g, 1, foe_card), defense), hero


def test_as_mr_knight_his_defense_is_worth_1_more(bprd):
    g = mk(bprd)
    become(g, MR)
    _, hero = attack_hero(g)                                         # 4 against 3 + 1: nothing gets through
    assert hero.hp == 16


def test_as_moon_knight_the_same_defense_is_worth_its_printed_value(bprd):
    g = mk(bprd)
    _, hero = attack_hero(g)                                         # 4 against 3: 1 damage
    assert hero.hp == 15


def test_mr_knights_bonus_is_not_added_to_his_attacks(bprd):
    g = mk(bprd)
    become(g, MR)
    fight(g, "I'm Not Real", TRAINING)
    assert hp(g, "hellboy") == [17]


# ---------------------------------------------------------------- I'm Not Real

def test_im_not_real_changes_to_the_next_identity_when_the_owner_says_yes(bprd):
    g = mk(bprd)
    g.controllers[0].queue = [[True]]
    fight(g, "I'm Not Real", TRAINING)
    assert g.form(0) == KHONSHU


def test_im_not_real_declined_leaves_the_identity(bprd):
    g = mk(bprd)
    g.controllers[0].queue = [[False]]
    fight(g, "I'm Not Real", TRAINING)
    assert g.form(0) == MK


def test_the_combat_is_fought_as_the_old_identity_and_the_turn_still_ends_with_a_change(bprd):
    g = mk(bprd)
    become(g, KHONSHU)
    g.controllers[0].queue = [[True]]
    fight(g, "I'm Not Real", TRAINING)                               # 4 + 2 (Khonshu while it was fought) - 3
    assert hp(g, "hellboy") == [15] and g.form(0) == MR
    g.end_turn()
    assert g.form(0) == MK                                           # the ability changes him once more at the end of the turn


def test_a_feint_against_im_not_real_cancels_the_change(bprd):
    g = mk(bprd, foe="bigfoot")
    hero, rival = pair(g, "moonknight", "bigfoot")
    g.controllers[0].queue = [[True]]
    g.attack(hero, rival, give(g, 0, "I'm Not Real"), give(g, 1, "Feint"))
    assert g.form(0) == MK and g.controllers[0].queue == [[True]]


# ---------------------------------------------------------------- the other cards

def test_thats_why_i_always_win_may_be_boosted_and_the_boost_is_spent(bprd):
    from sparring.effects.model import load_effects
    assert load_effects("moon-knight").cards["That's Why I Always Win"].may_boost
    g = mk(bprd)
    hero, rival = pair(g, "moonknight", "hellboy")
    attack, defense = give(g, 0, "That's Why I Always Win"), give(g, 1, TRAINING)
    spare = give(g, 0, "Fist of Khonshu")                            # BOOST 2
    g.controllers[0].boost = spare
    g.attack(hero, rival, attack, defense)
    assert spare in g.players[0].discard and rival.hp == 18 - (3 + 2 - 3)


def test_let_your_insanity_guide_you_discards_the_top_card_and_draws_its_boost(bprd):
    g = mk(bprd)
    hero, rival = pair(g, "moonknight", "hellboy")
    attack, defense = give(g, 0, "Let Your Insanity Guide You"), give(g, 1, TRAINING)
    top, deck = g.players[0].deck[0], len(g.players[0].deck)
    g.attack(hero, rival, attack, defense)
    assert top in g.players[0].discard and len(g.players[0].hand) == top.boost
    assert len(g.players[0].deck) == deck - 1 - top.boost


def test_let_your_insanity_guide_you_with_an_empty_deck_draws_nothing(bprd):
    g = mk(bprd)
    g.players[0].deck.clear()
    fight(g, "Let Your Insanity Guide You", TRAINING)
    assert not g.players[0].hand


def test_a_totally_sane_thing_to_do_hits_both_fighters_when_the_owner_says_yes(bprd):
    g = mk(bprd)
    g.controllers[0].queue = [[True]]
    _, hero, hellboy = fight(g, "A Totally Sane Thing To Do")        # 2 combat damage to Hellboy, then 2 to both
    assert hero.hp == 14 and hellboy.hp == 18 - 2 - 2


def test_a_totally_sane_thing_to_do_declined_deals_only_the_combat_damage(bprd):
    g = mk(bprd)
    g.controllers[0].queue = [[False]]
    _, hero, hellboy = fight(g, "A Totally Sane Thing To Do")
    assert hero.hp == 16 and hellboy.hp == 16


def test_fist_of_khonshu_moves_the_opposing_fighter_only_when_he_won(bprd):
    g = mk(bprd)
    hero, rival = pair(g, "moonknight", "hellboy")
    far = max(g.board.spaces, key=lambda s: g.board.distance(rival.pos, s) if g.board.distance(rival.pos, s) <= 4 else -1)
    g.controllers[0].queue = [[far]]
    g.attack(hero, rival, give(g, 0, "Fist of Khonshu"), None)
    assert rival.pos == far
    g = mk(bprd)
    hero, rival = pair(g, "moonknight", "hellboy")
    here = rival.pos
    g.controllers[0].queue = [[far]]
    g.attack(hero, rival, give(g, 0, "Fist of Khonshu"), give(g, 1, "B.P.R.D. Training"))      # 3 against 3: the defender wins the tie
    assert rival.pos == here


def test_good_enough_for_us_draws_2_and_costs_2_damage(bprd):
    g = mk(bprd)
    g.controllers[0].queue = [[True]]
    _, hero, _ = fight(g, "Good Enough For Us", TRAINING)
    assert len(g.players[0].hand) == 2 and hero.hp == 14


def test_good_enough_for_us_as_khonshu_costs_nothing(bprd):
    g = mk(bprd)
    become(g, KHONSHU)
    g.controllers[0].queue = [[True]]
    _, hero, _ = fight(g, "Good Enough For Us", TRAINING)
    assert len(g.players[0].hand) == 2 and hero.hp == 16


def test_good_enough_for_us_declined_draws_and_takes_nothing(bprd):
    g = mk(bprd)
    g.controllers[0].queue = [[False]]
    _, hero, _ = fight(g, "Good Enough For Us", TRAINING)
    assert not g.players[0].hand and hero.hp == 16


def test_past_and_present_adds_the_boost_of_the_top_card_of_the_discard_pile(bprd):
    g = mk(bprd)
    dead = next(c for c in g.players[0].deck if c.boost == 3)
    g.players[0].deck.remove(dead)
    g.players[0].discard.append(dead)
    fight(g, "Past and Present Intermingle", TRAINING)               # 2 + 3 against 3: 2 damage
    assert hp(g, "hellboy") == [16]


def test_past_and_present_with_an_empty_pile_adds_nothing(bprd):
    g = mk(bprd)
    fight(g, "Past and Present Intermingle", TRAINING)               # 2 against 3: nothing gets through
    assert hp(g, "hellboy") == [18]


def test_were_all_in_this_together_draws_a_card_only_when_he_won_the_combat(bprd):
    g = mk(bprd)
    hero, rival = pair(g, "moonknight", "hellboy")
    g.turn = 1
    g.actions_left = 2
    g.attack(rival, hero, give(g, 1, "Right Hand Of Doom"), give(g, 0, "We're All In This Together"))
    assert len(g.players[0].hand) == 0 and hero.hp == 15            # 4 against 3: he took the damage
    g = mk(bprd)
    become(g, MR)
    hero, rival = pair(g, "moonknight", "hellboy")
    g.turn = 1
    g.actions_left = 2
    g.attack(rival, hero, give(g, 1, "Right Hand Of Doom"), give(g, 0, "We're All In This Together"))
    assert len(g.players[0].hand) == 1 and hero.hp == 16            # 4 against 3 + 1 as Mr. Knight: he won


def test_madness_will_keep_you_alive_heals_2_and_gains_an_action_if_he_started_elsewhere(bprd):
    g = mk(bprd)
    hero = g.fighters["moonknight"]
    g.fx.turn_start_pos["moonknight"] = hero.pos
    hero.hp = 10
    card = give(g, 0, "Madness Will Keep You Alive")
    g.play_scheme(0, hero, card)
    assert hero.hp == 12 and g.actions_left == 1                     # no move: the action is spent and nothing is gained
    g = mk(bprd)
    hero = g.fighters["moonknight"]
    g.fx.turn_start_pos["moonknight"] = next(s for s in g.board.spaces if s != hero.pos)
    hero.hp = 10
    g.play_scheme(0, hero, give(g, 0, "Madness Will Keep You Alive"))
    assert hero.hp == 12 and g.actions_left == 2


def test_travelers_of_the_night_moves_4_through_opposing_fighters_and_gains_an_action(bprd):
    g = mk(bprd)
    hero, rival = pair(g, "moonknight", "hellboy")
    free = sorted(s for s in g.board.spaces if s not in g.occupied(0) | g.occupied(1))
    dest = max((s for s in free if g.board.distance(hero.pos, s) <= 4), key=lambda s: g.board.distance(hero.pos, s))
    g.controllers[0].queue = [[dest]]
    g.play_scheme(0, hero, give(g, 0, "Travelers of The Night"))
    assert hero.pos == dest and g.actions_left == 2


def test_his_feint_cancels_the_effects_of_the_rivals_card(bprd):
    g = mk(bprd)
    hero, rival = pair(g, "moonknight", "hellboy")
    g.turn = 1
    g.actions_left = 2
    g.attack(rival, hero, give(g, 1, "Right Hand Of Doom"), give(g, 0, "Feint"))      # Hellboy's AFTER (move an adjacent fighter) never asks
    assert not g.controllers[1].requests
    g = mk(bprd)
    hero, rival = pair(g, "moonknight", "hellboy")
    g.turn = 1
    g.actions_left = 2
    g.attack(rival, hero, give(g, 1, "Right Hand Of Doom"), give(g, 0, "We're All In This Together"))
    assert g.controllers[1].requests


def test_thats_the_part_i_like_discards_one_of_the_top_3_and_puts_the_other_2_back_when_he_won(bprd):
    g = mk(bprd)
    hero, rival = pair(g, "moonknight", "hellboy")
    attack = give(g, 0, "That's The Part I Like")
    top3 = list(g.players[1].deck[:3])
    g.controllers[0].queue = [[True], [top3[1].card_id], [top3[2].card_id, top3[0].card_id]]
    discard = len(g.players[1].discard)
    g.attack(hero, rival, attack, None)
    assert g.players[1].discard[discard:] == [top3[1]]
    assert g.players[1].deck[:2] == [top3[2], top3[0]]


def test_thats_the_part_i_like_does_nothing_when_he_lost_the_combat(bprd):
    g = mk(bprd)
    hero, rival = pair(g, "moonknight", "hellboy")
    attack, defense = give(g, 0, "That's The Part I Like"), give(g, 1, TRAINING)
    g.controllers[0].queue = [[True]]
    g.attack(hero, rival, attack, defense)                           # 3 against 3: a tie, the defender won
    assert g.players[1].discard == [defense] and g.controllers[0].queue == [[True]]
