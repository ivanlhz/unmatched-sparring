"""Nikola Tesla on the table through the panel (FakeTTS, batch mode), both seats. The human's Tesla: every "you may discharge coils" card as buttons
(one per tier the coils can pay), the start-of-turn discharge of ELECTRICAL OVERFLOW run by the engine (the bot's fighters take the damage and the
human chooses where they step), the coil tokens following the engine. The bot's Tesla: its own tiers paid, its tokens turned on the table, the
count said in the chat. The bot's side of the same cards is in tests/test_nikola_tesla_effects.py.

The two coils are two-faced Custom_Tokens (data/tts/nikola-tesla.json): lightning side up (Z rotation 180) is charged, the dark coil (0) is not."""
from __future__ import annotations

import re

import pytest

from sparring.ai_medusa import Act
from sparring.effects.select import counter_value
from sparring.tts.hero_table import load_hero_table
from sparring.tts.ui import Event
from test_batch import click
from test_d3_table_effects import bot_turn, build, card_ids, human_attack, human_hand, said
from test_e2_human_cards import bot_defends_with_nothing, by_hand, labels, press, put_adjacent
from test_jill_trent_human import JillTable

TRAINING = "B.P.R.D. Training"
COIL_GUIDS = load_hero_table("nikola-tesla").tokens
CHARGED, DISCHARGED = 180.0, 0.0


class TeslaTable(JillTable):
    """The deck table that also keeps the Z rotation of the coil tokens (`rot`) and every write the bot made to them (`writes`)."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.rot: dict[str, float] = {}
        self.writes: list[tuple[str, float]] = []
        self.missing: set[str] = set()

    def do_deck_top_to_discard(self, s):
        """The top cards of the human's deck (`human_deck`, the first is the top) face up onto their discard pile."""
        n = int(re.search(r"for _ = 1, (\d+) do", s).group(1))
        moved = [self.human_deck.pop(0) for _ in range(min(n, len(self.human_deck)))]
        self.human_discard += moved
        return {"moved": moved, "count": len(moved), "deck": True, "zone": True}

    def do_set_token_face(self, s):
        guid = re.search(r'getObjectFromGUID\("(\w+)"\)', s).group(1)
        if guid in self.missing:
            return {"found": False, "flipped": False}
        want = float(re.search(r"local want = ([\d.]+) % 360", s).group(1)) % 360
        flipped = abs((self.rot.get(guid, 0.0) - want) % 360) >= 1
        if flipped:
            self.rot[guid] = want
            self.writes.append((guid, want))
        return {"rot_z": want, "flipped": flipped}


def charged(table) -> int:
    return sum(1 for name in ("coil1", "coil2") if table.rot.get(COIL_GUIDS[name], 0.0) == CHARGED)


def coils(game, player) -> int:
    return counter_value(game, player, "coils")


@pytest.fixture
def mine(tmp_path):
    """The human plays Tesla (player 1) against the bot's Hellboy; both heroes stand side by side."""
    session, table, game, fake, cfg, client = build(tmp_path, "hellboy", "nikola-tesla", (TRAINING,), table_cls=TeslaTable)
    yield session, table, game, fake, cfg
    client.close()
    fake.close()


def attack(session, table, game, title):
    human_attack(session, table, game, "tesla", "hellboy", title)
    return click(session, table, Event.REVEAL)


# ---------------------------------------------------------------- the human's cards

def test_death_ray_puts_one_button_per_tier_the_coils_can_pay(mine, monkeypatch):
    session, table, game, fake, cfg = mine
    bot_defends_with_nothing(session, monkeypatch)
    game.fx.set_counter(1, "coils", 2)
    put_adjacent(game, table, cfg, "tesla", "hellboy")
    human_hand(table, game, "Death Ray", "7 Hertz")
    attack(session, table, game, "Death Ray")
    req = session.effect_run.awaiting
    assert req.kind == "effect" and req.extra["tag"] == "discharge" and req.options == [0, 1, 2]
    assert [x.startswith(("Do not", "Discharge 1", "Discharge 2")) for x in labels(session)] == [True, True, True]


def test_the_second_tier_is_seven_and_both_coils_leave(mine, monkeypatch):
    session, table, game, fake, cfg = mine
    bot_defends_with_nothing(session, monkeypatch)
    game.fx.set_counter(1, "coils", 2)
    put_adjacent(game, table, cfg, "tesla", "hellboy")
    human_hand(table, game, "Death Ray", "7 Hertz")
    hp = game.fighters["hellboy"].hp
    attack(session, table, game, "Death Ray")
    msgs = press(session, table, 2)
    assert game.fighters["hellboy"].hp == hp - 7 and coils(game, 1) == 0 and session.effect_run is None
    assert said(msgs, "descarga") and said(msgs, "0 de 2"), msgs
    assert charged(table) == 0


def test_the_first_tier_leaves_one_coil_and_the_tokens_show_it(mine, monkeypatch):
    session, table, game, fake, cfg = mine
    bot_defends_with_nothing(session, monkeypatch)
    game.fx.set_counter(1, "coils", 2)
    put_adjacent(game, table, cfg, "tesla", "hellboy")
    human_hand(table, game, "Death Ray", "7 Hertz")
    attack(session, table, game, "Death Ray")
    press(session, table, 1)
    assert coils(game, 1) == 1 and charged(table) == 1
    assert table.rot[COIL_GUIDS["coil1"]] == CHARGED and table.rot.get(COIL_GUIDS["coil2"], 0.0) == DISCHARGED


def test_with_no_coil_charged_there_is_nothing_to_ask(mine, monkeypatch):
    session, table, game, fake, cfg = mine
    bot_defends_with_nothing(session, monkeypatch)
    game.fx.set_counter(1, "coils", 0)
    put_adjacent(game, table, cfg, "tesla", "hellboy")
    human_hand(table, game, "Death Ray", "7 Hertz")
    hp = game.fighters["hellboy"].hp
    attack(session, table, game, "Death Ray")
    assert session.effect_run is None and game.fighters["hellboy"].hp == hp - 3


# ---------------------------------------------------------------- the bot's Tesla

def bots_attack(tmp_path, *hand):
    session, table, game, fake, cfg, client = build(tmp_path, "nikola-tesla", "hellboy", hand, table_cls=TeslaTable)
    put_adjacent(game, table, cfg, "hellboy", "tesla")
    return session, table, game, fake, cfg, client


def run_bot_attack(session, table, game, title):
    card = next(c for c in game.players[0].hand if c.title == title)
    first = bot_turn(session, table, [Act("attack", fid="tesla", target="hellboy", card=card)])
    return [*first, *click(session, table, Event.REVEAL)]


def test_the_bots_death_ray_pays_two_coils_and_its_tokens_are_turned_dark(tmp_path):
    session, table, game, fake, cfg, client = bots_attack(tmp_path, "Death Ray", "Kinetic Induction")
    try:
        game.fx.set_counter(0, "coils", 2)
        hp = game.fighters["hellboy"].hp
        msgs = run_bot_attack(session, table, game, "Death Ray")
        assert game.fighters["hellboy"].hp == hp - 1 - 7 and coils(game, 0) == 0, game.log[-6:]      # the 1 is ELECTRICAL OVERFLOW at the start of his turn
        assert said(msgs, "descarga") and charged(table) == 0
        assert (COIL_GUIDS["coil1"], DISCHARGED) in table.writes or table.rot.get(COIL_GUIDS["coil1"], 0.0) == DISCHARGED
    finally:
        client.close()
        fake.close()


def test_the_bots_tokens_are_laid_at_the_first_look_of_the_game(tmp_path):
    session, table, game, fake, cfg, client = bots_attack(tmp_path, "Death Ray")
    try:
        click(session, table, Event.MANEUVER)
        assert charged(table) == coils(game, 0) == 1
        assert table.rot[COIL_GUIDS["coil1"]] == CHARGED
    finally:
        client.close()
        fake.close()


def test_a_missing_coil_token_is_said_once_and_the_game_goes_on(tmp_path):
    session, table, game, fake, cfg, client = bots_attack(tmp_path, "Death Ray")
    try:
        table.missing.add(COIL_GUIDS["coil2"])
        game.fx.set_counter(0, "coils", 2)
        msgs = run_bot_attack(session, table, game, "Death Ray")
        assert said(msgs, "No encuentro todas las fichas de bobina"), msgs
    finally:
        client.close()
        fake.close()


# ---------------------------------------------------------------- ELECTRICAL OVERFLOW

def test_the_humans_overflow_hurts_the_bots_neighbour_and_the_human_chooses_where_it_steps(mine):
    session, table, game, fake, cfg = mine
    game.fx.set_counter(1, "coils", 2)
    put_adjacent(game, table, cfg, "tesla", "hellboy")
    hp = game.fighters["hellboy"].hp
    msgs = bot_turn(session, table, [])
    req = session.effect_run.awaiting
    assert game.fighters["hellboy"].hp == hp - 1 and req.kind == "space" and req.extra["fighter"] == "hellboy" and req.extra["steps"] == 1
    assert said(msgs, "Mueve a Hellboy hasta 1 casilla"), msgs[-3:]
    spot = req.options[-1]
    by_hand(session, table, cfg, "hellboy", spot)                    # the human pushes the bot's miniature by hand and presses Done
    assert game.fighters["hellboy"].pos == spot and session.effect_run is None
    assert coils(game, 1) == 2                                       # the text does not discharge them


def test_the_bots_overflow_pushes_the_human_fighter_by_its_own_choice_and_the_table_follows(tmp_path):
    session, table, game, fake, cfg, client = bots_attack(tmp_path, "Death Ray")
    try:
        game.fx.set_counter(0, "coils", 2)
        hp = game.fighters["hellboy"].hp
        bot_turn(session, table, [])
        assert game.fighters["hellboy"].hp == hp - 1 and game.turn == 1
        assert coils(game, 0) == 2
    finally:
        client.close()
        fake.close()


def test_the_end_of_the_bots_turn_charges_a_coil_and_the_token_follows(tmp_path):
    session, table, game, fake, cfg, client = bots_attack(tmp_path, "Death Ray")
    try:
        game.fx.set_counter(0, "coils", 0)
        click(session, table, Event.MANEUVER)
        click(session, table, Event.END_ACTION)
        click(session, table, Event.MANEUVER)
        click(session, table, Event.END_ACTION)                      # the human's turn ends, the bot plays and ends its own
        assert coils(game, 0) == 1 and charged(table) == 1
    finally:
        client.close()
        fake.close()


# ---------------------------------------------------------------- the cards that reach the human's hand and deck

def test_the_bots_repulsion_blast_at_two_coils_leaves_the_random_discard_to_the_human_by_hand(tmp_path, monkeypatch):
    from sparring import ai_tesla
    session, table, game, fake, cfg, client = bots_attack(tmp_path, "Repulsion Blast")
    try:
        monkeypatch.setattr(ai_tesla, "pick_discharge", lambda g, req: 2 if len(req.options) == 3 else 0)
        game.fx.set_counter(0, "coils", 1)                       # one at the start of the turn: the end of the human's turn adds none, so charge to 2 after it
        game.fx.set_counter(0, "coils", 2)
        msgs = run_bot_attack(session, table, game, "Repulsion Blast")
        paused = session._paused()
        asked = paused[2].awaiting if paused else None
        assert coils(game, 0) == 0
        assert asked is None and said(msgs, "descartar"), (msgs[-4:], asked)           # the human lays the random card by hand, as the chat says
    finally:
        client.close()
        fake.close()


def test_the_bots_x_ray_reads_the_humans_top_card_and_moves_the_real_one_for_two_coils(tmp_path, monkeypatch):
    from sparring import ai_tesla
    session, table, game, fake, cfg, client = bots_attack(tmp_path, "X-Ray Radiation")
    try:
        monkeypatch.setattr(ai_tesla, "pick_discharge", lambda g, req: 2 if len(req.options) == 3 else 0)
        game.fx.set_counter(0, "coils", 2)
        table.human_deck = [c.card_id for c in game.players[1].deck]
        top = table.human_deck[0]
        run_bot_attack(session, table, game, "X-Ray Radiation")
        asked = session._paused()[2].awaiting
        assert asked.kind == "amount" and asked.extra["top_discard"] and asked.extra["rival_deck"]            # the one button of the human's deck
        click(session, table, Event.CHOICE, {"i": 1})
        assert coils(game, 0) == 0 and top in table.human_discard and top not in table.human_deck
    finally:
        client.close()
        fake.close()
