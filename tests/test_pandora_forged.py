"""Forged by Hephaestus as a way to get away (Ivan 29/11/2026, docs/heroes/pandora.md "AI", sparring/ai_pandora_cards.py `kiting`).

Live, game 20261129-102437-7a53 turn 10: Pandora at 5 HP, her hand [] and then [Forged by Hephaestus] against a Blackbeard with a full hand;
the bot spent Forged as the +1 of a Maneuver. Ivan: with few cards in hand, the rival many more and nothing to defend with, she should PLAY
it, place herself far away and make the rival spend cards to boost its Maneuvers or discard over the hand limit. The gained action is
the normal AI's."""
from __future__ import annotations

import pytest

from sparring import ai_pandora_cards as cards
from sparring.ai_medusa import MedusaAI, Model
from sparring.search.adapter import EngineState
from sparring.search.controller import make_bot_ai
from test_pandora_ai import hand_of
from test_pandora_effects import mk

FORGED = cards.FORGED
KITE = ("scheme", FORGED, None, "kite")
BOTS = {"heuristic": lambda: MedusaAI(0), "ismcts": lambda: make_bot_ai({"ai": "ismcts", "ai_iterations": 40, "ai_seed": 1})}


def rival_hand(g, n):
    """Exactly `n` cards of the rival's deck in its hand."""
    rival = g.players[1]
    rival.hand.clear()
    for c in list(rival.deck)[:n]:
        rival.deck.remove(c)
        rival.hand.append(c)


def live(bprd, titles=(FORGED,), rival=7, hp=5, foe="blackbeard"):
    """Turn 10 of the live game: Pandora (5 HP) next to the rival hero, his sidekicks close, her hand `titles`, his `rival` cards."""
    g = mk(bprd, foe=foe)
    g.fighters["pandora"].hp = hp
    a = min(g.board.spaces)
    b = sorted(g.board.adj[a])[0]
    hero = g.hero(1)
    g.fighters["pandora"].pos, hero.pos = a, b
    ring = sorted((s for s in g.board.spaces if s not in (a, b)), key=lambda s: (g.board.distance(b, s), s))
    for f, s in zip([f for f in g.own(1) if f is not hero], ring):
        f.pos = s
    hand_of(g, titles)
    rival_hand(g, rival)
    return g


def rest_of(g):
    """Her hand without the Forged she would play."""
    hand = list(g.players[0].hand)
    hand.remove(next(c for c in hand if c.title == FORGED))
    return hand


def reachable_next_turn(g, steps=0):
    """Some rival fighter, moving up to its move + `steps`, ends where it can attack Pandora."""
    p = g.fighters["pandora"]
    for f in g.foes(0):
        spots = g.legal_moves(f, f.move + steps) | {f.pos}
        if any(g.board.can_reach_target(s, p.pos, f.ranged, f.reach) for s in spots):
            return True
    return False


def plan(g, bot):
    ai = BOTS[bot]()
    g.controllers[0] = ai
    return ai, ai.plan(g)


# ---------------------------------------------------------------- the situation

def test_the_live_position_is_the_kiting_one(bprd):
    g = live(bprd)
    assert cards.kiting(g, 0, rest_of(g))


@pytest.mark.parametrize("mine,theirs,kites", [(0, 3, True), (2, 5, True), (2, 4, False), (3, 9, False), (0, 2, False), (0, 0, False)])
def test_the_hands_decide_it_her_cards_at_most_two_and_the_rival_three_more(bprd, mine, theirs, kites):
    g = live(bprd, (FORGED,) + ("Hera's Curiosity", "Hindsight", "Hera's Curiosity")[:mine], rival=theirs)
    assert cards.kiting(g, 0, rest_of(g)) is kites


@pytest.mark.parametrize("title", ["Offering to the Gods", "Celestial Raiments", "Divine Intervention", "Feint", "Guided by the Fates"])
def test_a_card_that_defends_for_her_ends_it(bprd, title):
    g = live(bprd, (FORGED, title))
    assert not cards.kiting(g, 0, rest_of(g))


@pytest.mark.parametrize("title", ["Malice", "Spite"])
def test_a_card_only_a_kakodaemon_plays_does_not_defend_for_her(bprd, title):
    g = live(bprd, (FORGED, title))
    assert cards.kiting(g, 0, rest_of(g))


def test_it_is_hers_only(bprd):
    g = live(bprd)
    assert not cards.kiting(g, 1, [])


# ---------------------------------------------------------------- the heuristic and the search play it and land out of reach

@pytest.mark.parametrize("bot", sorted(BOTS))
def test_the_live_position_plays_forged_and_lands_out_of_reach(bprd, bot):
    g = live(bprd)
    assert reachable_next_turn(g)
    ai, act = plan(g, bot)
    assert act.kind == "scheme" and act.card.title == FORGED, act
    ai.execute(g, act)
    assert not reachable_next_turn(g, steps=1), g.fighters["pandora"].pos       # not with a plain Maneuver nor with a +1 boost: the map's best is two steps over its move
    assert g.actions_left == 2                                                   # the action it gives back is the normal AI's


@pytest.mark.parametrize("bot", sorted(BOTS))
def test_forged_goes_to_the_space_the_rival_needs_most_steps_to_attack_from(bprd, bot):
    g = live(bprd)
    best = max(cards.kite_slack(g, 0, s) for s in cards.free_spaces(g, 0))
    ai, act = plan(g, bot)
    ai.execute(g, act)
    assert cards.kite_slack(g, 0, g.fighters["pandora"].pos) == best


def test_the_heuristic_never_spends_forged_as_a_maneuver_boost_there(bprd):
    g = live(bprd)
    acts = MedusaAI(0).maneuver_acts(g, Model(g, 0))
    assert acts and not any(a.boost is not None and a.boost.title == FORGED for a in acts)


def test_the_search_offers_no_maneuver_there_only_the_kiting_scheme(bprd):
    moves = EngineState(live(bprd), observer=0).legal_moves()
    assert not any(m[0] == "maneuver" for m in moves)
    assert [m for m in moves if m[0] == "scheme" and m[1] == FORGED] == [KITE]


def test_the_search_keeps_the_maneuvers_with_three_other_cards_and_drops_them_with_two(bprd):
    g = live(bprd, (FORGED, "Hera's Curiosity", "Hindsight", "Hindsight"), rival=8)    # three other cards: not kiting, the Maneuvers stay
    assert any(m[0] == "maneuver" for m in EngineState(g, observer=0).legal_moves())
    g = live(bprd, (FORGED, "Hindsight", "Hindsight"), rival=8)                     # two other cards, no defense: kiting, no Maneuver at all
    assert not any(m[0] == "maneuver" for m in EngineState(g, observer=0).legal_moves())


# ---------------------------------------------------------------- no forcing outside it: Forged is what it was

def test_with_a_defense_in_hand_nothing_is_forced(bprd):
    g = live(bprd, (FORGED, "Offering to the Gods"))
    moves = EngineState(g, observer=0).legal_moves()
    assert any(m[0] == "maneuver" for m in moves) and KITE not in moves
    assert any(a.boost is not None and a.boost.title == FORGED for a in MedusaAI(0).maneuver_acts(g, Model(g, 0)))


def test_with_equal_hands_nothing_is_forced(bprd):
    g = live(bprd, rival=1)
    moves = EngineState(g, observer=0).legal_moves()
    assert any(m[0] == "maneuver" for m in moves) and KITE not in moves
    assert any(a.boost is not None and a.boost.title == FORGED for a in MedusaAI(0).maneuver_acts(g, Model(g, 0)))


def test_a_pandora_the_search_models_as_the_rival_keeps_the_plain_rules(bprd):
    g = live(bprd)
    moves = EngineState(g, observer=1).legal_moves()
    assert g.turn == 0
    assert any(m[0] == "maneuver" for m in moves) and KITE not in moves


def test_it_is_only_for_her_own_turn(bprd):
    g = live(bprd)
    g.turn = 1
    assert KITE not in EngineState(g, observer=0).legal_moves()


def test_once_as_far_as_she_can_get_a_second_forged_is_no_longer_forced(bprd):
    g = live(bprd, (FORGED, FORGED))
    ai, act = plan(g, "heuristic")
    ai.execute(g, act)
    assert not cards.kite_pays(g, 0, rest_of(g))
    assert KITE not in EngineState(g, observer=0).legal_moves()


# ---------------------------------------------------------------- round 2: the cache, the floor of 1, the fight and the rest of the turn (Ivan 29/11/2026)

def test_a_kiting_state_does_not_poison_the_cached_moves_of_a_state_that_is_not(bprd):
    """The moves of two states with one signature (the rival's hand size is not in it): the kiting one first, then the equal-hands one."""
    kiting = live(bprd, rival=7)
    plain = live(bprd, rival=1)
    assert EngineState(kiting, observer=0)._signature() != EngineState(plain, observer=0)._signature()     # the fix: what `_boost_variants` reads is in it
    first = EngineState(kiting, observer=0).legal_moves()
    second = EngineState(plain, observer=0).legal_moves()
    assert not any(m[0] == "maneuver" for m in first)
    assert ("maneuver", FORGED) in second and KITE not in second


def test_forged_is_not_forced_where_the_best_space_still_lets_the_rival_attack_with_a_plain_maneuver(bprd):
    g = live(bprd, foe="medusa")
    g.hero(1).pos = 14                  # Medusa (move 3, ranged) and three Harpies (move 3) on the small map: the best space is one step short
    free = cards.free_spaces(g, 0)
    assert max(cards.kite_slack(g, 0, s) for s in free) < cards.KITE_MIN_SLACK
    assert not cards.kite_pays(g, 0, rest_of(g))
    assert KITE not in EngineState(g, observer=0).legal_moves()
    assert MedusaAI(0).kiting_forged(g) is None


def test_the_survival_line_is_her_hit_points_and_defenses_against_two_attacks(bprd):
    assert not MedusaAI(0).survives_two_attacks(live(bprd, hp=5))
    assert MedusaAI(0).survives_two_attacks(live(bprd, hp=14))


@pytest.mark.parametrize("bot", sorted(BOTS))
def test_with_an_attack_in_hand_and_no_way_to_survive_forged_beats_the_attack(bprd, bot):
    g = live(bprd, (FORGED, "Hindsight"), hp=5)
    ai, act = plan(g, bot)
    assert act.kind == "scheme" and act.card.title == FORGED, act
    assert not any(m[0] == "attack" for m in EngineState(g, observer=0).legal_moves())


@pytest.mark.parametrize("bot", sorted(BOTS))
def test_surviving_two_attacks_she_may_attack_instead(bprd, bot):
    g = live(bprd, (FORGED, "Hindsight"), hp=14)
    moves = EngineState(g, observer=0).legal_moves()
    assert any(m[0] == "attack" for m in moves) and not any(m[:2] == ("maneuver", FORGED) for m in moves)
    assert KITE in moves
    assert MedusaAI(0).kiting_forged(g) is None


def turn_slacks(bprd, bot, seed, hp=5):
    """Plays her whole turn from hand [Forged]; (slack right after Forged, slack at the end, actions the plans used)."""
    g = live(bprd, hp=hp)
    ai = MedusaAI(0) if bot == "heuristic" else make_bot_ai({"ai": "ismcts", **({"ai_iterations": 40} if bot == "ismcts" else {}), "ai_seed": seed})
    g.controllers[0] = ai
    after_forged, steps = None, []
    while g.turn == 0 and g.actions_left > 0 and g.winner is None and len(steps) < 4:
        act = ai.plan(g)
        ai.execute(g, act)
        steps.append(act.kind)
        if after_forged is None:
            assert act.kind == "scheme" and act.card.title == FORGED, act
            after_forged = cards.kite_slack(g, 0, g.fighters["pandora"].pos)
    return after_forged, cards.kite_slack(g, 0, g.fighters["pandora"].pos), steps


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12])
def test_the_search_does_not_walk_back_into_reach_with_the_action_forged_gives(bprd, seed):
    after, end, steps = turn_slacks(bprd, "ismcts", seed)
    assert end >= after >= cards.KITE_MIN_SLACK, (after, end, steps)


def test_the_heuristic_does_not_walk_back_either(bprd):
    after, end, steps = turn_slacks(bprd, "heuristic", 0)
    assert end >= after >= cards.KITE_MIN_SLACK, (after, end, steps)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_the_default_time_budget_does_not_walk_back_either(bprd, seed):
    after, end, steps = turn_slacks(bprd, "default", seed)
    assert end >= after >= cards.KITE_MIN_SLACK, (after, end, steps)



# ---------------------------------------------------------------- round 3: one notion of a lethal attack, the floor survives a resume

def lethal_position(bprd, hp):
    """Robin Hood (rival, 4 cards) with `hp` left and no defense left in his pile: Hera's Curiosity kills him with a chance over LETHAL_GO."""
    g = live(bprd, (FORGED, "Hera's Curiosity"), rival=4, foe="robin-hood")
    g.hero(1).hp = hp
    rival = g.players[1]
    for c in [c for c in list(rival.deck) + list(rival.hand) if c.can_defend]:
        (rival.deck if c in rival.deck else rival.hand).remove(c)
        rival.discard.append(c)
    while len(rival.hand) < 4:
        rival.hand.append(rival.deck.pop())
    return g


@pytest.mark.parametrize("rival_hp", [2, 3, 4, 5])
def test_a_blow_that_cannot_kill_does_not_beat_forged_in_either_ai(bprd, rival_hp):
    """Blackbeard at 2 to 5 HP with seven cards: Hindsight is no lethal blow (the heuristic's chance of killing is under LETHAL_GO)."""
    g = live(bprd, (FORGED, "Hindsight"), hp=5)
    g.hero(1).hp = rival_hp
    assert not MedusaAI(0).lethal_blows(g)
    assert not any(m[0] == "attack" for m in EngineState(g, observer=0).legal_moves())
    for bot in sorted(BOTS):
        g = live(bprd, (FORGED, "Hindsight"), hp=5)
        g.hero(1).hp = rival_hp
        ai, act = plan(g, bot)
        assert act.kind == "scheme" and act.card.title == FORGED, (bot, rival_hp, act)


@pytest.mark.parametrize("bot", sorted(BOTS))
def test_a_lethal_blow_beats_forged_in_both_ais(bprd, bot):
    g = lethal_position(bprd, 1)
    assert MedusaAI(0).lethal_blows(g) == {("pandora", "robin")}
    assert not MedusaAI(0).survives_two_attacks(g)
    assert any(m[0] == "attack" and m[2] == "robin" for m in EngineState(g, observer=0).legal_moves())
    ai, act = plan(g, bot)
    assert act.kind == "attack" and act.target == "robin", act


def test_a_floor_of_zero_is_a_floor(bprd):
    g = live(bprd)
    g.kite_floor = 0
    worse = [s for s in cards.free_spaces(g, 0) if cards.kite_slack(g, 0, s) < 0 and s != g.fighters["pandora"].pos]
    assert worse and not any(cards.keeps_the_floor(g, 0, s) for s in worse)
    g.kite_floor = None
    assert all(cards.keeps_the_floor(g, 0, s) for s in worse)


def test_the_floor_is_saved_and_restored_only_when_set(bprd):
    from sparring import persist
    g = live(bprd)
    assert "kite_floor" not in persist.game_to_dict(g)
    g.kite_floor = 2
    d = persist.game_to_dict(g)
    assert d["kite_floor"] == 2
    again = live(bprd)
    persist.apply_game(again, d)
    assert again.kite_floor == 2
    g.kite_floor = 0
    assert persist.game_to_dict(g)["kite_floor"] == 0
    persist.apply_game(again, persist.game_to_dict(live(bprd)))
    assert again.kite_floor is None
    g.kite_floor = 2
    assert g.clone().kite_floor == 2
    g.begin_turn(emit=False)
    assert g.kite_floor is None


def test_after_a_resume_between_forged_and_the_gained_action_the_floor_still_holds(bprd):
    from sparring import persist
    g = live(bprd)
    ai = MedusaAI(0)
    g.controllers[0] = ai
    ai.execute(g, ai.plan(g))
    assert g.kite_floor is not None and g.actions_left == 2
    resumed = live(bprd)
    persist.apply_game(resumed, persist.game_to_dict(g))
    assert resumed.kite_floor == g.kite_floor
    assert MedusaAI(0).kite_after(resumed)
    acts = MedusaAI(0).maneuver_acts(resumed, Model(resumed, 0))
    assert acts and all(cards.keeps_the_floor(resumed, 0, a.moves["pandora"]) for a in acts)
    assert not any(m[0] == "attack" for m in EngineState(resumed, observer=0).legal_moves())


def test_the_survival_line_with_no_defense_in_hand_by_rival_and_rival_hand(bprd):
    """The lowest hit points at which she may attack with nothing to defend with (Ivan confirmed 29/11/2026: "si Pandora no tiene defensas"),
    by rival hero and rival hand size: she always flees below it."""
    table = {}
    for foe in ("blackbeard", "hellboy", "medusa"):
        for hand in (7, 3):
            table[foe, hand] = next(hp for hp in range(1, 15) if MedusaAI(0).survives_two_attacks(live(bprd, (FORGED,), rival=hand, hp=hp, foe=foe)))
    print(table)
    assert 9 <= min(table.values()) and max(table.values()) <= 13
    assert table["blackbeard", 7] >= table["blackbeard", 3] and table["hellboy", 7] >= table["hellboy", 3]


# ---------------------------------------------------------------- round 4: the verdict caches key on the CONTENTS of the rival's piles

def with_pile(bprd, kind, hp, n=8, rival=4):
    """Pandora (`hp`, hand [Forged]) against a Blackbeard with `rival` cards, whose discard pile holds his `n` strongest attacks ("strong") or his
    weakest cards ("weak"): the same sizes everywhere, a different pool for the Model."""
    g = live(bprd, (FORGED,), rival=rival, hp=hp)
    pile = g.players[1]
    deck = sorted(pile.deck, key=lambda c: ((c.value or 0) if c.can_attack else -1, c.card_id), reverse=(kind == "strong"))
    for c in deck[:n]:
        pile.deck.remove(c)
        pile.discard.append(c)
    return g


def hp_where_the_pile_decides(bprd):
    return next(hp for hp in range(6, 15) if MedusaAI(0).survives_two_attacks(with_pile(bprd, "strong", hp)) != MedusaAI(0).survives_two_attacks(with_pile(bprd, "weak", hp)))


def cold():
    from sparring.search import adapter
    adapter._kite_cache.clear()
    adapter._kite_lethal_cache.clear()
    adapter._moves_cache.clear()


def test_the_survival_verdict_follows_the_contents_of_the_rivals_discard_not_its_size(bprd):
    hp = hp_where_the_pile_decides(bprd)
    truth = {kind: MedusaAI(0).survives_two_attacks(with_pile(bprd, kind, hp)) for kind in ("strong", "weak")}
    assert truth["strong"] != truth["weak"]
    cold()
    first = EngineState(with_pile(bprd, "strong", hp), observer=0)._kite_fights(0)       # warms the cache with the same sizes...
    second = EngineState(with_pile(bprd, "weak", hp), observer=0)._kite_fights(0)        # ...and the other pile must not read it
    assert (first, second) == (truth["strong"], truth["weak"])


def test_the_root_moves_of_a_state_do_not_depend_on_the_state_priced_before_it(bprd):
    hp = hp_where_the_pile_decides(bprd)
    cold()
    alone = EngineState(with_pile(bprd, "weak", hp), observer=0).legal_moves()
    cold()
    EngineState(with_pile(bprd, "strong", hp), observer=0).legal_moves()
    after = EngineState(with_pile(bprd, "weak", hp), observer=0).legal_moves()
    assert after == alone


def test_the_lethal_verdict_follows_the_contents_of_the_rivals_discard_too(bprd):
    """Robin Hood with no defender in his pile is a lethal position (`lethal_position`); the same sizes with his defenders in the pile's place are not."""
    open_pile = lethal_position(bprd, 1)
    closed = live(bprd, (FORGED, "Hera's Curiosity"), rival=4, foe="robin-hood")
    closed.hero(1).hp = 1
    pile = closed.players[1]
    want = len(open_pile.players[1].discard) - len(pile.discard)
    for c in sorted(pile.deck, key=lambda c: (c.can_defend, c.card_id))[:want]:      # the same number of cards, defenders last
        pile.deck.remove(c)
        pile.discard.append(c)
    assert len(pile.discard) == len(open_pile.players[1].discard) and len(pile.hand) == len(open_pile.players[1].hand)
    truth = {"open": frozenset(MedusaAI(0).lethal_blows(open_pile)), "closed": frozenset(MedusaAI(0).lethal_blows(closed))}
    assert truth["open"] != truth["closed"]
    cold()
    first = EngineState(open_pile, observer=0)._kite_lethal(0, ("same",))
    second = EngineState(closed, observer=0)._kite_lethal(0, ("same",))
    assert (first, second) == (truth["open"], truth["closed"])
