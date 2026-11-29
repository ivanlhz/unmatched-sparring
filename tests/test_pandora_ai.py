"""How the bot answers Pandora's Box ("keep revealing?", sparring/ai_pandora.py): free while no feather is out, a gamble priced by the Miseries still in
the Box once feathers are, never into a lethal stop, and informed by HOPE; and whole games with the search AI and the heuristic.

The generic answer to an optional is yes, which would walk into three feathers every turn (the effects tests answer by hand).

Her cards that grow with the revealed Miseries (Ivan 29/11/2026, sparring/ai_pandora_cards.py): Hera's Curiosity is never spent as a boost
unless only she saves Pandora's life, Zeus's Mischief waits for two Miseries and room in the hand, and the Box counts what
each further Misery adds to them."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from conftest import give
from sparring import ai_pandora, sim
from sparring.ai_effects import EffectAI
from sparring.ai_medusa import MedusaAI, Model
from sparring.effects import plugins_pandora as box
from sparring.effects.choose import ChoiceRequest
from sparring.search.adapter import EngineState
from sparring.search.controller import make_bot_ai
from test_effects_combat import pair
from test_pandora_effects import IDX, KAKO, free_next_to, mk


def ask(g, revealed, top=None, ai=None):
    """What the bot answers when the interpreter asks to keep revealing, with `revealed` (Misery indexes) out and `top` seen by HOPE."""
    left = [i for i in range(7) if i not in revealed]
    req = ChoiceRequest("optional", 0, [True, False], key="pandora_box/0:0", prompt="", card_owner=0,
                        extra={"box": "open", "unrevealed": left, "top": top})
    return (ai or EffectAI(0)).decide(g, req, nested=False)[0]


def far_from_the_rival(g):
    far = sorted((s for s in g.board.spaces if not g.board.share_zone(g.fighters["pandora"].pos, s)), reverse=True)
    for f, s in zip([f for f in g.fighters.values() if f.owner == 1 and f.alive], far):
        f.pos = s


@pytest.mark.parametrize("hp", [14, 6, 2, 1])
def test_with_no_feather_out_one_more_reveal_cannot_cost_anything_so_it_is_free(bprd, hp):
    g = mk(bprd)
    far_from_the_rival(g)
    g.fighters["pandora"].hp = hp
    for first in (IDX["Woe"], IDX["Hope"], IDX["Confusion"]):          # the three feather-free Miseries
        assert ask(g, [first]) is True


def test_after_misfortune_the_next_reveal_is_a_gamble_the_bot_does_not_take(bprd):
    g = mk(bprd)
    far_from_the_rival(g)
    assert ask(g, [IDX["Misfortune"]]) is False


def test_hope_makes_a_safe_top_card_worth_taking_and_a_dangerous_one_not(bprd):
    g = mk(bprd)
    far_from_the_rival(g)
    two = [IDX["Misfortune"]]
    for safe in (IDX["Woe"], IDX["Hope"], IDX["Confusion"]):
        assert ask(g, two, top=safe) is True, box.NAMES[safe]
    for feather in (IDX["Toil"], IDX["Pain"], IDX["Greed"]):          # one feather more is the third: it must stop and pay 2
        assert ask(g, two, top=feather) is False, box.NAMES[feather]


@pytest.mark.parametrize("hp", [2, 3])
def test_it_never_reveals_into_a_stop_that_would_kill_it(bprd, hp):
    g = mk(bprd)
    far_from_the_rival(g)
    g.fighters["pandora"].hp = hp
    assert ask(g, [IDX["Misfortune"], IDX["Hope"]], top=IDX["Toil"]) is False      # 2 + 1 feathers: three revealed, 3 damage


def test_the_hit_points_are_dearer_the_lower_she_is(bprd):
    g = mk(bprd)
    far_from_the_rival(g)
    ai, risks = EffectAI(0), {}
    healthy = ai_pandora.stop_cost(ai, g, 0, 2, risks)
    g.fighters["pandora"].hp = 6
    assert ai_pandora.stop_cost(ai, g, 0, 2, {}) > healthy
    assert ai_pandora.stop_cost(ai, g, 0, 6, {}) == ai_pandora.DEATH


def test_woe_is_worth_a_body_only_while_a_kakodaemon_can_come(bprd):
    g = mk(bprd)
    assert ai_pandora.misery_worth(g, 0, IDX["Woe"]) > 0
    for fid in KAKO:
        f = g.fighters[fid]
        f.alive, f.hp, f.pos = True, 1, free_next_to(g, "pandora", exclude=[x.pos for x in g.fighters.values() if x.alive])
    assert ai_pandora.misery_worth(g, 0, IDX["Woe"]) == 0


def test_pain_is_worth_one_per_rival_next_to_her_and_toil_one_per_attack_in_hand(bprd):
    g = mk(bprd)
    far_from_the_rival(g)
    assert ai_pandora.misery_worth(g, 0, IDX["Pain"]) == 0
    g.fighters["hellboy"].pos = free_next_to(g, "pandora")
    assert ai_pandora.misery_worth(g, 0, IDX["Pain"]) == 1
    assert ai_pandora.misery_worth(g, 0, IDX["Toil"]) == 0
    give(g, 0, "Hindsight")
    assert ai_pandora.misery_worth(g, 0, IDX["Toil"]) == ai_pandora.TOIL_PER_ATTACK


def test_greed_is_worth_less_with_a_full_hand(bprd):
    g = mk(bprd)
    empty = ai_pandora.misery_worth(g, 0, IDX["Greed"])
    for c in list(g.players[0].deck)[:7]:
        g.players[0].deck.remove(c)
        g.players[0].hand.append(c)
    assert 0 < ai_pandora.misery_worth(g, 0, IDX["Greed"]) < empty


# ---------------------------------------------------------------- whole games

def spy_on_the_box(monkeypatch):
    """(hit points, feathers out, answer) of every "keep revealing?" the bot answers."""
    seen = []
    orig = ai_pandora.keep_revealing

    def spy(ai, game, req):
        out = orig(ai, game, req)
        left = req.extra["unrevealed"]
        seen.append((game.hero(req.player).hp, box.feathers(sum(1 << i for i in range(7) if i not in left)), out))
        return out
    monkeypatch.setattr(ai_pandora, "keep_revealing", spy)
    return seen


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_ismcts_plays_the_box_in_a_game_and_never_walks_into_its_own_death(monkeypatch, seed):
    seen = spy_on_the_box(monkeypatch)
    ai = make_bot_ai({"ai": "ismcts", "ai_iterations": 40, "ai_seed": seed})
    out = sim.play(seed, bot_hero="pandora", human_hero="hellboy", medusa=ai, rival="chaser", max_turns=40)
    assert out.turns >= 3 and ai.fallbacks == 0 and seen
    assert not any(answer and hp <= 2 and feathers >= 1 for hp, feathers, answer in seen), seen


def test_the_heuristic_ai_plays_the_box_too(monkeypatch):
    seen = spy_on_the_box(monkeypatch)
    out = sim.play(1, bot_hero="pandora", human_hero="hellboy", rival="chaser", max_turns=40)
    assert out.winner in ("Pandora", "Hellboy", "draw") and seen
    assert not any(answer and hp <= 2 and feathers >= 1 for hp, feathers, answer in seen), seen


@pytest.mark.parametrize("seed", [1, 2])
def test_the_search_plays_against_a_human_pandora_without_seeing_her_box(seed):
    """The bot (Hellboy) searches while the rival is Pandora: her Box in the simulations draws its Miseries at random when they are revealed."""
    ai = make_bot_ai({"ai": "ismcts", "ai_iterations": 30, "ai_seed": seed})
    out = sim.play(seed, bot_hero="hellboy", human_hero="pandora", medusa=ai, rival="chaser", max_turns=40)
    assert out.turns >= 3 and ai.fallbacks == 0


# ---------------------------------------------------------------- her cards that grow with the Miseries (Ivan 29/11/2026, docs/heroes/pandora.md "AI")
# The live game 20261129-102437-7a53 (bot Pandora against a human Blackbeard): on turn 3, with GREED alone revealed and 8 cards in hand,
# the bot played Zeus's Mischief (one card drawn) and then spent Hera's Curiosity as the boost of a Maneuver; on turn 4 the free BOOST of
# Offering to the Gods against a 7 spent Hera too (1 damage at 14 HP) while two Aphrodite's Beauty were in the hand.

HERA, ZEUS, APHRODITE, OFFERING = "Hera's Curiosity", "Zeus's Mischief", "Aphrodite's Beauty", "Offering to the Gods"
LIVE_TURN_3 = (APHRODITE, APHRODITE, "Malice", "Malice", OFFERING, "Hindsight", HERA, ZEUS)
LIVE_TURN_4 = (APHRODITE, APHRODITE, "Malice", "Malice", OFFERING, HERA, "Celestial Raiments")
BOTS = {"heuristic": lambda: MedusaAI(0), "ismcts": lambda: make_bot_ai({"ai": "ismcts", "ai_iterations": 30, "ai_seed": 1})}


def effect_ai_of(bot):
    return bot.effect_ai() if isinstance(bot, MedusaAI) else bot.heuristic.effect_ai()


def hand_of(g, titles, player=0):
    """Puts the cards named in `titles` (a title twice is two copies) in the player's hand."""
    seen: dict[str, int] = {}
    out = []
    for title in titles:
        out.append(give(g, player, title, seen.get(title, 0)))
        seen[title] = seen.get(title, 0) + 1
    return out


def box_opened(g, *miseries, player=0):
    """This turn's Box already opened and closed: the Miseries named are revealed (what the cards read) and she stopped."""
    g.fx.set_counter(player, "box_mask", sum(1 << IDX[m] for m in miseries))
    g.fx.set_counter(player, "revealed", len(miseries))
    g.fx.set_counter(player, "box_done", 1)


def turn_3(bprd, miseries=("Greed",), titles=LIVE_TURN_3):
    g = mk(bprd, foe="blackbeard")
    box_opened(g, *miseries)
    hand_of(g, titles)
    return g


def root_moves(g):
    return EngineState(g, observer=0).legal_moves()


@pytest.mark.parametrize("miseries", [("Greed",), ("Greed", "Woe")])
def test_the_maneuver_never_spends_hera_as_its_boost(bprd, miseries):
    g = turn_3(bprd, miseries)
    acts = MedusaAI(0).maneuver_acts(g, Model(g, 0))
    assert acts and not any(a.boost is not None and a.boost.title == HERA for a in acts)
    assert any(a.boost is not None for a in acts)                                       # the other boosts are still offered
    moves = root_moves(g)
    assert ("maneuver", HERA) not in moves and any(m[0] == "maneuver" and m[1] is not None for m in moves)


@pytest.mark.parametrize("bot", sorted(BOTS))
def test_the_live_turn_3_plays_neither_zeus_nor_a_hera_boost(bprd, bot):
    g = turn_3(bprd)
    act = BOTS[bot]().plan(g)
    assert not (act.kind == "scheme" and act.card.title == ZEUS), act
    assert act.boost is None or act.boost.title != HERA, act


def test_the_heuristic_turn_3_does_not_even_weigh_zeus_or_a_hera_boost(bprd):
    """The heuristic's plan of that turn is something else even without the gates (the search's is Zeus, as live): what the gates take away is
    in its candidates, where both stood before."""
    g = turn_3(bprd)
    acts = MedusaAI(0).candidates(g, Model(g, 0))
    assert acts and not any(a.kind == "scheme" and a.card.title == ZEUS for a in acts)
    assert not any(a.boost is not None and a.boost.title == HERA for a in acts)


def test_zeus_waits_with_one_misery_revealed(bprd):
    g = turn_3(bprd, ("Greed",), (ZEUS, HERA, APHRODITE))
    assert not any(a.card.title == ZEUS for a in MedusaAI(0).scheme_acts(g, Model(g, 0)))
    assert not any(m[0] == "scheme" and m[1] == ZEUS for m in root_moves(g))


def test_zeus_waits_when_what_it_draws_does_not_fit_the_hand(bprd):
    g = turn_3(bprd, ("Greed", "Woe"))                 # 8 cards: 8 - 1 + 2 = 9, over the 7 the turn closes with
    assert not any(a.card.title == ZEUS for a in MedusaAI(0).scheme_acts(g, Model(g, 0)))
    assert not any(m[0] == "scheme" and m[1] == ZEUS for m in root_moves(g))


@pytest.mark.parametrize("miseries", [("Greed", "Woe"), ("Woe", "Hope", "Confusion")])
def test_zeus_is_offered_with_two_miseries_and_room_for_the_cards(bprd, miseries):
    g = turn_3(bprd, miseries, (ZEUS, HERA, APHRODITE, "Malice", OFFERING))          # 5 - 1 + 2 (or 3) <= 7
    assert any(a.card.title == ZEUS for a in MedusaAI(0).scheme_acts(g, Model(g, 0)))
    assert any(m[0] == "scheme" and m[1] == ZEUS for m in root_moves(g))


def turn_4(bprd, hp=14, bot="heuristic"):
    """Blackbeard attacks Pandora with Queen Anne's Revenge (7, nothing in the Treasury to ransom it with) and she defends with Offering to the
    Gods, whose free BOOST the bot chooses (`combat_flow._free_boost` asks its controller's `choose_combat_boost`)."""
    g = mk(bprd, foe="blackbeard", turn=1)
    g.fx.set_counter(1, "treasury", 0)
    g.fx.set_counter(1, "doubloons", 3)
    bb, p = pair(g, "blackbeard", "pandora")
    p.hp = hp
    hand_of(g, LIVE_TURN_4)
    qar = give(g, 1, "Queen Anne's Revenge")
    g.controllers[0] = BOTS[bot]()
    offering = next(c for c in g.players[0].hand if c.title == OFFERING)
    g.attack(bb, p, qar, offering)
    spent = [c.title for c in g.players[0].discard if c is not offering]
    return g, p, spent


@pytest.mark.parametrize("bot", sorted(BOTS))
def test_offering_against_a_seven_at_full_health_boosts_with_another_card_than_hera(bprd, bot):
    g, p, spent = turn_4(bprd, 14, bot)
    assert HERA in [c.title for c in g.players[0].hand], spent
    assert len(spent) == 1 and spent[0] != HERA and p.hp == 12, (spent, p.hp)


@pytest.mark.parametrize("bot", sorted(BOTS))
def test_offering_spends_hera_only_when_she_alone_saves_pandoras_life(bprd, bot):
    g, p, spent = turn_4(bprd, 2, bot)                       # 7 - 2 = 5 kills; Aphrodite's 3 leaves 2, still lethal; Hera's 4 leaves 1
    assert spent == [HERA] and p.alive and p.hp == 1, (spent, p.hp)
    g, p, spent = turn_4(bprd, 4, bot)                       # Aphrodite or the Raiments save her as well: Hera stays
    assert spent and HERA not in spent and p.alive, (spent, p.hp)


def sim_boost(bprd, observer, hp, titles, atk_value=7, def_value=2):
    """The free BOOST the search's own simulations take (`SearchController.choose_combat_boost` of a clone whose observer is `observer`) for
    Pandora, at `hp`, holding `titles`, against a blow of `atk_value` on a defense of `def_value`."""
    g = mk(bprd, foe="blackbeard", turn=1)
    pair(g, "blackbeard", "pandora")
    hand_of(g, titles)
    sim_game = EngineState(g, observer=observer).game
    sim_game.fighters["pandora"].hp = hp
    ctx = SimpleNamespace(target=sim_game.fighters["pandora"], attacker=sim_game.fighters["blackbeard"], atk_card=None, atk_value=atk_value, def_value=def_value)
    pick = sim_game.controllers[0].choose_combat_boost(sim_game, ctx)
    return None if pick is None else pick.title


def test_the_search_simulations_spend_hera_only_to_save_pandora(bprd):
    """In the search's simulations the bot's combat boosts are `SearchController.choose_combat_boost`'s: the same gate for the observer, and a
    boost that keeps the observer's hero alive is taken (the cheapest that does); a Pandora the search models as the rival boosts as before."""
    assert sim_boost(bprd, 0, 14, LIVE_TURN_4) not in (None, HERA)          # the boost the plain rule took live, with another card
    assert sim_boost(bprd, 0, 14, (HERA,)) is None                          # nothing but Hera to spend: nothing spent
    assert sim_boost(bprd, 1, 14, (HERA,)) == HERA                          # the same hand of a Pandora the search models as the rival
    assert sim_boost(bprd, 0, 2, (HERA, "Malice", "Hindsight")) == HERA     # 5 kills, the 2s leave 3 (lethal), Hera's 4 leaves 1
    assert sim_boost(bprd, 0, 3, (HERA, "Malice", "Hindsight")) == HERA
    assert sim_boost(bprd, 0, 4, (HERA, "Hindsight", "Divine Intervention")) == "Hindsight"    # Hindsight's 2 saves her (Divine's 1 does not)
    assert sim_boost(bprd, 0, 4, (HERA, "Malice", "Hindsight")) == "Malice"                   # both save her: the cheaper goes


def test_the_gate_opens_only_when_hera_alone_saves_pandoras_life(bprd):
    from sparring import ai_pandora_cards
    g = mk(bprd, foe="blackbeard", turn=1)
    pair(g, "blackbeard", "pandora")
    hand = hand_of(g, LIVE_TURN_4)
    ctx = SimpleNamespace(target=g.fighters["pandora"], atk_value=7, def_value=2)
    g.fighters["pandora"].hp = 2
    assert ai_pandora_cards.hera_may_boost(g, 0, ctx, hand, lambda c: True)            # only Hera saves her life: the gate opens
    g.fighters["pandora"].hp = 4
    assert not ai_pandora_cards.hera_may_boost(g, 0, ctx, hand, lambda c: True)        # Aphrodite saves her too
    g.fighters["pandora"].hp = 14
    assert not ai_pandora_cards.hera_may_boost(g, 0, ctx, hand, lambda c: True)        # nothing to save
    g.fighters["blackbeard"].hp = 7
    attack = SimpleNamespace(target=g.fighters["blackbeard"], atk_value=3, def_value=0)
    assert not ai_pandora_cards.hera_may_boost(g, 0, attack, hand, lambda c: True)     # an attack never spends her, not even to win


def defend_against_a_hidden_seven(bprd, hp, titles, bot, known=False):
    """Blackbeard's Queen Anne's Revenge (7, no ransom possible) face down, or face up with `known`: the bot chooses its defense (not forced) and
    the combat is fought. Whether Pandora is alive after it."""
    g = mk(bprd, foe="blackbeard", turn=1)
    g.fx.set_counter(1, "treasury", 0)
    g.fx.set_counter(1, "doubloons", 3)
    bb, p = pair(g, "blackbeard", "pandora")
    p.hp = hp
    hand_of(g, titles)
    qar = give(g, 1, "Queen Anne's Revenge")
    ai = g.controllers[0] = bot()
    card = ai.choose_defense(g, bb, p, qar if known else None)
    g.attack(bb, p, qar, card)
    return p.alive


DEFENDS = {"Hindsight+Divine": (OFFERING, HERA, "Hindsight", "Divine Intervention"), "Feint+Hindsight": (OFFERING, HERA, "Feint", "Hindsight"),
           "Malice": (OFFERING, HERA, "Malice"), "Hera alone": (OFFERING, HERA)}


@pytest.mark.parametrize("hp", [2, 3, 4])
@pytest.mark.parametrize("hand", sorted(DEFENDS))
def test_the_heuristic_defense_keeps_pandora_alive_when_offering_and_a_boost_can(bprd, hp, hand):
    """With Hera out of the free BOOST estimate the defense saw no defense saving her and played none (the reviewer's probe, 29/11): the
    estimate counts Hera when only she saves Pandora (`free_boosts` with the blow's context)."""
    assert defend_against_a_hidden_seven(bprd, hp, DEFENDS[hand], lambda: MedusaAI(0))


@pytest.mark.parametrize("hp", [2, 3, 4])
@pytest.mark.parametrize("hand", sorted(DEFENDS))
def test_the_heuristic_defense_against_a_known_seven(bprd, hp, hand):
    """Face up: Offering and a boost save her and the heuristic plays it. At 2 hit points only Hera's 4 does, which the estimate now counts
    whole (the gate spends it for certain); before the rules it counted it at `BOOST_RELIANCE` and played no defense there."""
    assert defend_against_a_hidden_seven(bprd, hp, DEFENDS[hand], lambda: MedusaAI(0), known=True)


SEARCH_DEFENSE = lambda seed: (lambda: make_bot_ai({"ai": "ismcts", "ai_iterations": 200, "ai_seed": seed}))


@pytest.mark.parametrize("hp", [2, 3, 4])
@pytest.mark.parametrize("hand", sorted(DEFENDS))
def test_the_search_defense_against_a_known_seven_keeps_pandora_alive(bprd, hp, hand):
    """Face up (the reviewer's probe: before the rules it died at 2 and 3, with every root value 0, because each simulated turn of hers walked
    into three feathers; the simulations' Box rule keeps her lines alive)."""
    assert defend_against_a_hidden_seven(bprd, hp, DEFENDS[hand], SEARCH_DEFENSE(1), known=True)


@pytest.mark.parametrize("hp, hand", [(2, "Hera alone"), (2, "Malice"), (2, "Hindsight+Divine"), (3, "Hera alone"), (3, "Malice"), (3, "Feint+Hindsight"),
                                      (3, "Hindsight+Divine"), (4, "Hera alone"), (4, "Malice"), (4, "Feint+Hindsight"), (4, "Hindsight+Divine")])
@pytest.mark.parametrize("seed", [1, 2, 3, 4])
def test_the_search_defense_against_a_hidden_seven_keeps_pandora_alive(bprd, hp, hand, seed):
    """Face down, the positions where the search survived 8 seeds of 8 before the rules (the reviewer's probe, 200 iterations) survive with
    them, and Hindsight with Divine Intervention at 3 and 4 (19 and 17 seeds of 24 before, 24 and 24 now: the simulations' Box no longer
    kills her). Not asserted: Feint and Hindsight at 2 (Feint in 7 seeds of 8, 8 of 8 before)."""
    assert defend_against_a_hidden_seven(bprd, hp, DEFENDS[hand], SEARCH_DEFENSE(seed))


@pytest.mark.parametrize("bot", sorted(BOTS))
def test_the_hand_limit_never_throws_a_hera_away_before_a_weaker_card(bprd, bot):
    g = mk(bprd)
    hand_of(g, (HERA, HERA, HERA, "Hindsight", "Divine Intervention", "Guided by the Fates", "Feint", OFFERING))
    g.actions_left = 0
    out = BOTS[bot]().choose_discard(g, 0, 1, "hand_limit")
    assert [c.title for c in out] != [HERA], out


SEARCH_DISCARD = lambda g, n: EngineState(g, observer=0).game.controllers[0].choose_discard(g, 0, n, "hand_limit")


DISCARDERS = ["heuristic", "ismcts", "search simulation"]


def discarder(who):
    return SEARCH_DISCARD if who == "search simulation" else (lambda g, n: BOTS[who]().choose_discard(g, 0, n, "hand_limit"))


@pytest.mark.parametrize("who", DISCARDERS)
def test_a_single_hera_never_goes_before_a_weaker_card(bprd, who):
    """Ivan 29/11/2026: discards go by price, Hera at her real worth (3 plus the Miseries she counts plus the look): a lone Hera outlives every
    weaker card of the hand, for both AIs and the search's simulations (`card_worth`). A cut that would leave no card able to defend still
    swaps the cheapest kept card for the defender (the rule before Pandora), so the cuts stop one short of the whole hand."""
    g = mk(bprd)
    hand_of(g, (HERA, "Hindsight", "Divine Intervention", "Guided by the Fates", "Malice", "Spite", OFFERING, "Celestial Raiments"))
    g.actions_left = 0
    for n in range(1, 7):
        assert HERA not in [c.title for c in discarder(who)(g, n)], n


@pytest.mark.parametrize("who", ["heuristic", "ismcts"])
def test_three_heras_go_by_their_price_too(bprd, who):
    """Three copies pay the duplicate price of `keep_value` (0.4 each): against an effect-heavy rival (Blackbeard, reliance 1) a Feint and an
    Aphrodite's Beauty, cancellers priced up by `CANCEL_KEEP`, outrank them, so the fourth cut takes a Hera before them; every weaker card
    (Offering, Hindsight, Divine Intervention) goes first."""
    g = mk(bprd, foe="blackbeard")
    hand_of(g, (HERA, HERA, HERA, "Feint", APHRODITE, "Hindsight", "Divine Intervention", OFFERING))
    g.actions_left = 0
    for n in range(1, 4):
        assert HERA not in [c.title for c in discarder(who)(g, n)], n
    cut = [c.title for c in discarder(who)(g, 4)]
    assert cut.count(HERA) == 1 and "Feint" not in cut and APHRODITE not in cut, cut


def test_a_forced_discard_follows_the_same_price(bprd):
    """A discard an effect forces on her (Malice, Avast Ye!: ai_effects' hand choices) prices Hera the same way as the hand limit."""
    g = mk(bprd, foe="blackbeard")
    hand_of(g, (HERA, "Hindsight", "Malice", OFFERING, "Divine Intervention"))

    def forced(n):
        ids = [c.card_id for c in g.players[0].hand]
        req = ChoiceRequest("cards", 0, ids, n, n, key="malice", prompt="", card_owner=1, extra={"zone": "hand", "of": 0, "purpose": "discard"})
        by_id = {c.card_id: c.title for c in g.players[0].hand}
        return sorted(by_id[i] for i in EffectAI(0).decide(g, req, nested=False))
    for n in (1, 2, 3):
        assert HERA not in forced(n), n
    g.players[0].hand.clear()
    hand_of(g, (HERA, HERA, HERA, "Feint", APHRODITE, "Hindsight", "Divine Intervention", OFFERING))
    g.actions_left = 0
    assert forced(4) == sorted(c.title for c in MedusaAI(0).choose_discard(g, 0, 4, "hand_limit"))


def test_hera_is_priced_above_her_printed_three(bprd):
    from sparring.search.adapter import card_worth
    g = mk(bprd)
    hera, hindsight = give(g, 0, HERA), give(g, 0, "Hindsight")
    assert card_worth(hera) > card_worth(hindsight) + 2.0
    box_opened(g, "Woe", "Hope", "Confusion", "Greed")                 # her own turn, four Miseries out: a 7 to attack with now
    ai = MedusaAI(0)
    assert ai.keep(g, hera, g.players[0].hand) > ai.keep(g, hindsight, g.players[0].hand) + 0.25 * 4


def test_the_box_keeps_revealing_for_hera_and_zeus_where_the_plain_rule_stops(bprd):
    g = mk(bprd)
    far_from_the_rival(g)
    assert ask(g, [IDX["Misfortune"]]) is False                 # empty hand: the coin flip the bot does not take
    hand_of(g, (HERA, ZEUS))
    assert ask(g, [IDX["Misfortune"]]) is True                  # one more Misery is +1 to Hera and the second one Zeus needs
    g.players[0].hand.clear()
    hand_of(g, (HERA, HERA))
    assert ask(g, [IDX["Misfortune"]]) is True                  # +1 to each of the two attacks of the turn


@pytest.mark.parametrize("bot", sorted(BOTS))
def test_the_box_still_stops_before_a_lethal_or_very_costly_stop(bprd, bot):
    g = mk(bprd)
    far_from_the_rival(g)
    hand_of(g, (HERA, HERA, ZEUS, APHRODITE))
    effects = effect_ai_of(BOTS[bot]())
    g.fighters["pandora"].hp = 3
    assert ask(g, [IDX["Misfortune"], IDX["Hope"]], top=IDX["Toil"], ai=effects) is False      # three revealed, 3 damage: lethal
    g.fighters["pandora"].hp = 4
    assert ask(g, [IDX["Misfortune"], IDX["Hope"]], ai=effects) is False                       # 3 in 5 to be left at 1
    g.fighters["pandora"].hp = 14
    assert ask(g, [IDX["Misfortune"]], ai=effects) is True


def test_what_each_misery_adds_to_the_hand(bprd):
    g = mk(bprd)
    assert ai_pandora.reveal_bonus(g, 0, 1) == 0
    give(g, 0, HERA)
    assert ai_pandora.reveal_bonus(g, 0, 1) == pytest.approx(ai_pandora.HERA_PER_MISERY)
    g.players[0].hand.clear()
    give(g, 0, ZEUS)
    assert ai_pandora.reveal_bonus(g, 0, 0) == 0                                            # one Misery: Zeus still waits for the second
    assert ai_pandora.reveal_bonus(g, 0, 1) == pytest.approx(2 * ai_pandora.DRAW)           # the second: it draws two
    assert ai_pandora.reveal_bonus(g, 0, 2) == pytest.approx(ai_pandora.DRAW)
    g.players[0].hand.clear()
    give(g, 0, APHRODITE)
    assert ai_pandora.reveal_bonus(g, 0, 1) == 0                                            # unhurt: nothing to heal
    g.fighters["pandora"].hp = 12
    assert ai_pandora.reveal_bonus(g, 0, 1) > 0 and ai_pandora.reveal_bonus(g, 0, 2) == 0   # two points missing: the third Misery heals nothing
    g.turn = 1
    assert ai_pandora.reveal_bonus(g, 0, 1) == 0                                            # not her turn: nothing is played with it


def simulated_box(seed, pandora_seat, hp):
    """The start of a Pandora turn inside the search's simulations (a determinized clone, its controllers the `SearchController`s): the damage
    the Box costs her and the Miseries revealed. `pandora_seat` 0: she is the observer (the bot); 1: the rival the search models."""
    import random
    from sparring.board import Board
    from sparring.hellboy_script import ChasingHellboy
    from sparring.state import Game
    heroes = ("pandora", "hellboy") if pandora_seat == 0 else ("hellboy", "pandora")
    g = Game.new(Board.load("bprd-hq"), seed, {0: MedusaAI(0), 1: ChasingHellboy(1, seed)}, bot_player=0, heroes=heroes)
    g.turn = pandora_seat
    state = EngineState(g, observer=0).clone()
    state.determinize(0, random.Random(seed))
    sim_game = state.game
    sim_game.fighters["pandora"].hp = hp
    sim_game.begin_turn()
    return hp - sim_game.fighters["pandora"].hp, sim_game.fx.counter_value(pandora_seat, "revealed")


@pytest.mark.parametrize("seat", [0, 1])
def test_a_simulated_pandora_does_not_walk_into_three_feathers(monkeypatch, seat):
    """The search's simulations answer the Box with her stopping rule, for the bot's Pandora and for a Pandora it models as the rival: the
    generic yes took 2 to 6 damage every simulated turn (reviewer's probe, 29/11/2026), so at 6 hit points or less every line had her dead."""
    from sparring.search import adapter
    answers = []
    rule = ai_pandora.reveal_again

    def both(ai, game, req, cheap):              # the simulations' answer next to the live rule's (the chance of dying priced at every stop)
        out = rule(ai, game, req, cheap)
        answers.append((out, rule(ai, game, req, False), game.hero(req.player).hp, req.extra["feathers"]))
        return out
    monkeypatch.setattr(ai_pandora, "reveal_again", both)
    for hp in (2, 3, 4, 6):
        runs = [simulated_box(seed, seat, hp) for seed in range(1, 13)]
        assert all(damage < hp for damage, _ in runs), (hp, runs)               # never a stop that kills her
        assert sum(damage for damage, _ in runs) <= 2, (hp, runs)               # one priced gamble lost in 12 (seed 9: Toil, then Misfortune)
        assert sum(revealed for _, revealed in runs) >= 12 * 1.5, runs          # the feather-free reveals are still taken
    assert answers and all(sim == live for sim, live, _, _ in answers), answers
    assert not any(keep and hp <= 2 and feathers for keep, _, hp, feathers in answers)
    monkeypatch.setattr(adapter.SearchController, "choose_effect", lambda self, game, req: None)     # the generic answer, as before
    assert sum(simulated_box(seed, seat, 14)[0] for seed in range(1, 13)) >= 12 * 2


def test_another_optional_of_the_box_run_is_not_the_keep_revealing_question(bprd):
    """The Box's stop deals its damage inside the same run (key `pandora_box/...`): a rival that may take that damage instead asks an optional
    with the same key prefix (Baba Yaga, tests/test_pandora_matrix.py: a KeyError in the search's simulations). Only the Box's own question
    ("box": "open") gets the stopping rule."""
    from sparring.search.adapter import SearchController
    g = mk(bprd)
    other = ChoiceRequest("optional", 1, [True, False], key="pandora_box/0:3", prompt="", card_owner=0, extra={})
    assert SearchController(1, None).choose_effect(g, other) is None
    EffectAI(1).decide(g, other, nested=False)                           # the generic answer of optionals, not a KeyError
    box_question = ChoiceRequest("optional", 0, [True, False], key="pandora_box/0:0", prompt="", card_owner=0,
                                 extra={"box": "open", "unrevealed": [1, 2, 3, 5, 6], "feathers": 0, "top": None})
    assert SearchController(0, None).choose_effect(g, box_question) == [ai_pandora.keep_revealing(EffectAI(0), g, box_question)]
