"""The live scheme announcement uses only public/legitimately seen information."""
from types import SimpleNamespace
from inspect import signature

from conftest import give
from sparring.ai_medusa import play_signature
from sparring.session import Session
from sparring.state import Game


def public_signature(game, card):
    # Exercise the historical live snapshot on pre-fix builds as well.
    if "public" in signature(play_signature).parameters:
        return play_signature(game,0,card,public=True)
    return play_signature(game,0,card)


class Opaque:
    def __getattribute__(self, field):
        raise AssertionError(f"scheme announcement inspected hidden {field}")


def test_live_scheme_idle_does_not_read_rival_card_ids(bprd):
    g=Game.new(bprd,21,controllers={},bot_player=0,heroes=("sherlock-holmes","bigfoot"))
    card=give(g,0,"Confirm Suspicion")
    session=SimpleNamespace(game=g,bot=0)
    act=SimpleNamespace(card=card)
    before=public_signature(g,card)
    live=g.players[1]
    live.deck=[Opaque() for _ in live.deck]
    live.hand=[Opaque() for _ in live.hand]
    assert Session._scheme_idle(session,act,before)


def test_revealing_previously_unknown_hand_counts_as_a_scheme_effect(bprd):
    g=Game.new(bprd,21,controllers={},bot_player=0,heroes=("sherlock-holmes","bigfoot"))
    card=give(g,0,"Confirm Suspicion")
    session=SimpleNamespace(game=g,bot=0)
    act=SimpleNamespace(card=card)
    before=public_signature(g,card)
    g.observe_hand(0,g.players[1].hand[:])    # the effect has now legitimately read it
    assert not Session._scheme_idle(session,act,before)
    already_known=public_signature(g,card)
    g.observe_hand(0,list(reversed(g.players[1].hand)))   # same identities, different order
    assert Session._scheme_idle(session,act,already_known)
