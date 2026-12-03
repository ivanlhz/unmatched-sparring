"""Nikola Tesla against each of the other heroes in both seats: full session games to game over on FakeTTS (a passive scripted human and a human who
attacks every turn) and headless games with the heuristic and the search AI.

The same approach as tests/test_robin_hood_matrix.py (docs/card-identity.md): the human is a scripted player at the panel, the bot plays with its real AI,
and both heroes start worn down (HERO_HP) so a game ends in a few dozen steps. His deck is sheet 176 like Medusa's and the rest (CardIDs 17600-17629):
against those the matrix is the proof that the decks are told apart by image and owner. His life dial is also Robin Hood's and Yennenga's (GUID
1fc8df): the three are played in both seats. The coil tokens are turned by the bot on either side, so the table answers `set_token_face`.
The opponents are every other hero of data/heroes, so a hero added later is in the matrix without touching this file."""


from __future__ import annotations

import pytest

from sparring.heroes import available_heroes
from sparring.tts.ui import Event
from test_d3_table_effects import build, set_hand
from test_donatello_session import SPOTS, AsideTable
import re
from test_e2_human_cards import press
from test_tmnt_matrix import HERO_HP, MAX_STEPS, AttackDriver, human_step as plain_step

def human_step(session, table, game) -> list[str]:
    """One click of the scripted human. The human's Tesla pushes the bot's fighters at the start of the turn (ELECTRICAL OVERFLOW): the scripted human
    does not move any miniature, so it presses "No mover" for each."""
    run = session.effect_run
    if run is not None and run.awaiting is not None and run.awaiting.kind == "space" and session._paused() is not None:
        return press(session, table, "No mover")
    return plain_step(session, table, game)


class CoilTable(AsideTable):
    """The aside table that also answers the bot turning a coil token (the face is not tracked: the tests of tests/test_nikola_tesla_human.py read it)."""

    def do_set_token_face(self, s):
        return {"rot_z": float(re.search(r"local want = ([\d.]+) % 360", s).group(1)), "flipped": True}

    human_deck: list = []

    def do_deck_top_to_discard(self, s):
        """X-Ray Radiation's discard of the human's top card: the bot moves the real card (the first of `human_deck`) face up onto their pile."""
        n = int(re.search(r"for _ = 1, (\d+) do", s).group(1))
        moved = [self.human_deck.pop(0) for _ in range(min(n, len(self.human_deck)))]
        self.human_discard += moved
        return {"moved": moved, "count": len(moved), "deck": True, "zone": True}


OTHERS = [h for h in available_heroes() if h != "nikola-tesla"]
PAIRS = [("nikola-tesla", h) for h in OTHERS] + [(b, "nikola-tesla") for b in OTHERS]
IDS = [f"{b}-vs-{h}" for b, h in PAIRS]


def play_to_the_end(tmp_path, bot: str, human: str):
    session, table, game, fake, cfg, client = build(tmp_path, bot, human, (), table_cls=CoilTable, **SPOTS)
    try:
        table.human_deck = [c.card_id for c in game.players[1].deck]
        for player in (0, 1):
            hero = game.hero(player)
            hero.hp = HERO_HP
            guid = cfg.session_config().dials[hero.fid]
            table.dials[guid]["value"] = session.dials_written[guid] = HERO_HP
        steps, said = 0, []
        while game.winner is None and steps < MAX_STEPS:
            if game.turn == session.human or session.pending is not None or session._paused() is not None or session.moving:
                said += human_step(session, table, game)
            else:
                session._bot_continue()
            steps += 1
        return game, steps, said
    finally:
        client.close()
        fake.close()


@pytest.mark.parametrize("bot,human", PAIRS, ids=IDS)
def test_a_full_session_game_reaches_game_over(tmp_path, bot, human):
    game, steps, said = play_to_the_end(tmp_path, bot, human)
    assert game.winner is not None, f"no winner after {steps} steps (turn {game.turn_no})"
    assert not any("Accion ilegal" in m or "Illegal action" in m for m in said), said


@pytest.mark.parametrize("bot,human", PAIRS, ids=IDS)
def test_a_game_where_the_human_attacks_every_turn_reaches_game_over(tmp_path, bot, human):
    """The human walks up to the bot's hero and attacks with a card of their own deck each turn (so the CardIDs the table
    reports for the combat are resolved against the human's deck, never the bot's) and discards to the hand limit."""
    session, table, game, fake, cfg, client = build(tmp_path, bot, human, (), table_cls=CoilTable, **SPOTS)
    try:
        set_hand(session, table, game, *[c.title for c in game.players[0].deck[:game.start_hand(0)]])
        table.human_count = game.start_hand(1)
        table.human_deck = [c.card_id for c in game.players[1].deck]
        for player in (0, 1):
            hero = game.hero(player)
            hero.hp = HERO_HP
            guid = cfg.session_config().dials[hero.fid]
            table.dials[guid]["value"] = session.dials_written[guid] = HERO_HP
        d = AttackDriver(session, table, game, cfg, attacks=True)
        d.play_out()
        assert game.winner is not None
        assert any("Combate" in m for m in d.log), "the human never attacked"
        assert not [m for m in d.log if "ilegal" in m.lower()], d.log[-5:]
    finally:
        client.close()
        fake.close()


@pytest.mark.parametrize("bot,human", PAIRS, ids=IDS)
def test_headless_games_with_the_heuristic_and_the_search_ai(bot, human):
    from sparring import sim
    assert sim.play(1, bot_hero=bot, human_hero=human).winner != "draw"
    ai = sim.make_bot("ismcts", iterations=4, seed=1)
    out = sim.play(1, bot_hero=bot, human_hero=human, medusa=ai, max_turns=25)
    assert out.turns >= 1 and ai.fallbacks == 0


def test_the_matrix_has_robin_hood_in_both_seats_against_every_other_hero():
    assert len(PAIRS) == 2 * len(OTHERS) and all(("nikola-tesla", h) in PAIRS and (h, "nikola-tesla") in PAIRS for h in OTHERS)
