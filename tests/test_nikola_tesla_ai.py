"""How the bot plays Nikola Tesla (sparring/ai_tesla.py): the tier of coils each card's request answers, what Death Ray and X-Ray Radiation are
worth with the coils behind them, the price of the AFTERs, and whole games with the heuristic and the search AI in both seats."""
from __future__ import annotations

import pytest

from conftest import give
from sparring import ai_tesla, sim
from sparring.ai_effects import EffectAI
from sparring.ai_medusa import MedusaAI, Model
from sparring.effects.choose import ChoiceRequest, SyntheticChooser
from sparring.search.controller import make_bot_ai
from test_effects_combat import pair
from test_nikola_tesla_effects import mk, coils

NONE, ONE, TWO = 0, 1, 2


def request(g, title, options, extra=None, moment="during", player=0):
    card = give(g, player, title)
    return ChoiceRequest("effect", player, list(options), key=f"{moment}/0:0", prompt="", card_id=card.card_id, card_owner=player,
                         extra={"tag": "discharge", **(extra or {})})


# ---------------------------------------------------------------- the tiers

def test_death_ray_pays_every_coil_it_can(bprd):
    for n, tier in ((1, ONE), (2, TWO)):
        g = mk(bprd, coils=n)
        assert ai_tesla.pick_discharge(g, request(g, "Death Ray", range(n + 1))) == tier


def test_a_card_that_brings_nothing_is_not_paid_for(bprd):
    g = mk(bprd, coils=2)
    a, d = pair(g, "tesla", "hellboy")
    d.pos = max(g.board.spaces, key=lambda s: g.board.distance(a.pos, s))                 # nobody in his zone
    assert ai_tesla.pick_discharge(g, request(g, "Lightning Storm", [0, 1, 2], moment="after")) == NONE


def test_lightning_storm_pays_for_each_rival_in_his_zone(bprd):
    g = mk(bprd, coils=2)
    pair(g, "tesla", "hellboy")
    assert ai_tesla.pick_discharge(g, request(g, "Lightning Storm", [0, 1, 2], moment="after")) == TWO


def test_a_card_drawn_for_a_coil_is_not_worth_the_coil_but_two_cards_and_a_heal_are(bprd):
    g = mk(bprd, coils=2)
    g.fighters["tesla"].hp = g.fighters["tesla"].max_hp
    assert ai_tesla.pick_discharge(g, request(g, "Intense Experimentation", [0, 1, 2], moment="after")) == NONE
    g.fighters["tesla"].hp -= 5
    assert ai_tesla.pick_discharge(g, request(g, "Intense Experimentation", [0, 1, 2], moment="after")) == TWO


def test_the_alternating_current_heals_when_hurt_and_charges_when_not(bprd):
    g = mk(bprd, coils=2)
    g.fighters["tesla"].hp = g.fighters["tesla"].max_hp
    assert ai_tesla.pick_discharge(g, request(g, "The Alternating Current", [0, 1], moment="after")) == 0
    g.fighters["tesla"].hp = 6
    assert ai_tesla.pick_discharge(g, request(g, "The Alternating Current", [0, 1], moment="after")) == 1


def test_polyphase_ignores_a_big_value_for_two_coils_and_does_not_bother_with_a_zero(bprd):
    g = mk(bprd, coils=2)
    assert ai_tesla.pick_discharge(g, request(g, "Polyphase Coils", [0, 1, 2], extra={"values": [3, 5]}, moment="immediately")) == TWO
    assert ai_tesla.pick_discharge(g, request(g, "Polyphase Coils", [0, 1, 2], extra={"values": [3, 0]}, moment="immediately")) == NONE


def test_the_answer_is_the_same_in_the_live_chooser_and_the_rollout(bprd):
    g = mk(bprd, coils=2)
    req = request(g, "Death Ray", [0, 1, 2])
    live = EffectAI(0)._effect(g, req, False)
    assert live == [TWO] and SyntheticChooser(True)._effect(g, req) == [TWO] and SyntheticChooser(False)._effect(g, req) == [TWO]


def test_another_heros_request_is_none(bprd):
    g = mk(bprd, coils=2)
    foe = give(g, 1, "Excalibur")
    req = ChoiceRequest("effect", 1, [0, 1], key="during/0:0", prompt="", card_id=foe.card_id, card_owner=1, extra={"tag": "discharge"})
    assert ai_tesla.pick_discharge(g, req) is None


# ---------------------------------------------------------------- the value of the cards

def test_death_ray_is_worth_what_the_coils_behind_it_pay(bprd):
    g = mk(bprd)
    ray = give(g, 0, "Death Ray")
    values = []
    for n in (0, 1, 2):
        g.fx.set_counter(0, "coils", n)
        values.append(ai_tesla.attack_value(g, 0, ray))
    assert values == [3, 5, 7]
    assert ai_tesla.attack_value(g, 1, ray) is None and ai_tesla.attack_value(g, 0, give(g, 0, "7 Hertz")) is None


def test_the_planner_prefers_death_ray_with_two_coils_to_with_none(bprd):
    g = mk(bprd, coils=2)
    tesla, hellboy = pair(g, "tesla", "hellboy")
    ray = give(g, 0, "Death Ray")
    ai, model = MedusaAI(0), Model(g, 0)
    charged = ai.attack_outcome(g, model, tesla, hellboy, ray)[1]
    g.fx.set_counter(0, "coils", 0)
    assert charged > ai.attack_outcome(g, model, tesla, hellboy, ray)[1]


def test_kinetic_induction_is_worth_more_with_empty_coils(bprd):
    g = mk(bprd, coils=0)
    kin = give(g, 0, "Kinetic Induction")
    empty = ai_tesla.after_value(g, 0, kin, 0.5, 1.0, 0.4)
    g.fx.set_counter(0, "coils", 2)
    assert empty > ai_tesla.after_value(g, 0, kin, 0.5, 1.0, 0.4) == 0


# ---------------------------------------------------------------- whole games

def test_the_heuristic_ai_plays_tesla_and_wins_most_games_against_the_chaser():
    wins = sum(sim.play(seed, bot_hero="nikola-tesla", human_hero="hellboy", rival="chaser", max_turns=40).winner == "Nikola Tesla" for seed in range(6))
    assert wins >= 3


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_ismcts_plays_tesla_in_a_game_and_pays_coils(seed, monkeypatch):
    paid = []
    live = ai_tesla.pick_discharge
    monkeypatch.setattr(ai_tesla, "pick_discharge", lambda game, req: paid.append(live(game, req)) or paid[-1])
    ai = make_bot_ai({"ai": "ismcts", "ai_iterations": 40, "ai_seed": seed})
    out = sim.play(seed, bot_hero="nikola-tesla", human_hero="hellboy", medusa=ai, rival="chaser", max_turns=40)
    assert out.turns >= 3 and ai.fallbacks == 0
    assert any(k for k in paid), "the search never paid a coil in a whole game"


@pytest.mark.parametrize("seed", [1, 2])
def test_the_search_plays_against_a_human_tesla(seed):
    ai = make_bot_ai({"ai": "ismcts", "ai_iterations": 30, "ai_seed": seed})
    out = sim.play(seed, bot_hero="hellboy", human_hero="nikola-tesla", medusa=ai, rival="chaser", max_turns=40)
    assert out.turns >= 3 and ai.fallbacks == 0
