"""The human's Liz Sherman: WILDFIRE at the start of her turn is done by the bot on the table (`wildfire_auto`, Ivan 8/12).

FakeTTS sessions (batch mode), bot Hellboy against a human Liz. The bot takes the bottom card of the human's real deck to their
discard pile (`lua.deck_bottom_to_discard`), the engine runs the trigger itself with that card: a burning card hurts another
fighter in Liz's zone (one candidate: at once; several: the panel asks) and the bot puts it back in the hand from the pile; any
other card leaves Liz to be moved by hand, with End action. `wildfire_auto` false, an empty deck or a table that refuses keep
the old flow, where the human does it all."""
from __future__ import annotations

import pytest

from sparring.i18n import t

from sparring.ai_medusa import Act
from sparring.tts.ui import Event
from test_batch import click
from test_d3_table_effects import FxTable, bot_turn, build, card_ids, human_hand, said
from test_e2_human_cards import press, put_adjacent
from test_human_pile_to_hand import HandTable


class WildfireTable(HandTable):
    """The human's real deck (`human_deck`, the first is the top, the last the bottom) and the bottom-to-pile move."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.human_deck: list[int] = []
        self.bottom_moves = 0
        self.bottom_error = False
        self.bottom_gives_nothing = False
        self.error_after_move = False          # the card left the deck but the reply never came back
        self.dialogs: list[str] = []
        self.foreign_card = False              # the card that left the deck is not one of Liz's

    def do_info_dialog(self, s):
        self.dialogs.append(s)
        return {"dialog": True}

    def do_deck_bottom_to_discard(self, s):
        self.bottom_moves += 1
        if self.bottom_error:
            return {"__error__": "no se pudo mover"}
        if self.bottom_gives_nothing or not self.human_deck:
            return {"moved": [], "count": 0, "deck": False, "zone": True}
        card = self.human_deck.pop()
        self.human_discard.append(card)
        if self.error_after_move:
            return {"__error__": "timeout"}
        if self.foreign_card:
            return {"moved": [19800], "count": 1, "deck": True, "zone": True}
        return {"moved": [card], "count": 1, "deck": True, "zone": True}


@pytest.fixture
def rig(tmp_path):
    session, table, game, fake, cfg, client = build(
        tmp_path, "hellboy", "liz-sherman", ("Glimpse Of Hell", "Right Hand Of Doom", "Excalibur", "Second Shot", "Pancakes!"), table_cls=WildfireTable)
    yield session, table, game, fake, cfg
    client.close()
    fake.close()


def set_bottom(game, table, title):
    """The real bottom card of the human's deck is a copy of `title`; the rest of the deck is the engine's."""
    card = next(c for c in game.players[1].deck if c.title == title)
    table.human_deck = [c.card_id for c in game.players[1].deck if c is not card] + [card.card_id]
    return card


def end_human_turn(session, table):
    return bot_turn(session, table, [])


def test_a_burning_card_goes_to_the_pile_hurts_the_only_fighter_in_her_zone_and_returns_to_the_hand(rig):
    session, table, game, fake, cfg = rig
    human_hand(table, game, "Evade", "Pyrotechnics")
    card = set_bottom(game, table, "Fireball")
    put_adjacent(game, table, cfg, "hellboy", "liz")
    hp = game.fighters["hellboy"].hp
    msgs = end_human_turn(session, table)
    liz = cfg.nicknames["liz"]
    assert said(msgs, f"Wildfire: {liz} descarta la carta del fondo: Fireball (fuego)"), msgs
    assert game.turn == 1 and session.ability_wait is None
    assert game.fighters["hellboy"].hp == hp - 1
    assert card.card_id in table.human_hand and card.card_id not in table.human_discard
    assert card in game.players[1].hand and card not in game.players[1].discard and card not in game.players[1].deck
    assert table.bottom_moves == 1 and len(table.pile_moves) == 1
    assert not said(msgs, "Hazlo en la mesa y pulsa Fin de accion"), msgs


def far_from_liz(game, table, cfg):
    """Every bot fighter out of Liz's zone: nobody to burn."""
    for f in game.own(0):
        f.pos = sorted(game.board.spaces)[-1 - ["hellboy", "lobster"].index(f.fid)]
        table.positions[cfg.nicknames[f.fid]] = f.pos
    assert not any(game.board.share_zone(game.hero(1).pos, f.pos) for f in game.own(0))


def test_two_fighters_in_her_zone_the_human_chooses_who_burns(rig):
    session, table, game, fake, cfg = rig
    human_hand(table, game, "Evade", "Pyrotechnics")
    card = set_bottom(game, table, "Fireball")
    for fid in ("hellboy", "lobster"):
        put_adjacent(game, table, cfg, fid, "liz")
    hp = {fid: game.fighters[fid].hp for fid in ("hellboy", "lobster")}
    msgs = end_human_turn(session, table)
    assert said(msgs, "Elige un luchador"), msgs
    assert session.effect_run.awaiting.kind == "fighter" and session.effect_run.awaiting.options == ["hellboy", "lobster"]
    assert {f.hp for f in game.own(0)} == {hp["hellboy"], hp["lobster"]}, "nobody is hurt before the human chooses"
    assert session.ability_wait is None and card.card_id in table.human_hand and not table.human_discard
    msgs = press(session, table, "lobster")
    assert game.fighters["lobster"].hp == hp["lobster"] - 1 and game.fighters["hellboy"].hp == hp["hellboy"]
    assert session.effect_run is None and card in game.players[1].hand and card.card_id in table.human_hand
    assert said(msgs, "lobster -1 PV"), msgs


def test_a_burning_card_with_nobody_else_in_her_zone_hurts_no_one_and_still_returns(rig):
    session, table, game, fake, cfg = rig
    human_hand(table, game, "Evade", "Pyrotechnics")
    card = set_bottom(game, table, "Fireball")
    far_from_liz(game, table, cfg)
    hp = {f.fid: f.hp for f in game.own(0)}
    msgs = end_human_turn(session, table)
    liz = cfg.nicknames["liz"]
    assert said(msgs, f"Wildfire: no hay nadie mas en la zona de {liz} a quien quemar."), msgs
    assert {f.fid: f.hp for f in game.own(0)} == hp and session.effect_run is None and session.ability_wait is None
    assert card.card_id in table.human_hand and not table.human_discard and card in game.players[1].hand


def test_a_card_that_is_not_burning_stays_on_the_pile_and_liz_is_moved_by_hand_with_end_action(rig):
    session, table, game, fake, cfg = rig
    human_hand(table, game, "Evade", "Pyrotechnics")
    card = set_bottom(game, table, "Feint")
    msgs = end_human_turn(session, table)
    liz = cfg.nicknames["liz"]
    assert said(msgs, f"Wildfire: {liz} descarta la carta del fondo: Feint"), msgs
    assert not said(msgs, "(fuego)")
    assert said(msgs, f"Wildfire: no es de fuego, mueve a {liz} hasta 2 casillas y pulsa Fin de accion cuando termines."), msgs
    assert card.card_id in table.human_discard and card not in game.players[1].hand and card in game.players[1].discard
    assert not table.pile_moves and session.ability_wait is None
    assert game.hand_moves["liz"]["steps"] == 2
    dest = next(s for s in sorted(game.board.adj[game.hero(1).pos]) if s not in {f.pos for f in game.fighters.values()})
    table.positions[liz] = dest
    click(session, table, Event.END_ACTION)
    assert game.hero(1).pos == dest and game.turn == 1 and "liz" not in game.hand_moves


def test_an_empty_deck_does_nothing(rig, monkeypatch):
    session, table, game, fake, cfg = rig
    human_hand(table, game, "Evade", "Pyrotechnics")
    take = session._wildfire_take
    monkeypatch.setattr(session, "_wildfire_take", lambda: (game.players[1].deck.clear(), take())[1])      # their maneuvers would refill it
    msgs = end_human_turn(session, table)
    assert table.bottom_moves == 0 and session.ability_wait is None and game.turn == 1
    assert not said(msgs, "Wildfire") and not table.human_discard


def test_wildfire_auto_off_leaves_it_to_the_human_as_before(rig):
    session, table, game, fake, cfg = rig
    session.cfg.wildfire_auto = False
    human_hand(table, game, "Evade", "Pyrotechnics")
    set_bottom(game, table, "Fireball")
    msgs = end_human_turn(session, table)
    assert table.bottom_moves == 0 and not table.human_discard
    assert session.ability_wait is not None and said(msgs, "WILDFIRE: descarta la carta del fondo de tu mazo")
    assert said(msgs, "Hazlo en la mesa y pulsa Fin de accion: hasta entonces el resto de botones espera")
    assert click(session, table, Event.MANEUVER) and game.actions_left == 2


@pytest.mark.parametrize("failure", ["error", "nothing"])
def test_a_table_that_refuses_the_move_leaves_it_to_the_human(rig, failure):      # an error may hide a move: it asks to check the pile
    session, table, game, fake, cfg = rig
    table.bottom_error, table.bottom_gives_nothing = failure == "error", failure == "nothing"
    human_hand(table, game, "Evade", "Pyrotechnics")
    set_bottom(game, table, "Fireball")
    msgs = end_human_turn(session, table)
    assert table.bottom_moves == 1 and not table.human_discard and table.human_deck
    assert said(msgs, "No pude coger la carta del fondo de tu mazo para Wildfire" if failure == "nothing" else "la carta del fondo ya pudo llegar a tu pila"), msgs
    assert session.ability_wait is not None and said(msgs, "WILDFIRE: descarta la carta del fondo de tu mazo")
    assert not game.players[1].discard


def dial_of(cfg, table, fid):
    return table.dials[cfg.session_config().dials[fid]]["value"]


def test_the_single_target_hit_is_written_to_the_life_dial_and_end_action_finds_no_mismatch(rig):
    session, table, game, fake, cfg = rig
    human_hand(table, game, "Evade", "Pyrotechnics")
    set_bottom(game, table, "Fireball")
    put_adjacent(game, table, cfg, "hellboy", "liz")
    hp = game.fighters["hellboy"].hp
    msgs = end_human_turn(session, table)
    assert game.fighters["hellboy"].hp == hp - 1
    assert dial_of(cfg, table, "hellboy") == hp - 1, "the table dial follows the Wildfire hit"
    assert session.dials_written[cfg.session_config().dials["hellboy"]] == hp - 1
    msgs = click(session, table, Event.END_ACTION)
    assert not said(msgs, "dial"), msgs


def test_a_lethal_wildfire_hit_ends_the_game_with_the_game_over_line_and_no_your_turn(rig, monkeypatch):
    session, table, game, fake, cfg = rig
    dialogs = []
    monkeypatch.setattr(session, "_game_over_dialog", lambda: dialogs.append(game.winner))
    human_hand(table, game, "Evade", "Pyrotechnics")
    set_bottom(game, table, "Fireball")
    put_adjacent(game, table, cfg, "hellboy", "liz")
    game.fighters["hellboy"].hp = 1
    table.dials[cfg.session_config().dials["hellboy"]]["value"] = 1
    session.dials_written[cfg.session_config().dials["hellboy"]] = 1
    msgs = end_human_turn(session, table)
    assert game.winner == 1
    assert said(msgs, t("game.over", winner=1)), msgs
    assert not said(msgs, "Tu turno."), msgs
    assert dial_of(cfg, table, "hellboy") == 0 and dialogs == [1]


@pytest.mark.parametrize("failure", ["error_after_move", "foreign_card"])
def test_a_card_that_may_already_be_on_the_pile_is_never_asked_to_be_taken_again_by_hand(rig, failure):
    session, table, game, fake, cfg = rig
    setattr(table, failure, True)
    human_hand(table, game, "Evade", "Pyrotechnics")
    set_bottom(game, table, "Fireball")
    msgs = end_human_turn(session, table)
    assert table.human_discard, "the card did move on the table"
    assert said(msgs, "la carta del fondo ya pudo llegar a tu pila"), msgs
    assert not said(msgs, "hazlo tu en la mesa como siempre"), msgs
    assert not game.players[1].discard and session.ability_wait is not None


def test_the_first_turn_of_a_human_liz_takes_her_bottom_card_writes_the_dial_and_returns_a_burning_card(rig):
    session, table, game, fake, cfg = rig
    human_hand(table, game, "Evade", "Pyrotechnics")
    card = set_bottom(game, table, "Fireball")
    put_adjacent(game, table, cfg, "hellboy", "liz")
    hp = game.fighters["hellboy"].hp
    game.turn_no, session.first_turn_pending = 1, True
    session._start_first_turn()
    assert not session.first_turn_pending and table.bottom_moves == 1
    assert game.fighters["hellboy"].hp == hp - 1 and dial_of(cfg, table, "hellboy") == hp - 1
    assert card.card_id in table.human_hand and card in game.players[1].hand and not table.human_discard


def test_the_first_turn_of_a_human_liz_without_a_burning_card_leaves_the_card_on_the_pile(rig):
    session, table, game, fake, cfg = rig
    human_hand(table, game, "Evade", "Pyrotechnics")
    card = set_bottom(game, table, "Feint")
    game.turn_no, session.first_turn_pending = 1, True
    session._start_first_turn()
    assert card.card_id in table.human_discard and card in game.players[1].discard and game.fx.wildfire_card == card.card_id


# ---------------------------------------------------------------- the silent fallbacks: the human does it by hand as before

@pytest.mark.parametrize("missing", ["human_deck_guid", "human_discard_zone"])
def test_without_the_deck_or_the_pile_configured_it_is_left_to_the_human(rig, missing):
    session, table, game, fake, cfg = rig
    setattr(session.cfg, missing, None)
    human_hand(table, game, "Evade", "Pyrotechnics")
    set_bottom(game, table, "Fireball")
    msgs = end_human_turn(session, table)
    assert table.bottom_moves == 0 and not table.human_discard
    assert session.ability_wait is not None and said(msgs, "WILDFIRE: descarta la carta del fondo de tu mazo")


def test_a_table_deck_that_is_empty_while_the_engines_is_not_leaves_it_to_the_human(rig):
    session, table, game, fake, cfg = rig
    human_hand(table, game, "Evade", "Pyrotechnics")
    table.human_deck = []
    msgs = end_human_turn(session, table)
    assert table.bottom_moves == 1 and not table.human_discard and game.players[1].deck
    assert said(msgs, "No pude coger la carta del fondo de tu mazo para Wildfire"), msgs
    assert session.ability_wait is not None and not game.players[1].discard


def test_a_human_who_is_not_liz_is_never_touched(tmp_path):
    session, table, game, fake, cfg, client = build(
        tmp_path, "liz-sherman", "hellboy", ("Fireball", "Feint"), table_cls=WildfireTable)
    try:
        table.human_deck = [c.card_id for c in game.players[1].deck]
        end_human_turn(session, table)
        assert table.bottom_moves == 0 and not table.human_discard
    finally:
        client.close()
        fake.close()


# ---------------------------------------------------------------- a bot fighter killed by the automatic hit leaves the board

def lobster_alone_in_her_zone(game, table, cfg, hp=1):
    far_from_liz(game, table, cfg)
    put_adjacent(game, table, cfg, "lobster", "liz")
    game.fighters["lobster"].hp = hp
    dial = cfg.session_config().dials["lobster"]
    table.dials[dial]["value"] = hp
    return dial


def test_a_sidekick_killed_by_the_single_target_hit_is_taken_off_the_table_and_the_game_goes_on(rig):
    session, table, game, fake, cfg = rig
    human_hand(table, game, "Evade", "Pyrotechnics")
    set_bottom(game, table, "Fireball")
    dial = lobster_alone_in_her_zone(game, table, cfg)
    session.dials_written[dial] = 1
    nick = cfg.nicknames["lobster"]
    msgs = end_human_turn(session, table)
    assert not game.fighters["lobster"].alive and game.winner is None
    assert not table.positions.get(nick), f"{nick} still on the board: {table.positions.get(nick)}"
    assert table.dials[dial]["value"] == 0
    assert said(msgs, "cae: la he apartado fuera del tablero"), msgs
    assert said(msgs, "Tu turno.")


def test_the_hero_killed_by_the_single_target_hit_ends_the_game_and_shows_the_real_dialog(rig):
    session, table, game, fake, cfg = rig
    session.cfg.live_ui = True
    human_hand(table, game, "Evade", "Pyrotechnics")
    set_bottom(game, table, "Fireball")
    put_adjacent(game, table, cfg, "hellboy", "liz")
    dial = cfg.session_config().dials["hellboy"]
    game.fighters["hellboy"].hp = table.dials[dial]["value"] = session.dials_written[dial] = 1
    msgs = end_human_turn(session, table)
    assert game.winner == 1 and said(msgs, t("game.over", winner=1)) and not said(msgs, "Tu turno.")
    assert len(table.dialogs) == 1 and session.over_shown


def test_a_sidekick_killed_by_the_first_turn_hit_is_taken_off_the_table(rig):
    session, table, game, fake, cfg = rig
    human_hand(table, game, "Evade", "Pyrotechnics")
    set_bottom(game, table, "Fireball")
    dial = lobster_alone_in_her_zone(game, table, cfg)
    session.dials_written[dial] = 1
    game.turn_no, session.first_turn_pending = 1, True
    session._start_first_turn()
    nick = cfg.nicknames["lobster"]
    assert not game.fighters["lobster"].alive and not table.positions.get(nick) and table.dials[dial]["value"] == 0
    assert said(session.messages, "cae: la he apartado fuera del tablero")


def test_with_several_candidates_the_manual_discard_prompt_is_not_repeated(rig):
    session, table, game, fake, cfg = rig
    human_hand(table, game, "Evade", "Pyrotechnics")
    set_bottom(game, table, "Fireball")
    for fid in ("hellboy", "lobster"):
        put_adjacent(game, table, cfg, fid, "liz")
    msgs = end_human_turn(session, table)
    assert said(msgs, "Elige un luchador")
    assert not said(msgs, "WILDFIRE: descarta la carta del fondo de tu mazo"), msgs
    msgs = press(session, table, "lobster")
    assert not said(msgs, "devuelves 1 carta"), msgs


@pytest.mark.parametrize("case, cost", [("auto_off", 3), ("not_burning", 4), ("burning_no_target", 5),
                                        ("burning_two_candidates", 5), ("burning_one_target", 6)])
def test_the_bot_turn_that_ends_with_a_human_liz_wildfire_costs_exactly_this_many_messages(rig, case, cost):
    """The End action that hands the turn to a human Liz: the bot's turn, then her Wildfire at the turn change."""
    session, table, game, fake, cfg = rig
    human_hand(table, game, "Evade", "Pyrotechnics")
    session.cfg.wildfire_auto = case != "auto_off"
    set_bottom(game, table, "Feint" if case == "not_burning" else "Fireball")
    if case == "burning_no_target":
        far_from_liz(game, table, cfg)
    elif case == "burning_one_target":
        put_adjacent(game, table, cfg, "hellboy", "liz")
    elif case == "burning_two_candidates":
        for fid in ("hellboy", "lobster"):
            put_adjacent(game, table, cfg, fid, "liz")
    session.ai.plan = lambda g: Act("maneuver", moves={})
    session.ai.pick_ability_target = lambda g: None
    click(session, table, Event.MANEUVER)
    click(session, table, Event.END_ACTION)
    click(session, table, Event.MANEUVER)
    before = fake.lua_messages
    click(session, table, Event.END_ACTION)
    assert fake.lua_messages - before == cost
