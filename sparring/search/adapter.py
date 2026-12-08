"""Adapter of the current engine (Medusa vs Hellboy) to the `SearchState` Protocol.

What the search sees: moves as hashable tuples, with card titles (copies of a card are
equivalent, so statistics are not split among them). A combinatorial action is decomposed into
chained sub-decisions that share statistics in the tree (the root has ~12 children instead of ~150):
  ("ability", fid | None)                       Medusa's ability at the start of her turn
  ("anung", title) -> ("anung_to", d | None)   forced discard + movement of ANUNG UN RAMA
  ("attack", fid, target) -> ("attack_card", fid, title)   the rival sees ("attack_card", fid, None)
  ("defend", title | None)                      resolves the pending combat
  ("scheme", title, target | None, variant)     schemes: Medusa's with their target / policy (C5); those of
                                                any other hero interpreted with a SyntheticChooser
                                                deciding inside (variant greedy | safe, D2; None if the
                                                card asks nothing), at most SCHEME_MOVES_KEEP per node
  ("maneuver", boost | None) -> ("place", d, policy)   the hero's destination and the sidekicks' policy
Sub-phases with a single option resolve themselves. `decision_pending()` says whether the action is half-done, so
the controller completes the move following the principal variation.

What the engine delegates in mid-resolution (Second Shot's boost, Dash, Hounds, forced discard, repositioning
a Harpy) is decided by `SearchController` with fixed heuristics: it is not part of the tree. The sidekicks move
as a block with a policy (stay, advance, retreat, guard: stand where the rivals' paths to the hero are blocked). Only complete placements enter the tree
(hero and sidekicks already moved) best scored by the static evaluation as an end-of-turn position
(`PLACEMENT_KEEP`), plus the best ones from which the hero strikes and staying still: with all of them, the maneuver
had ~30 leaves with few visits each and the noise chose the space. The rollout does not prune.

No cheating: `determinize` only uses `full_set`, `discard`, `len(hand)` and the known cards (`Knowledge`).

Leaf evaluation (`evaluate`): material of each side (hero HP, HP and number of sidekicks, hand, deck) minus
the threat on its hero next turn (`EngineState.threat`): expected damage from the rivals that really reach it
(without passing through its own fighters, so a sidekick in the corridor is a shield), with the average attack of the
attacker's whole deck against the best defense in hand, plus the probability of being killed. It is generic
(any hero, any sidekick) and, subtracted from the opposing side, is its own pressure: a sidekick within range of the
rival hero counts as an attacker, not just as HP to keep. The weights live in `EvalWeights` (F10 tunes them); `HERO_EVAL` holds
the ones a hero plays with: the bot's Raptors (a team, beaten only with their last fighter) count their three fighters as one life,
threatened through whichever of them the rival reaches.
"""
from __future__ import annotations

import os
import random
from dataclasses import dataclass, field, replace
from functools import lru_cache
from math import comb, fsum, prod, sqrt

from .. import ai_achilles, ai_blackbeard, ai_double, ai_elektra, ai_mary, ai_pandora, ai_pandora_cards, enraged, off_board, pack, tracks, tricks
from ..ai_hazards import zone_cover_factor, zone_damage, zone_exposed
from ..ai_medusa import (ATTACKS_PER_TURN, DRAWS_PER_TURN, GAZE, LONG_GAME, MIN_NET, SETUP_CARDS, MedusaAI, beside_stake, boost_effect_value, bot_may_spend,
                         can_return, can_use, discard_cut, exhaustion_owed, finisher_plan, held_for_plan, maneuver_may_spend, play_signature, scheme_fighter)
from ..cards import Card, can_be_boost
from ..combat import is_medusa_card, resolve_combat
from ..controller import Controller
from ..effects import ongoing
from ..effects.inventions import INVENTION_WORTH, spec_of as invention_spec
from ..effects.choose import KITE, SCHEME_VARIANTS, SyntheticChooser
from ..effects.model import load_effects, walk_ops
from ..effects.events import attack_revealed
from ..effects.ops_combat import FACE_DOWN, PREDICT_VALUES
from ..effects.modifiers import adjacent_only, plays_face_up
from ..guard import boost_reach, guard_dest, free_steps, reach_from, strike_spots
from ..state import ANUNG, EXHAUST_DAMAGE, Fighter, Game, PlayerState
from .lethal import known_lethal_reply

SIDEKICK_POLICIES = ("stay", "advance", "retreat", "guard")
PACK = "pack"           # a follower closes on the rival the hero ends next to, so every Raptor stands beside the defender (the pack bonus); offered only to a hero with that passive
BESIDE = "beside"       # a sidekick ends next to its hero (cards that pay for it: `beside_stake`); in the tree only, offered when the stake is not 0
ROLLOUT_POLICIES = ("stay", "advance", "retreat", PACK)    # "guard" lives in the tree only: its path analysis costs more than a random playout is worth
FRENZY_VARIANTS = ("advance", "retreat")
SCHEME_MOVES_KEEP = 6         # scheme moves per node: every title's greedy line first, the safe ones while they fit
ASKING_OPS = ("move", "place", "swap", "revive", "summon", "optional", "choose_effect", "choose", "search_deck")
ROLLOUT_ATTACK_PROB = 0.7     # in the rollout, whoever can attack almost always does (makes threats visible)
ROLLOUT_BOOST_PROB = 0.3
ROLLOUT_APPROACH_PROB = 0.5   # in the rollout, the hero maneuvering looks for a space from which to strike
PLACEMENT_KEEP = 6            # maneuver placements in the tree: the best by static evaluation...
PLACEMENT_STRIKE_KEEP = 2     # ...plus the best ones from which the hero strikes, plus staying still
LOOKAHEAD_KEEP = 3            # ...plus, with `EvalWeights.lookahead`, the best waypoints of a two-maneuver turn (`EngineState._lookahead`)
OFF_BOARD_LIFE = 0.85         # the life term of a hero that is off the board but not defeated (Elektra): a fresh hero, a turn behind
HAND_RESERVE = 3              # the cards of a hand that are its reserve (`EvalWeights.hand_reserve`): two blows to answer next turn and one card to play
REFERENCE_HP = 16               # the hero hit points that one life is measured in when a card or a deck is priced in hit points (`card_hp`, `deck_hp`), whoever the side is
GAME_TURNS = 15               # turns of its own that a game can last, for the exhaustion race (`EngineState._exhaustion`): the live games and the duels went 8 to 13
MIN_HORIZON = 6               # the fewest turns an exhaustion race still looks ahead (`EngineState._exhaustion`), however long the game has gone on
SAVE_LIFE = 10.0              # the simulated combat boost that keeps the observer's own hero alive (`SearchController.choose_combat_boost`): above any card's price (0.3 x `card_worth`)
LAST_DEFENCE_WORTH = 100.0   # the price of the bot's only card able to defend as a maneuver boost (`_boost_variants`): the dearest card, offered only when nothing else boosts as much
PACK_RESERVE = 2              # cards a pack keeps after a blow (a defense among them) for that blow to be forced on its last action: the rival answers with two actions


@dataclass(frozen=True)
class EvalWeights:
    """Weights of the leaf evaluation. Units: 1.0 = all of the hero's HP."""
    sidekicks: float = 1.0          # HP of the living sidekicks, measured in the hero's max HP
    alive: float = 0.15             # living sidekicks: a fallen one is one attacker and one shield less
    hand: float = 0.15
    deck: float = 0.1
    threat: float = 0.6             # expected damage on the hero next turn (fraction of its current HP)
    lethal: float = 0.5             # probability that that turn kills it
    victim_moves_first: float = 0.1 # discount if the threatened one moves first: it can step aside or strike first
    boost_reach: float = 0.4        # the attacker that needs a boost to reach: it costs a card and is uncertain
    defend_card_hp: float = 0.75    # each attack received also costs a defense card (in equivalent HP)
    ongoing: float = 1.0            # the ONGOING in play, in hero HP (`effects.ongoing.worth`)
    beside: float = 0.0             # share of the sidekicks standing next to their hero, when its cards pay for it (`beside_stake`)
    pack: float = 0.15              # for a hero with the pack bonus (the Raptors): each fighter beyond the first standing beside the same rival, in hero HP (the +1 of every blow it lands is about two points a turn)
    caution: float = 1.0            # multiplier of the expected damage on the bot's own hero (less: it stands in reach); the lethal risk is not scaled
    reserve: float = 0.0            # cards are counted per blow in `threat`. Above 0 the attacker lands no more blows than it has cards for; and each blow after the first is measured that far from the best defense in hand towards the next one (1: a card defends once)
    team_life: float = 0.0          # above 0, a team (the Raptors) is one life: the hit points of all its fighters in `_side_value`, threatened through whichever of them the rival reaches (`_life_pool`)
    hand_reserve: float = 0.0       # the first `HAND_RESERVE` cards of the hand, on top of `hand`: an empty hand answers nothing, a seventh card adds little
    slope: float = 1.5              # scale of `squash` over the difference between sides
    # F-AI-EVAL-RESOLUTION. Each of these is off at 0 (the evaluation above, untouched); `RESOLUTION` turns them on together
    normalize: float = 0.0          # above 0, every side is measured against its own full strength (`_side_value_normalized`): hit points of the hero and of all the sidekicks as shares of what each started with, so a hero with a sidekick does not open ahead of one without
    card_hp: float = 0.0            # above 0 (with `normalize`), a card in hand is this many hit points (of the side's life) and the deck counts linearly: `deck_hp` per card, no ceiling
    hand_quality: float = 0.0       # with `normalize`, blend the card count (0) towards the usable hand value (1)
    deck_hp: float = 0.0
    race: float = 0.0               # above 0 (with `normalize`), the exhaustion each deck will owe over the length of the game (turns until the first hero falls, at the real draw rate, Wildfire's burn included), scaled by this weight
    race_rival: float = 1.0         # the share of the rival's exhaustion bill that the evaluation counts in the bot's favour (the bot's own bill counts whole): the rival's deck is its own to manage, and it is refilled by its cards (Rekindle) or spared by playing them
    fighter_threat: float = 0.0     # above 0, `_exposure` adds the loss of the best-placed sidekick the rival reaches (hit points and the fighter itself), scaled by this weight
    unseen: float = 0.0             # above 0, the rival's blows are valued from the cards it may still hold (its set minus discard and removed) and its hand size: the i-th best attack of a hand of that size
    next_draw: float = 0.0          # above 0 (with `normalize`), the draws the next turn needs (this many) are charged to the hit points of a side whose deck is short of them: every fighter pays EXHAUST_DAMAGE per missing card, so a hero at that many hit points or fewer cannot afford to maneuver
    piles: float = 0.0              # above 0, a VOYAGE card (Sinbad's) is valued at the attack it will be, 2 plus the VOYAGE cards in its owner's pile, wherever the evaluation reads the attacks of a hand or a deck
    lethal_mix: float = 0.0         # above 0, the leaf is a mixture: lost with the chance the bot's hero is killed next, won with the rival's, the squashed material otherwise (`EngineState._mixed_value`); the lethal term leaves the material
    turn_plans: float = 0.0         # compare turn plans through the opponent reply in the hard search
    next_turn_pressure: float = 0.0 # experimental: compare staging and cover when no attack is found this turn
    lookahead: float = 0.0          # a search switch carried with the weights (so `ai_duel` can set it): above 0, the first of two maneuvers also keeps the waypoints of the best ends of the turn (`EngineState._lookahead`, F-AI-LOOKAHEAD)
    hidden_attack: float = 0.0      # above 0, the rival's face-down attack is one of the attack cards of the hand it is dealt (known and sampled cards alike), not always one of the known ones


# The evaluation of F-AI-EVAL-RESOLUTION, to be switched on by configuration (`ai_eval`) until the duels (tools/ai_duel.py `eval=new`) accept it
RESOLUTION: dict[str, float] = {"turn_plans": 1.0, "normalize": 1.0, "card_hp": 1.0, "deck_hp": 0.8, "race": 1.0, "fighter_threat": 0.5, "unseen": 1.0,
                                "hidden_attack": 1.0, "team_life": 1.0, "reserve": 1.0, "piles": 1.0, "next_draw": 1.0, "caution": 0.5, "race_rival": 0.0, "victim_moves_first": 0.5}

# evaluation weights a hero plays with; the configuration's own values win. Doctor Strange stands in reach (F-STRANGE-AGGRO); the Raptors
# are one life, count a card per blow and keep a reserve (F-RAPTORS-SWARM: they attacked themselves out of cards, and only a third of
# their deck defends). A bot of another hero facing the Raptors keeps the old evaluation: one life there cost it attacks and, if
# anything, games (120 paired games of Liz Sherman, features.json)
HERO_EVAL: dict[str, dict[str, float]] = {"doctor-strange": {"caution": 0.3},
                                          "raptors": {"team_life": 1.0, "reserve": 1.0, "hand_reserve": 0.45}}


@dataclass(frozen=True)
class PackPlan:
    """The one place where the rule of a pack (the Raptors: "never maneuver with the last action if an attack exists") is decided, per hero.
    `reserve`: the pack presses only while a blow leaves it this many cards (a defense among them), the rule F-RAPTORS-SWARM measured.
    `press`: always (the rule before it). `pulse`: `span` of its own turns pressing, then `span` not (the video's pattern for a pack that does
    not draw: two turns forward, two back). The plan layer of phase 3 sets the mode of the game; until then the table says `reserve`."""
    mode: str = "reserve"
    reserve: int = PACK_RESERVE
    span: int = 2


PACK_PLANS: dict[str, PackPlan] = {}
DEFAULT_PACK_PLAN = PackPlan()


def pack_plan(game: Game, player: int) -> PackPlan:
    return PACK_PLANS.get(game.players[player].hero.slug, DEFAULT_PACK_PLAN)


def hero_weights(weights: EvalWeights, slug: str, explicit: frozenset[str] = frozenset()) -> EvalWeights:
    """`weights` with the hero's profile on top of every field the configuration did not set: those in `explicit` (the keys the
    configuration's own `ai_eval` sets, even when equal to the default) and any field that differs from the default are left alone. The values of
    `RESOLUTION` count as the default, so a profile (Doctor Strange's caution) still wins over the new evaluation."""
    base = EvalWeights()
    mine = {k: v for k, v in HERO_EVAL.get(slug, {}).items() if k not in explicit and getattr(weights, k) in (getattr(base, k), RESOLUTION.get(k))}
    return replace(weights, **mine) if mine else weights


@dataclass(frozen=True)
class Knowledge:
    """A frozen snapshot of the observer's `KnownHand` (the single source of truth, kept by the engine, already
    discounted of the cards that left): what a legitimate look-at-the-hand or reveal effect showed. The adapter only
    respects it. Keys are the RIVAL player whose hand/deck it describes.
    - known_in_hand: certainly in that hand.
    - possible_in_hand / possible_bounds: seen once, maybe gone face down; between lo and hi of them are in the hand.
    - top_of_deck: that deck's known prefix, top first."""
    known_in_hand: dict[int, tuple[Card, ...]] = field(default_factory=dict)
    possible_in_hand: dict[int, tuple[Card, ...]] = field(default_factory=dict)
    possible_bounds: dict[int, tuple[int, int]] = field(default_factory=dict)
    top_of_deck: dict[int, tuple[Card, ...]] = field(default_factory=dict)

    @classmethod
    def from_game(cls, game: Game, observer: int) -> "Knowledge":
        known, rival = game.players[observer].known, 1 - observer
        st = game.players[rival]
        poss = tuple(known.possible_cards(st))
        return cls({rival: (*known.cards(st), *known.foreign_cards(game.players[observer]))}, {rival: poss},       # Loki's own TRICKs that lie in the rival's hand are known cards too
                   {rival: (min(known.possible_lo, len(poss)), min(known.possible_hi, len(poss)))},
                   {rival: tuple(known.top(st))})


def first_life(hp: float) -> float:
    """The life term of Elektra with `hp` hit points of her first life left: one pool with the nine she comes back with, in the unit of the
    resurrected hero (nine of nine is 1.0). 1.0 at 0, 4/3 at 7: every point counts and none reads below the hero she returns as."""
    return sqrt((off_board.RESURRECTED_HEALTH + hp) / off_board.RESURRECTED_HEALTH)


def squash(x: float) -> float:
    """Advantage (in hero lives) to reward in (0, 1), with heavy tails. With the sigmoid, a badly
    lost position (Medusa at 3 HP against a full Hellboy) was worth ~0.04 whatever she did, and a 10 % chance of dying now
    weighed less than cancelling a card; this way staying alive is distinguished from dying there too."""
    return 0.5 + 0.5 * x / (1.0 + abs(x))


HERA_LOOK_WORTH = 0.5        # Pandora's Hera's Curiosity: its AFTER look at the rival's hand, in `card_worth` points (value points)


def card_worth(c: Card) -> float:
    """What a card is worth to whoever holds it, in value points (the printed value, half its BOOST, 2 for a scheme). Pandora's Hera's Curiosity
    counts the Miseries a turn of hers reveals (`ai_pandora_cards.EXPECTED_MISERIES`: +1 to its value each) and its look at the hand."""
    hera = ai_pandora_cards.EXPECTED_MISERIES + HERA_LOOK_WORTH if c.title == ai_pandora_cards.HERA else 0.0
    return (c.value or 0) + 0.5 * c.boost + (2.0 if c.is_scheme else 0.0) + (INVENTION_WORTH if "invention" in c.tags else 0.0) + hera


def by_title(hand: list[Card], title: str) -> Card:
    return next(c for c in hand if c.title == title)


_near_cache: dict[tuple, int] = {}
_moves_cache: dict[tuple, list] = {}
_kite_cache: dict[tuple, bool] = {}      # `EngineState._kite_fights`
_kite_lethal_cache: dict[tuple, frozenset] = {}      # `EngineState._kite_lethal`
MOVES_CACHE_MAX = 50_000
_pure_loss_cache: dict[tuple, bool] = {}
PURE_LOSS_SHADOW = {"on": os.environ.get("SPARRING_PURE_LOSS_SHADOW") == "1", "verdicts": 0, "hits": 0, "disagree": []}


def reach(game: Game, f: Fighter, steps: int, through: bool = False) -> frozenset[int]:
    """`Game.legal_moves` with a cache (a fighter immobilized by an effect, Burning Barrier, stays where it is)."""
    if not game.fx.can_move(f):
        return frozenset({f.pos})
    if f.large or through == "sidekicks" or tracks.free_spaces(game, f):     # a large fighter (two spaces), a move through the rivals' sidekicks only, or one over John Henry's tracks (not worth a cache entry)
        return frozenset(game.legal_moves(f, steps, through))
    own = frozenset(game.occupied(f.owner) - {f.pos})
    enemy = frozenset(game.occupied(1 - f.owner))
    return reach_from(game.board, f.pos, steps, own, enemy, through)


def nearest_walk_from(board, pos: int, foes: tuple[int, ...]) -> int:
    """Steps the nearest foe needs to walk to `pos` (fleeing and placement: it is the foe that walks, and with one-way
    edges that is not the distance from `pos` to the foe)."""
    key = (board.key, "from", pos, foes)
    d = _near_cache.get(key)
    if d is None:
        d = _near_cache[key] = min((board.distance(e, pos) for e in foes), default=0)
    return d


def nearest(board, pos: int, foes: tuple[int, ...]) -> int:
    key = (board.key, pos, foes)
    d = _near_cache.get(key)
    if d is None:
        d = _near_cache[key] = min((board.distance(pos, e) for e in foes), default=0)
    return d


_attack_values_cache: dict[tuple, tuple[int, ...]] = {}
_attack_stats_cache: dict[tuple, tuple[float, float]] = {}


def attack_stats(values: tuple[int, ...], delta: int, hp: float) -> tuple[float, float]:
    """(mean net damage, fraction of cards that kill) of a deck of values `values` with `delta` = attacker's
    bonus minus the target's defense, against `hp` HP. It repeats thousands of times per decision: cached."""
    key = (values, delta, hp)
    r = _attack_stats_cache.get(key)
    if r is None:
        n = len(values)
        r = _attack_stats_cache[key] = (sum(max(0, v + delta) for v in values) / n,
                                        sum(1 for v in values if v + delta >= hp) / n)
    return r


def pile_bonus(st: PlayerState) -> int:
    """What a VOYAGE card adds to its printed value for `st` now: the VOYAGE cards of its discard pile (0 for any other hero)."""
    return sum(1 for c in st.discard if "voyage" in c.tags) if "voyage" in st.hero.counters else 0


def attack_values(st: PlayerState, fighter_name: str, piles: bool = False) -> tuple[int, ...]:
    """Attack values of the whole deck that `fighter_name` can use: the printed ones, and a VOYAGE card (Sinbad's) at 2 plus the VOYAGE cards
    in its owner's pile (`piles`), the value it will have when played (`ai_sinbad.own_value`): the pile is public."""
    bonus = pile_bonus(st) if piles else 0
    key = (st.hero_name, fighter_name, bonus)
    v = _attack_values_cache.get(key)
    if v is None:
        v = _attack_values_cache[key] = tuple(c.value + (bonus if "voyage" in c.tags else 0)
                                              for c in st.full_set if c.can_attack and c.usable_by(fighter_name))
    return v


_unseen_values_cache: dict[tuple, tuple[int, ...]] = {}
_best_stats_cache: dict[tuple, tuple[float, float]] = {}
UNSEEN_BEST, UNSEEN_MEAN = 1.0, 2.0     # `EvalWeights.unseen`: the i-th best attack of the hand the rival holds, or the mean attack of the cards it may still hold
NO_ATTACK = -1      # in `unseen_values`: a card that cannot attack with that fighter (it still takes a place in the hand)


def unseen_values(st: PlayerState, fighter_name: str, piles: bool = False, *, active_id: int | None = None) -> tuple[int, ...]:
    """The cards `st` may still hold in its hand or deck (public piles and the active card excluded), as the attack value
    each gives `fighter_name`, best first; `NO_ATTACK` for the ones that cannot attack with it."""
    gone = frozenset(c.card_id for c in st.gone)
    if active_id is not None:
        gone |= {active_id}
    bonus = pile_bonus(st) if piles else 0
    # Distinct tables can use the same public ID for different printed cards.
    key = (st.hero.slug, st.full_set[0].card_id if st.full_set else None, fighter_name, gone, bonus)
    v = _unseen_values_cache.get(key)
    if v is None:
        if len(_unseen_values_cache) >= MOVES_CACHE_MAX:
            _unseen_values_cache.clear()
        v = _unseen_values_cache[key] = tuple(sorted((c.value + (bonus if "voyage" in c.tags else 0) if c.can_attack and c.usable_by(fighter_name) else NO_ATTACK
                                                       for c in st.full_set if c.card_id not in gone), reverse=True))
    return v


def best_attack_stats(values: tuple[int, ...], hand: int, rank: int, delta: int, hp: float) -> tuple[float, float]:
    """(mean net damage, probability of killing) of the `rank`-th best attack (0 = the best) of a hand of `hand` cards dealt at random
    from the cards `values` (best first, `NO_ATTACK` for the ones that cannot attack), with `delta` = the attacker's bonus minus the target's
    defense, against `hp` HP. The i-th best of the hand is the card of place j of the pool with the probability C(j, i) C(n-1-j, h-1-i) / C(n, h)."""
    n = len(values)
    hand = min(hand, n)
    key = (values, hand, rank, delta, hp)
    r = _best_stats_cache.get(key)
    if r is None:
        if len(_best_stats_cache) >= MOVES_CACHE_MAX:
            _best_stats_cache.clear()
        mean = kill = 0.0
        if rank < hand:
            total = comb(n, hand)
            for j in range(rank, n - (hand - 1 - rank)):
                v = values[j]
                if v == NO_ATTACK:
                    break
                p = comb(j, rank) * comb(n - 1 - j, hand - 1 - rank) / total
                mean += p * max(0, v + delta)
                kill += p * (v + delta >= hp)
        r = _best_stats_cache[key] = (mean, kill)
    return r


def policy_dest_from(board, pos: int, options, foes: tuple[int, ...], policy: str) -> int:
    if policy == "stay" or not foes:
        return pos
    cands = set(options) | {pos}
    if policy == "advance":
        return min(cands, key=lambda d: (nearest(board, d, foes), d))
    return max(cands, key=lambda d: (nearest_walk_from(board, d, foes), -d))


def foe_positions(game: Game, player: int) -> tuple[int, ...]:
    return tuple(sorted(game.occupied(1 - player)))


def policy_dest(game: Game, f: Fighter, options, policy: str) -> int:
    return policy_dest_from(game.board, f.pos, options, foe_positions(game, f.owner), policy)


def sidekick_plan(game: Game, player: int, extra: int, policy: str,
                  hero_dest: int | None = None) -> tuple[tuple[str, int], ...]:
    """Destinations of the sidekicks in fid order, with the occupation updated after each one (and the hero already at
    `hero_dest` if given): exactly the order in which the engine validates the maneuver. Without cloning the `Game`."""
    board = game.board
    own = {f.fid: f.pos for f in game.own(player)}
    if hero_dest is not None:
        own[game.hero(player).fid] = hero_dest
    enemy = frozenset(game.occupied(1 - player))
    foes = tuple(sorted(enemy))
    stake = beside_stake(game, player) > 0
    out = []
    for h in sorted((x for x in game.own(player) if not x.hero), key=lambda x: x.fid):
        others = frozenset(v for k, v in own.items() if k != h.fid)
        if not game.fx.can_move(h):
            out.append((h.fid, h.pos))
            continue
        options = reach_from(board, own[h.fid], h.move + extra, others, enemy)
        if policy == PACK:
            dest = pack_dest(game, own[game.hero(player).fid], options, h, own[h.fid])
        elif policy == "guard":
            dest = guard_dest(game, own[game.hero(player).fid], options, h.fid, own)
        elif policy == BESIDE or (policy == "advance" and stake):      # advancing, a sidekick whose hero's cards pay for it closes up
            dest = beside_dest(board, h, own[game.hero(player).fid], options, foes)
        else:
            dest = policy_dest_from(board, own[h.fid], options, foes, policy)
        own[h.fid] = dest
        out.append((h.fid, dest))
    return tuple(out)


def pack_dest(game: Game, hero_pos: int, options, h: Fighter, pos: int) -> int:
    """Where a follower goes to join the pack: the space next to the rival the hero stands (or ends) nearest to, the one
    nearest to the follower among those it can reach (every such space is a strike with the pack bonus); with none in reach,
    the reachable space nearest to that rival. The rival is the closest to the hero, the weakest of a tie."""
    board = game.board
    foes = [e for e in game.foes(h.owner) if e.pos is not None]
    if not foes:
        return pos
    prey = min(foes, key=lambda e: (board.distance(hero_pos, e.pos), e.hp, e.fid))
    cands = set(options) | {pos}
    ring = cands & set(board.adj[prey.pos])
    if ring:
        return min(ring, key=lambda d: (board.distance(pos, d), d))
    return min(cands, key=lambda d: (board.distance(d, prey.pos), d))


def beside_dest(board, h: Fighter, hero_pos: int, options, foes: tuple[int, ...]) -> int:
    """The square next to the hero that gives up no strike the best `advance` square has, the nearest to the rivals among them;
    the `advance` square itself when none is reachable (like `MedusaAI.sidekick_dest` but with no slack bound: any reachable adjacent square is taken)."""
    best = policy_dest_from(board, h.pos, options, foes, "advance")
    strikes = lambda d: any(board.can_reach_target(d, e, h.ranged, h.reach) for e in foes)
    keeps = strikes(best)
    near = [d for d in set(options) | {h.pos} if d in board.adj[hero_pos] and (strikes(d) or not keeps)]
    return min(near, key=lambda d: (nearest(board, d, foes), d)) if near else best


def plan_frenzy(game: Game, player: int, variant: str) -> tuple[dict[str, int], int | None]:
    """Winged Frenzy movements (all fighters, 3 steps, through rivals) and the space where the fallen
    Harpy returns, with the same policy the simulation uses."""
    g = game.clone()
    moves = {}
    for f in sorted(g.own(player), key=lambda x: x.fid):
        dest = policy_dest(g, f, reach(g, f, 3, True), variant)
        f.pos = dest
        moves[f.fid] = dest
    spot = None
    dead = [f for f in g.own(player, alive_only=False) if not f.hero and not f.alive]
    if dead:
        hero = g.hero(player)
        taken = {f.pos for f in g.fighters.values() if f.alive}
        options = sorted(s for s in g.board.spaces if s not in taken and g.board.share_zone(hero.pos, s))
        spot = placement_choice(g, player, options)
    return moves, spot


def placement_choice(game: Game, player: int, options: list[int]) -> int | None:
    foes = foe_positions(game, player)
    return max(options, key=lambda s: (nearest_walk_from(game.board, s, foes), -s)) if options else None


@lru_cache(maxsize=None)
def scheme_variants(slug: str, title: str) -> tuple:
    """The chooser policies worth a move of their own for this scheme: both when its ops ask something (a
    destination, an option, a price, a card to give up), a single line (None) when nothing is decided inside."""
    ops = load_effects(slug).moment_ops(title, "scheme")
    for o in walk_ops(ops):
        if o["op"] in ASKING_OPS or any(isinstance(v, dict) and "chooser" in v for v in o.values()):
            return SCHEME_VARIANTS
    return (None,)


class BoxPricer:
    """The one thing `ai_pandora.keep_revealing` asks of its AI: a `MedusaAI` per player, for the chance of dying next turn. A fresh one per
    decision: nothing of a simulated game is kept between them."""

    def __init__(self):
        self._medusas: dict[int, MedusaAI] = {}

    def medusa(self, player: int) -> MedusaAI:
        return self._medusas.setdefault(player, MedusaAI(player))


class SearchController(Controller):
    """Decisions delegated by the engine inside the simulation: fixed, cheap heuristics."""

    revive_allies_only = True

    def __init__(self, me: int, state: "EngineState"):
        self.me = me
        self.state = state
        self.elementary_prediction: int | None = None
        self.perfect_shot_prediction: int | None = None

    def choose_effect(self, game: Game, req):
        """Blackbeard's ransoms in the simulations are answered by `ai_blackbeard.ransom_pays`, for whichever seat is the opponent (29/11/2026: the
        generic answer paid them all: 564 of 1966 simulated answers disagreed with the live rule).

        Pandora's Box in the simulations ("keep revealing?", the trigger `pandora_box`) is answered with her stopping rule
        (`ai_pandora.keep_revealing`), for whichever seat plays her: the generic answer to an optional is yes, which walked every simulated
        turn of hers into three feathers (2 to 6 damage a turn over 12 seeds, against 0 in 11 for the live rule: reviewer's probe, 29/11/2026),
        so at 6 hit points or less every line had her dead on her next turn. Anything else keeps the generic answer (None)."""
        if req.kind == "effect" and req.extra.get("elementary"):
            # A double attack's second part is already public. The first
            # prediction, when necessary, was fixed before cards resolved.
            known = req.extra.get("known_value")
            number = self.elementary_prediction if known is None else known
            if number is not None:
                return [number]
        if req.kind == "effect" and req.extra.get("face_down") == FACE_DOWN:
            if self.perfect_shot_prediction is not None:
                return [self.perfect_shot_prediction]
        if req.kind == "amount" and req.extra.get("queens"):
            # The combat values and treasury are public at the DURING
            # moment. Pay the live price, not the generic one coin.
            from ..ai_effects import EffectAI
            return [ai_blackbeard.queens_amount(EffectAI(req.player), game, req)]
        if req.kind == "amount" and req.extra.get("assign"):
            # Reuse the lightweight rollout split for damage resolved by
            # ControllerChooser as well as by SyntheticChooser.
            from ..ai_yennenga import archer_share
            return [archer_share(game, req)]
        if req.kind == "optional" and "draws" in req.extra and req.extra.get("draws_at") == "end_of_turn":
            # Use the actual bot's draw rule: the generic yes makes Bigfoot
            # suffer imaginary exhaustion or spend a draw at the hand cap.
            from ..ai_effects import EffectAI
            return [EffectAI._free_draw(game, req)]
        if (req.kind == "optional" and req.player == self.me and req.card_id is None
                and game.hero_def(req.player).slug == "sun-wukong"
                and str(req.key).split("/", 1)[0] == "clone_summon"):
            # A simulated Wukong should not pay a hit point that his
            # controller would refuse, especially his last one.
            from .. import ai_wukong
            from ..ai_effects import EffectAI
            if not self.state._sampled and req.player != self.state.observer:
                return [False]  # no legitimate rival hand in a pre-sample copy
            return [ai_wukong.summon_pays(EffectAI(req.player), game, req)]
        if (req.kind == "optional" and req.player == self.me and req.card_id is None
                and "doubloon_action" in req.extra and game.hero_def(req.player).slug == "blackbeard"):
            # Match the live decision before spending a real resource;
            # never consult the other seat's undeterminized hand.
            if not self.state._sampled and req.player != self.state.observer:
                return [False]
            from ..ai_effects import EffectAI
            return [ai_blackbeard.action_pays(EffectAI(req.player), game, req)]
        if (req.kind == "optional" and req.player == self.me and "action_buys" in req.extra
                and game.hero_def(req.player).slug == "she-hulk"):
            # Same price as the actual bot. This choice only sees
            # combat values that have already been revealed.
            if game.turn != req.player or game.paid_actions < 1 or game.attack_only():
                return [False]
            from ..ai_effects import EffectAI
            return [EffectAI(req.player)._action_for_value(game, req)]
        if (req.kind == "optional" and req.player == self.me and "pact" in req.extra
                and str(req.key).split("/", 1)[0] == "dark_pact"
                and game.hero_def(req.player).slug == "doctor-strange"):
            # Recycle and draw under the live bot's policy. The actor's
            # hand must be its own information or a determinization.
            if not self.state._sampled and req.player != self.state.observer:
                return [False]
            from ..ai_effects import EffectAI
            return [EffectAI(req.player)._dark_pact(game, req)]
        if req.kind == "optional" and "rival_value" in req.extra:
            from ..ai_sherlock import deduce_pays
            return [deduce_pays(req.extra["rival_value"])]
        if req.kind == "optional" and "defeats" in req.extra:
            # Icy Guile and Foul Purpose: simulate whether the live bot
            # would give up a Red Rider, using the resolved combat values.
            from ..ai_effects import EffectAI
            return [EffectAI._fighter_pays(game, req)]
        if req.kind == "optional" and "damage_buys" in req.extra:
            # The Day of Your Doom: Patroclus only pays for the actual
            # benefit (including his fall), not by the default yes.
            buys = req.extra["damage_buys"]
            return [ai_achilles.doom_pays(game, game.fighters.get(buys["fighter"]),
                                          buys["gain"], game.fighters.get(buys["target"]))]
        if req.kind == "optional" and str(req.key).startswith(ai_pandora.BOX_KEY) and req.extra.get("box") == "open":
            return [ai_pandora.keep_revealing_simulated(BoxPricer(), game, req)]      # only the Box's own question: not another optional of that run
        if req.kind == "optional" and ("gains_action" in req.extra or "cancels" in req.extra):
            # A card to the bottom is a real cost. In combat both sides use
            # the live bot's decision, not an unconditional yes.
            from ..ai_effects import EffectAI
            return [EffectAI(req.player)._card_from_hand_pays(game, req)]
        if (req.kind == "cards" and req.extra.get("zone") == "hand" and req.extra.get("purpose") == "return"
                and req.extra.get("position") == "bottom" and req.extra.get("of", req.player) == req.player
                and req.card_owner == req.player and req.card_id is not None
                and game.players[req.player].hero.slug == "michelangelo"):
            card = game.card_of(req.card_id, req.player)
            if card is not None and card.title in ("Hi-Yaaaaah!!", "Guaranteed Delivery"):
                from ..ai_effects import EffectAI
                return EffectAI(req.player).choose_effect(game, req)
        if req.kind in ("optional", "cards", "order") and req.card_id is not None and game.players[req.player].hero.slug == "liz-sherman":
            # Pyrotechnics is optional. Returning arbitrary cards predicts a
            # hand loss the live bot wouldn't take, and ordering them
            # differently changes what Wildfire can recover next turn.
            owner = req.player if req.card_owner is None else req.card_owner
            if owner == req.player and any(c.card_id == req.card_id and c.title == "Pyrotechnics"
                                           for c in game.players[owner].full_set):
                from ..ai_effects import EffectAI
                return EffectAI(req.player).choose_effect(game, req)
        if req.kind == "optional" and "ransom" in req.extra:        # Blackbeard's "unless N doubloons": the live rule, not the generic yes (which paid every ransom in every simulation)
            from ..ai_effects import EffectAI           # ai_effects imports this module
            return [ai_blackbeard.ransom_pays(EffectAI(req.player), game, req)]
        return None

    def choose_combat_boost(self, game: Game, ctx):
        """Attacking: the damage the boost adds; defending (Out Of Time): the damage it spares, same price. The observer's own hero that the
        blow would defeat takes a boost that keeps it alive (`SAVE_LIFE`: the cheapest such card), Pandora's Hera's Curiosity only when no
        other card does (R1, `ai_pandora_cards.hera_may_boost`). A modelled rival boosts as before."""
        hand = game.players[self.me].hand
        t = ctx.target
        sign = -1 if t.owner == self.me else 1
        now = min(game.combat_damage_taken(t, max(0, ctx.atk_value - ctx.def_value)), t.hp)
        best, best_gain = None, 0.0
        own = self.state is None or self.me == self.state.observer      # the bot's own side: Pandora keeps Hera's Curiosity (R1), its hero's life counts
        lethal = own and sign < 0 and t.hero and now >= t.hp
        for c in filter(bot_may_spend, hand):
            if own and ai_pandora_cards.holds_hera(game, self.me, c) and not ai_pandora_cards.hera_may_boost(game, self.me, ctx, hand, bot_may_spend):
                continue
            net = min(game.combat_damage_taken(t, max(0, ctx.atk_value + sign * c.boost - ctx.def_value)), t.hp)
            gain = sign * (net - now) - 0.3 * card_worth(c) + 0.3 * boost_effect_value(game, self.me, c)     # BOOSTED WITH
            if lethal and net < t.hp:
                gain += SAVE_LIFE
            if gain > best_gain:
                best, best_gain = c, gain
        return best

    def choose_second_defense(self, game: Game, attacker: Fighter, target: Fighter, value: int, card):
        """DOUBLE ATTACK in a rollout: the defender spends the card that spares the most for what it is worth (`ai_double.greedy_defense`)."""
        return ai_double.greedy_defense(game, game.players[target.owner].hand, attacker, target, value, card_worth)

    def choose_discard(self, game: Game, player: int, n: int, reason: str):
        return discard_cut(game, player, game.players[player].hand, card_worth, n)

    def choose_move(self, game: Game, fighter: Fighter, steps: int, through_enemies: bool = False):
        policy = self.state.variant
        if policy in (None, "advance") and not fighter.hero and beside_stake(game, fighter.owner):
            hero_pos = game.hero(fighter.owner).pos
            foes = foe_positions(game, fighter.owner)
            if hero_pos is not None and foes:
                return beside_dest(game.board, fighter, hero_pos, reach(game, fighter, steps, through_enemies) | {fighter.pos}, foes)
        if policy is None:      # Dash and Hounds: the ranged hero moves away, the others approach
            policy = "retreat" if (fighter.hero and fighter.ranged) else "advance"
        return policy_dest(game, fighter, reach(game, fighter, steps, through_enemies), policy)

    def choose_placement(self, game: Game, fighter: Fighter, options: list[int]):
        return placement_choice(game, fighter.owner, options)


def search_attack_titles(g, p, f, target, observer):
    """Attack options shared by the search and reconstruction of automatic steps."""
    return list(dict.fromkeys(c.title for c in g.players[p].hand
                             if enraged.may_attack_with(g,p,c) and c.usable_by(f.name)
                             and (target is None or g.attack_card_reaches(f,target,c))
                             and not (p==observer and (ai_mary.holds_for_third(g,p,c) or ai_elektra.holds(g,p,c)))))


class EngineState:
    """`pending`: (attacker fid, target fid, card | None). With card None the play is face down and
    determinization samples it (the bot choosing a defense). `phase`: "start", "action" or a sub-phase
    ("attack_card", "maneuver_place", "anung_to") with the decision half-made in `partial`."""

    SUBPHASES = ("attack_card", "maneuver_place", "anung_to")

    def __init__(self, game: Game, observer: int, knowledge: Knowledge | None = None,
                 pending: tuple[str, str, Card | None] | None = None, phase: str = "action",
                 weights: EvalWeights | None = None, *, public_prediction: int | None = None):
        self.game = game.clone()
        self.game.controllers = {0: SearchController(0, self), 1: SearchController(1, self)}
        # own things in canonical order: with the same seed the decision does not depend on the real order of the deck or
        # the hand (the rival's is replaced entirely when determinizing and is not read here)
        mine = self.game.players[observer]
        mine.hand.sort(key=lambda c: c.card_id)
        mine.deck.sort(key=lambda c: c.card_id)
        # Card IDs in cached menus only have meaning within this
        # table's deck numbering, including for any borrowed TRICK.
        self._table_decks = tuple((st.hero.slug, st.full_set[0].card_id if st.full_set else None)
                                  for st in self.game.players)
        self.observer = observer
        self.knowledge = knowledge or Knowledge()
        self.weights = weights or EvalWeights()
        self.pending = pending
        self._public_attack = pending[2].title if pending is not None and pending[2] is not None else None
        if public_prediction is not None:
            assert self._public_attack == "Perfect Shot" and public_prediction in PREDICT_VALUES
        self._perfect_shot_prediction = public_prediction
        self.phase = phase
        self.partial: tuple = ()
        self.variant: str | None = None
        self._eval: float | None = None
        self._sampled = False
        # A combat waiting on a real defense must not resolve in this
        # undeterminized copy. In particular, its combat effects may shuffle
        # with the live RNG that Game.clone intentionally shares.
        if pending is None:
            self._advance()

    # ---------- Protocol ----------
    def clone(self) -> "EngineState":
        c = EngineState.__new__(EngineState)
        c.game = self.game.clone()
        c.game.controllers = {0: SearchController(0, c), 1: SearchController(1, c)}
        c.observer, c.knowledge, c.pending, c.weights = self.observer, self.knowledge, self.pending, self.weights
        c.phase, c.partial, c.variant, c._eval = self.phase, self.partial, self.variant, self._eval
        c._sampled = self._sampled
        c._table_decks = self._table_decks
        c._public_attack = self._public_attack
        c._perfect_shot_prediction = self._perfect_shot_prediction
        return c

    def player_to_move(self) -> int:
        if self.pending is not None:
            return self.game.fighters[self.pending[1]].owner
        return self.game.turn

    def turn_owner(self) -> int:
        return self.game.turn

    def is_terminal(self) -> bool:
        return self.game.winner is not None

    def winner(self) -> int | None:
        return self.game.winner

    def pending_card(self) -> Card | None:
        return self.pending[2] if self.pending else None

    def decision_pending(self) -> bool:
        return self.phase in self.SUBPHASES

    def legal_moves(self) -> list:
        """Memoized by signature (phase, pending, positions, hand of whoever moves): the root is the same in every
        iteration and the rival's nodes repeat a lot. The returned list is not modified."""
        key = self._signature()
        moves = _moves_cache.get(key)
        if moves is None:
            if len(_moves_cache) >= MOVES_CACHE_MAX:
                _moves_cache.clear()
            moves = _moves_cache[key] = self._generate_moves()
        return self._kiting(self._without_waiting_schemes(self._without_pure_losses(moves)), key)

    def _kiting(self, moves: list, key: tuple) -> list:
        """Pandora's R4 for the bot's own Pandora (`ai_pandora_cards`, Ivan 29/11/2026), outside the cache: the hands and the floor are not all in
        the signature. Before Forged (`forged_is_kiting`): its one scheme line is the "kite" chooser; with nothing to fight with
        (`MedusaAI.survives_two_attacks`) no Maneuver and no attack but a lethal one is left (the Maneuver boosted with Forged goes in any case).
        After it (`Game.kite_floor`), still with nothing to fight with: no attack but a lethal one and no placement nearer than the floor
        (`keeps_the_floor`). The modelled rival plays by the rules."""
        g, p = self.game, self.game.turn
        if self.pending is not None or p != self.observer or not ai_pandora_cards.is_hers(g, p) or self.phase not in ("action", "maneuver_place"):
            return moves
        hand = g.players[p].hand
        card = next((c for c in hand if c.title == ai_pandora_cards.FORGED), None)
        before = self.phase == "action" and card is not None and ai_pandora_cards.forged_is_kiting(g, p, card)
        after = ai_pandora_cards.kite_floor(g, p) is not None
        if not (before or after):
            return moves
        fights = self._kite_fights(p)
        if self.phase == "maneuver_place":
            return moves if fights else [m for m in moves if ai_pandora_cards.keeps_the_floor(g, p, m[1])]
        if not fights:
            if any(m[0] == "attack" for m in moves):
                lethal = self._kite_lethal(p, key)
                moves = [m for m in moves if m[0] != "attack" or (m[1], m[2]) in lethal]
        if before:
            moves = [m for m in moves if not (m[0] == "scheme" and m[1] == ai_pandora_cards.FORGED) and not (m[0] == "maneuver" and (not fights or m[1] == card.title))]
            moves = moves + [("scheme", card.title, None, KITE)]
        return moves

    def _without_waiting_schemes(self, moves: list) -> list:
        """The bot's own Pandora leaves out Zeus's Mischief while it waits (R2, `ai_pandora_cards.zeus_waits`: two Miseries revealed and room
        for the cards it draws). Outside the cache: the revealed count is not in the signature. The modelled rival plays it as the rules allow."""
        p = self.game.turn
        if self.pending is not None or self.phase != "action" or p != self.observer or not any(m[0] == "scheme" and m[1] == ai_pandora_cards.ZEUS for m in moves):
            return moves
        card = by_title(self.game.players[p].hand, ai_pandora_cards.ZEUS)
        return [m for m in moves if not (m[0] == "scheme" and m[1] == ai_pandora_cards.ZEUS)] if ai_pandora_cards.zeus_waits(self.game, p, card) else moves

    def _without_pure_losses(self, moves: list) -> list:
        """The schemes that would only spend here (`_pure_loss`) leave the list. Judged on this very state at every
        call, outside the cache: the verdict reads what the signature does not hold (piles, hidden hands, draws)."""
        if self.pending is not None or self.phase != "action" or not any(m[0] == "scheme" and m[2] is None for m in moves):
            return moves
        p = self.game.turn
        hand = self.game.players[p].hand
        probe = self
        if not self._sampled:
            # At the live root, don't preview schemes whose outcome depends
            # on a hidden hand or draw. Strange's restore/put-back has no
            # such input, but the generic comparator still inspects both
            # sides' zones. Give it a canonical synthetic copy even here.
            if p != self.observer or self.game.players[p].hero.slug != "doctor-strange" or not any(
                m[0] == "scheme" and m[1] == "No, Really, I'm a Doctor" for m in moves
            ):
                return moves
            probe = self.clone()
            probe.determinize(p, random.Random(0))

        def spends_only(m) -> bool:
            if m[0] != "scheme" or m[2] is not None:
                return False
            if probe is not self and m[1] != "No, Really, I'm a Doctor":
                return False
            card = by_title(hand, m[1])
            # Confirm Suspicion can learn the rival's hand even if the
            # named value misses. That is not a pure spend, and filtering
            # on a sampled match would also give different menus for the
            # same information. Only the public hand size matters here.
            if card.title == "Confirm Suspicion" and probe.game.players[1 - p].hand:
                return False
            return not is_medusa_card(card) and probe._pure_loss(p, card, m[3])
        return [m for m in moves if not spends_only(m)]

    def _signature(self) -> tuple:
        g = self.game
        mover = self.player_to_move()
        # Mary's own Speak Three Times may be reserved earlier in the turn.
        # Cache the gate's result, not the underlying draw order or rival hand.
        mary_reserved = (self.pending is None and self.phase in ("action", "attack_card")
                         and g.turn == self.observer and ai_mary.is_hers(g, g.turn)
                         and any(ai_mary.holds_for_third(g, g.turn, c)
                                 for c in g.players[g.turn].hand))
        # Her life counter alone does not distinguish an outstanding combo
        # card from one already in the public discard. Reuse the policy result.
        elektra_ready = (self.pending is None and g.turn == self.observer
                         and ai_elektra.is_hers(g, g.turn)
                         and ai_elektra.combo_ready(g, g.turn))
        # Houdini only reserves his setup cards as BOOSTs while a finisher is
        # still in his hand or not yet seen in a public pile. The fact that it
        # remains is public plus own hand; never examine the unknown deck.
        houdini_setup = False
        if self.pending is None and self.phase == "action" and mover == self.observer and g.players[mover].hero.slug == "houdini":
            hand = g.players[mover].hand
            setup = next((c for c in hand if c.title in SETUP_CARDS), None)
            houdini_setup = setup is not None and finisher_plan(g, mover, setup, hand) is not None
        # Losing the last reviver changes the price of cards exclusive to
        # a fallen fighter even though the hand and board are unchanged.
        returning = ()
        if self.pending is None and self.phase == "action":
            fallen = [f for f in g.own(mover, alive_only=False) if not f.alive]
            if fallen:
                restricted = [c for c in g.players[mover].hand if c.fighter != "any"]
                returning = tuple(f.fid for f in fallen if any(c.usable_by(f.name) for c in restricted)
                                  and can_return(g, mover, f, public=not self._sampled))
        # Defense options can change with Little Red's public basket even if
        # her hand, fighters and the newly announced attack are unchanged.
        basket_defense = self.pending is not None and "little-red-riding-hood" in g.fx.dsl_heroes and any(
            g.fx.may_defend_with(mover, c) for c in g.players[mover].hand)
        # A pulsing pack can switch from pressing to holding with identical
        # hand and pieces. Cache the policy result, not a whole turn number.
        pack_pressing = (self.pending is None and self.phase in ("action", "maneuver_place")
                         and self._pack_presses(mover))
        # the observer and the weights too: the placements are scored with the weights and the boosts offered depend on whose search it is
        # (`_boost_variants`), and two controllers of one process (ai_duel's A and B) share this cache: without them, one side's lists leaked into the other's search
        return (self.observer, self.weights, self._table_decks, g.board.key, g.turn, self.phase, self.partial, self.pending[:2] if self.pending else None,
                tuple(st.hero.slug in g.fx.dsl_heroes for st in g.players),  # legacy saves may disable one interpreter
                g.form(1 - g.turn) if self.phase == "start" else None,
                tuple((f.fid, f.pos, f.tail, f.hp, f.ranged) for f in g.fighters.values() if f.alive),       # a large fighter's tail decides who reaches whom; public ranged mode can change (Rosie's Whizbang)
                tuple(g.form(q) for q in (0, 1)),      # the identity of a hero with a cycle (Moon Knight) is part of the key at any phase
                tuple(sorted(tricks.zone_id(g.players[mover], c) for c in g.players[mover].hand)),       # a TRICK of Loki's in the hand is a card of its own, whatever CardID a card of the hand's own deck has
                tuple(f.fid for f in g.fighters.values() if f.alive and not g.fx.can_move(f)),    # pinned by an effect
                tuple(f.move for f in g.own(g.turn)) if self.phase == "maneuver_place" else (),    # publicly changed move stats, e.g. Polymorphy.
                g.fx.boost_bonus(g.turn) if self.phase == "maneuver_place" and self.partial[0] is not None else None,
                g.maneuver_bonus(g.turn, public=not self._sampled),  # only public borrowed TRICKs before sampling
                g.actions_left if self.weights.lookahead or pack.passive(g, g.turn) or ai_elektra.is_hers(g, g.turn) else None,    # a pack's last action (and Elektra's) is spent on a blow, not on a walk (`_generate_moves`)
                g.fx.counter_value(g.turn, "life") if ai_elektra.is_hers(g, g.turn) else None,    # her gates read which life she is in (`ai_elektra.holds`)
                tuple(map(tuple, g.fx.tracks)), tuple(map(tuple, g.fx.foot)), tracks.attack_only(g), tuple(g.free_attacks),      # John Henry's tracks decide his walks, and a free action to attack allows nothing else (and Wyatt Earp's can be bound to a fighter)
                g.fx.may_attack(mover) if self.pending is None else None,    # Pact Of Freedom forbids the first attack action even with an unchanged hand and board.
                mary_reserved, elektra_ready, houdini_setup, returning, basket_defense, pack_pressing, self._forged_kites())      # `_boost_variants` leaves Forged out of the Maneuvers of a Pandora that R4 plays it: it reads the rival's hand size and the actions left

    def _kite_reads(self, p: int) -> tuple:
        """What `MedusaAI.survives_two_attacks` and `lethal_blows` read of the game besides the positions (`Model`: the rival's set less the CONTENTS of
        its discard, tucked and removed cards, its hand size, its VOYAGE cards, the attack bonuses of every fighter; `two_hit_threat`: her hit points
        and hand, the rival fighters): the cards by id, not by count (a pile of strong cards and one of weak ones price differently), and the effect
        state `_pure_loss_key` reads for the same reason. The caches below outlive decisions and games, so they key on all of it."""
        g = self.game
        mine, rival = g.players[p], g.players[1 - p]
        return (g.board.key, g.turn, g.hero(p).hp, tuple(sorted(c.card_id for c in mine.hand)), tuple(sorted((f.fid, f.hp, f.alive) for f in g.foes(p))),
                len(rival.hand), len(rival.deck), tuple(c.card_id for c in rival.gone), tuple(sorted(rival.known.seen)),
                g.form(1 - p), tuple(g.fx.ongoing_card_id(q) for q in (0, 1)), repr(g.fx.statuses), repr(g.fx.modifiers), repr(g.fx.counters))

    def _kite_fights(self, p: int) -> bool:
        """R4: can she survive two attacks (`MedusaAI.survives_two_attacks`)? Memoised by `_kite_reads` (not by where anyone stands: it does not read
        that), so one verdict serves every node that shares them (the pricing builds a MedusaAI and a Model)."""
        key = self._kite_reads(p)
        fights = _kite_cache.get(key)
        if fights is None:
            if len(_kite_cache) >= MOVES_CACHE_MAX:
                _kite_cache.clear()
            fights = _kite_cache[key] = MedusaAI(p).survives_two_attacks(self.game)
        return fights

    def _kite_lethal(self, p: int, signature: tuple) -> frozenset:
        """R4: the attacks on the rival hero that kill it with `LETHAL_GO` chance (`MedusaAI.lethal_blows`, the heuristic's notion), per signature
        and `_kite_reads`: only asked when she cannot fight and an attack is on the list."""
        key = (signature, self._kite_reads(p))
        blows = _kite_lethal_cache.get(key)
        if blows is None:
            if len(_kite_lethal_cache) >= MOVES_CACHE_MAX:
                _kite_lethal_cache.clear()
            blows = _kite_lethal_cache[key] = frozenset(MedusaAI(p).lethal_blows(self.game))
        return blows

    def _forged_kites(self) -> bool | None:
        """What `_boost_variants` reads of Pandora's R4 (the hands, the action left, the spaces): None unless it is the observer's own Pandora's turn with a Forged."""
        g, p = self.game, self.game.turn
        if p != self.observer or not ai_pandora_cards.is_hers(g, p):
            return None
        card = next((c for c in g.players[p].hand if c.title == ai_pandora_cards.FORGED), None)
        return None if card is None else ai_pandora_cards.forged_is_kiting(g, p, card)

    def _generate_moves(self) -> list:
        g = self.game
        if self.pending is not None:
            return self._defend_moves()
        p = g.turn
        hero = g.hero(p)
        if self.phase == "start":
            return self._start_moves(p)
        if self.phase == "anung_to":
            card = by_title(g.players[p].hand, self.partial[0])
            return [("anung_to", None)] + [("anung_to", d) for d in sorted(reach(g, hero, card.boost))]
        if self.phase == "attack_card":
            f = g.fighters[self.partial[0]]
            return [("attack_card", f.fid, t) for t in self._attack_titles(p, f, g.fighters[self.partial[1]])]
        if self.phase == "maneuver_place":
            return [("place", d, policy) for d, policy in self._placements(p, hero)]
        attacks = self._attack_moves(p)
        if tracks.attack_only(g):                   # the action left is a free action to attack: nothing else may spend it
            return attacks
        moves = attacks + self._scheme_moves(p)
        if attacks and g.actions_left <= 1 and (self._pack_presses(p) or self._elektra_presses(p)):
            return moves        # the pack whose hand can pay for it never spends its last action walking when it has a blow to land (Iván: super aggressive); with an action to spare it may close up first (`_placements`). Elektra the same (`ai_elektra.presses`)
        moves += [("maneuver", c.title if c else None) for c in self._boost_variants(p)]
        return moves

    def resolve_pending(self, def_card, resolve=None) -> None:
        """Resolve only the combat, before any automatic turn advancement.

        The search and its combat-only ledger must agree on what was public
        when a prediction was committed; the sampled hidden card is not it.
        """
        g = self.game
        self._eval = None
        resolve = resolve_combat if resolve is None else resolve
        att, tgt, atk_card = self.pending
        attacker, target = g.fighters[att], g.fighters[tgt]
        predictor = None
        if def_card is not None and def_card.title == "Elementary":
            from ..ai_sherlock import predict_attack_value
            known = (atk_card.value or 0) if self.defense_observation() is not None else None
            predictor = g.controllers[target.owner]
            predictor.elementary_prediction = predict_attack_value(g, target.owner, att, known)
        shot = None
        if atk_card.title == "Perfect Shot":
            shot = g.controllers[attacker.owner]
            n = self._perfect_shot_prediction
            shot.perfect_shot_prediction = FACE_DOWN if n is None else n
        self.pending = None
        self._public_attack = None
        self._perfect_shot_prediction = None
        try:
            resolve(g, attacker, target, atk_card, def_card)
        finally:
            if predictor is not None:
                predictor.elementary_prediction = None
            if shot is not None:
                shot.perfect_shot_prediction = None

    def apply(self, move) -> None:
        g = self.game
        kind = move[0]
        p = self.player_to_move()
        hand = g.players[p].hand
        self._eval = None
        if kind == "defend":
            self.resolve_pending(by_title(hand, move[1]) if move[1] is not None else None)
        elif kind == "attack":
            self.phase, self.partial = "attack_card", (move[1], move[2])
        elif kind == "attack_card":
            att, tgt = self.partial
            self.phase, self.partial = "action", ()
            g.use_action(attack=True, attack_on=tgt)
            attacker, target = g.fighters[att], g.fighters[tgt]
            card = by_title(hand, move[2])
            self.pending = (att, tgt, card)
            # Match Game._declare_attack: observe the reveal before the
            # attacked trigger (e.g. Uncanny Intuition spends its token).
            disclosed = plays_face_up(card, g, attacker, target) or attack_revealed(g, target)
            self._public_attack = card.title if disclosed else None
            g.fx.emit("attacked", attacker, target, card)
            if card.title == "Perfect Shot" and g.fx.interprets(attacker.owner):
                from ..ai_effects import predict_value
                # Both modeled fighters follow the live bot's choice to
                # announce. The estimate sees no hidden defense or draw.
                self._perfect_shot_prediction = predict_value(g, attacker.owner)
                self._public_attack = card.title
        elif kind == "maneuver":
            self.phase, self.partial = "maneuver_place", (move[1],)
        elif kind == "place":
            title, = self.partial
            _, d, policy = move
            self.phase, self.partial = "action", ()
            boost = by_title(hand, title) if title is not None else None
            plan = sidekick_plan(g, p, g.planned_maneuver_extra(p, boost), policy, hero_dest=d)
            g.maneuver(p, dict(((g.hero(p).fid, d),) + plan), boost)
        elif kind == "scheme":
            card = by_title(hand, move[1])
            if move[2] is not None:
                g.play_scheme(p, g.hero(p), card, target=g.fighters[move[2]])
            elif is_medusa_card(card):      # C5: the frenzy policy reaches choose_move through the controller
                self.variant = move[3]
                try:
                    g.play_scheme(p, g.hero(p), card)
                finally:
                    self.variant = None
            else:                           # D2: the chooser of the variant decides inside; the rival answers greedy
                mine = SyntheticChooser(policy=move[3] or "greedy")
                g.play_scheme(p, scheme_fighter(g, p, card), card, choosers={p: mine, 1 - p: SyntheticChooser(policy="greedy")})
                if move[3] == KITE:
                    g.kite_floor = ai_pandora_cards.kite_slack(g, p, g.hero(p).pos)
        elif kind == "ability":
            if move[1] is not None:
                g.use_ability(p, GAZE, g.fighters[move[1]])
            self.phase = "action"
        elif kind == "anung":
            self.phase, self.partial = "anung_to", (move[1],)
        elif kind == "anung_to":
            title, = self.partial
            self.phase, self.partial = "action", ()
            g.hellboy_anung_start(p, by_title(hand, title), move[1])
        else:
            raise ValueError(f"unknown move: {move!r}")
        self._advance()

    def defense_observation(self) -> str | tuple[str, int] | None:
        """Public attack title and announcement; never a face-down sample."""
        if self.pending is None:
            return None
        if self._perfect_shot_prediction is not None:
            return ("Perfect Shot", self._perfect_shot_prediction)
        return self._public_attack

    def observe(self, move, viewer: int):
        if move[0] == "attack_card" and self.game.fighters[move[1]].owner != viewer:
            return ("attack_card", move[1], None)
        return move

    def evaluate(self, player: int) -> float:
        g = self.game
        if g.winner is not None:
            return 1.0 if g.winner == player else 0.0
        if self._eval is None:      # the search asks for the leaf from both sides: computed once
            if self.lethal_reply():
                self._eval = float(g.turn == 0)
            elif self.weights.lethal_mix:
                self._eval = self._mixed_value()
            else:
                self._eval = squash(self.weights.slope * self._advantage(0))
        return self._eval if player == 0 else 1.0 - self._eval

    def lethal_reply(self):
        if self._sampled and self.weights.turn_plans:
            return known_lethal_reply(self)
        return None

    def _mixed_value(self) -> float:
        """Resolve lethal risks in turn order, then value material if both heroes survive."""
        g = self.game
        self._lethal = {}
        try:
            base = squash(self.weights.slope * self._advantage(0))      # `_exposure` leaves the lethal term out and records it in `_lethal`
            l0, l1 = self._lethal.get(0, 0.0), self._lethal.get(1, 0.0)
        finally:
            self._lethal = None
        if g.turn == 1:             # the rival moves first: its blows come before the bot's
            lose, win = l0, (1 - l0) * l1
        else:
            win, lose = l1, (1 - l1) * l0
        return win + (1 - win - lose) * base

    def _advantage(self, p: int, urgent: bool = False) -> float:
        return self._side_value(p, urgent) - self._side_value(1 - p, urgent)

    def _hero_options(self, hero: Fighter) -> frozenset[int]:
        """Where the hero can end up in the maneuver under way (with the chosen boost), staying included. A hero that
        places himself when he boosts (ESCAPE ARTIST) can end on any empty space."""
        g = self.game
        if self.partial and self.partial[0] is not None and g.fx.can_move(hero) and g.fx.hero_rule(hero.owner, "maneuver_boost_places_hero"):
            taken = {f.pos for f in g.fighters.values() if f.alive and f is not hero}
            return frozenset(s for s in g.board.spaces if s not in taken) | {hero.pos}
        return reach(g, hero, hero.move + self._extra()) | {hero.pos}

    def rollout_move(self, rng: random.Random):
        """Move that is legal for the engine; the hero's destination comes from the full reach (without the tree's pruning, which
        costs one evaluation per space and does not pay off in the rollout)."""
        if move := self.lethal_reply():
            return move
        g = self.game
        if self.phase == "maneuver_place":
            p = g.turn
            dests = sorted(self._hero_options(g.hero(p)))
            d = self._approach_dest(dests, rng) if rng.random() < ROLLOUT_APPROACH_PROB else rng.choice(dests)
            return ("place", d, rng.choice([x for x in self._policies(p) if x in ROLLOUT_POLICIES]))
        if self.pending is not None or self.phase != "action":
            return rng.choice(self.legal_moves())
        p = g.turn
        attacks = self._attack_moves(p)
        if attacks and (tracks.attack_only(g) or rng.random() < ROLLOUT_ATTACK_PROB):
            return rng.choice(attacks)
        boosts = self._boost_variants(p)
        boost = rng.choice(boosts[1:]) if len(boosts) > 1 and rng.random() < ROLLOUT_BOOST_PROB else None
        return ("maneuver", boost.title if boost else None)

    def can_be_face_down_attack(self, card: Card) -> bool:
        """Filter hypotheticals using only the attacker, target and public card rules."""
        g = self.game
        attacker, target = (g.fighters[fid] for fid in self.pending[:2])
        return (enraged.may_attack_with(g, attacker.owner, card)
                and card.usable_by(attacker.name)
                and g.attack_card_reaches(attacker, target, card)
                and not plays_face_up(card, g, attacker, target))

    def determinize(self, observer: int, rng: random.Random) -> None:
        g = self.game
        self._eval = None
        self._sampled = True
        g.rng = random.Random(rng.random())     # a shuffle inside a simulated effect never moves the live game's rng
        for p, st in enumerate(g.players):
            if p == observer:
                # The reveal-to-top effect told the holder explicitly. Ignore the
                # rival's *private* looks at this deck: only the opt-in stamp can
                # preserve a card, never its current hidden position.
                watcher=g.players[1-p].known
                marked=watcher.public_top_to_holder
                public = (next((c for c in st.deck if c.card_id==marked),None)
                          if watcher.top_of_deck and watcher.top_of_deck[0]==marked else None)
                if public is not None:
                    st.deck.remove(public)
                st.deck.sort(key=lambda c: c.card_id)   # never rely on the real order
                rng.shuffle(st.deck)
                if public is not None:
                    st.deck.insert(0,public)
                continue
            gone = g.public_outside_hidden(p)
            known = [c for c in self.knowledge.known_in_hand.get(p, ()) if c not in gone]
            if self.pending is not None and self.pending[2] is not None and g.fighters[self.pending[0]].owner == p \
                    and self.pending[2] not in known:
                known.append(self.pending[2])         # an attack played face up (Witness My Last Battle) is in the hand the defense answers
            top = [c for c in self.knowledge.top_of_deck.get(p, ()) if c not in gone and c not in known]
            away = [c for c in g.players[observer].hand if c in st.full_set] if tricks.in_game(g) else []     # a TRICK of this deck lies in the observer's hand: it is not in this one
            pool = sorted((c for c in st.full_set if c not in gone and c not in known and c not in top and c not in away),
                          key=lambda c: c.card_id)
            face_down = self.pending is not None and self.pending[2] is None and g.fighters[self.pending[0]].owner == p
            if face_down and not self.weights.hidden_attack:
                legal = list(filter(self.can_be_face_down_attack, known))
                if not legal:
                    legal = list(filter(self.can_be_face_down_attack, pool))
                # Recover from a table that disagrees with public piles without
                # moving a discarded card into a sampled hand if a pool exists.
                card = rng.choice(legal or pool or list(filter(self.can_be_face_down_attack, st.full_set))
                                  or list(st.full_set))
                if card not in known:
                    known.append(card)
                    if card in pool:
                        pool.remove(card)
                self.pending = (self.pending[0], self.pending[1], card)
            rng.shuffle(pool)
            k = max(0, len(st.hand) - len(known))
            maybe = [c for c in self.knowledge.possible_in_hand.get(p, ()) if c in pool]
            if maybe and k:
                # seen once but maybe gone face down: between lo and hi of them are in the hand, the rest back in the pool
                lo, hi = self.knowledge.possible_bounds.get(p, (0, len(maybe)))
                lo = min(lo, k, len(maybe))
                chosen = rng.sample(maybe, rng.randint(lo, min(max(hi, lo), k, len(maybe))))
                others = [c for c in pool if c not in maybe]
                st.hand = known + chosen + others[:k - len(chosen)]
                leftover = others[k - len(chosen):] + [c for c in maybe if c not in chosen]
                rng.shuffle(leftover)
                st.deck = top + leftover
                if face_down and self.weights.hidden_attack:
                    self._commit_attack(st, known, rng)
                continue
            st.hand = known + pool[:k]
            st.deck = top + pool[k:]
            if face_down and self.weights.hidden_attack:
                self._commit_attack(st, known, rng)

    def _commit_attack(self, st: PlayerState, known: list[Card], rng: random.Random) -> None:
        """The face-down attack of a rival whose hand was just dealt (the known cards and the sampled ones): one of the attack cards that
        hand holds, each card as likely as any other, so a hand with a known Fireball and four hidden cards plays it about one time in five and
        not every time. A hand that holds none (what is public does not explain the attack) is given one from the cards still unseen, in place of
        a sampled one; a pool without any, or a set that cannot attack, plays any card of the set."""
        legal = list(filter(self.can_be_face_down_attack, st.hand))
        if not legal:
            top = set(self.knowledge.top_of_deck.get(self.game.fighters[self.pending[0]].owner, ()))
            unknown_deck = [c for c in st.deck if c not in top]
            legal = (list(filter(self.can_be_face_down_attack, unknown_deck))
                     or unknown_deck or st.hand
                     or list(filter(self.can_be_face_down_attack, st.full_set)) or list(st.full_set))
            card = rng.choice(legal)
            if card not in st.hand:
                if card in st.deck:
                    st.deck.remove(card)
                swap = [c for c in st.hand if c not in known] or st.hand
                if swap:
                    out = rng.choice(swap)
                    st.hand.remove(out)
                    st.deck.append(out)
                st.hand.append(card)
        else:
            card = rng.choice(legal)
        self.pending = (self.pending[0], self.pending[1], card)

    def commit(self, card: Card) -> None:
        """In this determinization the face-down attack is `card` (the defense ledger fights every card the rival may have played,
        `defense.ledger`): if the hand dealt does not hold it, it takes the place of the card sampled as played, or of another one
        that is not known to be there. Only in a determinized world (its deal names the card played): any other still holds the rival's
        real hand, and fighting in it would be reading that hand."""
        assert self.pending[2] is not None, "the face-down attack was committed in a world that was not determinized (the rival's real hand)"
        attacker = self.game.fighters[self.pending[0]]
        st = self.game.players[attacker.owner]
        if card not in st.hand:
            if card in st.deck:
                st.deck.remove(card)
            known = self.knowledge.known_in_hand.get(attacker.owner, ())
            out = next((c for c in [self.pending[2], *st.hand] if c in st.hand and c not in known), None)
            if out is not None:
                st.hand.remove(out)
                st.deck.append(out)
            st.hand.append(card)
        self.pending = (self.pending[0], self.pending[1], card)

    # ---------- automatic steps ----------
    def _advance(self) -> None:
        g = self.game
        while g.winner is None:
            if self.pending is not None:
                if self.pending[2] is None or len(self._defend_moves()) > 1:
                    return
                self.apply(("defend", None))
                return
            p = g.turn
            if not g.own(p):            # every fighter of the mover is off the board (Elektra removed in her own turn): nothing to do, the turn is over
                g.end_turn()
                g.begin_turn()
                self.phase = "start"
                continue
            if self.phase == "start":
                hero = g.hero(p)
                if hero.name == "Medusa":
                    if self._ability_targets(p):
                        return
                    self.phase = "action"
                    continue
                if hero.name == "Hellboy" and "hellboy" not in g.fx.dsl_heroes:   # interpreted: begin_turn did it
                    if g.form(p) == ANUNG and g.players[p].hand:
                        return
                    g.hellboy_detective_draw(p)
                self.phase = "action"
                continue
            if self.phase == "maneuver_place":      # without pruning: here all that matters is whether there is a choice
                hero = g.hero(p)
                if len(self._hero_options(hero)) == 1 and len(self._policies(p)) == 1:
                    self.apply(("place", hero.pos, "stay"))
                return
            if self.phase in self.SUBPHASES:
                moves = self.legal_moves()
                if len(moves) == 1:         # sub-phase without a real choice: it resolves itself
                    self.apply(moves[0])
                return
            if not tracks.turn_goes_on(g):
                g.end_turn()
                g.begin_turn()
                self.phase = "start"
                continue
            return

    # ---------- generators ----------
    def _ability_targets(self, p: int) -> list[Fighter]:
        medusa = self.game.hero(p)
        return [f for f in self.game.foes(p) if self.game.board.share_zone(medusa.pos, f.pos)]

    def _start_moves(self, p: int) -> list:
        g = self.game
        hero = g.hero(p)
        if hero.name == "Medusa":
            return [("ability", f.fid) for f in self._ability_targets(p)] + [("ability", None)]
        return [("anung", t) for t in dict.fromkeys(c.title for c in g.players[p].hand)]

    def _defend_moves(self) -> list:
        g = self.game
        target = g.fighters[self.pending[1]]
        out, seen = [("defend", None)], set()
        for c in g.players[target.owner].hand:
            if (c.can_defend or g.fx.may_defend_with(target.owner, c)) and c.usable_by(target.name) and c.title not in seen:
                seen.add(c.title)
                out.append(("defend", c.title))
        return out

    def _attack_titles(self, p: int, f: Fighter, target: Fighter | None = None) -> list[str]:
        """The titles `f` may attack with; with `target`, only the cards that can reach it (an adjacent-only attack)."""
        return search_attack_titles(self.game,p,f,target,self.observer)

    def _attack_moves(self, p: int) -> list:
        g = self.game
        out = []
        for f in g.own(p):
            if not self._attack_titles(p, f):
                continue
            out += [("attack", f.fid, t.fid) for t in g.foes(p) if g.can_declare_attack(f, t) and self._attack_titles(p, f, t)
                    and (g.paid_actions > 0 or g.free_attack_for(t.fid) is not None)]
        return out

    def _scheme_moves(self, p: int) -> list:
        """Medusa's schemes with their planned target / policy (C5); any other interpreted hero's with the chooser
        variants of `scheme_variants`, capped at SCHEME_MOVES_KEEP (the safe lines are the ones dropped). A hero
        outside `fx.dsl_heroes` (a save that switched the interpreter off) plays no scheme in the search."""
        g = self.game
        hero = g.hero(p)
        slug = g.players[p].hero.slug
        interpreted = slug in g.fx.dsl_heroes
        out, seen = [], set()
        for c in g.players[p].hand:
            if not c.is_scheme or c.title in seen or scheme_fighter(g, p, c) is None:
                continue
            if p == self.observer and ai_elektra.holds(g, p, c):
                continue      # Elektra keeps her Mesmerize for the combo (ai_elektra)
            seen.add(c.title)
            if c.title == "A Momentary Glance":
                out += [("scheme", c.title, t.fid, None) for t in g.foes(p) if g.board.share_zone(hero.pos, t.pos)]
            elif c.title == "Winged Frenzy":
                out += [("scheme", c.title, None, v) for v in FRENZY_VARIANTS]
            elif interpreted and not is_medusa_card(c):
                out += [("scheme", c.title, None, v) for v in scheme_variants(slug, c.title)]
        if len(out) > SCHEME_MOVES_KEEP:
            out = sorted(out, key=lambda m: m[3] == "safe")[:SCHEME_MOVES_KEEP]
        return out

    def _pure_loss(self, p: int, card: Card, variant: str | None) -> bool:
        """`_judge_pure_loss`, memoized by what the verdict reads of the state: everything of the mover's and the
        public cards and pieces, and of the rival only the sizes of hand and deck (the determinization re-samples
        their ids and order at every iteration, and a scheme that only spends moves none of them)."""
        key = self._pure_loss_key(p, card, variant)
        verdict = _pure_loss_cache.get(key)
        shadow = PURE_LOSS_SHADOW
        if shadow["on"]:
            exact = self._judge_pure_loss(p, card, variant)
            shadow["verdicts"] += 1
            if verdict is not None:
                shadow["hits"] += 1
                if verdict != exact:
                    shadow["disagree"].append((card.title, variant, verdict, exact))
            else:
                _pure_loss_cache[key] = exact
            return exact
        if verdict is None:
            if len(_pure_loss_cache) >= MOVES_CACHE_MAX:
                _pure_loss_cache.clear()
            verdict = _pure_loss_cache[key] = self._judge_pure_loss(p, card, variant)
        return verdict

    def _pure_loss_key(self, p: int, card: Card, variant: str | None) -> tuple:
        g = self.game
        mine, rival = g.players[p], g.players[1 - p]
        ids = lambda cards: tuple(c.card_id for c in cards)
        return (tricks.zone_id(mine, card), variant, p, g.turn, g.actions_left, g.board.key, tuple(tricks.zone_id(mine, c) for c in mine.hand), tuple(sorted(ids(mine.deck))),
                ids(mine.discard), ids(rival.discard), len(rival.hand), len(rival.deck), tuple(g.drawn),
                tuple((fid, f.hp, f.pos, f.alive) for fid, f in sorted(g.fighters.items())),
                tuple(g.fx.ongoing_card_id(q) for q in (0, 1)), repr(g.fx.statuses), repr(g.fx.modifiers), repr(g.fx.counters))

    def _judge_pure_loss(self, p: int, card: Card, variant: str | None) -> bool:
        """The scheme, played here as `apply` would, only spends: its own card and action, and maybe more cards of the
        hand (No, Really, I'm a Doctor with nobody to heal puts one back on the deck). Nothing else moved: no piece, no
        health, no ONGOING or status, no rival card, no draw, no action handed back, no card gained. Such a line is not a
        move while the deck holds cards (with an empty deck it is the pass that does not exhaust), as in
        `MedusaAI.scheme_act`. The leaf evaluation cannot tell by itself: a card is 0.15 / hand limit of a hero's life
        and the random placements of the maneuvers it competes with are noisier than that."""
        g = self.game
        if not g.players[p].deck:
            return False
        # A played invention installs its persistent bonus even when its
        # immediate effect has no target (e.g. Smoke bomb with no used schemes).
        if g.fx.interprets(p) and invention_spec(g, p, card) is not None:
            return False
        after = g.clone()
        after.rng = random.Random(0)        # the clone shares the game's rng: a simulated shuffle must not move it
        after.drawn = list(g.drawn)         # `Game.clone` resets the draw counter the signatures compare
        played = next(c for c in after.players[p].hand if c == card)
        after.play_scheme(p, scheme_fighter(after, p, played), played,
                          choosers={p: SyntheticChooser(policy=variant or "greedy"), 1 - p: SyntheticChooser(policy="greedy")})
        if after.winner is not None or after.actions_left >= g.actions_left:
            return False
        kept = set(g.players[p].hand)
        if any(c not in kept for c in after.players[p].hand):
            return False
        # play_signature[0] is the own hand (it may shrink) and [1] the own deck (it may take those cards)
        return play_signature(g, p, card)[2:] == play_signature(after, p, card)[2:]

    def _boost_variants(self, p: int) -> list[Card | None]:
        """Without boost, the cheapest card with the maximum boost and the cheapest card in hand (if its boost is
        different): at most three reaches."""
        may = maneuver_may_spend if p == self.observer else can_be_boost     # Iván's bans are the bot's own; the modelled rival boosts as the rules allow
        every = self.game.players[p].hand
        usable = {c.card_id: can_use(self.game, p, c, public=not self._sampled) for c in every}
        defenders = [c for c in every if c.can_defend and usable[c.card_id]]
        last_defence = defenders[0] if len(defenders) == 1 and p == self.observer else None     # the bot's only defence card: the dearest of the hand
        worth = lambda c: (0.0 if not usable[c.card_id] else card_worth(c) + (LAST_DEFENCE_WORTH if c is last_defence else 0.0))    # a card nobody alive can use is the cheapest of all
        hand = [c for c in every if may(c) and not (p == self.observer and (held_for_plan(self.game, p, c, every) or ai_pandora_cards.forged_is_kiting(self.game, p, c)))]
        if not hand:
            return [None]
        cheapest = min(hand, key=lambda c: (worth(c), c.card_id))
        top = max(hand, key=lambda c: (c.boost, -worth(c), -c.card_id))
        out = [None, top]
        if cheapest.boost != top.boost:
            out.append(cheapest)
        g = self.game
        rich = max(hand, key=lambda c: (boost_effect_value(g, p, c) - 0.3 * worth(c), -c.card_id))    # the best BOOSTED WITH for its price
        if boost_effect_value(g, p, rich) > 0 and all(rich.title != c.title for c in out if c is not None):
            out.append(rich)
        return out

    def _extra(self) -> int:
        title, g = self.partial[0], self.game
        boost = by_title(g.players[g.turn].hand, title) if title is not None else None
        return g.planned_maneuver_extra(g.turn, boost, public=not self._sampled)

    def _approach_dest(self, dests: list[int], rng: random.Random) -> int:
        """Hero destination in the rollout: a space from which it strikes a rival; if there is none, the closest.
        Without this Hellboy never approached Medusa in 6 plays and being in her reach was not punished."""
        g = self.game
        p = g.turn
        foes = foe_positions(g, p)
        striking = [d for d in dests if d in self._striking_spots(p)]
        if striking:
            return rng.choice(striking)
        return min(dests, key=lambda d: (nearest(g.board, d, foes), d))

    def _striking_spots(self, p: int) -> frozenset[int]:
        g = self.game
        hero = g.hero(p)
        return frozenset().union(*(strike_spots(g.board, e.pos, hero.ranged, hero.reach) for e in g.foes(p)))

    def _policies(self, p: int) -> tuple[str, ...]:
        if not any(not f.hero for f in self.game.own(p)):
            return ("stay",)
        base = SIDEKICK_POLICIES + (BESIDE,) if beside_stake(self.game, p) else SIDEKICK_POLICIES
        return base + (PACK,) if pack.passive(self.game, p) else base

    def _placements(self, p: int, hero: Fighter) -> list[tuple[int, str]]:
        """(hero destination, sidekick policy) that enter the tree: the `PLACEMENT_KEEP` best by the
        static evaluation with all already moved and seen as an end of turn (the rival moves afterwards), the
        `PLACEMENT_STRIKE_KEEP` best ones from which the hero strikes, and staying still."""
        g = self.game
        options = sorted(self._hero_options(hero))
        policies = self._policies(p)
        if self._pack_presses(p) and self._attack_moves(p):
            # a pack with a blow to land walks only to join it: every Raptor to a space beside the rival, the hero where he strikes from
            options = [d for d in options if d in self._striking_spots(p)] or options
            policies = (PACK,)
        if len(options) * len(policies) <= PLACEMENT_KEEP:
            return [(d, policy) for d in options for policy in policies]
        extra = self._extra()
        side = [f for f in g.own(p) if not f.hero]
        origin = {f.fid: f.pos for f in g.own(p)}
        scored = []
        seen = set()        # policies that end in the same sidekick squares are one placement: the first one stands
        pressing = g.paid_actions >= 2 and self._elektra_presses(p)
        armed: set[tuple[int, str]] = set()

        def score(d: int, policy: str) -> None:
            plan = sidekick_plan(g, p, extra, policy, hero_dest=d)
            if (d, plan) in seen:
                return
            seen.add((d, plan))
            hero.pos = d
            for fid, dest in plan:
                g.fighters[fid].pos = dest
            scored.append((self._exposure(1 - p, True) - self._exposure(p, True), d, policy))
            if pressing and self._blow_without(p, self.partial[0]):
                armed.add((d, policy))
            for f in side:
                f.pos = origin[f.fid]

        spots = self._striking_spots(p)

        def pick() -> tuple[list, set]:
            ranked = sorted(scored, key=lambda x: (-x[0], x[1], x[2]))
            striking = [(d, policy) for _, d, policy in ranked if d in spots][:PLACEMENT_STRIKE_KEEP]
            return ranked, {(d, policy) for _, d, policy in ranked[:PLACEMENT_KEEP]} | set(striking) | {(origin[hero.fid], "stay")}

        plain = [x for x in policies if x != "guard"]
        for d in options:
            for policy in plain:
                score(d, policy)
        if "guard" in policies:     # the covering placements cost a path analysis each: only for hero squares that already made the cut
            for d in sorted({d for d, _ in pick()[1]}):
                score(d, "guard")
        hero.pos = origin[hero.fid]
        keep = pick()[1]
        if armed:       # Elektra with an action still to come walks to where a blow can be landed with it (`ai_elektra.presses`)
            keep = set([(d, policy) for _, d, policy in pick()[0] if (d, policy) in armed][:PLACEMENT_KEEP])
        if self.weights.lookahead and p == self.observer and g.actions_left >= 2 and not tracks.attack_only(g):
            keep |= set(self._lookahead(p, hero, options, origin, policies)[:LOOKAHEAD_KEEP])
            hero.pos = origin[hero.fid]
        return sorted(keep)

    def _lookahead(self, p: int, hero: Fighter, options: list[int], origin: dict[str, int], policies: tuple[str, ...]) -> list[tuple[int, str]]:
        """Keep first steps that lead to safe end positions after a second maneuver.
        Price that second boost and deduplicate destinations with identical sidekick positions."""
        g, w = self.game, self.weights
        hand = g.players[p].hand
        spent = by_title(hand, self.partial[0]) if self.partial and self.partial[0] is not None else None
        if spent is not None:
            spent_index = hand.index(spent)
            hand.pop(spent_index)
        try:
            boosts = self._boost_variants(p)[:2]
        finally:
            if spent is not None:
                hand.insert(spent_index, spent)
        card = w.card_hp / (2.0 * REFERENCE_HP) if w.card_hp else w.hand / max(1, g.hand_cap(p))
        side = [f for f in g.own(p) if not f.hero]
        ends: dict[tuple, float] = {}
        ranked = []
        for d in options:
            hero.pos = d
            best = float("-inf")
            for b in boosts:
                extra2 = g.planned_maneuver_extra(p, b)
                for d2 in sorted(reach(g, hero, hero.move + extra2) | {d}):
                    for pol in policies:
                        plan = sidekick_plan(g, p, extra2, pol, hero_dest=d2)
                        key = (d2, plan)
                        val = ends.get(key)
                        if val is None:
                            hero.pos = d2
                            for fid, dest in plan:
                                g.fighters[fid].pos = dest
                            val = ends[key] = self._exposure(1 - p, True) - self._exposure(p, True)
                            hero.pos = d
                            for f in side:
                                f.pos = origin[f.fid]
                        val -= card if b is not None else 0.0
                        best = max(best, val)
            ranked.append((best, d))
        hero.pos = origin[hero.fid]
        ranked.sort(key=lambda x: (-x[0], x[1]))
        return [(d, "stay") for _, d in ranked]

    # ---------- evaluation ----------
    def _side_value(self, p: int, urgent: bool = False) -> float:
        if self.weights.normalize:
            return self._side_value_normalized(p, urgent)
        g, w = self.game, self.weights
        hero = g.hero(p)
        everyone = g.own(p, alive_only=False)
        side = [f for f in everyone if not f.hero]
        if w.team_life and g.players[p].hero.team:
            # a team is one life: with each follower counted as a sidekick on top of a whole hero, three Raptors were worth three heroes
            # against the rival's one, the leaf sat on the flat end of `squash` and no move (a card kept, a blow taken) changed it
            life = sqrt(sum(f.hp for f in everyone if f.alive) / sum(f.max_hp for f in everyone))
            side_hp = 0.0
        else:
            # square root: the first HP are worth more than the last; staying alive at 3 HP is not almost the same as dying
            life = self._hero_life(hero)
            side_hp = sum(f.hp for f in side if f.alive or f.off_board) / hero.max_hp      # in hero HP: a Harpy is worth less than Lobster
        alive = sum(1 for f in side if f.alive or f.off_board) / len(side) if side else 0.0
        cap = g.hand_cap(p)                                  # a 3-card hero (Michelangelo) is full at 3, not at 7
        held = len(g.players[p].hand)
        hand = min(held, cap) / cap
        reserve = min(held, HAND_RESERVE, cap) / min(HAND_RESERVE, cap)
        deck = min(len(g.players[p].deck), 10) / 10
        next_to = 0.0
        if alive and hero.pos is not None and beside_stake(g, p):
            next_to = sum(1 for f in side if f.alive and f.pos in g.board.adj[hero.pos]) / len(side)
        hand += ai_mary.kept_cards_bonus(g, p) / cap       # Bloody Mary: a hand of exactly 3 cards is a third action next turn, worth cards of hand
        return (life + w.sidekicks * side_hp + w.beside * next_to + w.alive * alive + w.hand * hand + w.hand_reserve * reserve + w.pack * self._pack_ready(p)
                + w.deck * deck + w.ongoing * ongoing.worth(g, p) / hero.max_hp + self._vengeance(p) - self._exposure(p, urgent))

    def _hero_life(self, hero: Fighter, owed: float = 0) -> float:
        """The hero's life term. A hero taken off the board and not defeated (Elektra's first life) comes back next turn with the flipped dial and
        all her fighters: worth a fresh hero a turn behind, not a dead one. While she is still in her first life the second one stands behind it:
        one pool of her hit points and the nine she returns with, in the unit of the resurrected hero (nine of nine is 1.0). So every point she
        loses counts, and her first life at 1 reads above the away value and above the hero she comes back as: removing her is never a loss
        for the one who does it."""
        if hero.off_board:
            return OFF_BOARD_LIFE
        left = max(hero.hp - owed, 0)
        return first_life(left) if self._first_life(hero) else sqrt(left / hero.max_hp)

    def _first_life(self, hero: Fighter) -> bool:
        """Elektra's hero on the board with her second life still to come: her defeat removes her (`off_board.intercept_defeat`), it ends nothing."""
        g = self.game
        return hero.hero and hero.alive and off_board.is_elektra(g, hero.owner) and off_board.life(g, hero.owner) == off_board.FIRST_LIFE

    def _side_value_normalized(self, p: int, urgent: bool) -> float:
        return sum(self._side_terms(p, urgent).values())

    def _usable_hand(self, p: int, cap: int) -> float:
        """Estimate the uses of the cards within the hand limit, in units of one ordinary card."""
        g = self.game
        st = g.players[p]
        if p != self.observer and not self._sampled:
            # At the root, only the size of the opposing hand is public.
            return min(len(st.hand), cap)
        fighters = [f for f in g.own(p) if f.pos is not None]
        targets = [f for f in g.foes(p) if f.pos is not None]
        protected = {f.name for f in self._life_pool(p)}
        defenses = sorted((c for c in st.hand if c.can_defend and any(c.usable_by(name) for name in protected)),
                          key=lambda c: c.value or 0, reverse=True)[:2]
        approach: dict[str, frozenset[int]] = {}
        values = []
        for card in st.hand:
            users = [f for f in fighters if card.usable_by(f.name)]
            if not users:
                value = 0.75 if can_use(g, p, card) else 0.4 if can_be_boost(card) else 0.0
            elif card in defenses:
                value = 1.25
            elif enraged.may_attack_with(g, p, card):
                value = 0.85 if card.can_defend else 0.6
                for fighter in users:
                    if any(g.attack_card_reaches(fighter, target, card) for target in targets):
                        value = 1.0
                        break
                    if not st.deck or not targets:
                        continue
                    if fighter.fid not in approach:
                        approach[fighter.fid] = reach(g, fighter, fighter.move + free_steps(g, fighter))
                    adjacent = adjacent_only(card)
                    if any(approach[fighter.fid] & (strike_spots(g.board, target.pos, fighter.ranged, fighter.reach)
                                                   if not adjacent else g.board.adj[target.pos]) for target in targets):
                        value = max(value, 0.9)
            else:
                value = 1.0
            values.append(value)
        return sum(sorted(values, reverse=True)[:cap])

    def _side_terms(self, p: int, urgent: bool) -> dict[str, float]:
        """What `_side_value` measures, with every side at 1.0 for its own full strength, so that the position is judged by what each
        side has lost and not by how many pieces it began with (a hero with a sidekick opened 0.5 ahead of one without, and a bot facing
        the Raptors saw three lives of Blue): the hit points of the hero (square root: the first ones are worth more) and of all the
        sidekicks together, each as a share of what it started with and weighed by its share of the side's hit points; a team is one
        life, every fighter's hit points over the total. A card in hand is `card_hp` hit points of the side's life (up to the hand limit),
        a card of the deck `deck_hp` (no ceiling), and the exhaustion the deck owes over the length of the game is charged (`_exhaustion`)."""
        g, w = self.game, self.weights
        hero = g.hero(p)
        everyone = g.own(p, alive_only=False)
        side = [f for f in everyone if not f.hero]
        # the draw the next turn will cost: with fewer cards in the deck than that, every fighter pays EXHAUST_DAMAGE for each one it is short of
        # (a maneuver is the only way to move), so a hero left at that many hit points or fewer is, for the next turn, a hero that cannot move
        owed = EXHAUST_DAMAGE * max(0, w.next_draw - len(g.players[p].deck)) if w.next_draw else 0
        if w.team_life and g.players[p].hero.team:
            life_hp = sum(f.max_hp for f in everyone)
            life = sqrt(sum(max(f.hp - owed, 0) for f in everyone if f.alive) / life_hp)
        else:
            life = self._hero_life(hero, owed)
            if side:
                side_max = sum(f.max_hp for f in side)
                share = side_max / (side_max + hero.max_hp)
                life = (1 - share) * life + share * sum(max(f.hp - owed, 0) for f in side if f.alive or f.off_board) / side_max
        alive = sum(1 for f in side if f.alive or f.off_board) / len(side) if side else 1.0
        cap = g.hand_cap(p)
        held = len(g.players[p].hand)
        hp_life = 1.0 / (2.0 * REFERENCE_HP)             # a hit point in lives at full health (the slope of the square root there), on one scale for every side: a card is worth the same to a team and to a hero
        hand_cards = min(held, cap)
        if w.hand_quality:
            hand_cards += w.hand_quality * (self._usable_hand(p, cap) - hand_cards)
        hand = w.card_hp * hand_cards * hp_life if w.card_hp else w.hand * hand_cards / cap
        action_cards = ai_mary.kept_cards_bonus(g, p)      # Bloody Mary: a hand of exactly 3 cards is a third action next turn, worth this many cards of hand
        tempo = (w.card_hp * action_cards * hp_life) if w.card_hp else w.hand * action_cards / cap
        reserve = min(held, HAND_RESERVE, cap) / min(HAND_RESERVE, cap)
        deck = (w.deck_hp * len(g.players[p].deck) * hp_life) if w.deck_hp else w.deck * min(len(g.players[p].deck), 10) / 10
        next_to = 0.0
        if side and hero.pos is not None and beside_stake(g, p):
            next_to = sum(1 for f in side if f.alive and f.pos in g.board.adj[hero.pos]) / len(side)
        return {"life": life, "beside": w.beside * next_to, "alive": w.alive * alive, "hand": hand, "tempo": tempo, "hand_reserve": w.hand_reserve * reserve,
                "pack": w.pack * max(0, self._pack_ready(p)), "vengeance": self._vengeance(p), "deck": deck, "ongoing": w.ongoing * ongoing.worth(g, p) / hero.max_hp,
                "exposure": -self._exposure(p, urgent), "exhaustion": -self._exhaustion(p) * hp_life}

    def _vengeance(self, p: int) -> float:
        """Achilles with Patroclus down: +2 to every attack and a card per combat won, `ai_achilles.LEAF_HP` hit points in this evaluation's unit
        (the discard is already in the simulated hand)."""
        return ai_achilles.leaf_term(self.game, p, bool(self.weights.normalize))

    def _exhaustion(self, p: int) -> float:
        """Hit points that `p`'s deck will cost it through exhaustion over the rest of the game, in the units of `exhaustion_owed`: the draws it
        is short of, over the turns the game can still last (`GAME_TURNS` of each player's own, less those played), at its own rate of draws a turn (one, plus what its start-of-turn triggers
        discard from the bottom of the deck: Wildfire), each costing `EXHAUST_DAMAGE` to every fighter it still has. The bill grows smoothly as
        the deck runs down (`exhaustion_owed`), so the last cards of a deck are worth more than the first ones. The length is the turns of
        `GAME_TURNS` the game has left, never fewer than `MIN_HORIZON` (a game can always go on a few turns more), and not a function of the hit
        points or the hands: the first version took the turns until a hero falls, and every blow on a deck that burns shortened the race and
        cancelled what it took from her life, while a hand emptied by attacking read as a shorter game."""
        w = self.weights
        if not w.race:
            return 0.0
        g = self.game
        length = max(MIN_HORIZON, GAME_TURNS - g.turn_no // 2)
        st = g.players[p]
        rate = DRAWS_PER_TURN + sum(1 for t in st.hero.triggers if t.get("when") == "start_of_turn" and "discard_bottom" in str(t.get("effect")))
        owed = exhaustion_owed(max(0.0, length * rate - len(st.deck)))
        share = 1.0 if p == self.observer else w.race_rival
        return share * w.race * EXHAUST_DAMAGE * len(g.own(p)) * owed if owed else 0.0

    def _elektra_presses(self, p: int) -> bool:
        """The bot's Elektra lands the blow she has (`ai_elektra.presses`). As a rival she is modelled as any other hero."""
        return p == self.observer and ai_elektra.presses(self.game, p)

    def _blow_without(self, p: int, spent: str | None) -> bool:
        """Whether a fighter of `p` can attack from where they all stand, with a card left once one `spent` (the boost of the walk) is gone."""
        g = self.game
        hand = g.players[p].hand
        last_copy = spent is not None and sum(1 for c in hand if c.title == spent) == 1
        return any(g.can_declare_attack(f, t) and any(title != spent or not last_copy for title in self._attack_titles(p, f, t))
                   for f in g.own(p) for t in g.foes(p))

    def _pack_presses(self, p: int) -> bool:
        """Whether a hero with the pack bonus forces the blow on its last action and binds the walk to the rival's side (Iván: super
        aggressive), as its `PackPlan` says. A bot of another hero facing the Raptors models the pack as it was, always pressing: its hand
        is a sample, and that bot's play against the Raptors was not measured with any other model."""
        g = self.game
        if not pack.passive(g, p):
            return False
        if p != self.observer:
            return True
        plan = pack_plan(g, p)
        if plan.mode == "press":
            return True
        if plan.mode == "pulse":       # `span` turns forward, `span` back: a pack that does not draw spends cards only while it presses
            return (g.turn_no // 2 // plan.span) % 2 == 0
        hand = g.players[p].hand
        if len(hand) <= plan.reserve:
            return False
        defenses = sum(1 for c in hand if c.can_defend)
        return defenses > 1 or (defenses == 1 and any(c.can_attack and not c.can_defend for c in hand))

    def _pack_ready(self, p: int) -> int:
        """Fighters beyond the first of `p` standing beside the same rival, for a hero whose attacks grow with them (`pack.passive`): the pack
        bonus every blow on that rival is worth next turn. 0 for any other hero."""
        g = self.game
        if not pack.passive(g, p):
            return 0
        mine = [f.pos for f in g.own(p) if f.pos is not None]
        return max((sum(1 for pos in mine if pos in g.board.adj[e.pos]) - 1 for e in g.foes(p) if e.pos is not None), default=0) if len(mine) > 1 else 0

    def _exposure(self, p: int, urgent: bool) -> float:
        """What the threat on `p`'s hero subtracts from their side (weighted `threat`)."""
        w = self.weights
        expected, lethal = self.threat(p, urgent)
        hero = self.game.hero(p)
        if self._first_life(hero):
            return self._first_life_exposure(hero, expected, lethal)
        if w.lethal_mix and not urgent and getattr(self, "_lethal", None) is not None:
            self._lethal[p] = min(1.0, w.lethal_mix * lethal)      # `_mixed_value` turns it into the chance the game ends
            lethal = 0.0
        return w.threat * expected + w.lethal * lethal + (w.fighter_threat * self._fighters_exposure(p, urgent) if w.fighter_threat else 0.0)

    def _first_life_exposure(self, hero: Fighter, expected: float, lethal: float) -> float:
        """The threat on Elektra in her first life. The blow that takes her out removes her, it does not kill her: the expected damage costs
        what `_hero_life` says those hit points are worth, and the removal on top costs the turn she is away (the step from a fresh hero down to
        `OFF_BOARD_LIFE`), never the game, so nothing is recorded for `_mixed_value`. Her threatened first life therefore never reads below
        being away, at any health. With `normalize` it is scaled like her life is, by her share of the side's hit points. The Hand are left
        out: every one of them is back at the Resurrect, also those defeated before it."""
        w = self.weights
        loss = first_life(hero.hp) - first_life(hero.hp * (1.0 - min(1.0, expected)))
        share = 1.0
        if w.normalize:
            side_max = sum(f.max_hp for f in self.game.own(hero.owner, alive_only=False) if not f.hero)
            share = hero.max_hp / (side_max + hero.max_hp)
        return share * (w.threat * loss + w.lethal * lethal * (1.0 - OFF_BOARD_LIFE))

    def _fighters_exposure(self, victim: int, urgent: bool) -> float:
        """The loss, in lives, of the sidekick the rival's next turn hurts most: the hit points it would lose (up to the ones it has) and the
        chance of it falling, each as `_side_value` counts them. A sidekick left next to the rival with a few hit points shows here; with the
        weight `fighter_threat` it is added to the threat on the hero. A team's fighters are all in `threat` already."""
        g, w = self.game, self.weights
        hero = g.hero(victim)
        if not hero.alive or (w.team_life and g.players[victim].hero.team):
            return 0.0
        side = [f for f in g.own(victim, alive_only=False) if not f.hero]
        if not side:
            return 0.0
        per_hp = 1.0 / (sum(f.max_hp for f in side) + hero.max_hp) if w.normalize else w.sidekicks / hero.max_hp
        per_fall = w.alive / len(side)
        worst = 0.0
        for f in side:
            blows = self._blows_on(victim, f) if f.alive else None
            if blows is not None:
                expected, kill = blows
                worst = max(worst, per_hp * min(expected, f.hp) + per_fall * kill)
        fear = w.caution if victim == self.observer else 1.0
        return fear * worst * (w.victim_moves_first if g.turn == victim and not urgent else 1.0)

    def threat(self, victim: int, urgent: bool = False) -> tuple[float, float]:
        """Threat on `victim`'s hero in the rival's next turn: (expected damage as a fraction of its current
        HP, probability of being killed). Each rival counts if it reaches a striking space with its movement
        (without passing through `victim`'s fighters: sidekicks in the way are a shield), discounted if it needs a
        boost: the biggest one the attacker's side still has to play (`boost_reach`, public), none once its cards are
        gone. The cost of an attack is the average value of the attacker's whole deck against the best defense in
        hand, plus the defense card it spends; with the weight `reserve`, each later blow meets the next defense of the hand
        (none left: it lands whole). Actions limit: whoever is already in range can hit twice;
        whoever has to maneuver, once. If the threatened one moves first, the threat is discounted, except with `urgent`
        (the position is seen as an end of turn: used by the placement pruning). For a team that is one life (`_life_pool`)
        the blows are measured on each of its fighters, the worst counts, over the hit points of all of them, and none of
        them kills while another stands."""
        g, w = self.game, self.weights
        hero = g.hero(victim)
        if hero.off_board:
            return 0.0, 0.0              # nothing can be hit while she is away
        if not hero.alive:
            return 0.0, 1.0
        pool = self._life_pool(victim)
        blows = [b for b in (self._blows_on(victim, f) for f in pool) if b is not None]
        gaze_hp, gaze_kill = self._zone_exposure(victim, hero)
        urgency = w.victim_moves_first if g.turn == victim and not urgent else 1.0
        if not blows:
            return gaze_hp * urgency, gaze_kill * urgency
        expected = max(e for e, _ in blows)
        lethal = max(k for _, k in blows) if len(pool) == 1 else 0.0       # a team is beaten only with its last fighter
        # over the current HP, not the maximum: the same expected hit weighs more the less life is left
        fear = w.caution if victim == self.observer and not (w.team_life and g.players[victim].hero.team) else 1.0       # only of the blows in reach: the zone hazard keeps its weight; a team keeps the fear its own profile was measured with
        return (min(1.0, fear * expected / sum(f.hp for f in pool) + gaze_hp) * urgency,
                1 - (1 - lethal * urgency) * (1 - gaze_kill * urgency))

    def _life_pool(self, p: int) -> list[Fighter]:
        """The living fighters whose hit points are `p`'s life: the hero, or with the weight `team_life` every fighter of a team (the
        Raptors lose with the last of the three, so the three are one life and the rival's blows fall on whichever of them it reaches)."""
        g = self.game
        return g.own(p) if self.weights.team_life and g.players[p].hero.team else [g.hero(p)]

    def _blows_on(self, victim: int, hero: Fighter) -> tuple[float, float] | None:
        """(expected damage in hit points, probability of being killed) for `hero`, a fighter of `victim`'s life pool, in the
        rival's next turn; None when no rival reaches it."""
        g, w = self.game, self.weights
        reduction = g.fx.combat_damage_reduction(hero)       # public rule, only for the fighter it protects
        attacker = 1 - victim
        hand = g.players[victim].hand
        shield_bonus = sum(n for n, _ in g.players[victim].hero.defense_bonuses(g.form(victim))) if hero.hero else 0     # Moon Knight as Mr. Knight: +1 to each defense
        defenses = sorted((c.value + shield_bonus for c in hand if c.can_defend and c.usable_by(hero.name)), reverse=True)
        actions = g.actions_left if g.turn == attacker else 2
        strikes, walk_strikes = actions, actions - 1    # blows from where the rival stands, and after a Maneuver to get in range
        answers = [defenses[0] if defenses else 0] * strikes       # the defense each of those blows meets
        held = len(g.players[attacker].hand)
        if w.reserve:
            # a card per blow on both sides: the attacker's are the ones it holds (the count is public) plus one drawn per Maneuver
            strikes = max(min(actions - walks, held + walks) for walks in range(actions + 1))
            walk_strikes = min(walk_strikes, held + 1)
            answers = (defenses + [0] * strikes)[:strikes]
        shield = frozenset(g.occupied(victim))
        mates = g.occupied(attacker)
        boost = None                                    # the attacker's boost reach: read only when someone needs it
        chained = bool(w.piles) and "voyage" in g.players[attacker].hero.counters      # each VOYAGE blow lands in the pile: the next one is worth one more
        in_range: list[list[tuple[float, float]]] = []      # per blow, (cost, p. of killing) of whoever is already in range
        after_move: list[list[tuple[float, float]]] = []    # same for whoever arrives by maneuvering (factor already applied)
        for e in g.foes(victim):
            values = (unseen_values(g.players[attacker], e.name, bool(w.piles), active_id=g.fx.ongoing_card_id(attacker))
                      if w.unseen else attack_values(g.players[attacker], e.name, bool(w.piles)))
            if w.unseen == UNSEEN_MEAN:
                values = tuple(v for v in values if v != NO_ATTACK)
            if not values or values[0] == NO_ATTACK:
                continue
            spots = strike_spots(g.board, hero.pos, e.ranged, e.reach)
            own = frozenset(mates - {e.pos})
            steps = e.move + free_steps(g, e)
            if e.pos in spots:
                factor, bucket = 1.0, in_range
            elif reach_from(g.board, e.pos, steps, own, shield) & spots:
                factor, bucket = 1.0, after_move
            else:
                if boost is None:
                    boost = boost_reach(g, attacker)
                if not boost or not reach_from(g.board, e.pos, steps + boost, own, shield) & spots:
                    continue
                factor, bucket = w.boost_reach, after_move
            bonus = g.attack_bonus(e, hero if e.pos in spots else None)
            blows: list[tuple[float, float]] = []
            cards = max(held, 1) if bucket is in_range else held + 1       # a blow after a Maneuver is dealt from a hand with the card it drew
            for rank, answer in enumerate(answers):
                if blows and answer == answers[0] and w.unseen != UNSEEN_BEST:
                    blows.append(blows[0])
                    continue
                delta = bonus + (rank if chained else 0) - answer
                net, kill = (best_attack_stats(values, cards, rank, delta - reduction, hero.hp)
                             if w.unseen == UNSEEN_BEST else attack_stats(values, delta - reduction, hero.hp))
                # HP may be protected without making a spent defense free.
                # Preserve the old material criterion if reduction absorbed
                # every positive remainder from the played defense.
                spend = net or w.unseen != UNSEEN_BEST or (
                    reduction and rank < min(cards, len(values)) and values[rank] != NO_ATTACK
                    and values[rank] + delta > 0)
                cost = net + (w.defend_card_hp if answer and spend else 0.0)
                if blows:           # `reserve` below 1: part of the way from the best defense to this one
                    first_cost, first_kill = blows[0]
                    cost, kill = first_cost + w.reserve * (cost - first_cost), first_kill + w.reserve * (kill - first_kill)
                blows.append((cost, kill))
            bucket.append([(factor * cost, factor * kill) for cost, kill in blows])
        if not in_range and not after_move:
            return None
        everyone = in_range + after_move
        now_cost = [max((blows[i][0] for blows in in_range), default=0.0) for i in range(strikes)]
        now_kill = [max((blows[i][1] for blows in in_range), default=0.0) for i in range(strikes)]
        any_cost = [max(blows[i][0] for blows in everyone) for i in range(walk_strikes)]
        any_kill = max(blows[0][1] for blows in everyone) if walk_strikes >= 1 else 0.0
        # two attacks in a row from where it is, or a maneuver and the best attack of all
        return max(fsum(now_cost), fsum(any_cost)), max(1 - prod(1 - k for k in now_kill), any_kill)

    def _zone_exposure(self, victim: int, hero: Fighter) -> tuple[float, float]:
        """(expected damage as a fraction of HP, probability of dying) from the rival hero's start-of-turn damage to a fighter in
        its zone (Medusa's gaze, from the effects data), for the fighters of `victim` that stand in that zone: the hero alone, or
        every fighter of a team (the Raptors: many fighters of few hit points, each one standing there is a target the rival
        picks from, so each is weighed on its own (as its share of the team's life with the weight `team_life`) and they add up; the
        game is lost only when the last one falls). The hit points (never the chance of dying) weigh less the better the fighter's defenses in hand cover the
        rival hero's average attack (`zone_cover_factor`, as in the heuristic's `zone_hazard_cost`)."""
        g = self.game
        rival = g.hero(1 - victim)
        exposed = zone_exposed(g, victim, rival)
        if not exposed:
            return 0.0, 0.0
        dmg = zone_damage(g, 1 - victim)
        if not dmg:
            return 0.0, 0.0
        values = attack_values(g.players[1 - victim], rival.name, bool(self.weights.piles))
        blow = sum(values) / len(values) if values else 0.0
        hand = g.players[victim].hand
        team = g.players[victim].hero.team
        pool = self._life_pool(victim)
        life = sum(f.hp for f in pool)
        expected = sum(min(1.0, dmg / f.hp) * (f.hp / life if len(pool) > 1 else 1.0)
                       * zone_cover_factor([c.value for c in hand if c.can_defend and c.usable_by(f.name)], blow)
                       for f in exposed)
        last = len(g.own(victim)) == 1
        dies = any(dmg >= f.hp for f in exposed) and (last or not team)
        return (expected if team else min(1.0, expected)), 1.0 if dies else 0.0
