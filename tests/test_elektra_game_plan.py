"""Elektra's game plan (sparring/ai_elektra.py, Ivan 26/11/2026): the two Mesmerize and one The Fist are kept for the resurrected combo, and
nothing else of her hand is held back: she attacks with every other card, with Elektra and with the Hand."""
from __future__ import annotations

import random

import pytest

from sparring import ai_elektra
from sparring.ai_medusa import MedusaAI, discard_cut, held_for_plan
from sparring.search.adapter import HERO_EVAL, RESOLUTION, EngineState, EvalWeights, Knowledge, hero_weights
from sparring.search.controller import IsmctsMedusa
from sparring.search.ismcts import SearchConfig
from conftest import give
from test_elektra_effects import HANDS, mk, remove_elektra, spread

FULL = ["Ninjitsu", "Sai", "Hands of Red", "Whirlwind", "Mystic Assassin", "Cloaked In Shadow"]       # one under the limit of seven
ORDINARY = ["Sai", "Mystic Assassin", "Hands of Red", "Whirlwind", "Ninjitsu", "Snakeroot Clan"]


def second_life(bprd, foe="liz-sherman"):
    """Resurrected, her turn, empty hands: Elektra and the four Hand on the board."""
    g = mk(bprd, foe=foe)
    spread(g)
    g.fx.set_counter(0, "life", ai_elektra.RESURRECTED)
    g.hero(0).max_hp = g.hero(0).hp = 9
    return g


def held(g):
    return sorted(c.title for c in g.players[0].hand if ai_elektra.holds(g, 0, c))


def test_first_life_she_keeps_both_mesmerize_and_one_fist_and_nothing_else(bprd):
    g = mk(bprd)
    spread(g)
    for title in ORDINARY:
        give(g, 0, title)
    give(g, 0, "Mesmerize"), give(g, 0, "Mesmerize", 1), give(g, 0, "The Fist")
    assert held(g) == ["Mesmerize", "Mesmerize", "The Fist"]
    give(g, 0, "The Fist", 1)
    assert held(g) == ["Mesmerize", "Mesmerize"], "with two The Fist in the hand one of them is hers to attack with"


def test_no_gate_ever_holds_an_ordinary_card_in_either_life(bprd):
    for g in (mk(bprd), second_life(bprd)):
        spread(g)
        cards = [give(g, 0, title) for title in ORDINARY]
        give(g, 0, "Mesmerize"), give(g, 0, "The Fist")
        assert not any(ai_elektra.holds(g, 0, c) or held_for_plan(g, 0, c, g.players[0].hand) for c in cards)


def test_the_gates_are_hers_alone(bprd):
    g = mk(bprd)
    assert not any(ai_elektra.holds(g, 1, c) or ai_elektra.combo_piece(g, 1, c) for c in g.players[1].full_set)


def test_resurrected_with_the_combo_in_hand_the_mesmerize_go_first_and_the_fist_waits_for_them(bprd):
    g = second_life(bprd)
    first, _ = give(g, 0, "Mesmerize"), give(g, 0, "Mesmerize", 1)
    give(g, 0, "The Fist")
    assert ai_elektra.combo_ready(g, 0) and held(g) == ["The Fist"]
    g.players[0].hand.remove(first)
    g.players[0].discard.append(first)
    assert held(g) == ["The Fist"], "one Mesmerize still to play"
    g.players[0].discard.append(g.players[0].hand.pop(0))
    assert held(g) == [], "the rival's defenses are gone: the Hand strike with The Fist"


def test_resurrected_she_waits_for_a_piece_still_in_the_deck_but_not_for_one_in_the_discard_pile(bprd):
    g = second_life(bprd)
    give(g, 0, "Mesmerize"), give(g, 0, "The Fist")
    assert not ai_elektra.combo_ready(g, 0) and held(g) == ["Mesmerize", "The Fist"]
    other = next(c for c in g.players[0].deck if c.title == "Mesmerize")
    g.players[0].deck.remove(other)
    g.players[0].discard.append(other)
    assert ai_elektra.combo_ready(g, 0) and held(g) == ["The Fist"]


def test_resurrected_without_a_hand_on_the_board_there_is_no_combo_to_wait_with(bprd):
    g = second_life(bprd)
    for h in HANDS:
        g.fighters[h].alive, g.fighters[h].pos = False, None
    give(g, 0, "Mesmerize"), give(g, 0, "Mesmerize", 1), give(g, 0, "The Fist")
    assert not ai_elektra.combo_ready(g, 0)


def test_resurrected_and_waiting_with_the_hand_about_full_she_plays_mesmerize_instead_of_losing_it(bprd):
    g = second_life(bprd)
    give(g, 0, "Mesmerize"), give(g, 0, "The Fist")
    for title in ORDINARY[:3]:
        give(g, 0, title)
    assert "Mesmerize" in held(g)
    limit = g.fx.hand_limit(0, g.hand_cap(0))
    for title in ORDINARY[3:3 + limit - 1 - len(g.players[0].hand)]:
        give(g, 0, title)
    assert len(g.players[0].hand) == limit - 1 and held(g) == ["The Fist"]


def test_the_hand_limit_throws_the_combo_away_last(bprd):
    """Live 26/11/2026: over the limit, the bot discarded both Mesmerize. Even priced the cheapest of the hand they stay."""
    g = second_life(bprd)
    combo = [give(g, 0, "Mesmerize"), give(g, 0, "Mesmerize", 1), give(g, 0, "The Fist")]
    rest = [give(g, 0, title) for title in ORDINARY]
    for n in (1, 2, 3):
        out = discard_cut(g, 0, g.players[0].hand, lambda c: 0 if c in combo else 9, n)
        assert len(out) == n and all(c in rest for c in out), [c.title for c in out]


def test_mesmerize_takes_the_rival_s_best_defense_first(bprd):
    g = second_life(bprd, foe="leonardo")
    cards = sorted(g.players[1].full_set, key=lambda c: ai_elektra.discard_key(g, 0, c))
    defenders = [c for c in g.players[1].full_set if c.can_defend]
    assert cards[0].can_defend and cards[0].value == max(c.value or 0 for c in defenders)
    assert not any(c.can_defend for c in cards[len(defenders):])


# ---------------------------------------------------------------- aggressive (Ivan 26/11/2026: "hazla mas agresiva")

def test_her_profile_fears_the_blows_on_her_no_more_than_any_other_hero_does():
    assert "elektra" not in HERO_EVAL and hero_weights(EvalWeights(**RESOLUTION), "elektra").caution == RESOLUTION["caution"]


def search_state(g, observer=0):
    return EngineState(g, observer=observer, knowledge=Knowledge.from_game(g, observer), weights=EvalWeights(**RESOLUTION))


def rival_in_the_far_corner(g):
    """Liz Sherman away from where `spread` leaves Elektra and the Hand: none of them reaches her."""
    liz = g.hero(1)
    liz.pos = min(s for s in g.board.spaces if all(f.pos != s for f in g.fighters.values()))
    return liz


def a_hand_beside_the_rival(bprd, cards, actions=1, resurrected=True):
    """Her turn with `actions` left, The Hand 1 next to Liz Sherman and everyone else of hers far away, `cards` in her hand."""
    g = second_life(bprd) if resurrected else mk(bprd, foe="liz-sherman")
    spread(g)
    liz = rival_in_the_far_corner(g)
    g.fighters["hand1"].pos = min(g.board.adj[liz.pos])
    for title in cards:
        give(g, 0, title, sum(1 for c in g.players[0].hand if c.title == title))
    g.actions_left = actions
    return g


def kinds(g, observer=0):
    return {m[0] for m in search_state(g, observer).legal_moves()}


@pytest.mark.parametrize("resurrected", [False, True])
def test_with_a_blow_to_land_her_last_action_is_never_a_walk(bprd, resurrected):
    """Live 26/11/2026: resurrected she maneuvered twice a turn for seven turns holding Mystic Assassin, Sai, Hands of Red and Whirlwind."""
    g = a_hand_beside_the_rival(bprd, FULL, resurrected=resurrected)
    assert kinds(g) == {"attack"}
    g.actions_left = 2
    assert kinds(g) == {"attack", "maneuver"}, "with an action to spare she may walk first"


def test_with_room_in_the_hand_for_what_a_walk_draws_the_search_decides(bprd):
    g = a_hand_beside_the_rival(bprd, FULL[:-1])
    assert not ai_elektra.presses(g, 0) and kinds(g) == {"attack", "maneuver"}


def test_the_fist_she_holds_for_the_combo_is_not_a_blow_to_land_and_a_second_one_is(bprd):
    g = a_hand_beside_the_rival(bprd, ["Mesmerize", "The Fist", "Intercept", "Sai", "Hands of Red", "Whirlwind"], resurrected=False)
    assert ai_elektra.presses(g, 0) and kinds(g) == {"maneuver"}, "the Hand play only The Fist and Ninjitsu, and Elektra is out of reach"
    give(g, 0, "The Fist", 1)
    assert kinds(g) == {"attack"}


def test_as_a_rival_she_is_not_pressed(bprd):
    g = a_hand_beside_the_rival(bprd, FULL)
    assert kinds(g, observer=1) == {"attack", "maneuver"}


def blows_after_each_walk(g):
    """For every placement the search offers after an unboosted Maneuver: whether one of hers can attack from there."""
    state = search_state(g)
    assert not state._attack_moves(0), "nobody reaches Liz Sherman from where the Resurrect left them"
    state.apply(("maneuver", None))
    out = []
    for move in state.legal_moves():
        after = state.clone()
        after.apply(move)
        out.append(bool(after.game.turn == 0 and after._attack_moves(0)))
    return out


def test_the_walk_of_her_first_action_ends_where_one_of_hers_can_strike(bprd):
    g = second_life(bprd)
    liz = rival_in_the_far_corner(g)
    g.fighters["hand1"].pos = min(s for near in g.board.adj[liz.pos] for s in g.board.adj[near] if s not in g.board.adj[liz.pos] and s != liz.pos)     # two steps away
    for title in FULL:
        give(g, 0, title)
    g.actions_left = 2
    first = blows_after_each_walk(g)
    assert first and all(first)
    g.actions_left = 1
    assert not any(blows_after_each_walk(g)), "the walk of her last action is judged as an end of turn, as before"


def test_a_scheme_known_in_the_rival_s_hand_does_not_break_the_search_while_she_is_off_the_board(bprd):
    """Live 26/11/2026 against Liz Sherman: off the board Elektra has 0 health and no space, so any scheme the bot had seen in the rival's
    hand passed for a lethal one and the check of the shared zone raised KeyError(None) in every rollout that took her out: the heuristic
    played her whole first life (8 fallbacks of 21 decisions)."""
    g = mk(bprd, foe="liz-sherman", turn=1)
    remove_elektra(g)
    g.turn, g.actions_left = 1, 2
    g.observe_hand(0, [give(g, 1, "Fight Or Flight")])
    state = EngineState(g, observer=0, knowledge=Knowledge.from_game(g, 0), weights=EvalWeights(**RESOLUTION))
    state.determinize(0, random.Random(0))
    assert state.lethal_reply() is None
