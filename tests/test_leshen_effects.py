"""The Ancient Leshen on the engine, bot side (player 0 plays him, the controllers answer): HEART OF THE FOREST (+3 on a second attack of his own
turn), the Wolves (two, on the board from the start; "summon" is Blackbeard's reading), Vanish into Murder (off the board, back at the start of his
next turn) and the cards with the numbers printed on them. The human side (panel, FakeTTS) is in tests/test_leshen_human.py, the AI in
tests/test_leshen_ai.py and the full games in tests/test_leshen_matrix.py.

The rival is Leonardo: Katana (attack 6) and Heroes in a half shell (defense 5) have no effect text, so what happens is the Leshen's."""
from __future__ import annotations

from conftest import give
from sparring.effects.select import counter_value
from sparring.i18n import t
from sparring.state import Game
from test_bigfoot_effects import Answers
from test_effects_combat import pair, put_adjacent

WOLVES = ["wolf1", "wolf2"]
FOE = "leonardo"


def mk(bprd, foe=FOE, seed=3, turn=0):
    """The Leshen = player 0 (the bot), `foe` = player 1; the turn is `turn`'s, empty hands."""
    ctl = {0: Answers(), 1: Answers()}
    g = Game.new(bprd, seed, controllers=ctl, heroes=("the-ancient-leshen", foe), bot_player=0)
    g.turn, g.turn_no = turn, 2
    g.begin_turn()
    for p in g.players:
        p.hand.clear()
    for c in ctl.values():
        c.requests.clear()
    return g


def hand_of(g, player, title):
    c = next(c for c in g.players[player].full_set if c.title == title)
    if c in g.players[player].deck:
        g.players[player].deck.remove(c)
    g.players[player].hand.append(c)
    return c


def wall(g):
    return hand_of(g, 1, "Heroes in a half shell")


def katana(g):
    return hand_of(g, 1, "Katana")


def spaces_free(g, near=None, zone_of=None):
    taken = {f.pos for f in g.fighters.values() if f.alive}
    out = [s for s in sorted(g.board.spaces) if s not in taken]
    if zone_of is not None:
        out = [s for s in out if g.board.share_zone(g.fighters[zone_of].pos, s)]
    return out


def away_from_leshen(g):
    """Every Wolf far from the Leshen, so nothing is adjacent or in his zone by accident."""
    me = g.fighters["leshen"]
    far = [s for s in sorted(g.board.spaces, reverse=True) if not g.board.share_zone(me.pos, s) and all(f.pos != s for f in g.fighters.values() if f.alive)]
    for fid, s in zip(WOLVES, far):
        g.fighters[fid].pos = s


def attacked(g):
    return counter_value(g, 0, "attacked")


# ---------------------------------------------------------------- the hero

def test_the_leshen_is_a_ranged_hero_with_two_wolves_on_the_board_that_move_three(bprd):
    g = mk(bprd)
    h = g.fighters["leshen"]
    assert (h.hp, h.move, h.ranged, h.name) == (13, 1, True, "Ancient Leshen")
    assert all((g.fighters[w].hp, g.fighters[w].move, g.fighters[w].ranged, g.fighters[w].name, g.fighters[w].alive) == (1, 3, False, "Wolf", True)
               for w in WOLVES)
    assert all(g.fighters[w].pos is not None for w in WOLVES)
    assert "the-ancient-leshen" in g.fx.dsl_heroes and g.winner is None


def test_the_deck_has_the_printed_bands_and_numbers(bprd):
    g = mk(bprd)
    seen = {}
    for c in g.players[0].full_set:
        s = seen.setdefault(c.title, (c.type, c.value, c.boost, c.fighter, 0))
        seen[c.title] = s[:4] + (s[4] + 1,)
    assert len(g.players[0].full_set) == 30
    L, W = "Ancient Leshen", "Wolf"
    assert seen == {
        "Flock of Birds": ("attack", 5, 1, L, 2), "Primeval Slam": ("attack", 4, 3, L, 3), "Nature Abounds": ("attack", 2, 2, "any", 3),
        "Command the Forest": ("attack", 4, 2, "any", 2), "Disturbing Howls": ("attack", 1, 1, W, 3), "Planted Feet": ("versatile", 4, 3, "any", 3),
        "Wily Fighting": ("versatile", 3, 1, "any", 3), "Harrying Strike": ("versatile", 2, 2, W, 3),
        "Primeval Guardian": ("defense", 5, 2, L, 3), "Strength of the Pack": ("scheme", None, 1, L, 3),
        "Vanish into Murder": ("scheme", None, 3, L, 2)}


def test_the_wolf_cards_are_for_a_wolf_and_the_forest_cards_for_the_leshen(bprd):
    g = mk(bprd)
    howls = next(c for c in g.players[0].full_set if c.title == "Disturbing Howls")
    slam = next(c for c in g.players[0].full_set if c.title == "Primeval Slam")
    assert howls.usable_by("Wolf") and not howls.usable_by("Ancient Leshen")
    assert slam.usable_by("Ancient Leshen") and not slam.usable_by("Wolf")


# ---------------------------------------------------------------- HEART OF THE FOREST

def test_the_first_attack_of_the_turn_has_no_bonus(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    res = g.attack(me, foe, give(g, 0, "Flock of Birds"), wall(g))
    assert res.atk_value == 5 and attacked(g) == 1


def test_a_second_attack_of_the_same_turn_adds_three_and_the_chat_says_why(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    g.attack(me, foe, give(g, 0, "Nature Abounds"), wall(g))
    res = g.attack(me, foe, give(g, 0, "Command the Forest"), wall(g))
    assert res.atk_value == 4 + 3
    assert any("HEART OF THE FOREST (+3)" in p for p in res.atk_parts), res.atk_parts


def test_the_bonus_is_three_and_not_cumulative(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    g.attack(me, foe, give(g, 0, "Flock of Birds"), wall(g))
    g.actions_left = 3
    g.attack(me, foe, give(g, 0, "Flock of Birds"), wall(g))
    res = g.attack(me, foe, give(g, 0, "Command the Forest"), wall(g))
    assert res.atk_value == 4 + 3


def test_a_wolf_attacking_first_arms_the_leshen(bprd):
    """Ivan LS3 (2026-12-03): "if it already attacked this turn" counts an attack of ANY fighter of the owner."""
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    put_adjacent(g, "wolf1", FOE)
    g.attack(g.fighters["wolf1"], foe, give(g, 0, "Disturbing Howls"), wall(g))
    assert attacked(g) == 1
    res = g.attack(me, foe, give(g, 0, "Flock of Birds"), wall(g))
    assert res.atk_value == 5 + 3
    assert any("HEART OF THE FOREST (+3)" in p for p in res.atk_parts), res.atk_parts


def test_a_rival_fighters_attack_does_not_arm_the_leshen(bprd):
    g = mk(bprd, turn=1)
    foe, me = pair(g, FOE, "leshen")
    g.attack(foe, me, katana(g), give(g, 0, "Primeval Guardian"))
    assert attacked(g) == 0


def test_the_leshen_attacking_first_does_not_arm_the_wolves(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    put_adjacent(g, "wolf1", FOE)
    g.attack(me, foe, give(g, 0, "Flock of Birds"), wall(g))
    res = g.attack(g.fighters["wolf1"], foe, give(g, 0, "Disturbing Howls"), wall(g))
    assert res.atk_value == 1


def test_the_attack_rests_at_the_end_of_his_turn(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    g.attack(me, foe, give(g, 0, "Flock of Birds"), wall(g))
    assert attacked(g) == 1
    g.end_turn()
    assert attacked(g) == 0
    g.end_turn()
    g.begin_turn()
    res = g.attack(me, foe, give(g, 0, "Flock of Birds"), wall(g))
    assert res.atk_value == 5


def test_a_defense_never_gets_the_bonus(bprd):
    g = mk(bprd, turn=1)
    foe, me = pair(g, FOE, "leshen")
    g.fx.set_counter(0, "attacked", 1)
    res = g.attack(foe, me, katana(g), give(g, 0, "Primeval Guardian"))
    assert res.def_value == 5                      # the milled card's BOOST goes to the ATTACK; the wall stays at its printed 5
    assert not any("HEART" in p for p in res.def_parts)


def test_the_estimate_of_the_next_attack_counts_the_bonus_once_he_has_attacked(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    assert g.attack_bonus(me, foe) == 0
    g.attack(me, foe, give(g, 0, "Flock of Birds"), wall(g))
    assert g.attack_bonus(me, foe) == 3
    assert g.attack_bonus(g.fighters["wolf1"], foe) == 0


# ---------------------------------------------------------------- the Wolves

def test_summon_returns_a_defeated_wolf_into_the_leshens_zone_with_one_health(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    away_from_leshen(g)
    g.defeat(g.fighters["wolf2"])
    g.attack(me, foe, give(g, 0, "Primeval Slam"), wall(g))
    wolf = g.fighters["wolf2"]
    assert wolf.alive and wolf.hp == 1


def test_summon_with_no_wolf_down_lets_the_leshens_owner_reposition_one_into_his_zone(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    away_from_leshen(g)
    where = spaces_free(g, zone_of="leshen")[0]
    g.controllers[0].queue = [[True], ["wolf1"], [where]]
    g.play_scheme(0, me, give(g, 0, "Strength of the Pack"))
    assert g.fighters["wolf1"].pos == where and all(g.fighters[w].alive for w in WOLVES)


def test_the_repositioning_is_optional(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    away_from_leshen(g)
    before = {w: g.fighters[w].pos for w in WOLVES}
    g.controllers[0].queue = [[False]]
    g.play_scheme(0, me, give(g, 0, "Strength of the Pack"))
    assert {w: g.fighters[w].pos for w in WOLVES} == before


def test_summon_with_no_free_space_in_the_zone_does_nothing_and_says_so(bprd, monkeypatch):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    away_from_leshen(g)
    g.defeat(g.fighters["wolf2"])
    shared = {me.pos, foe.pos}
    monkeypatch.setattr(g.board, "share_zone", lambda a, c: a == c or {a, c} <= shared)
    res = g.attack(me, foe, give(g, 0, "Primeval Slam"), wall(g))
    assert not g.fighters["wolf2"].alive
    assert any(t("narr.notice.wolf_no_space") in line for line in res.applied), res.applied


def moves_asked(g):
    return [r for r in g.controllers[0].requests if r.kind == "space" and r.extra.get("op") == "move"]


def test_primeval_slam_moves_every_wolf_up_to_three_spaces_after_the_summon(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    away_from_leshen(g)
    g.defeat(g.fighters["wolf2"])
    g.attack(me, foe, give(g, 0, "Primeval Slam"), wall(g))
    moved = moves_asked(g)
    assert sorted(r.extra["fighter"] for r in moved) == WOLVES and all(r.extra["steps"] == 3 for r in moved)


def test_each_wolf_moves_up_to_three_spaces_from_the_space_it_is_on_not_from_a_common_spot(bprd):
    """Ivan LS7: "move each Wolf up to 3 spaces" measures from where THAT Wolf stands (two Wolves, two different starts)."""
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    away_from_leshen(g)
    g.attack(me, foe, give(g, 0, "Primeval Slam"), wall(g))
    start = {fid: g.fighters[fid].pos for fid in WOLVES}      # the summon repositioned one Wolf; the test controller leaves both where they are after that
    assert start["wolf1"] != start["wolf2"]
    asked = {r.extra["fighter"]: r for r in moves_asked(g)}
    assert sorted(asked) == WOLVES
    for fid, r in asked.items():
        assert r.options and all(g.board.distance(start[fid], o) <= 3 for o in r.options), (fid, r.options)
    assert set(asked["wolf1"].options) != set(asked["wolf2"].options)


def test_primeval_guardian_moves_each_wolf_up_to_three_spaces_after_the_combat(bprd):
    g = mk(bprd, turn=1)
    foe, me = pair(g, FOE, "leshen")
    away_from_leshen(g)
    g.attack(foe, me, katana(g), give(g, 0, "Primeval Guardian"))
    assert sorted(r.extra["fighter"] for r in moves_asked(g)) == WOLVES


def test_a_defeated_wolf_is_not_moved(bprd):
    g = mk(bprd, turn=1)
    foe, me = pair(g, FOE, "leshen")
    away_from_leshen(g)
    g.defeat(g.fighters["wolf1"])
    g.attack(foe, me, katana(g), give(g, 0, "Primeval Guardian"))
    assert [r.extra["fighter"] for r in moves_asked(g)] == ["wolf2"]


# ---------------------------------------------------------------- Strength of the Pack

def test_strength_of_the_pack_summons_a_wolf_and_stays_in_play(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    away_from_leshen(g)
    g.defeat(g.fighters["wolf1"])
    pack = give(g, 0, "Strength of the Pack")
    g.play_scheme(0, me, pack)
    assert g.fighters["wolf1"].alive and g.fx.ongoing_card_id(0) == pack.card_id


def test_strength_of_the_pack_heals_the_leshen_at_the_start_of_each_of_his_turns(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    away_from_leshen(g)
    g.defeat(g.fighters["wolf1"])
    g.play_scheme(0, me, give(g, 0, "Strength of the Pack"))
    me.hp = 8
    g.fx.emit("start_of_turn", 0)
    assert me.hp == 9
    g.fx.emit("start_of_turn", 0)
    assert me.hp == 10


def test_strength_of_the_pack_never_heals_above_the_maximum(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    away_from_leshen(g)
    g.defeat(g.fighters["wolf1"])
    g.play_scheme(0, me, give(g, 0, "Strength of the Pack"))
    g.fx.emit("start_of_turn", 0)
    assert me.hp == 13


def test_strength_of_the_pack_stays_while_a_wolf_shares_the_leshens_zone_at_the_end_of_his_turn(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    away_from_leshen(g)
    g.defeat(g.fighters["wolf1"])
    pack = give(g, 0, "Strength of the Pack")
    g.play_scheme(0, me, pack)
    g.end_turn()
    assert g.fx.ongoing_card_id(0) == pack.card_id and pack not in g.players[0].discard


def test_strength_of_the_pack_is_discarded_at_the_end_of_his_turn_with_no_wolf_in_his_zone(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    away_from_leshen(g)
    g.defeat(g.fighters["wolf1"])
    pack = give(g, 0, "Strength of the Pack")
    g.play_scheme(0, me, pack)
    g.defeat(g.fighters["wolf1"])
    g.defeat(g.fighters["wolf2"])
    g.end_turn()
    assert g.fx.ongoing_card_id(0) is None and pack in g.players[0].discard


def test_the_pack_survives_the_opponents_turn_end_even_with_no_wolves_nearby(bprd):
    """"At the end of YOUR turn": the opponent's turn ending does not discard it."""
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    away_from_leshen(g)
    g.defeat(g.fighters["wolf1"])
    pack = give(g, 0, "Strength of the Pack")
    g.play_scheme(0, me, pack)
    g.end_turn()
    g.defeat(g.fighters["wolf1"])
    g.defeat(g.fighters["wolf2"])
    g.end_turn()
    assert g.fx.ongoing_card_id(0) == pack.card_id


# ---------------------------------------------------------------- Vanish into Murder

def test_vanish_into_murder_hits_each_opposing_fighter_in_his_zone_and_takes_him_off_the_board(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    away_from_leshen(g)
    foe_hp = foe.hp
    g.play_scheme(0, me, give(g, 0, "Vanish into Murder"))
    assert foe.hp == foe_hp - 1
    assert (me.alive, me.pos, me.off_board) == (False, None, True) and g.winner is None
    assert counter_value(g, 0, "vanished") == 1


def test_vanish_into_murder_spares_an_opposing_fighter_outside_his_zone_and_his_own_wolves(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    far = next(s for s in sorted(g.board.spaces, reverse=True) if not g.board.share_zone(me.pos, s) and all(f.pos != s for f in g.fighters.values() if f.alive))
    foe.pos = far
    wolf = g.fighters["wolf1"]
    put_adjacent(g, "wolf1", "leshen")
    hp = (foe.hp, wolf.hp)
    g.play_scheme(0, me, give(g, 0, "Vanish into Murder"))
    assert (foe.hp, wolf.hp) == hp


def test_he_comes_back_at_the_start_of_his_next_turn_with_the_health_he_left_with_and_draws(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    away_from_leshen(g)
    me.hp = 9
    g.play_scheme(0, me, give(g, 0, "Vanish into Murder"))
    g.end_turn()
    g.end_turn()
    where = spaces_free(g)[-1]
    g.controllers[0].queue = [[where]]
    hand = len(g.players[0].hand)
    g.turn = 0
    g.begin_turn()
    assert me.alive and me.pos == where and me.hp == 9 and not me.off_board
    assert len(g.players[0].hand) == hand + 1 and counter_value(g, 0, "vanished") == 0


def test_while_he_is_away_the_wolves_still_play_and_the_game_goes_on(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    put_adjacent(g, "wolf1", FOE)
    g.play_scheme(0, me, give(g, 0, "Vanish into Murder"))
    res = g.attack(g.fighters["wolf1"], foe, give(g, 0, "Disturbing Howls"), wall(g))
    assert res.atk_value == 1 and g.winner is None and not me.alive


def test_he_does_not_come_back_before_his_owners_next_turn(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    g.play_scheme(0, me, give(g, 0, "Vanish into Murder"))
    g.end_turn()
    g.begin_turn()                                      # the opponent's start of turn
    assert not me.alive and me.pos is None


# ---------------------------------------------------------------- the other cards

def test_flock_of_birds_lets_him_place_himself_in_any_space(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    where = spaces_free(g)[-1]
    g.controllers[0].queue = [[True], [where]]
    g.attack(me, foe, give(g, 0, "Flock of Birds"), wall(g))
    assert me.pos == where


def test_flock_of_birds_may_be_declined(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    here = me.pos
    g.controllers[0].queue = [[False]]
    g.attack(me, foe, give(g, 0, "Flock of Birds"), wall(g))
    assert me.pos == here


def test_nature_abounds_draws_one_card_per_fighter_of_his_next_to_the_opposing_fighter(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    away_from_leshen(g)
    put_adjacent(g, "wolf1", FOE)
    put_adjacent(g, "wolf2", FOE)
    hand = len(g.players[0].hand)
    g.attack(me, foe, give(g, 0, "Nature Abounds"), wall(g))
    assert len(g.players[0].hand) == hand + 3 - 0         # the Leshen, both Wolves; the played card left the hand and the draws came in


def test_nature_abounds_draws_nothing_with_nobody_of_his_adjacent(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    away_from_leshen(g)
    foe.pos = next(s for s in spaces_free(g, zone_of="leshen") if s not in g.board.adj[me.pos])
    hand = len(g.players[0].hand)
    g.attack(me, foe, give(g, 0, "Nature Abounds"), wall(g))
    assert len(g.players[0].hand) == hand


def test_command_the_forest_makes_the_opponent_discard_when_he_wins(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    for _ in range(3):
        hand_of(g, 1, "Katana")
    g.controllers[1].queue = [lambda req: [req.options[0]]]
    cards = len(g.players[1].hand)
    g.attack(me, foe, give(g, 0, "Command the Forest"), None)
    assert len(g.players[1].hand) == cards - 1


def test_command_the_forest_discards_nothing_when_he_loses(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    hand_of(g, 1, "Katana")
    defense = wall(g)
    cards = len(g.players[1].hand)
    g.attack(me, foe, give(g, 0, "Command the Forest"), defense)
    assert len(g.players[1].hand) == cards - 1       # only the wall that defended
    assert not any(r.kind == "cards" for r in g.controllers[1].requests)


def test_disturbing_howls_moves_the_opposing_fighter_and_gains_an_action(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    put_adjacent(g, "wolf1", FOE)
    g.actions_left = 2
    g.attack(g.fighters["wolf1"], foe, give(g, 0, "Disturbing Howls"), wall(g))
    moved = [r for r in g.controllers[0].requests if r.kind == "space" and r.extra.get("fighter") == foe.fid]
    assert moved and moved[0].extra["steps"] == 2
    assert g.actions_left == 2           # one spent on the attack, one gained


def test_planted_feet_draws_when_the_fighter_has_not_left_its_space(bprd):
    g = mk(bprd)
    g.fx.emit("start_of_turn", 0)
    me, foe = pair(g, "leshen", FOE)
    g.fx.turn_start_pos["leshen"] = me.pos
    hand = len(g.players[0].hand)
    g.attack(me, foe, give(g, 0, "Planted Feet"), wall(g))
    assert len(g.players[0].hand) == hand + 1


def _step(g, f):
    """Walks `f` one space to a free neighbour and returns where it started."""
    start = f.pos
    taken = {o.pos for o in g.fighters.values() if o.alive}
    dest = next(x for x in sorted(g.board.adj[start]) if x not in taken)
    g.walk(f, dest, 1)
    return start


def test_planted_feet_draws_nothing_when_the_fighter_moved_this_turn(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    g.fx.emit("start_of_turn", 0)
    _step(g, me)
    hand = len(g.players[0].hand)
    g.attack(me, foe, give(g, 0, "Planted Feet"), wall(g))
    assert len(g.players[0].hand) == hand


def test_planted_feet_draws_nothing_when_the_fighter_went_away_and_came_back(bprd):
    """Ivan LS6: a fighter that left its space at any moment of the turn has left it, even if it ended where it started."""
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    g.fx.emit("start_of_turn", 0)
    start = _step(g, me)
    g.walk(me, start, 1)
    assert me.pos == start and "leshen" in g.fx.left_space
    hand = len(g.players[0].hand)
    g.attack(me, foe, give(g, 0, "Planted Feet"), wall(g))
    assert len(g.players[0].hand) == hand


def test_a_fighter_that_left_its_space_on_an_earlier_turn_has_not_left_it_this_turn(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    g.fx.emit("start_of_turn", 0)
    _step(g, me)
    g.fx.emit("start_of_turn", 0)
    assert not g.fx.left_space
    hand = len(g.players[0].hand)
    g.attack(me, foe, give(g, 0, "Planted Feet"), wall(g))
    assert len(g.players[0].hand) == hand + 1


def test_a_placement_counts_as_leaving_the_space_and_the_record_survives_save_and_copy(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    g.fx.emit("start_of_turn", 0)
    g.place_fighter(me, next(x for x in sorted(g.board.spaces) if x != me.pos and all(o.pos != x for o in g.fighters.values())))
    assert "leshen" in g.fx.left_space and "leshen" in g.fx.copy().left_space
    assert g.fx.to_dict()["left_space"] == ["leshen"]


def test_wily_fighting_hits_every_opposing_fighter_next_to_the_fighter_that_played_it(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    hp = foe.hp
    g.attack(me, foe, give(g, 0, "Wily Fighting"), wall(g))
    assert foe.hp == hp - 1


def test_harrying_strike_adds_two_for_each_of_his_fighters_next_to_the_opposing_fighter(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    away_from_leshen(g)
    wolf = g.fighters["wolf1"]
    put_adjacent(g, "wolf1", FOE)
    res = g.attack(wolf, foe, give(g, 0, "Harrying Strike"), wall(g))
    assert res.atk_value == 2 + 2 * 2          # the Leshen and the Wolf itself


def test_harrying_strike_counts_the_wolf_that_plays_it(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    away_from_leshen(g)
    foe.pos = next(s for s in sorted(g.board.spaces, reverse=True) if not g.board.share_zone(me.pos, s) and all(f.pos != s for f in g.fighters.values() if f.alive))
    put_adjacent(g, "wolf1", FOE)
    res = g.attack(g.fighters["wolf1"], foe, give(g, 0, "Harrying Strike"), wall(g))
    assert res.atk_value == 2 + 2


def test_primeval_guardian_discards_the_top_of_the_opponents_deck_and_adds_its_boost_to_their_attack(bprd):
    g = mk(bprd, turn=1)
    foe, me = pair(g, FOE, "leshen")
    attack = katana(g)
    deck_before = list(g.players[1].deck)
    res = g.attack(foe, me, attack, give(g, 0, "Primeval Guardian"))
    milled = [c for c in deck_before if c not in g.players[1].deck]
    assert len(milled) == 1 and milled[0] in g.players[1].discard
    assert res.atk_value == 6 + milled[0].boost


def test_primeval_guardian_with_an_empty_deck_adds_nothing(bprd):
    g = mk(bprd, turn=1)
    foe, me = pair(g, FOE, "leshen")
    g.players[1].deck.clear()
    res = g.attack(foe, me, katana(g), give(g, 0, "Primeval Guardian"))
    assert res.atk_value == 6


def test_a_save_while_he_is_away_keeps_him_away_and_he_still_comes_back_with_his_health(bprd):
    from sparring import persist
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    me.hp = 9
    g.play_scheme(0, me, give(g, 0, "Vanish into Murder"))
    d = persist.game_to_dict(g)
    g2 = Game.new(bprd, 99, controllers={0: Answers(), 1: Answers()}, heroes=("the-ancient-leshen", FOE), bot_player=0)
    persist.apply_game(g2, d)
    back = g2.fighters["leshen"]
    assert (back.alive, back.pos, back.off_board, g2.winner) == (False, None, True, None) and counter_value(g2, 0, "vanished") == 1
    g2.turn, g2.turn_no = 1, 3
    g2.end_turn()
    where = spaces_free(g2)[-1]
    g2.controllers[0].queue = [[where]]
    g2.begin_turn()
    assert back.alive and back.pos == where and back.hp == 9
