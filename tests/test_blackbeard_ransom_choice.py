"""The bot as the opponent of Blackbeard chooses among the lines of a ransom card with the Treasury in mind (Ivan 29/11/2026) and the chat says plainly
which line each coin cancelled (sparring/ai_blackbeard.py `ransom_pays`, sparring/effects/plugins_blackbeard.py `ransom_lines`).

The live game that asked for it (state/session.log, turn 9): Blackbeard (human) at 12/13 with both Sea Dogs defeated and one doubloon in the Treasury plays
Scourge of the Seven Seas; Pandora paid on the Sea Dog line and the log only said that Blackbeard recovered 1 and gained an action."""
from __future__ import annotations

import pytest

from conftest import give
from sparring import ai_blackbeard
from sparring.ai_effects import EffectAI
from sparring.ai_medusa import MedusaAI
from sparring.effects import narrate
from sparring.effects.choose import ChoiceRequest, ControllerChooser
from sparring.effects.run import Ctx, EffectRun
from sparring.effects.select import counter_value
from sparring.state import Game
from test_bigfoot_effects import Answers

BLACKBEARD = 1                    # the human's seat; Pandora (the bot) is player 0
HEAL, SUMMON, ACTION = "heal", "summon", "action"
LINE = {HEAL: "la curacion de Blackbeard", SUMMON: "el Sea Dog que vuelve a la mesa", ACTION: "la accion extra de Blackbeard"}


def table(bprd, held, treasury, hp=12, defeated=("seadog1", "seadog2"), seed=3, foe="pandora"):
    """Blackbeard (player 1, his turn) against `foe` driven by the real bot AI (player 0)."""
    ctl = {0: MedusaAI(0), 1: Answers()}
    g = Game.new(bprd, seed, controllers=ctl, heroes=(foe, "blackbeard"), bot_player=0)
    g.turn, g.turn_no = 1, 2
    g.begin_turn(emit=False)
    for p in g.players:
        p.hand.clear()
    g.fx.set_counter(BLACKBEARD, "doubloons", held)
    g.fx.set_counter(BLACKBEARD, "treasury", treasury)
    g.fighters["blackbeard"].hp = hp
    for fid in defeated:
        g.defeat(g.fighters[fid])
    return g


def coins(g):
    return counter_value(g, BLACKBEARD, "doubloons"), counter_value(g, BLACKBEARD, "treasury")


def play(g, title):
    """Blackbeard plays `title` as a scheme through the interpreter; returns (the narrated line, the ransom questions the bot was asked)."""
    card = give(g, BLACKBEARD, title)
    ctx = Ctx(owner=BLACKBEARD, this_fid="blackbeard", card_id=card.card_id, moment="scheme")
    run = EffectRun.for_card("blackbeard", title, "scheme", ctx)
    before = narrate.snapshot(g)
    asked = []
    bot = g.controllers[0]
    orig = bot.choose_effect

    def spy(game, req):
        if "ransom" in req.extra:
            asked.append(req)
        return orig(game, req)
    bot.choose_effect = spy
    assert run.run(g, {0: ControllerChooser(), 1: ControllerChooser()}) is None
    return narrate.describe(g, before, run), asked


def costs(g):
    """What the bot's valuation says each Scourge line costs it, in the order of the card."""
    ai = EffectAI(0)
    return [ai_blackbeard.effect_cost(ai, g, 0, {"what": HEAL, "amount": 2}),
            ai_blackbeard.effect_cost(ai, g, 0, {"what": SUMMON, "defeated": True}),
            ai_blackbeard.effect_cost(ai, g, 0, {"what": ACTION})]


# ---------------------------------------------------------------- the live position

def test_live_position_prices_of_the_three_scourge_lines(bprd):
    g = table(bprd, held=2, treasury=1, hp=12)           # Blackbeard 12/13 (the card is 13), both Sea Dogs defeated
    g.fighters["blackbeard"].max_hp = 13
    heal, summon, action = costs(g)
    assert heal == pytest.approx(1.0)                    # the heal is capped by the 13 maximum: 1 hit point, W_HERO 1.0
    assert summon == pytest.approx(ai_blackbeard.SEA_DOG_BACK) == pytest.approx(1.3)
    assert action == pytest.approx(ai_blackbeard.ACTION_BONUS) == pytest.approx(1.4)
    assert action > summon > ai_blackbeard.COIN + ai_blackbeard.PAY_MARGIN > heal       # Ivan 29/11/2026: heal > action > Sea Dog; a coin is worth 1.25


def test_a_real_heal_is_the_dearest_line(bprd):
    g = table(bprd, held=2, treasury=1, hp=8)
    g.fighters["blackbeard"].max_hp = 13
    assert costs(g)[0] == pytest.approx(2.0)
    assert costs(g)[0] > costs(g)[2]


@pytest.mark.parametrize("treasury, paid", [(1, [ACTION]), (2, [SUMMON, ACTION]), (3, [SUMMON, ACTION])])
def test_live_position_the_coins_cancel_the_action_first_and_the_chat_says_so(bprd, treasury, paid):
    """Treasury 1: the Sea Dog (line 2) clears the price of a coin but the action (line 3) is dearer, so the coin waits for it; the heal of 1 never
    clears it, so with 3 coins Pandora still lets it happen."""
    g = table(bprd, held=3 - treasury, treasury=treasury, hp=12)
    g.fighters["blackbeard"].max_hp = 13
    line, asked = play(g, "Scourge of the Seven Seas")
    assert [r.extra["effect"]["what"] for r in asked] == [HEAL, SUMMON, ACTION][:len(asked)] and len(asked) >= len(paid)
    assert g.fighters["blackbeard"].hp == 13                                         # the heal of 1 happened
    assert g.fighters["seadog1"].alive == (SUMMON not in paid)
    assert coins(g) == (3 - treasury + len(paid), treasury - len(paid))
    assert line.count("paga 1 doblon") == len(paid), line
    for what in paid:
        assert f"para que no se aplique: {LINE[what]}" in line, line
    assert "recibe" not in line, line                        # the coin is told once, by the line that names what it cancelled


# ---------------------------------------------------------------- the joint choice

@pytest.mark.parametrize("hp, defeated, treasury, paid", [
    (12, ("seadog1", "seadog2"), 0, []),                     # nothing in the Treasury: no question at all
    (12, ("seadog1", "seadog2"), 1, [ACTION]),               # the dearest (the action) whatever its place on the card
    (12, ("seadog1", "seadog2"), 2, [SUMMON, ACTION]),       # the two dearest
    (12, ("seadog1", "seadog2"), 3, [SUMMON, ACTION]),       # a heal of 1 never clears the coin
    (6, (), 1, [HEAL]),                                      # a real heal of 2 beats the action (1.4) and the Sea Dog that only repositions (0.4)
    (6, (), 2, [HEAL, ACTION]),
])
def test_the_bot_pays_for_the_dearest_lines_the_treasury_buys(bprd, hp, defeated, treasury, paid):
    g = table(bprd, held=3 - treasury, treasury=treasury, hp=hp, defeated=defeated)
    g.fighters["blackbeard"].max_hp = 13
    line, asked = play(g, "Scourge of the Seven Seas")
    assert coins(g) == (3 - treasury + len(paid), treasury - len(paid))
    assert line.count("paga 1 doblon") == len(paid), line
    assert bool(asked) == bool(treasury)
    for what in paid:
        assert f"para que no se aplique: {LINE[what]}" in line, line


def ransom_req(g, effect, later, treasury, n=1):
    return ChoiceRequest("optional", 0, [True, False], 1, 1, None, "scheme/0:0", "pay the ransom?",
                         {"ransom": n, "effect": effect, "treasury": treasury, "later": later}, 1)


def test_a_coin_is_kept_for_a_later_line_that_costs_strictly_more(bprd):
    g = table(bprd, held=2, treasury=1)
    ai = EffectAI(0)
    summon, action = {"what": SUMMON, "defeated": True}, {"what": ACTION}
    assert ai.decide(g, ransom_req(g, summon, [{"ransom": 1, "effect": action}], 1), False) == [False]
    assert ai.decide(g, ransom_req(g, action, [{"ransom": 1, "effect": summon}], 1), False) == [True]


def test_equal_lines_do_not_keep_the_coin_waiting(bprd):
    g = table(bprd, held=2, treasury=1)
    action = {"what": ACTION}
    assert EffectAI(0).decide(g, ransom_req(g, action, [{"ransom": 1, "effect": action}], 1), False) == [True]


def test_a_line_that_does_not_clear_the_price_of_the_coin_is_never_paid(bprd):
    g = table(bprd, held=2, treasury=3, hp=13)
    assert EffectAI(0).decide(g, ransom_req(g, {"what": HEAL, "amount": 2}, [], 3), False) == [False]       # full health: the heal costs nothing


def test_a_single_line_ransom_is_decided_as_before(bprd):
    g = table(bprd, held=2, treasury=1)
    assert EffectAI(0).decide(g, ransom_req(g, {"what": ACTION}, [], 1), False) == [True]       # no `later`: the old rule, the line against the coin


def test_the_interpreter_tells_the_bot_the_lines_still_to_come(bprd):
    g = table(bprd, held=1, treasury=2)
    _, asked = play(g, "Scourge of the Seven Seas")
    first = asked[0].extra
    assert [x["effect"]["what"] for x in first["later"]] == [SUMMON, ACTION] and first["treasury"] == 2
    assert asked[1].extra["later"][0]["effect"]["what"] == ACTION


# ---------------------------------------------------------------- the narration of every ransom

def test_scourge_names_the_line_each_coin_cancels_heal_and_action(bprd):
    g = table(bprd, held=1, treasury=2, hp=6, defeated=())
    g.fighters["blackbeard"].max_hp = 13
    line, _ = play(g, "Scourge of the Seven Seas")
    assert "Pandora paga 1 doblon del Tesoro para que no se aplique: la curacion de Blackbeard (2 PV) (Blackbeard tiene 2, el Tesoro 1)" in line, line
    assert "Pandora paga 1 doblon del Tesoro para que no se aplique: la accion extra de Blackbeard (Blackbeard tiene 3, el Tesoro 0)" in line, line


def test_a_scourge_nobody_pays_says_nothing_about_coins(bprd):
    g = table(bprd, held=3, treasury=0)
    line, _ = play(g, "Scourge of the Seven Seas")
    assert "doblon" not in line and "Tesoro" not in line, line


def test_brace_names_the_damage_it_cancels(bprd):
    g = table(bprd, held=1, treasury=2, defeated=())
    g.fighters["blackbeard"].pos, g.fighters["pandora"].pos = 1, 1
    ai = EffectAI(0)
    ai_effect = {"what": "damage", "amount": 3, "fighters": ["pandora"]}
    g.fighters["pandora"].hp = 2
    assert ai.decide(g, ransom_req(g, ai_effect, [], 2, n=2), False) == [True]
    from sparring.effects import plugins_blackbeard as pb
    run = EffectRun([], Ctx(owner=BLACKBEARD, card_id=1))
    pb.note_ransom(g, run, 0, 2, ai_effect)
    assert pb.ransom_lines(g, run) == ["Pandora paga 2 doblones del Tesoro para que no se aplique: el dano de 3 a Pandora (Blackbeard tiene 3, el Tesoro 0)"]


def test_avast_ye_the_random_discard_and_the_pistols_of_the_wall_name_their_line(bprd, monkeypatch):
    from sparring.effects import plugins_blackbeard as pb
    g = table(bprd, held=2, treasury=1, defeated=())
    monkeypatch.setattr(ai_blackbeard, "ransom_pays", lambda ai, game, req: True)
    run = EffectRun([], Ctx(owner=BLACKBEARD, card_id=1))
    pb.note_ransom(g, run, 0, 1, {"what": "random_discard", "cards": [g.players[0].deck[0].card_id]})
    pb.note_ransom(g, run, 0, 1, {"what": "damage", "amount": 1, "fighters": ["pandora"]})
    first, second = pb.ransom_lines(g, run)
    assert "para que no se aplique: el descarte de " in first and first.endswith("(Blackbeard tiene 3, el Tesoro 0)"), first
    assert "para que no se aplique: el dano de 1 a Pandora" in second, second


def test_every_other_card_says_its_line(bprd):
    from sparring.effects import plugins_blackbeard as pb
    g = table(bprd, held=2, treasury=1, defeated=())
    run = EffectRun([], Ctx(owner=BLACKBEARD, card_id=1))
    for effect in ({"what": "random_discard", "which": "la tercera"}, {"what": "cancel", "moments": 1}, {"what": ACTION}):
        pb.note_ransom(g, run, 0, 1, effect)
    pb.note_ransom(g, run, 0, 1, None)                          # Queen Anne's Revenge: a payment, nothing cancelled
    lines = pb.ransom_lines(g, run)
    assert "el descarte de una carta al azar" in lines[0] and "la cancelacion de los efectos de la carta" in lines[1]
    assert "la accion extra de Blackbeard" in lines[2]
    assert "Queen Anne's Revenge" in lines[3] and "para que no se aplique" not in lines[3], lines[3]


def test_the_english_strings_exist_for_every_line(bprd):
    from sparring.i18n import using
    from sparring.effects import plugins_blackbeard as pb
    g = table(bprd, held=2, treasury=1, defeated=())
    with using("en"):
        run = EffectRun([], Ctx(owner=BLACKBEARD, card_id=1))
        for effect in ({"what": HEAL, "amount": 2}, {"what": SUMMON, "defeated": True}, {"what": SUMMON, "defeated": False}, {"what": ACTION}):
            pb.note_ransom(g, run, 0, 1, effect)
        lines = pb.ransom_lines(g, run)
    assert lines[0].startswith("Pandora pays 1 doubloon from the Treasury so this does not apply: Blackbeard's healing (2 HP)"), lines[0]
    assert all("narr." not in x for x in lines), lines


# ---------------------------------------------------------------- the question the human reads

def test_the_panel_question_names_the_amount_the_heal_gives(bprd):
    from sparring.session_choices import ransom_what
    g = table(bprd, held=2, treasury=1)
    req = ChoiceRequest("optional", 1, [True, False], 1, 1, None, "scheme/0:0", "", {"ransom": 1, "effect": {"what": HEAL, "amount": 2}, "treasury": 1}, 1)
    assert "2" in ransom_what(g, req)
    for what, word in ((SUMMON, "Sea Dog"), (ACTION, "1 accion")):
        req.extra["effect"] = {"what": what}
        assert word in ransom_what(g, req)


@pytest.mark.parametrize("name, bonus, treasury, paid", [("ACTION_BONUS", 3.0, 1, [ACTION]), ("ACTION_BONUS", 3.0, 2, [HEAL, ACTION]),
                                                          ("SEA_DOG_BACK", 3.0, 1, [SUMMON])])
def test_the_dearest_line_wins_the_coin_whatever_its_place_on_the_card(bprd, monkeypatch, name, bonus, treasury, paid):
    """One line is made dearer than the rest: whatever its place, the coin goes there and not to the first line that clears its price."""
    monkeypatch.setattr(ai_blackbeard, name, bonus)
    g = table(bprd, held=3 - treasury, treasury=treasury, hp=8, defeated=("seadog1",))
    g.fighters["blackbeard"].max_hp = 13
    line, asked = play(g, "Scourge of the Seven Seas")
    assert line.count("paga 1 doblon") == len(paid), line
    for what in paid:
        assert f"para que no se aplique: {LINE[what]}" in line, line


# ---------------------------------------------------------------- the heal that would really heal, the lines not reached yet, the search

def test_the_heal_named_is_what_it_would_really_heal(bprd):
    from sparring.effects import plugins_blackbeard as pb
    from sparring.session_choices import ransom_what
    g = table(bprd, held=2, treasury=1, hp=12)
    g.fighters["blackbeard"].max_hp = 13
    run = EffectRun([], Ctx(owner=BLACKBEARD, card_id=1))
    effect = pb.describe_effect(g, run, [{"op": "heal", "target": "hero", "amount": 2}])
    assert effect == {"what": HEAL, "amount": 1}                                       # 12/13: it heals 1
    req = ChoiceRequest("optional", 1, [True, False], 1, 1, None, "scheme/0:0", "", {"ransom": 1, "effect": effect, "treasury": 1}, 1)
    assert ransom_what(g, req) == "Blackbeard recupera 1 de vida"
    g.fighters["blackbeard"].hp = 6
    assert pb.describe_effect(g, run, [{"op": "heal", "target": "hero", "amount": 2}])["amount"] == 2


def test_a_line_that_cannot_be_described_before_its_turn_never_stops_the_card(bprd):
    from sparring.effects import plugins_blackbeard as pb
    g = table(bprd, held=2, treasury=1)
    cost = [{"op": "counter", "name": "treasury", "delta": -1}, {"op": "counter", "name": "doubloons", "delta": 1}]
    ops = [{"op": "optional", "chooser": "opponent", "cost": cost, "ops": [], "else": [{"op": "gain_action", "amount": 1}]},
           {"op": "optional", "chooser": "opponent", "cost": cost, "ops": [], "else": [{"op": "discard", "cards": "$chosen"}]}]
    run = EffectRun(ops, Ctx(owner=BLACKBEARD, card_id=1))
    assert pb.later_ransoms(g, run) == [{"ransom": 1, "effect": {"what": "other"}}]
    assert ai_blackbeard.effect_cost(EffectAI(0), g, 0, {"what": "other"}) == 0.0


def test_the_searchs_simulations_answer_a_ransom_with_the_live_rule_not_with_yes(bprd):
    from sparring.search.adapter import SearchController
    g = table(bprd, held=2, treasury=1, hp=12)
    g.fighters["blackbeard"].max_hp = 13
    ctl = SearchController(0, None)
    for effect, later, expected in (({"what": HEAL, "amount": 1}, [], [False]), ({"what": ACTION}, [], [True]),
                                    ({"what": SUMMON, "defeated": True}, [{"ransom": 1, "effect": {"what": ACTION}}], [False])):
        req = ransom_req(g, effect, later, 1)
        assert ctl.choose_effect(g, req) == expected == [ai_blackbeard.ransom_pays(EffectAI(0), g, req)]
    other = ChoiceRequest("optional", 0, [True, False], 1, 1, None, "x/0:0", "", {}, 1)
    assert ctl.choose_effect(g, other) is None                       # anything else keeps the generic answer
