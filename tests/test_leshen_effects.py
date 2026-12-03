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


def test_a_wolf_attacking_first_does_not_arm_the_leshen(bprd):
    g = mk(bprd)
    me, foe = pair(g, "leshen", FOE)
    put_adjacent(g, "wolf1", FOE)
    g.attack(g.fighters["wolf1"], foe, give(g, 0, "Disturbing Howls"), wall(g))
    assert attacked(g) == 0
    res = g.attack(me, foe, give(g, 0, "Flock of Birds"), wall(g))
    assert res.atk_value == 5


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
