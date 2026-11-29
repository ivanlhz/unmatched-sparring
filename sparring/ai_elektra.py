"""Elektra's game plan (Ivan 26/11/2026, live): keep the combo for the second life, and meanwhile land every blow a full hand can pay for.

First life: hold on with the Hand until they fall, spend the deck freely (the Resurrect shuffles the whole discard pile back into it) and
keep in the hand the two Mesmerize and at least one The Fist, which come back to the hand anyway.

Resurrected, the combo: the two Mesmerize first (each gives its action back and makes the rival discard the card she chooses: their best
defenses), then the Hand around the rival attack with The Fist (3), each one deals itself the 1 damage, The Fist returns to the hand with
one more action and the next Hand attacks with it, so the rival meets every blow with no defense left. While a piece of the combo is still
to be drawn she waits: the Hand hold the line and make the rival spend cards killing them, Elektra stays out of reach.

These are hard gates on the cards (like `ai_mary.holds_for_third`): the search's rollouts play the cards of a turn in random order and
would never find the combo by themselves."""
from __future__ import annotations

HERO_FID = "elektra"
MESMERIZE = "Mesmerize"
FIST = "The Fist"
RESURRECTED = 2            # the `life` counter of her effects: 0 first life, 1 off the board, 2 resurrected
KEEP_FISTS = 1             # The Fist kept in the hand while the combo waits
FULL_ROOM = 1              # the hand is about full with this much room or less under its limit: the card a walk draws would be thrown away


def is_hers(game, owner: int) -> bool:
    return game.players[owner].hero.fid == HERO_FID


def resurrected(game, owner: int) -> bool:
    return game.fx.counter_value(owner, "life") >= RESURRECTED


def _count(cards, title: str) -> int:
    return sum(1 for c in cards if c.title == title)


def combo_ready(game, owner: int) -> bool:
    """Resurrected, a Hand on the board, and every Mesmerize and a The Fist she can still have are in the hand: a piece in the discard
    pile (the rival made her discard it) is not waited for, only one still to be drawn from the deck."""
    if not resurrected(game, owner):
        return False
    st = game.players[owner]
    if not any(f.alive and not f.hero for f in game.own(owner)):
        return False
    hand, deck = st.hand, st.deck
    mesmerize_wanted = min(2, _count(hand, MESMERIZE) + _count(deck, MESMERIZE))
    fist_wanted = min(1, _count(hand, FIST) + _count(deck, FIST))
    return _count(hand, MESMERIZE) >= mesmerize_wanted and _count(hand, FIST) >= fist_wanted


def holds(game, owner: int, card) -> bool:
    """`card` stays in Elektra's hand for now: not played as a scheme or an attack, not spent as a boost."""
    if card.title not in (MESMERIZE, FIST) or not is_hers(game, owner):
        return False
    hand = game.players[owner].hand
    if combo_ready(game, owner):
        # the combo itself: the Mesmerize first, so the rival has lost its defenses when the Hand strike
        return card.title == FIST and _count(hand, MESMERIZE) > 0 and game.turn == owner
    if card.title == MESMERIZE:
        # resurrected and waiting, but the hand is about full: the limit would throw it away, so it strips a rival card now (Ivan 26/11/2026)
        return not (resurrected(game, owner) and game.turn == owner and len(hand) >= _limit(game, owner) - FULL_ROOM)
    return _count(hand, FIST) <= KEEP_FISTS


def _limit(game, owner: int) -> int:
    return game.fx.hand_limit(owner, game.hand_cap(owner))


def combo_piece(game, owner: int, card) -> bool:
    """A card of the combo (Mesmerize, The Fist) in Elektra's hand: the hand limit throws everything else away first."""
    return card.title in (MESMERIZE, FIST) and is_hers(game, owner)


def discard_key(game, owner: int, card) -> tuple:
    """Mesmerize resurrected: the rival's best defense goes first (the combo strips the two best), then the card it would miss most."""
    defends = bool(card.can_defend)
    return (not defends, -(card.value or 0) if defends else 0)


def presses(game, owner: int) -> bool:
    """Elektra lands the blow she has (Ivan 26/11/2026, live: resurrected she walked for seven turns, twice a turn, with six to eight
    cards in the hand, Mystic Assassin, Sai and Hands of Red among them). With the hand about full, her last action is never a walk when
    a fighter of hers can attack with a card the gates do not hold, and the walk of a first action ends where one of them can, Elektra
    or a Hand: the search priced the blow as a card spent and the walk as a card drawn, and the limit threw that card away.
    With a shorter hand the search decides: pressed always she attacked more and lost more (28 seeds against Liz Sherman, 200
    iterations: 17 won unpressed, 14 pressed with a full hand, 11 from four cards, 12 always)."""
    return is_hers(game, owner) and len(game.players[owner].hand) >= _limit(game, owner) - FULL_ROOM


SNAKEROOT = "Snakeroot Clan"
HAND_NAME = "The Hand"


def hands_on_board(game, owner: int) -> list:
    return [f for f in game.own(owner) if f.name == HAND_NAME]


def snakeroot_hand(game, owner: int):
    """A Hand that can take her place with Snakeroot Clan, or None: no Hand on the board, `owner` does not play Elektra, or a status keeps
    her or the Hand in its space (Burning Barrier, Golden Bat's pin: the engine's `swap` does nothing then, `fx.can_move`) and the card would
    be a defense of value 1 (review of 7564ea8)."""
    if not is_hers(game, owner) or not game.fx.can_move(game.hero(owner)):
        return None
    return next((f for f in hands_on_board(game, owner) if game.fx.can_move(f)), None)


def hand_is_free(game, owner: int) -> bool:
    """A Hand lost in her first life costs nothing: it comes back with her at the Resurrect (also the ones defeated earlier, the three
    `revive` of her effects file) and Hands of Red can return one sooner (Ivan 26/11/2026, live game 20261126-193643: at 2 health the
    search chose no defense against Hera's Curiosity because falling in the first life looked cheap)."""
    return is_hers(game, owner) and not resurrected(game, owner)


LAST_HAND = 6.0            # resurrected, the last Hand on the board: about five hit points (the combo needs a Hand to strike with)
LAST_HAND_BLOW = 5         # ... and she gives it up for a blow of this many hit points, or one that would defeat her


def _last_hand(game, owner: int) -> bool:
    return resurrected(game, owner) and len(hands_on_board(game, owner)) <= 1


def hand_price(game, hand, p_hit: float, harpy: float) -> float:
    """What the swap costs when the Hand takes the blow: the Hand, a hit point and no more (`harpy` is the AI's price of a sidekick's
    hit point). Ivan 26/11/2026, live: "defend with Snakeroot Clan and swap with a Hand, so the Hand dies and eats a lot of damage". The
    Hand is a card engine worth a defense card, not the kill value the generic sidekick price protects, and the Resurrect brings it back.
    In the first life it is free (`hand_is_free`); resurrected there is no second Resurrect and the combo needs a Hand on the board, so
    the last one costs `LAST_HAND` (review of 7564ea8: it died to save two hit points and the combo with it)."""
    if hand_is_free(game, hand.owner):
        return 0.0
    return -(LAST_HAND if _last_hand(game, hand.owner) else harpy * hand.max_hp) * p_hit


def swap_pays(game, this, blow: float) -> bool:
    """Snakeroot Clan, "may swap": yes whenever the blow would hurt her, a Hand dying for it is the point of the card (the generic rule weighed
    the Hand's kill value against the damage and let her take blows of three or four). Resurrected with one Hand left only for a blow that
    would defeat her or costs `LAST_HAND_BLOW`. `blow` is what the interpreter knows at IMMEDIATELY: the DURING bonuses (Hera's Curiosity)
    are not in it yet, so a blow that only a bonus makes lethal is not seen here."""
    if not this.hero or snakeroot_hand(game, this.owner) is None:
        return False
    taken = game.combat_damage_taken(this, blow)
    if _last_hand(game, this.owner):
        return taken >= min(this.hp, LAST_HAND_BLOW)
    return taken >= 1


TIE = 0.05                 # a tie is not enough: a Hand is not thrown away for a blow another card stops as well (7 health, a 2 against Ninjitsu)
SNAKEROOT_MARGIN = 1.2     # the heuristic must value Snakeroot Clan this much (one hit point) above the search's defense to override it


def prefer_snakeroot(scores: list, chosen: str | None, free: bool = False) -> bool:
    """The search weighed the Hand's death like a kill of the rival's (its value in the evaluation) and let her take blows of two and three
    hit points with Sai (Ivan 26/11/2026, live: "it is important to use Snakeroot Clan and swap with a Hand, so the Hand dies and eats a lot
    of damage"). `scores` are the heuristic's, which prices the swap (`hand_price`): Snakeroot Clan is played when it is worth more than
    the search's choice by `SNAKEROOT_MARGIN`; with the Hand free (`hand_is_free`, her first life: live game 20261126-193643, the search let
    Cloaked In Shadow take a hit point at two health) by more than `TIE`: it then costs only the card, and the blow it stops is a Hand that returns."""
    by_title = {s["move"][1]: s["score"] for s in scores}
    return SNAKEROOT in by_title and chosen != SNAKEROOT and by_title[SNAKEROOT] > by_title.get(chosen, float("-inf")) + (TIE if free else SNAKEROOT_MARGIN)
