"""Blackbeard's doubloons are read from the table (sparring/session_blackbeard.py; Ivan 27/11/2026): the bot makes the Treasury zone under the
chest, moves the doubloons in and out whoever plays him, reads the zone back, and a doubloon the human moves by hand wins over the engine.

The session runs on the fake table, but everything about the doubloons runs for REAL on the Lua stub (`StubCoinTable`): the zone, the stack that
is one object, `takeObject` whose doubloon is still spawning until the next message, a doubloon in a player's hand. The places are the ones of the
real config/table.json. The Lua itself is tested in tests/test_blackbeard_coins_lua.py."""
from __future__ import annotations

import json

import pytest
from lupa import lua54

from sparring import session_blackbeard, treasury_layout
from sparring.effects.select import counter_value
from sparring.i18n import t
from sparring.tts import lua_blackbeard
from sparring.tts.ui import Event
from test_batch import click
from test_blackbeard_coins_lua import COIN_LUA, COIN_URL, RAW, STACK, TABLE, TILE, TILE_URL
from test_d3_table_effects import FxTable, build, human_hand, said
from test_e2_human_cards import press
from test_effects_bridge import STUB, conv

HELLBOY_HAND = ("Excalibur", "B.P.R.D. Training", "Service Pistol", "Right Hand Of Doom", "Second Shot")
BLACKBEARD_HAND = ("A Brace of Primed Pistols", "Avast Ye!", "Parley", "Give No Quarter", "Queen Anne's Revenge")


class StubCoinTable(FxTable):
    """The fake table with the chest, the doubloons and the Treasury zone on the Lua stub: their scripts run for real. Every message to the
    table is a later frame: what `takeObject` spawned in the one before is settled when the next one starts, never inside the same one."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.rt = lua54.LuaRuntime()
        self.rt.execute(STUB)
        self.rt.globals().JSON = self.rt.table_from({"encode": lambda v: json.dumps(conv(v))})
        self.rt.execute(f"COIN_URL = '{COIN_URL}'\n" + COIN_LUA)
        self.coin_scripts: list[str] = []          # "zone", "set N" (the Treasury count asked), "read": in the order they reached the table
        self.moved: list[int] = []                 # how many doubloons each `set` moved
        self.after_set = None                      # what the table does right after the bot's move (a doubloon that rolls away)
        self.unreachable = False                   # the scripts of the doubloons fail

    def __call__(self, msg):
        self.rt.execute("settle()")
        return super().__call__(msg)

    def _stub(self, s):
        if self.unreachable:
            return {"__error__": "the table does not answer"}
        if "local __rid" in s:
            n = len(self.rt.globals().SENT)
            self.rt.execute(s)
            reply = conv(self.rt.globals().SENT[n + 1])
            return {"__error__": reply["err"]} if "err" in reply else json.loads(reply["value"])
        self.rt.execute("function __OP()\n" + s + "\nend")
        return json.loads(self.rt.eval("__OP()"))

    def do_treasury_zone(self, s):
        self.coin_scripts.append("zone")
        return self._stub(s)

    def do_zone_overlaps(self, s):
        return self._stub(s)

    def do_set_doubloons(self, s):
        import re
        self.coin_scripts.append("set " + re.search(r"local WANT = (\d+)", s).group(1))
        out = self._stub(s)
        if isinstance(out, dict) and "moved" in out:
            self.moved.append(out["moved"])
        if self.after_set:
            self.after_set()
        return out

    def do_clear_setup(self, s):
        return self._stub(s)

    def do_read_treasury(self, s):
        self.coin_scripts.append("read")
        return self._stub(s)

    # -- what lies on the stub
    def lay(self, spec, stack=3):
        """As Prepare leaves it: the chest in the Box's slot, the whole stack on the middle place of his row."""
        self.spec = spec
        self.rt.execute(f"local t = mkobj({{guid = '{TILE}', type = 'Tile', name = 'Treasury', pos = Vector({spec.spot[0]}, 1.76, {spec.spot[1]})}})\n"
                        f"t.getCustomObject = function() return {{image = '{TILE_URL}'}} end\nSEATED = {{Red = true}}")
        if stack:
            at = spec.coin_spots[1]
            self.rt.execute(f"mkcoin({{guid = '{STACK}', x = {at[0]}, z = {at[2]}, qty = {stack}}})")

    def in_treasury(self) -> int:
        """Doubloons whose centre lies in the zone the session knows, counted off the stub (not by the scripts under test)."""
        cx, cz, hx, hz = self.zone_rect()
        return int(self.rt.eval(f"""(function()
  local n = 0
  for _, o in ipairs(getObjects()) do
    if o.image == COIN_URL and o.held_by_color == nil and math.abs(o.pos.x - {cx}) <= {hx} and math.abs(o.pos.z - {cz}) <= {hz} then n = n + o.qty end
  end
  return n
end)()"""))

    def zone_rect(self):
        zone = self.rt.globals().getObjectFromGUID(self.session.cfg.treasury_zone)
        return zone.pos.x, zone.pos.z, zone.scale.x / 2, zone.scale.z / 2

    def by_hand(self, into: bool, hold: bool = False):
        """The human takes one doubloon (out of a stack if need be) and drops it on the chest (`into`) or beside his row; `hold`: keeps it in the hand."""
        cx, cz, hx, hz = self.zone_rect()
        x, z = (cx, cz + 0.3) if into else (self.spec.coin_spots[0][0], self.spec.coin_spots[0][2])
        self.rt.execute(f"""local pick = nil
for _, o in ipairs(getObjects()) do
  local inside = math.abs(o.pos.x - {cx}) <= {hx} and math.abs(o.pos.z - {cz}) <= {hz}
  if o.image == COIN_URL and inside ~= {'true' if into else 'false'} and pick == nil then pick = o end
end
assert(pick ~= nil, 'no doubloon to take')
if pick.qty > 1 then pick = pick.takeObject({{position = Vector({x}, 1.8, {z})}}) pick.spawning = nil else pick.pos = Vector({x}, 1.8, {z}) end
{"pick.held_by_color = 'Red'" if hold else ""}
HELD_COIN = pick""")

    def chest_pings(self) -> int:
        self.rt.execute("for _, f in ipairs(TIMERS) do f() end TIMERS = {}")
        return len(conv(self.rt.globals().PINGS) or []) if self.rt.globals().PINGS is not None else 0


@pytest.fixture
def coin_rig(request, tmp_path):
    bot, human, hand = request.param
    session, table, game, fake, cfg, client = build(tmp_path, bot, human, hand, table_cls=StubCoinTable)
    side = "bot" if bot == "blackbeard" else "human" if human == "blackbeard" else None
    if side:
        session.cfg.treasury = treasury_layout.spec(RAW, side, TABLE)       # the REAL table's places, not the test configuration's
        table.lay(session.cfg.treasury)
    session.cfg.zone_spawns, session.cfg.remove_plan = {}, ()                # only the Treasury's zone is at stake at start-up
    session._startup_notes = []
    yield session, table, game, fake, cfg
    client.close()
    fake.close()


def with_coins(bot, human, *hand):
    return pytest.mark.parametrize("coin_rig", [(bot, human, hand)], indirect=True)


def coins(game, player):
    return counter_value(game, player, "doubloons"), counter_value(game, player, "treasury")


def started(coin_rig):
    """The start-up made the zone and the game began: the Treasury holds its one doubloon. The human Blackbeard's question (pay for an action?)
    is answered No, so no question is open."""
    session, table, game, fake, cfg = coin_rig
    session.prepare_table(resume=False)
    session_blackbeard.track(session, announce=True)          # what `_begin_game` does
    if session.effect_run is not None and session.effect_run.awaiting is not None:
        press(session, table, False)
    else:
        click(session, table, Event.MANEUVER)
    table.coin_scripts.clear()
    table.moved.clear()
    table.rt.execute("TIMERS = {}; PINGS = {}")
    table.point_pings.clear()
    return session, table, game, cfg


# ---------------------------------------------------------------- the zone at start-up

@with_coins("hellboy", "blackbeard", *HELLBOY_HAND)
def test_start_up_makes_the_treasury_zone_under_the_human_s_chest_and_the_session_file_keeps_it(coin_rig):
    session, table, game, fake, cfg = coin_rig
    session.prepare_table(resume=False)
    guid = session.cfg.treasury_zone
    zone = table.rt.globals().getObjectFromGUID(guid)
    assert zone.type == "Scripting" and (zone.pos.x, zone.pos.z) == pytest.approx(session.cfg.treasury.spot)
    assert session.cfg.treasury.spot == pytest.approx((-6.7, 20.78)), "where Iván laid the chest by hand (human side)"
    assert session.to_dict()["zones_live"] == {"treasury_zone": guid}
    assert any(guid in text and t("blackbeard.zone_at_tile") in text for text, _ in session._startup_notes)


@with_coins("blackbeard", "hellboy", *BLACKBEARD_HAND)
def test_the_bot_s_blackbeard_gets_the_same_zone_under_its_own_chest(coin_rig):
    session, table, game, fake, cfg = coin_rig
    session.prepare_table(resume=False)
    zone = table.rt.globals().getObjectFromGUID(session.cfg.treasury_zone)
    assert (zone.pos.x, zone.pos.z) == pytest.approx((5.13, 20.94)) and session.cfg.treasury.side == "bot"


@with_coins("hellboy", "blackbeard", *HELLBOY_HAND)
def test_a_resume_finds_the_saved_zone_and_makes_no_other(coin_rig):
    session, table, game, fake, cfg = coin_rig
    session.prepare_table(resume=False)
    saved = session.to_dict()["zones_live"]
    session.cfg.treasury_zone = None                                         # a new process: the configuration does not know it
    session._zone_origin.pop("treasury_zone")
    session._saved_zones = session.read_saved_zones(saved)
    session._startup_notes = []
    session.prepare_table(resume=True)
    assert session.cfg.treasury_zone == saved["treasury_zone"] and len(table.rt.globals().SPAWNS) == 1
    assert session.to_dict()["zones_live"] == saved and session._startup_notes == []


@with_coins("hellboy", "leonardo", *HELLBOY_HAND)
def test_nobody_playing_blackbeard_means_no_zone_and_the_doubloons_are_never_touched(coin_rig):
    session, table, game, fake, cfg = coin_rig
    session.prepare_table(resume=False)
    click(session, table, Event.MANEUVER)
    assert table.coin_scripts == [] and session.cfg.treasury_zone is None and session_blackbeard._player(session) is None


# ---------------------------------------------------------------- the bot moves the doubloons, whoever plays Blackbeard

@with_coins("hellboy", "blackbeard", *HELLBOY_HAND)
def test_the_start_of_a_game_gives_the_treasury_its_doubloon_reads_it_back_and_pings_the_chest(coin_rig):
    session, table, game, fake, cfg = coin_rig
    session.prepare_table(resume=False)
    session_blackbeard.track(session, announce=True)
    press(session, table, False)
    assert table.coin_scripts[:2] == ["zone", "set 1"] and table.coin_scripts[-1] == "read" and table.in_treasury() == 1
    assert table.moved[0] == 1 and table.chest_pings() == 1


@with_coins("hellboy", "blackbeard", *HELLBOY_HAND)
def test_nothing_is_read_off_the_table_before_the_bot_laid_the_doubloons_for_this_game(coin_rig):
    session, table, game, fake, cfg = coin_rig
    session.prepare_table(resume=False)                       # the whole stack is beside the chest: the Treasury of the table is empty
    msgs = press(session, table, False)
    assert "read" not in table.coin_scripts and coins(game, 1) == (2, 1) and not said(msgs, "TESORO")


@with_coins("blackbeard", "hellboy", *BLACKBEARD_HAND)
def test_the_first_button_of_a_game_does_not_read_a_table_the_bot_s_first_move_has_not_reached_yet(coin_rig, monkeypatch):
    """The start of a game queues the first move; the button that sends it must not take the still untouched table (0 in the Treasury) for a
    doubloon moved by hand."""
    from sparring import ai_blackbeard
    monkeypatch.setattr(ai_blackbeard, "action_pays", lambda ai, g, req: False)
    session, table, game, fake, cfg = coin_rig
    session.prepare_table(resume=False)
    session_blackbeard.track(session, announce=True)
    msgs = click(session, table, Event.MANEUVER)
    assert coins(game, 0) == (2, 1) and table.in_treasury() == 1 and not said(msgs, "TESORO")
    assert table.coin_scripts == ["zone", "set 1", "read"]


@with_coins("hellboy", "blackbeard", *HELLBOY_HAND)
def test_the_human_blackbeard_s_payment_for_an_action_is_moved_by_the_bot(coin_rig):
    session, table, game, fake, cfg = coin_rig
    session.prepare_table(resume=False)
    session_blackbeard.track(session, announce=True)
    msgs = press(session, table, True)                        # the doubloon for an action
    assert coins(game, 1) == (1, 2) and table.in_treasury() == 2 and sum(table.moved) == 2
    assert said(msgs, "Blackbeard paga 1 doblon al Tesoro (tiene 1, el Tesoro 2)") and not said(msgs, "TESORO:")


@with_coins("hellboy", "blackbeard", *HELLBOY_HAND)
def test_a_step_that_changes_nothing_moves_nothing_and_only_reads(coin_rig):
    session, table, game, cfg = started(coin_rig)
    msgs = click(session, table, Event.MANEUVER)
    assert table.coin_scripts == ["read"] and table.chest_pings() == 0 and not said(msgs, "TESORO")


@with_coins("blackbeard", "hellboy", *BLACKBEARD_HAND)
def test_a_ransom_the_human_pays_at_the_panel_takes_the_doubloons_out_of_the_bot_s_treasury(coin_rig, monkeypatch):
    from sparring import ai_blackbeard
    from test_blackbeard_human import bot_attacks, next_to_the_human, set_coins
    session, table, game, fake, cfg = coin_rig
    monkeypatch.setattr(ai_blackbeard, "action_pays", lambda ai, g, req: False)
    session.prepare_table(resume=False)
    next_to_the_human(session, table, game, cfg)
    set_coins(game, 0, 1, 2)
    session_blackbeard.track(session, announce=True)
    human_hand(table, game, "B.P.R.D. Training", "Excalibur", "Service Pistol", "Glimpse Of Hell", "Right Hand Of Doom")
    bot_attacks(session, table, game, "A Brace of Primed Pistols", "blackbeard", "hellboy", None)
    assert table.in_treasury() == 2
    msgs = press(session, table, True)                        # the human pays the 2 doubloons of the ransom
    assert coins(game, 0) == (3, 0) and table.in_treasury() == 0 and table.coin_scripts[-1] == "read"
    assert said(msgs, "paga 2 doblones del Tesoro para que no se aplique: el dano de 3 a") and said(msgs, "(Blackbeard tiene 3, el Tesoro 0)")


# ---------------------------------------------------------------- the table wins

@with_coins("hellboy", "blackbeard", *HELLBOY_HAND)
def test_a_doubloon_the_human_lays_on_the_chest_by_hand_sets_the_engine_and_is_said_with_both_counts_and_pinged(coin_rig):
    session, table, game, cfg = started(coin_rig)
    table.by_hand(into=True)
    msgs = click(session, table, Event.MANEUVER)
    assert coins(game, 1) == (1, 2), "the table wins and the three still add up"
    assert said(msgs, "TESORO: en la mesa hay 2 doblon(es) en el cofre y yo contaba 1. Vale la mesa: Blackbeard tiene 1 y el Tesoro 2.")
    assert table.point_pings == [1] and not any(s.startswith("set") for s in table.coin_scripts), "the bot pings the chest and moves nothing"
    assert table.in_treasury() == 2


@with_coins("blackbeard", "hellboy", *BLACKBEARD_HAND)
def test_a_doubloon_the_human_takes_out_of_the_bot_s_treasury_by_hand_is_blackbeard_s(coin_rig, monkeypatch):
    from sparring import ai_blackbeard
    monkeypatch.setattr(ai_blackbeard, "action_pays", lambda ai, g, req: False)
    session, table, game, cfg = started(coin_rig)
    table.by_hand(into=False)
    msgs = click(session, table, Event.MANEUVER)
    assert coins(game, 0) == (3, 0) and said(msgs, "yo contaba 1. Vale la mesa: Blackbeard tiene 3 y el Tesoro 0.")
    click(session, table, Event.MANEUVER)
    assert coins(game, 0) == (3, 0) and table.in_treasury() == 0, "the next step agrees with the table and moves nothing back"


@with_coins("blackbeard", "hellboy", *BLACKBEARD_HAND)
def test_a_ransom_is_offered_out_of_what_the_table_holds(coin_rig, monkeypatch):
    """The engine counted 1 in the Treasury (a ransom of 2 could not be paid); the human drops another on the chest, so the table holds 2 and
    the ransom of A Brace of Primed Pistols is offered."""
    from sparring import ai_blackbeard
    from test_blackbeard_human import bot_attacks, next_to_the_human
    monkeypatch.setattr(ai_blackbeard, "action_pays", lambda ai, g, req: False)
    session, table, game, cfg = started(coin_rig)
    next_to_the_human(session, table, game, cfg)
    table.by_hand(into=True)
    human_hand(table, game, "B.P.R.D. Training", "Excalibur", "Service Pistol", "Glimpse Of Hell", "Right Hand Of Doom")
    bot_attacks(session, table, game, "A Brace of Primed Pistols", "blackbeard", "hellboy", None)
    req = session._paused()[2].awaiting
    assert req.extra.get("ransom") == 2 and req.extra.get("treasury") == 2 and coins(game, 0) == (1, 2)


# ---------------------------------------------------------------- an open question about doubloons: the answer decides

@with_coins("hellboy", "blackbeard", *HELLBOY_HAND)
def test_a_human_who_lays_the_doubloon_and_then_answers_yes_pays_once(coin_rig):
    session, table, game, fake, cfg = coin_rig
    session.prepare_table(resume=False)
    session_blackbeard.track(session, announce=True)
    session._commit()                                          # the Treasury has its doubloon; the question "pay 1 for an action?" is open
    table.moved.clear()
    table.by_hand(into=True)                                   # they pay on the table...
    msgs = press(session, table, True)                         # ...and then say so on the panel
    assert coins(game, 1) == (1, 2) and table.in_treasury() == 2, "one payment, not two"
    assert sum(table.moved) == 0 and not said(msgs, "TESORO"), "the doubloon was already there: nothing to move, nothing to report"


@with_coins("hellboy", "blackbeard", *HELLBOY_HAND)
def test_a_human_who_lays_the_doubloon_and_then_answers_no_gets_it_back(coin_rig):
    session, table, game, fake, cfg = coin_rig
    session.prepare_table(resume=False)
    session_blackbeard.track(session, announce=True)
    session._commit()
    table.by_hand(into=True)
    press(session, table, False)
    assert coins(game, 1) == (2, 1) and table.in_treasury() == 1 and table.chest_pings() >= 1, "the bot takes it back out and pings"


# ---------------------------------------------------------------- readings that cannot be trusted

@with_coins("hellboy", "blackbeard", *HELLBOY_HAND)
def test_a_doubloon_in_the_player_s_hand_is_said_once_and_the_count_stays_until_it_is_back_on_the_table(coin_rig):
    session, table, game, cfg = started(coin_rig)
    table.by_hand(into=False, hold=True)                       # the Treasury's doubloon, picked up and not dropped
    msgs = click(session, table, Event.MANEUVER) + click(session, table, Event.MANEUVER)
    warnings = [m for m in msgs if "solo veo 2 doblon" in m]
    assert len(warnings) == 1 and "Blackbeard tiene 2 y el Tesoro 1" in warnings[0] and coins(game, 1) == (2, 1)
    table.rt.execute("HELD_COIN.held_by_color = nil")          # dropped beside his row
    msgs = click(session, table, Event.MANEUVER)
    assert coins(game, 1) == (3, 0) and said(msgs, "Vale la mesa: Blackbeard tiene 3 y el Tesoro 0.")


@with_coins("hellboy", "blackbeard", *HELLBOY_HAND)
def test_a_fourth_doubloon_is_said_and_never_corrupts_the_count(coin_rig):
    session, table, game, cfg = started(coin_rig)
    cx, cz, _, _ = table.zone_rect()
    table.rt.execute(f"mkcoin({{guid = 'extra1', x = {cx}, z = {cz - 0.5}}}); mkcoin({{guid = 'extra2', x = {cx}, z = {cz + 0.6}}})")
    msgs = click(session, table, Event.MANEUVER)
    assert said(msgs, "veo 5 doblones en la mesa y son tres") and coins(game, 1) == (2, 1)


@with_coins("hellboy", "blackbeard", *HELLBOY_HAND)
def test_a_table_that_does_not_answer_the_read_changes_nothing(coin_rig):
    session, table, game, cfg = started(coin_rig)
    table.by_hand(into=True)
    table.unreachable = True
    click(session, table, Event.MANEUVER)
    assert coins(game, 1) == (2, 1)


ROLL_OFF = "for _, o in ipairs(getObjects()) do if o.image == COIN_URL and o.spawning then o.pos = Vector(0, 1.8, 0) end end"


@with_coins("hellboy", "blackbeard", *HELLBOY_HAND)
def test_a_doubloon_that_does_not_end_where_the_bot_put_it_is_laid_again_at_the_next_button_and_never_given_back(coin_rig):
    session, table, game, fake, cfg = coin_rig
    session.prepare_table(resume=False)
    session_blackbeard.track(session, announce=True)
    session._commit()
    table.point_pings.clear()
    table.after_set = lambda: table.rt.execute(ROLL_OFF)
    msgs = press(session, table, True)                         # he pays 1: the bot's doubloon rolls off the chest
    assert coins(game, 1) == (1, 2) and table.in_treasury() == 1
    assert not said(msgs, "TESORO") and table.point_pings == [], "a first mismatch is not said: the bot tries again first"
    table.after_set = None
    msgs = click(session, table, Event.MANEUVER)               # the engine wins: the doubloon is laid again, not given back
    assert coins(game, 1) == (1, 2) and table.in_treasury() == 2 and not said(msgs, "Vale la mesa")
    assert table.coin_scripts[-1].startswith("read") and "set 2" in table.coin_scripts


@with_coins("hellboy", "blackbeard", *HELLBOY_HAND)
def test_when_the_second_lay_also_fails_it_is_said_with_both_counts_and_pinged_and_the_engine_still_wins(coin_rig):
    session, table, game, fake, cfg = coin_rig
    session.prepare_table(resume=False)
    session_blackbeard.track(session, announce=True)
    session._commit()
    table.point_pings.clear()
    table.after_set = lambda: table.in_treasury() >= 2 and table.by_hand(into=False)      # every lay ends with one coin out of the chest again
    press(session, table, True)
    msgs = click(session, table, Event.MANEUVER)
    assert said(msgs, "TESORO: he movido los doblones pero en el cofre hay 1 y deberia haber 2.") and table.point_pings == [1]
    assert coins(game, 1) == (1, 2)


@with_coins("hellboy", "blackbeard", *HELLBOY_HAND)
def test_a_doubloon_the_human_moves_after_the_bot_s_verified_lay_wins_over_the_baseline(coin_rig):
    session, table, game, cfg = started(coin_rig)
    table.by_hand(into=True)                                   # the table moved away from what it showed (1) and from the engine
    msgs = click(session, table, Event.MANEUVER)
    assert coins(game, 1) == (1, 2) and said(msgs, "Vale la mesa: Blackbeard tiene 1 y el Tesoro 2.")


@with_coins("hellboy", "blackbeard", *HELLBOY_HAND)
def test_a_treasury_zone_somebody_deleted_is_said_once_and_the_planned_place_counts(coin_rig):
    session, table, game, cfg = started(coin_rig)
    table.rt.execute(f"getObjectFromGUID('{session.cfg.treasury_zone}').destruct()")
    msgs = click(session, table, Event.MANEUVER) + click(session, table, Event.MANEUVER)
    assert len([m for m in msgs if "no encuentro la zona del Tesoro" in m]) == 1 and coins(game, 1) == (2, 1)


# ---------------------------------------------------------------- the real begin, setup and resume paths

@with_coins("hellboy", "blackbeard", *HELLBOY_HAND)
def test_a_new_game_lays_the_engine_s_treasury_count(coin_rig):
    session, table, game, fake, cfg = coin_rig
    session.prepare_table(resume=False)
    session._begin_game()
    press(session, table, False)
    assert table.in_treasury() == 1 and "set 1" in table.coin_scripts


@with_coins("blackbeard", "hellboy", *BLACKBEARD_HAND)
def test_a_game_that_begins_again_starts_from_its_own_count_whatever_the_last_one_left_on_the_chest(coin_rig, monkeypatch):
    from sparring import ai_blackbeard
    monkeypatch.setattr(ai_blackbeard, "action_pays", lambda ai, g, req: False)
    session, table, game, cfg = started(coin_rig)
    table.by_hand(into=True)                                   # the last game left 2 on the chest, laid by hand and never read
    session._begin_game()                                      # a restart: the counters are the new game's, 2 and 1
    msgs = click(session, table, Event.MANEUVER)
    assert coins(game, 0) == (2, 1) and table.in_treasury() == 1 and not said(msgs, "Vale la mesa")


@with_coins("hellboy", "blackbeard", *HELLBOY_HAND)
def test_the_end_of_the_setup_lays_the_doubloons_again_and_reads_nothing_before(coin_rig):
    session, table, game, cfg = started(coin_rig)
    table.by_hand(into=True)                                   # a table left over from the game before: 2 in the Treasury
    session.setup = {"stage": "wait_human", "mull_done": False, "mull_decision": None, "mull_step": "start", "human_mull": False}
    session._setup_begin()
    session._commit()
    assert coins(game, 1) == (2, 1) and table.in_treasury() == 1, "a new game starts from the rules, not from the table of the last one"


@with_coins("hellboy", "blackbeard", *HELLBOY_HAND)
def test_a_resumed_game_lays_the_saved_count(coin_rig):
    session, table, game, fake, cfg = coin_rig
    session.prepare_table(resume=False)
    game.fx.set_counter(1, "doubloons", 0)
    game.fx.set_counter(1, "treasury", 3)
    session._resume()
    press(session, table, False)
    assert table.in_treasury() == 3 and coins(game, 1) == (0, 3)


def test_the_zone_key_is_one_of_the_zones_saved_with_the_session():
    from sparring import table_prep
    assert session_blackbeard.ZONE_KEY in table_prep.ZONE_KEYS and lua_blackbeard.COINS == 3


# ---------------------------------------------------------------- a lay that did not happen is tried again

@with_coins("hellboy", "blackbeard", *HELLBOY_HAND)
def test_a_first_lay_refused_because_the_stack_is_held_is_tried_again_at_the_next_button(coin_rig):
    session, table, game, fake, cfg = coin_rig
    session.prepare_table(resume=False)
    table.rt.execute(f"getObjectFromGUID('{STACK}').held_by_color = 'Red'")      # the human carries the whole stack when the game begins
    session_blackbeard.track(session, announce=True)
    click(session, table, Event.MANEUVER)
    assert table.in_treasury() == 0 and "set 1" in table.coin_scripts, "the bot tried and the table refused"
    table.rt.execute(f"getObjectFromGUID('{STACK}').held_by_color = nil")        # he puts it down
    table.coin_scripts.clear()
    msgs = click(session, table, Event.MANEUVER)
    assert "set 1" in table.coin_scripts and table.in_treasury() == 1 and coins(game, 1) == (2, 1), msgs
    assert not said(msgs, "Vale la mesa")


@with_coins("hellboy", "blackbeard", *HELLBOY_HAND)
def test_a_first_lay_that_failed_to_reach_the_table_is_tried_again_at_the_next_button(coin_rig):
    session, table, game, fake, cfg = coin_rig
    session.prepare_table(resume=False)
    table.unreachable = True
    session_blackbeard.track(session, announce=True)
    click(session, table, Event.MANEUVER)
    assert table.in_treasury() == 0
    table.unreachable = False
    click(session, table, Event.MANEUVER)
    assert table.in_treasury() == 1 and coins(game, 1) == (2, 1)


@with_coins("hellboy", "blackbeard", *HELLBOY_HAND)
def test_the_table_is_not_read_while_the_bot_s_own_move_is_still_in_the_queue(coin_rig):
    session, table, game, cfg = started(coin_rig)
    game.fx.set_counter(1, "treasury", 2)
    game.fx.set_counter(1, "doubloons", 1)
    session_blackbeard.track(session)                       # the move is queued, not yet on the table (the button was aborted before its closing)
    table.coin_scripts.clear()
    session_blackbeard.sync(session)
    assert "read" not in table.coin_scripts and coins(game, 1) == (1, 2), "the table still shows the old count: it must not win over the bot's own move"


# ---------------------------------------------------------------- Clean table

@with_coins("hellboy", "blackbeard", *HELLBOY_HAND)
def test_clean_table_removes_the_treasury_zone_and_does_not_make_it_again_for_a_game_without_blackbeard(coin_rig):
    from types import SimpleNamespace
    from sparring import table_reset
    session, table, game, fake, cfg = coin_rig
    session.prepare_table(resume=False)
    assert table.rt.eval("#getObjects()") and table.rt.globals().getObjectFromGUID(session.cfg.treasury_zone) is not None
    zone_guid = session.cfg.treasury_zone
    session.cfg.raw = RAW
    gate = SimpleNamespace(session=session, client=session.client, cfg=session.cfg, say=lambda *a, **k: None, announce=lambda m: None,
                           _forget_saved_game=lambda: None, _say_startup_notes=lambda: None, errors=(Exception,), refresh=lambda: None,
                           asking=None, _panel_for=None, cleaned=False)
    table_reset.Gate.on_clean(gate)
    assert table.rt.globals().getObjectFromGUID(zone_guid) is None, "Clean table removes the zone"
    assert not any(o.type == "Scripting" and o.name == lua_blackbeard.ZONE_NAME for o in table.rt.globals().getObjects().values()), \
        "and the clean does not make it again"
    assert "zone" not in table.coin_scripts[1:], table.coin_scripts


def test_clean_does_not_count_the_bot_s_own_zone_among_the_objects_removed():
    from sparring import player_setup
    assert player_setup.cleared_summary({"cards": 1, "boards": 0, "bags": 0, "objects": 2, "zones": 1, "mixed": []}) == (3, [])


@with_coins("hellboy", "blackbeard", *HELLBOY_HAND)
def test_a_hand_move_taken_in_the_same_button_as_a_payment_that_does_not_stick_does_not_give_the_payment_back(coin_rig):
    session, table, game, cfg = started(coin_rig)
    table.by_hand(into=True)                                   # the table now shows 2 in the Treasury, the engine 1
    session_blackbeard.sync(session)                           # the start of the button: the table wins, 2 is the new baseline
    assert coins(game, 1) == (1, 2)
    game.fx.set_counter(1, "treasury", 3)                      # the same button: he pays his last doubloon
    game.fx.set_counter(1, "doubloons", 0)
    table.after_set = lambda: table.in_treasury() >= 3 and table.by_hand(into=False)      # the third one rolls off the chest
    session_blackbeard.track(session)
    session._commit()
    assert table.in_treasury() == 2
    table.after_set = None
    msgs = click(session, table, Event.MANEUVER)               # the table (2) is the baseline: nobody moved anything by hand
    assert coins(game, 1) == (0, 3) and table.in_treasury() == 3 and not said(msgs, "Vale la mesa")
