"""One paid action can make an as-yet unusable attack credit usable."""
from random import Random

import pytest

from conftest import give
from sparring import tracks
from sparring.search.adapter import EngineState
from sparring.state import Game

HEROES = [
    ("wyatt-earp", "You Just Gonna Stand There And Bleed?", None),
    ("wyatt-earp", "You Just Gonna Stand There And Bleed?", "hellboy"),
    ("john-henry", None, "dsl"),
    ("rosie-the-riveter", None, "dsl"),
    ("george-washington", None, "dsl"),
]


def position(board, slug, title, mode, seat=0, paid=1):
    g = Game.new(board, 991723, {}, bot_player=seat, heroes=(slug, "hellboy"))
    g.turn = seat
    g.begin_turn(emit=False)
    for st in g.players:
        st.deck.extend(st.hand)
        st.hand.clear()
    a, d = g.hero(seat), g.hero(1-seat)
    ally = g.own(1-seat)[1]
    d.hp = d.max_hp = 25
    if title is None:
        title = next(c.title for c in g.players[seat].deck if c.type == "attack" and c.usable_by(a.name))
    card = give(g, seat, title)
    fresh = list(g.players[seat].deck)
    for x in sorted(g.board.spaces):
        a.pos = x
        for y in sorted(set(g.board.spaces) - {x}):
            d.pos = y
            for z in sorted(set(g.board.spaces) - {x, y}):
                ally.pos = z
                if any(g.attack_card_reaches(a, f, card) for f in g.foes(seat)):
                    continue
                ends = sorted(g.legal_moves(a, a.move))
                for end in ends:
                    # Probe only geometry, leave the original unmodified.
                    if not g.board.can_reach_target(end, d.pos, a.ranged, a.reach):
                        continue
                    a.pos = end
                    ok = g.attack_card_reaches(a, d, card)
                    a.pos = x
                    if ok:
                        break
                else:
                    continue
                break
            else:
                continue
            break
        else:
            continue
        break
    else:
        raise AssertionError("no board fixture")
    assert g.players[seat].deck == fresh
    g.actions_left = paid
    if mode == "dsl":
        g.grant_actions(1)
        g.fx.attack_credit = 1
    else:
        assert g.grant_free_attack(mode)
        g.fx.set_counter(seat, "showdown_attack", 1)
    return g, card, end


@pytest.mark.parametrize("seat", [0, 1])
@pytest.mark.parametrize("slug,title,mode", HEROES)
def test_paid_maneuver_preserves_credit_until_an_attack_is_reachable(bprd, seat, slug, title, mode):
    g, card, end = position(bprd, slug, title, mode, seat)
    a, d = g.hero(seat), g.hero(1-seat)
    live = g.clone()
    assert tracks.turn_goes_on(live)
    assert live.actions_left == 2, "an ordinary action can still make the free one usable"
    live.maneuver(seat, {a.fid: end})
    assert live.attack_only() and tracks.turn_goes_on(live)
    live.attack(live.fighters[a.fid], live.fighters[d.fid], card, None)
    assert card not in live.players[seat].hand
    if mode != "dsl":
        assert not live.free_attacks

    s = EngineState(g, seat)
    s.determinize(seat, Random(9174))
    assert s.game.actions_left == 2
    assert not s._attack_moves(seat)
    s.apply(("maneuver", None))
    # Every test uses the real movement operations, not synthetic relocation.
    places = [m for m in s.legal_moves() if m[0] == "place" and m[1] == end]
    assert places, (seat, slug, s.legal_moves())
    s.apply(places[0])
    assert s.game.turn == seat and s.game.attack_only()
    assert ("attack", a.fid, d.fid) in s.legal_moves()
    if mode == "hellboy":
        assert {m[2] for m in s.legal_moves()} == {"hellboy"}
    assert g.actions_left == 2 and a.pos != end


@pytest.mark.parametrize("slug,title,mode", HEROES)
def test_credit_without_paid_action_cannot_buy_a_maneuver(bprd, slug, title, mode):
    g, _, _ = position(bprd, slug, title, mode, paid=0)
    assert not tracks.turn_goes_on(g)
    if mode == "dsl":
        assert g.attack_only()
    else:
        assert g.actions_left == 0


def test_maneuver_may_draw_the_card_that_pays_the_credit(bprd):
    g, card, end = position(bprd, *HEROES[1])
    g.players[0].hand.remove(card)
    g.players[0].deck.insert(0, card)
    assert tracks.turn_goes_on(g)
    assert g.free_attacks == ["hellboy"]
    g.maneuver(0, {"wyatt": end})
    assert tracks.turn_goes_on(g) and g.attack_only()
    assert card in g.players[0].hand


def test_boosting_away_only_attack_can_still_end_turn(bprd):
    g, card, end = position(bprd, *HEROES[1])
    st = g.players[0]
    defense = next(c for c in st.deck if not c.can_attack)
    st.deck.remove(defense)
    st.deck.insert(0, defense)
    assert tracks.turn_goes_on(g)
    g.maneuver(0, {"wyatt": end}, card)
    assert not tracks.turn_goes_on(g)
    assert g.actions_left == 0 and not g.free_attacks


def test_credit_sequence_is_independent_of_unused_real_allocations(bprd):
    g, _, end = position(bprd, *HEROES[1])
    rival = g.players[1]
    rival.hand = rival.deck[:3]
    del rival.deck[:3]
    alt = g.clone()
    alt.players[0].deck.reverse()
    alt.players[1].hand = rival.deck[-3:]
    alt.players[1].deck = rival.hand + rival.deck[:-3]
    rng_before = g.rng.getstate()

    def views(game):
        s = EngineState(game, 0)
        s.determinize(0, Random(356447))
        assert not s._attack_moves(0)
        s.apply(("maneuver", None))
        paths = s.legal_moves()
        s.apply(next(m for m in paths if m[0] == "place" and m[1] == end))
        return paths, s.legal_moves(), s.game.free_attacks

    one, two = views(g), views(alt)
    assert one == two and one[-1] == ["hellboy"]
    assert g.rng.getstate() == rng_before
