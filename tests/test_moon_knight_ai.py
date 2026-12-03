"""How the bot plays Moon Knight: the search sees the identity cycle (Khonshu's +2, Mr. Knight's +1 in the threat on him, Moon Knight's free
steps), I'm Not Real's change is priced (sparring/ai_moonknight.py) and whole games with the heuristic and the search AI in both seats.
The engine side of the identity is in tests/test_moon_knight_effects.py."""
from __future__ import annotations

import pytest

from conftest import give
from sparring import ai_moonknight, sim
from sparring.ai_effects import EffectAI
from sparring.effects.choose import ChoiceRequest
from sparring.guard import free_steps
from sparring.search.adapter import RESOLUTION, EngineState, EvalWeights, Knowledge, hero_weights
from sparring.search.controller import make_bot_ai
from test_effects_combat import pair
from test_moon_knight_effects import KHONSHU, MK, MR, become, mk


def leaf(g, p=0):
    weights = hero_weights(EvalWeights(**RESOLUTION), g.players[p].hero.slug, frozenset(RESOLUTION))
    return EngineState(g, observer=p, knowledge=Knowledge.from_game(g, p), weights=weights)


def change_request(g):
    """What the interpreter asks Moon Knight's player after I'm Not Real: change identity (yes) or not."""
    card = give(g, 0, "I'm Not Real")
    return ChoiceRequest("optional", 0, [True, False], key="after/0:0", prompt="", card_id=card.card_id, card_owner=0, extra={})


def answer(g):
    return EffectAI(0).choose_effect(g, change_request(g))


# ---------------------------------------------------------------- the search sees the identity

def test_the_threat_on_him_is_smaller_as_mr_knight_because_each_defense_is_worth_one_more(bprd):
    g = mk(bprd, turn=1)
    hero, rival = pair(g, "moonknight", "hellboy")
    for title in ("We're All In This Together", "We're All In This Together"):
        give(g, 0, title)
    for _ in range(3):
        give(g, 1, "Right Hand Of Doom")
    plain = leaf(g)._blows_on(0, hero)
    become(g, MR)
    shielded = leaf(g)._blows_on(0, hero)
    assert plain is not None and shielded is not None and shielded[0] < plain[0]


def test_his_side_of_the_leaf_is_worth_more_as_mr_knight_when_the_rival_is_about_to_hit_him(bprd):
    g = mk(bprd, turn=1)
    pair(g, "moonknight", "hellboy")
    give(g, 0, "We're All In This Together")
    for _ in range(3):
        give(g, 1, "Right Hand Of Doom")
    base = leaf(g)._side_value(0)
    become(g, MR)
    assert leaf(g)._side_value(0) > base


def test_moon_knights_start_of_turn_steps_count_for_his_reach_only_as_moon_knight(bprd):
    g = mk(bprd)
    hero = g.fighters["moonknight"]
    assert free_steps(g, hero) == 2
    for identity in (KHONSHU, MR):
        become(g, identity)
        assert free_steps(g, hero) == 0


def test_as_moon_knight_the_rival_is_more_exposed_to_him_because_he_walks_2_more_before_his_actions(bprd):
    """Five spaces away: 3 steps do not reach a space next to him but 3 + 2 do: only as Moon Knight is the rival in danger from him."""
    g = mk(bprd, turn=1)
    hero, rival = pair(g, "moonknight", "hellboy")
    far = sorted((s for s in g.board.spaces if s not in (hero.pos, rival.pos) and g.board.distance(rival.pos, s) == 5), key=lambda s: -s)
    assert far
    hero.pos = far[0]
    for _ in range(3):
        give(g, 0, "I'm Not Real")
    as_moon_knight = leaf(g, 1).threat(1)[0]
    become(g, MR)                                    # no attack bonus either: only the start-of-turn steps differ
    assert as_moon_knight > leaf(g, 1).threat(1)[0]


def test_the_search_move_cache_tells_two_identities_apart(bprd):
    """The cached move lists key on the identity of both heroes (`EngineState._signature`): the same position as Moon Knight and as Mr. Knight is two entries."""
    import sparring.search.adapter as ad
    g = mk(bprd)
    pair(g, "moonknight", "hellboy")
    give(g, 0, "Feint")
    signatures = []
    ad._moves_cache.clear()
    for identity in (MK, MR, MK):
        become(g, identity)
        state = EngineState(g, 0)
        state.legal_moves()
        signatures.append((state._signature(), len(ad._moves_cache)))
    assert signatures[0][0] != signatures[1][0] and signatures[0][0] == signatures[2][0]
    assert [n for _, n in signatures] == [1, 2, 2], "Moon Knight again is the first entry, not a third"


# ---------------------------------------------------------------- I'm Not Real is priced

def test_as_mr_knight_he_changes_because_the_next_identity_after_moon_knight_is_the_attack_turn(bprd):
    g = mk(bprd)
    become(g, MR)
    assert answer(g) == [True]


def test_as_khonshu_with_an_attack_to_play_and_a_rival_in_reach_he_keeps_the_identity(bprd):
    g = mk(bprd)
    pair(g, "moonknight", "hellboy")
    become(g, KHONSHU)
    give(g, 0, "That's Why I Always Win")
    g.actions_left = 1
    assert ai_moonknight.attacks_left(g, 0) == 1.0
    assert answer(g) == [False]


def test_as_khonshu_with_nobody_in_reach_the_bonus_of_this_turn_is_worth_nothing(bprd):
    g = mk(bprd)
    hero, rival = pair(g, "moonknight", "hellboy")
    rival.pos = max(g.board.spaces, key=lambda s: g.board.distance(hero.pos, s))
    become(g, KHONSHU)
    give(g, 0, "That's Why I Always Win")
    assert ai_moonknight.attacks_left(g, 0) == 0.0


def test_the_choice_never_depends_on_the_rivals_hand(bprd):
    g = mk(bprd)
    become(g, MR)
    first = answer(g)
    for _ in range(4):
        give(g, 1, "Right Hand Of Doom")
    assert answer(g) == first


def test_the_cycle_helpers_follow_the_hero_data(bprd):
    g = mk(bprd)
    assert [ai_moonknight.following(g, 0, f) for f in (MK, KHONSHU, MR)] == [KHONSHU, MR, MK]
    assert ai_moonknight.following(g, 0, MK, 2) == MR


# ---------------------------------------------------------------- whole games

@pytest.mark.parametrize("seed", [1, 2, 3])
def test_ismcts_plays_moon_knight_in_a_game_and_the_identity_cycles(seed):
    ai = make_bot_ai({"ai": "ismcts", "ai_iterations": 30, "ai_seed": seed})
    trace: list[str] = []
    out = sim.play(seed, bot_hero="moon-knight", human_hero="hellboy", medusa=ai, rival="chaser", max_turns=30, trace=trace)
    assert out.turns >= 3 and ai.fallbacks == 0
    changes = [line for line in trace if "becomes" in line]
    assert changes and all(name in "".join(changes) for name in ("Khonshu", "Mr. Knight"))


@pytest.mark.parametrize("seed", [1, 2])
def test_the_search_plays_against_a_human_moon_knight(seed):
    ai = make_bot_ai({"ai": "ismcts", "ai_iterations": 30, "ai_seed": seed})
    out = sim.play(seed, bot_hero="hellboy", human_hero="moon-knight", medusa=ai, rival="chaser", max_turns=30)
    assert out.turns >= 3 and ai.fallbacks == 0


def test_the_heuristic_ai_plays_moon_knight_to_the_end_of_a_game():
    out = sim.play(1, bot_hero="moon-knight", human_hero="hellboy", rival="chaser", max_turns=60)
    assert out.turns >= 3
