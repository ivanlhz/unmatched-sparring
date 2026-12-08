"""EffectAI: how the bot answers the decisions an effect asks (`ChoiceRequest`, docs/effects-dsl.md §11).

Each kind has its own rule, all built on the evaluation the heuristic bot already uses (`ai_medusa`):
  fighter    scored for what the op does to it (`extra["op"]`/`extra["amount"]`, set by `pick_fighters`): damage
             to the enemy that pays most (kills first), or to the own piece that loses least; heals to the own piece
             that needs it most; a move/place/swap to the piece whose relocation gains most `position_value`.
             An op the rule does not know is left to the controller's default path.
  space      an own piece's move is `MedusaAI.choose_move` (the planned destination of a scheme, else the kiting /
             harpy rules) and a dead own piece's placement `choose_placement`, exactly as the legacy engine asked;
             the rest through `position_value` / `harpy_score`; a rival piece goes where it hurts the bot least.
  cards      own hand: give up the lowest `keep_value`; own piles and the rival's public piles: take the best.
             Never looks at the rival hand: only what `KnownHand` has seen.
  effect     simulate every option on a determinized clone and keep the best evaluation. A Perfect Shot
             prediction (`op: predict`) is `predict_value`: the most common printed value among the rival's
             defense cards the bot has legitimately seen, else among the rival's whole deck minus its public
             discard pile.
  optional   same, yes against no; a price paid in cards is judged by `worth_paying` on the combat context the
             interpreter sends (`cost_cards`, `at_stake`, `hp`), the one policy every bot shares.
  order      best first for the bot's own cards, worst first for the rival's.
  amount     the largest useful one.

NO-CHEATING: the bot never reads the human's hidden hand. Every clone used to evaluate is built blind
(`blind_clone`): the rival hand and deck are never copied, they are re-drawn from what the bot legitimately knows
(`KnownHand`, public piles) before anything is simulated; the bot's own deck order is shuffled too.

Deterministic (the clone's rng is seeded from the request) and cheap: at most one clone per option, no search."""
from __future__ import annotations

import copy
import random
from functools import lru_cache
from itertools import combinations

from . import ai_achilles, ai_blackbeard, ai_elektra, ai_little_red, ai_mary, ai_moonknight, ai_pandora, ai_pandora_cards, ai_robin, ai_sherlock, ai_tesla, ai_washington, ai_wukong, ai_wyatt, ai_yennenga, enraged, tricks
from .ai_medusa import (ACTION_VALUE, DECK_SCARCITY, HARPY_VALUE, KILL_SIDEKICK, LETHAL, SURVIVAL_P, W_HERO, W_MEDUSA_HP,
                        W_SIDEKICK, MedusaAI, Model, can_use, defence_keeper, discard_cut, effect_reliance, hand_room, hera_keep, keep_value, kept_hand_value, kill_value, play_signature)
from .controller import Controller
from .effects import ongoing
from .effects.choose import ChoiceRequest, ControllerChooser, SyntheticChooser, default_answer, worth_paying
from .effects.model import EffectError, load_effects, walk_ops
from .effects.modifiers import card_effects
from .effects.ops_core import _passed_through
from .effects.ops_combat import PREDICT_OP
from .effects.run import Ctx, EffectRun
from .search.adapter import card_worth
from .state import Game, PlayerState, RuleError

GIVE_UP_PURPOSES = ("discard", "return", "reveal")      # cards the chooser parts with: the least useful go
DUST_MARGIN = 0.3        # Blinding dust: the net gain (the blow against the card's keep value) a discard must beat


def predict_value(game: Game, me: int) -> int:
    """Perfect Shot: the printed value the rival's defense most likely has. Only legitimate information: the rival's
    cards a look showed (`KnownHand`) if any can defend, else the composition of their deck (public) minus their
    discard pile (public). Ties go to the higher value. The rival's hand and deck are never read."""
    rival = game.players[1 - me]
    seen = [c for c in game.players[me].known.cards(rival) if c.can_defend]
    pool = seen or [c for c in rival.full_set if c.can_defend and c not in rival.gone]
    if not pool:
        return 0
    counts: dict[int, int] = {}
    for c in pool:
        counts[c.value or 0] = counts.get(c.value or 0, 0) + 1
    return max(counts, key=lambda v: (counts[v], v))
SIM_WIN = 200.0                                         # a finished game dominates any material
PAY_MARGIN = 0.1                                        # an optional price is paid only when it clearly returns more
CARD_FLAT = 1.2                                         # an unseen rival card, in the units of keep_value
DEFAULT_BLOW = 1                                        # damage or heal assumed when a pick does not say how much
DEFAULT_REACH = 2                                       # steps a place/swap candidate is assumed to relocate by
HP_OPS = ("damage", "heal", "set_hp", "defeat")
RIDER_PRICE = 2.0                                       # hit points a defeated sidekick given up for an effect is worth (Eredin's Red Riders)
RIDER_KEEP = 2                                          # a Red Rider is given up for a card back in the hand only while this many or fewer are left
ENRAGE_BONUS = 2.0                                      # what the last Red Rider's fall is worth on top: the hero is enraged (+1 to every card, move 3)
RELOCATE_OPS = ("move", "place", "swap")
CANCEL_MAX_KEEP = 1.6                                   # the card given up to cancel the rival's effects is worth this or less
RETURN_MARGIN = 0.3                                       # a card taken back to the hand must be worth this much more than the one given up for it (Five Against Thousands)
BONUS_MARGIN = 0.2                                      # a card is given up for a bonus only when it clearly pays
BOUNCE_BONUS = 0.5                                      # a returning card at the bottom also burns 1 when it comes back
PACT_MARGIN = 0.3                                       # DARK PACT is paid when it returns this much more than the hit point costs
PACT_FLOOR = 4                                          # DARK PACT never leaves the hero with fewer hit points than this (effect damage, exhaustion)
PACT_COMFORT = 8                                        # below this many hit points left, each one costs more (PACT_URGENCY per missing point)
PACT_URGENCY = 0.15
PACT_RISK_STEP = 0.1                                    # ... and the hit point does not raise the chance of dying next turn by more than this
PACT_RECYCLE = 4.0                                      # a card put at the bottom of a deck of n cards comes back with weight PACT_RECYCLE / (n + 1)
SPY_SWAP_MARGIN = 0.5                                   # Undercover Agent gives a Spy up for the hero's hit points only when it saves this much more than the Spy is worth
SWAP_MARGIN = 0.4                                       # Sleight Of Hand is swapped only when the other card beats it by this much, after the cards each one costs to keep
SWAP_KEEP_SHARE = 0.5                                   # share of the difference between keeping Sleight Of Hand and keeping the other card that counts against the swap
DEVIL_TITLE, DEVIL_EMPTY_VALUE = "Devil of Hell's Kitchen", 8    # Daredevil's card: worth 8 once the deck is empty, which a blind boost can cause
ACTION_PRICE = 2 * ACTION_VALUE                         # an action spent for a bigger blow (The Savage She-Hulk) must buy a blow worth this much more
THROW_MARGIN = 0.3                                      # JUST THROW SOMETHING discards a card only when its blow beats what the card is worth by this much
BLIND_COST = 0.1                                        # a blind boost mills one card of the deck: the exhaustion clock ticks


@lru_cache(maxsize=None)
def returning_tag(slug: str) -> str | None:
    """The card tag that comes back to its owner's hand when discarded from the deck (Liz's WILDFIRE returns a
    burning card; her start of turn discards the bottom one): a card so tagged put at the bottom is not lost."""
    for trig in load_effects(slug).triggers:
        when = trig["when"]
        if when["event"] == "card_discarded" and "deck" in when.get("from", ()) and (when.get("filter") or {}).get("tag"):
            return when["filter"]["tag"]
    return None


def bounces_back(game, player: int, card) -> bool:
    tag = returning_tag(game.players[player].hero.slug)
    return tag is not None and tag in card.tags


def blind_clone(game: Game, me: int, rng: random.Random) -> Game:
    """A copy of `game` for `me` to simulate on, with nothing of the rival's hidden cards in it: the rival hand and
    deck are re-drawn from what `me` has legitimately learned, and `me`'s own deck is shuffled (its order is hidden
    too). The real rival hand is only measured (its size), never iterated."""
    rival = 1 - me
    real = game.players[rival]
    n_hand, n_deck = len(real.hand), len(real.deck)
    shell = PlayerState(real.hero, [], real.full_set, [], list(real.discard), real.known.copy(),
                        list(real.tucked), list(real.removed))
    shadow = copy.copy(game)
    shadow.players = list(game.players)
    shadow.players[rival] = shell
    g = Game.clone(shadow)
    g.rng = rng
    g.controllers = {0: _SimulationController(), 1: _SimulationController()}
    shell = g.players[rival]                 # the clone's rival, still empty: filled below
    known = g.players[me].known
    # Active ONGOINGs are on the table, not in discard or any hidden zone.
    # This also invalidates a stale observation of that card before it was played.
    outside = g.public_outside_hidden(rival)
    sure = [c for c in known.cards(shell) if c not in outside]
    top = [c for c in known.top(shell) if c not in sure and c not in outside]
    pool = [c for c in sorted(shell.full_set, key=lambda c: c.card_id) if c not in outside]
    for c in sure:
        if c in pool:
            pool.remove(c)
    for c in top:
        if c in pool:
            pool.remove(c)
    rng.shuffle(pool)
    need = max(0, n_hand - len(sure))
    maybe = [c for c in known.possible_cards(shell) if c in pool]
    if maybe and need:
        lo = min(known.possible_lo, need, len(maybe))
        picked = rng.sample(maybe, rng.randint(lo, min(max(known.possible_hi, lo), need, len(maybe))))
        for c in picked:
            pool.remove(c)
        rest = [c for c in pool if c not in picked]
        extra = rest[:need - len(picked)]
        pool = [c for c in pool if c not in picked and c not in extra]
        hand = sure + picked + extra
    else:
        hand, pool = sure + pool[:need], pool[need:]
    shell.hand = hand[:n_hand]
    shell.deck = (top + pool)[:max(n_deck, 0)] if n_deck else []
    mine = g.players[me]
    mine.deck.sort(key=lambda c: c.card_id)
    rng.shuffle(mine.deck)
    if mine.deck and bounces_back(g, me, mine.deck[-1]):      # the bottom is unknown too: only what a simulated
        plain = next((i for i in range(len(mine.deck) - 1, -1, -1)     # effect puts there counts as coming back
                      if not bounces_back(g, me, mine.deck[i])), None)
        if plain is not None:
            mine.deck.append(mine.deck.pop(plain))
    return g


class _KnownDefense(Model):
    """The rival's defense when it is already face up: one exact total instead of the distribution of what it may hold."""

    def __init__(self, game: Game, me: int, defense: float):
        super().__init__(game, me)
        self.defense = defense

    def defense_dist(self, t) -> list[tuple[float, int]]:
        return [(1.0, max(0, self.defense))]


class _SimulationController(Controller):
    """Controller-free rule previews still use the bot's revival policy."""

    revive_allies_only = True


class _SimChooser:
    """Answers the decisions inside a simulated effect: the same rules, but never a nested simulation."""

    revive_allies_only = True

    def __init__(self, ai: "EffectAI"):
        self.ai = ai

    def choose(self, game, req):
        answer = self.ai.decide(game, req, nested=True)
        return default_answer(req) if answer is None else answer


UTILITY_BELT = "Utility Belt"


class EffectAI:
    def __init__(self, me: int = 0, medusa: MedusaAI | None = None, seed: int = 0):
        self.me, self.seed = me, seed
        self._medusas: dict[int, MedusaAI] = {me: medusa} if medusa is not None else {}

    def medusa(self, player: int) -> MedusaAI:
        if player not in self._medusas:
            self._medusas[player] = MedusaAI(player)
        return self._medusas[player]

    # ------------------------------------------------------------------ entry
    def choose_effect(self, game: Game, req: ChoiceRequest) -> list | None:
        return self.decide(game, req, nested=False)

    def decide(self, game: Game, req: ChoiceRequest, nested: bool) -> list | None:
        handler = getattr(self, f"_{req.kind}", None)
        if handler is None or not req.options:
            return None
        answer = handler(game, req, nested)
        if answer is None:
            return None
        try:
            return req.validate(answer)
        except ValueError:                  # a rule that overreached: the generic fallback is always legal
            return None

    # ------------------------------------------------------------------ fighters
    def _fighter(self, game: Game, req: ChoiceRequest, nested: bool) -> list | None:
        me, op = req.player, req.extra.get("op")
        cands = [game.fighters[i] for i in req.options if i in game.fighters]
        if not cands:
            return None
        if op in HP_OPS:
            score = self._hp_scorer(op, req.extra.get("amount"), me, game)
        elif req.extra.get("purpose") == "die_first":      # You Die First: the rival the free attack on it hurts most
            return [ai_wyatt.die_first_fighter(self.medusa(me), game, me, cands)]
        elif op in RELOCATE_OPS:
            score = self._relocation_scorer(game, op, req.extra, me)
        else:
            return None
        if score is None:
            return None
        return [min(cands, key=lambda f: (-score(f), f.fid)).fid]

    @staticmethod
    def _hp_scorer(op: str, n, me: int, game: Game | None = None):
        """Value to `me` of `op` landing on a fighter; None when a `set_hp` does not say the hit points."""
        if op == "set_hp":
            if not isinstance(n, (int, float)):
                return None
            return lambda f: EffectAI.hp_change(f, n, me, game)
        if op == "defeat":                      # the fighter falls outright: the cheapest own piece pays, the dearest rival piece goes
            return lambda f: EffectAI.hp_change(f, 0, me, game)
        n = n if isinstance(n, (int, float)) else DEFAULT_BLOW
        if op == "damage":
            return lambda f: EffectAI.hp_change(f, f.hp - n, me, game)
        return lambda f: EffectAI.hp_change(f, f.hp + n, me, game)

    def _relocation_scorer(self, game: Game, op: str, extra: dict, me: int):
        """The best `position_value` gain a fighter's relocation can bring `me`: an own piece goes where it is
        best placed, a rival piece where it hurts the bot least (the same chooser picks the space next)."""
        ai, model = self.medusa(me), Model(game, me)
        steps = int(extra.get("amount") or DEFAULT_REACH) if op == "move" else DEFAULT_REACH
        through = extra.get("through", False)         # False | True | "sidekicks"

        def gain(f) -> float:
            if not f.alive or f.pos is None:
                return 0.0
            stay = ai.position_value(game, model, {f.fid: f.pos})
            dests = game.legal_moves(f, steps, through)
            return max((ai.position_value(game, model, {f.fid: s}) for s in dests), default=stay) - stay
        return gain

    @staticmethod
    def hp_change(f, new_hp: float, me: int, game: Game | None = None) -> float:
        """What `f` going from its hit points to `new_hp` is worth to `me`: hit points by the weights the
        evaluation uses, and a kill on top (a loss when the piece is `me`'s, the game when it is the hero; a prize
        when it is a rival's). With the `game`, a sidekick's kill is worth what its AI profile says (`kill_value`)."""
        new = max(0, min(f.max_hp, new_hp))
        delta, dead = new - f.hp, new <= 0 < f.hp
        kill = (LETHAL if f.hero else kill_value(game, f) if game else KILL_SIDEKICK) if dead else 0.0
        if f.owner == me:
            return (W_MEDUSA_HP if f.hero else HARPY_VALUE) * delta - kill
        return -(W_HERO if f.hero else W_SIDEKICK) * delta + kill

    @staticmethod
    def blow_value(f, dmg: float, game: Game | None = None) -> float:
        """What hitting `f` for `dmg` is worth to its rival."""
        return EffectAI.hp_change(f, f.hp - dmg, 1 - f.owner, game)

    # ------------------------------------------------------------------ spaces
    def _space(self, game: Game, req: ChoiceRequest, nested: bool) -> list | None:
        me = req.player
        f = game.fighters.get(req.extra.get("fighter"))
        if f is None:
            return None
        ai = self.medusa(me)
        options = list(req.options)
        if f.owner != me and req.extra.get("purpose") == "die_first":      # You Die First: where the hand strikes the pulled rival best
            return ai_wyatt.die_first_dest(ai, game, me, f, options, req.min == 0)
        if f.owner == me and req.extra.get("op") == "move":     # the legacy move rule, plan included; staying = []
            dest = ai.choose_move(game, f, req.extra["steps"], req.extra.get("through", False))
            dest = self._dest_with_pass_damage(game, req, f, dest, options)
            return [dest] if dest in options else ([] if req.min == 0 else None)
        if f.owner == me and f.hero and req.extra.get("op") == "place" and self._forged_kites(game, req):     # Pandora's Forged by Hephaestus (R4)
            return [ai_pandora_cards.kite_space(game, me, options)]
        if f.owner == me and f.hero and not f.alive:              # the hero coming back (All Part of the Show): where he stands best
            return self._hero_return(game, req, f, options)
        if f.owner == me and (f.pos is None or not f.alive):     # a placement (a Harpy returning): plan included
            dest = ai.choose_placement(game, f, options)
            return [dest] if dest in options else None
        if f.owner == me and not f.hero:
            scored = {s: ai.harpy_score(game, f, s) for s in options}
            stay = ai.harpy_score(game, f, f.pos)
        else:
            if not f.alive or f.pos is None:
                return None
            model = Model(game, me)
            scored = {s: ai.position_value(game, model, {f.fid: s}) for s in options}
            stay = ai.position_value(game, model, {f.fid: f.pos})
        best = max(options, key=lambda s: (scored[s], -s))
        if req.min == 0 and stay >= scored[best]:
            return []
        return [best]

    @staticmethod
    def _forged_kites(game: Game, req: ChoiceRequest) -> bool:
        """The placement asked is the one of Pandora's Forged by Hephaestus (`req.card_id`) played in the situation of R4 (`ai_pandora_cards.kiting`):
        it goes where the rival needs most steps to attack her (`kite_space`)."""
        card = next((c for c in game.players[req.player].full_set if c.card_id == req.card_id and c.title == ai_pandora_cards.FORGED), None)
        return card is not None and ai_pandora_cards.is_hers(game, req.player) and ai_pandora_cards.kiting(game, req.player, ai_pandora_cards.forged_rest(game, req.player, card))

    def _dest_with_pass_damage(self, game: Game, req: ChoiceRequest, f, usual: int | None, options: list) -> int | None:
        """A move whose card then hits each rival it passed (Through Adversity: `damage` to `passed_by` the mover) is
        judged by the position AND the blows on the fighters crossed on the way, a kill included (a 1-HP sidekick
        passed is dead). The usual destination is a candidate, so nothing is gained only when nothing is hit."""
        dmg, hits_all = self._pass_damage(game, req)
        if not dmg or not req.extra.get("through"):
            return usual
        me, steps, ai = req.player, req.extra["steps"], self.medusa(req.player)
        model = Model(game, me)

        def total(d: int) -> float:
            rivals = [game.fighters[i] for i in _passed_through(game, f, f.pos, d, steps, True)]
            blows = [self.blow_value(e, dmg, game) for e in rivals if e.owner != me]
            hits = sum(blows) if hits_all else max(blows, default=0.0)       # one chosen rival (Party wagon!) is worth the best single blow
            return ai.position_value(game, model, {f.fid: d}) - ai.hazard_cost(game, f, d, steps, True) + hits

        cands = {d for d in options if d is not None} | {f.pos}
        if usual is not None:
            cands.add(usual)
        return max(cands, key=lambda d: (total(d), d == usual, -d))

    @staticmethod
    def _pass_damage(game: Game, req: ChoiceRequest) -> tuple[float, bool]:
        """(damage, to_all) the asking card deals to the fighters its mover passed through: to every one of them
        (`pick: all`, Through Adversity) or to the one rival its owner chooses (Party wagon!). (0, False) when none."""
        if req.card_id is None or req.card_owner is None:
            return 0.0, False
        fx = card_effects(game.card_of(req.card_id, req.card_owner))
        if fx is None:
            return 0.0, False
        for o in walk_ops(fx.moments):
            sel = o.get("target") or {}
            if o.get("op") == "damage" and isinstance(sel, dict) and "passed_by" in (sel.get("filter") or {})                     and isinstance(o.get("amount"), (int, float)):
                return float(o["amount"]), sel.get("pick") == "all"
        return 0.0, False

    def _hero_return(self, game: Game, req: ChoiceRequest, f, options: list) -> list | None:
        """The hero put back on the board with `hp` (the request says) is judged where he would stand: the evaluation of the
        position with him there, not the Harpy rule (which looks for the rival)."""
        me, ai, hp = req.player, self.medusa(req.player), req.extra.get("hp")
        best, best_v = None, None
        for s in options:
            g = game.clone()
            hero = g.fighters[f.fid]
            hero.alive, hero.pos, hero.hp = True, s, min(hp or hero.max_hp, hero.max_hp)
            v = ai.position_value(g, Model(g, me))
            if best_v is None or v > best_v + 1e-9:
                best, best_v = s, v
        return None if best is None else [best]

    # ------------------------------------------------------------------ cards
    def _cards(self, game: Game, req: ChoiceRequest, nested: bool) -> list | None:
        me = req.player
        zone, purpose = req.extra.get("zone"), req.extra.get("purpose")
        of = req.extra.get("of", me)
        n_min, n_max = req.min, min(req.max, len(req.options))
        if purpose == "swap_attack":
            return self._swap_attack(game, req)
        if purpose == "bonus":
            return self._bonus_discards(game, req)
        if purpose == "reveal_top":
            return self._card_to_reveal(game, req)
        if purpose == "throw":
            return self._card_to_throw(game, req)
        if purpose == "lodge":
            return self._lodge_card(game, req)
        if purpose == "dust":
            return self._dust_card(game, req)
        if purpose == "bidding":
            return self._bidding_card(game, req)
        if purpose == "trouble":
            return self._trouble_card(game, req)
        if purpose == "ruse":
            return self._ruse_discards(game, req)
        if purpose == "ruse_reveal":
            return self._ruse_reveal(game, req)
        if req.extra.get("confirm") is not None and zone == "hand" and of == me:      # Confirm Suspicion: the card given up costs its keep value and its BOOST in hit points
            by_id = {c.card_id: c for c in game.players[me].hand}
            hand, rel = game.players[me].hand, effect_reliance(game, me)
            return sorted((i for i in req.options if i in by_id), key=lambda i: (keep_value(by_id[i], hand, rel) + W_MEDUSA_HP * by_id[i].boost, i))[:n_min]
        if zone == "hand" and of != me:                    # C4: what a look showed, the rest by position
            return ControllerChooser._from_rival_hand(game, req, of)
        if zone == "hand":
            by_id = {c.card_id: c for c in game.players[me].hand}
            hand = game.players[me].hand
            rel = effect_reliance(game, me)
            own_keep = lambda c: keep_value(c, hand, rel) + hera_keep(game, me, c)       # Pandora's Hera's Curiosity at her real worth (Ivan 29/11/2026)
            ranked = sorted((i for i in req.options if i in by_id), key=lambda i: (own_keep(by_id[i]), i))
            if purpose == "return" and req.extra.get("position") == "bottom":     # Wildfire: a burning card comes back
                back = [i for i in ranked if bounces_back(game, me, by_id[i])]
                ranked = back + [i for i in ranked if i not in back]
                return ranked[:max(n_min, min(n_max, len(back)))]
            if purpose in GIVE_UP_PURPOSES:
                price = own_keep
                offered = [by_id[i] for i in ranked]
                forced = [c.card_id for c in discard_cut(game, me, offered, price, n_min, hand=hand)] if purpose != "reveal" else ranked[:n_min]
                if purpose != "discard":
                    return forced
                rest = [c for c in offered if c.card_id not in forced]
                keeper = defence_keeper(game, me, [c for c in hand if c.card_id not in forced], price)    # the optional extras never take the last defence
                junk = [c.card_id for c in rest if price(c) < 0.9 and c is not keeper][:max(0, n_max - n_min)]
                return forced + junk
            best = ranked[::-1]
            return best[:n_max] if n_min < n_max else best[:n_min]
        cards = game.cards_by_id(of)
        worth = lambda i: card_worth(cards[i]) if i in cards else 0.0
        if of == me and purpose == "discard":                       # parting with own deck or discard cards
            return sorted(req.options, key=lambda i: (worth(i), i))[:n_min]
        if of == me and purpose == "remove":                        # removing own discard cards from the game: as many as allowed, the cheapest
            return sorted(req.options, key=lambda i: (worth(i), i))[:n_max]
        if of == me and zone == "discard" and purpose == "return":   # own discard back into the deck (Pancakes!): all it
            belt = lambda i: i in cards and cards[i].title == UTILITY_BELT       # Helpful Assistant is mostly played to get Utility Belt back
            ranked = sorted(req.options, key=lambda i: (i in cards and cards[i].destiny, not belt(i), -worth(i), i))
            return ranked[:n_max]                                    # may, destiny cards last (they keep ANUNG UN RAMA)
        ranked = sorted(req.options, key=lambda i: (-worth(i), i))
        take = n_max if n_min < n_max and worth(ranked[0]) > 0 else n_min
        return ranked[:take]

    def _lodge_card(self, game: Game, req: ChoiceRequest) -> list:
        """Lodge of sorceresses: the card to reveal draws its printed BOOST in cards but the player who draws the most takes that
        much damage. Only the own hand and hit points count (the rival picks at the same time): the biggest boost the hero can afford
        to take twice over, else the smallest one, which usually draws fewer than the rival and takes nothing."""
        by_id = {c.card_id: c for c in game.players[req.player].hand}
        cards = [by_id[i] for i in req.options if i in by_id]
        hp = game.hero(req.player).hp
        afford = [c for c in cards if c.boost * 2 < hp]
        best = max(afford, key=lambda c: (c.boost, -c.card_id)) if afford else min(cards, key=lambda c: (c.boost, c.card_id))
        return [best.card_id]

    def _dust_card(self, game: Game, req: ChoiceRequest) -> list:
        """Blinding dust: the card to discard for damage equal to ITS BOOST, or none. Each card is weighed as the blow it deals the opposing
        fighter against what it is worth in the hand (`keep_value`); the best net gain wins when it beats DUST_MARGIN, else the bot keeps
        its hand. Only the bot's own hand is read."""
        me, hand = req.player, game.players[req.player].hand
        foe = game.fighters.get(req.extra.get("foe"))
        if foe is None:
            return []
        by_id = {c.card_id: c for c in hand}
        scored = [(self.blow_value(foe, c.boost, game) - keep_value(c, hand), -c.card_id, c.card_id) for c in (by_id[i] for i in req.options if i in by_id)]
        best = max(scored, default=None)
        return [best[2]] if best is not None and best[0] > DUST_MARGIN else []

    def _bidding_card(self, game: Game, req: ChoiceRequest) -> list:
        """Do my bidding: the card the rival is made to play, among the cards of their hand the bot has seen (the returned one included).
        The weakest in value goes first, then in worth: the bot wants the rival's blow to be the least it can be."""
        rival = req.extra.get("of", 1 - req.player)
        cards = {c.card_id: c for c in game.players[rival].full_set}
        return [min(req.options, key=lambda i: ((cards[i].value or 0), card_worth(cards[i]), i))]

    def _trouble_card(self, game: Game, req: ChoiceRequest) -> list:
        """Loki's Looking For Trouble: the card the rival is made to defend with, among the cards of their hand it has seen (the returned one
        included, and the TRICKs it knows they hold). The weakest defense goes first, a TRICK before another card of the same value: whoever
        plays a TRICK that is not Loki's runs its NOT LOKI part (ai_loki.after_value)."""
        rival = req.extra.get("of", 1 - req.player)
        cards = {i: tricks.card_of_option(game, rival, i) for i in req.options}
        return [min(req.options, key=lambda i: ((cards[i].value or 0), not tricks.is_trick(cards[i]), card_worth(cards[i]), i))]

    def _ruse_discards(self, game: Game, req: ChoiceRequest) -> list:
        """Spymaster's ruse: of the cards the rival revealed, the ones to discard are the two it would miss most (`card_worth`)."""
        rival = req.extra.get("of", 1 - req.player)
        cards = {c.card_id: c for c in game.players[rival].full_set}
        ranked = sorted(req.options, key=lambda i: (-card_worth(cards[i]), i))
        return ranked[:req.max]

    def _ruse_reveal(self, game: Game, req: ChoiceRequest) -> list:
        """Spymaster's ruse, the bot as the opponent: it reveals the cards it would miss least, because the rival discards the two best
        of what is shown (`keep_value`, the least valuable first)."""
        hand = game.players[req.player].hand
        by_id = {c.card_id: c for c in hand}
        ranked = sorted((i for i in req.options if i in by_id), key=lambda i: (keep_value(by_id[i], hand), i))
        return ranked[:req.max]

    def _zone(self, game: Game, req: ChoiceRequest) -> int:
        """Chain lightning: the zone whose opposing fighters cost the rival most hit points (the lowest option on a tie)."""
        best = lambda k: sum(self.blow_value(game.fighters[fid], 1, game) for fid in req.extra["hits"][k] if fid in game.fighters)
        return max(req.options, key=lambda k: (best(k), -k))

    def _swap_attack(self, game: Game, req: ChoiceRequest) -> list:
        """Sleight Of Hand: keep the card or return it and play another one from the hand. The rival's card is face up and its total
        is known (`def_value`), so every card is weighed against that exact defense: the blow it lands, the kill prize and the effects
        the attack evaluation already prices (`MedusaAI.attack_outcome`), minus what it costs to spend it. Swapping puts Sleight Of Hand
        back in the hand (it counts there, and as a free boost for the new card) and spends the other card instead of it, so the swap
        has to beat keeping the card by `SWAP_MARGIN` plus the share of the keep values it gives up: a small gain does not spend a strong
        card. Only the bot's own hand and public information are read."""
        info, me = req.extra["sleight"], req.player
        f, target, old = game.fighters[info["fighter"]], game.fighters[info["target"]], game.card_of(info["old"], me)
        ai = self.medusa(me)
        known = _KnownDefense(game, me, info["def_value"] - (info["atk_value"] - (old.value or 0) - game.attack_bonus(f, target)))
        keep = ai.attack_outcome(game, known, f, target, old)[0]
        hand = game.players[me].hand
        shadow = copy.copy(game)                      # the hand as it would be after the swap: Sleight Of Hand back in it
        shadow.players = list(game.players)
        mine = copy.copy(game.players[me])
        mine.hand = [*hand, old]
        shadow.players[me] = mine
        by_id = {c.card_id: c for c in hand}
        best, best_gain = None, SWAP_MARGIN
        for i in sorted(req.options):
            card = by_id.get(i)
            if card is None:
                continue
            swapped = ai.attack_outcome(shadow, known, f, target, card)[0]
            gain = swapped - keep + SWAP_KEEP_SHARE * (keep_value(old, mine.hand) - keep_value(card, mine.hand))
            if gain > best_gain + 1e-9:
                best, best_gain = i, gain
        return [] if best is None else [best]

    def _card_to_reveal(self, game: Game, req: ChoiceRequest) -> list:
        """No, Really, I'm a Doctor: the card shown goes on top of the deck (it is drawn next) and heals its BOOST value to
        Doctor Strange or the fighter beside him. The one that heals most (only the hit points missing count) for the least
        it is worth in hand."""
        me, hand = req.player, game.players[req.player].hand
        by_id = {c.card_id: c for c in hand}
        missing = req.extra.get("missing", 0)
        best = max((i for i in req.options if i in by_id),
                   key=lambda i: (W_MEDUSA_HP * min(by_id[i].boost, missing) - 0.5 * keep_value(by_id[i], hand), -i), default=None)
        return None if best is None else [best]

    def _card_to_throw(self, game: Game, req: ChoiceRequest) -> list:
        """JUST THROW SOMETHING: the card whose BOOST hurts the best target in the zone most for the least it is worth in hand, or none
        when no card pays for itself (the blow must beat the card's keep value by THROW_MARGIN)."""
        me, hand = req.player, game.players[req.player].hand
        by_id = {c.card_id: c for c in hand}
        targets = [game.fighters[i] for i in req.extra["targets"] if i in game.fighters]
        rel = effect_reliance(game, me)
        best, best_gain = None, THROW_MARGIN
        for i in sorted(req.options):
            card = by_id.get(i)
            if card is None or not card.boost:
                continue
            gain = max((self.blow_value(f, card.boost, game) for f in targets), default=0.0) - keep_value(card, hand, rel)
            if gain > best_gain + 1e-9:
                best, best_gain = i, gain
        return [] if best is None else [best]

    def _action_for_value(self, game: Game, req: ChoiceRequest) -> bool:
        """The Savage She-Hulk: an additional action makes the card's value 9. Only an attacker gains from it: pay when the blow it adds
        is worth more than ACTION_PRICE (the extra damage, a kill included)."""
        x = req.extra["action_buys"]
        target = game.fighters.get(x["target"])
        if target is None or not x["attacking"]:
            return False
        now = game.combat_damage_taken(target, max(0, x["mine"] - x["theirs"]))
        then = game.combat_damage_taken(target, max(0, x["mine"] + x["gain"] - x["theirs"]))
        return self.blow_value(target, then, game) - self.blow_value(target, now, game) > ACTION_PRICE

    def _bonus_discards(self, game: Game, req: ChoiceRequest) -> list:
        """Unbridled rage: each card given up adds `per_card` to the value of the card. Cards go from the least to the
        most valuable to keep while the damage the next bonus adds to the blow is worth more than the card. Only an
        attack counts (the damage the bot adds); a defense adds nothing it can price."""
        me, hand = req.player, game.players[req.player].hand
        foe = game.fighters.get(req.extra.get("foe"))
        if foe is None or not req.extra.get("attacking"):
            return []
        by_id = {c.card_id: c for c in hand}
        per, margin = req.extra["per_card"], req.extra["margin"]
        ranked = sorted(req.options, key=lambda i: (keep_value(by_id[i], hand), i))
        defends = lambda c: c.can_defend and can_use(game, me, c)
        guarded = any(defends(c) for c in hand)            # the last card able to defend goes only for the blow that wins the game
        team = game.players[foe.owner].hero.team
        wins = lambda blow: (game.combat_damage_taken(foe, blow) >= foe.hp
                             and (foe.hero and not team or team and len(game.own(foe.owner)) == 1))
        taken = lambda blow: game.combat_damage_taken(foe, max(0, blow))      # what the foe really loses: its damage reduction comes off the blow
        base = self.blow_value(foe, taken(margin), game)
        best, best_net, spent = 0, 0.0, 0.0
        for k, i in enumerate(ranked, 1):
            spent += keep_value(by_id[i], hand)
            gone = set(ranked[:k])
            if guarded and not any(defends(c) for c in hand if c.card_id not in gone) and not wins(margin + per * k):
                continue
            net = self.blow_value(foe, taken(margin + per * k), game) - base - spent - BONUS_MARGIN
            if net > best_net:
                best, best_net = k, net
        return ranked[:best]

    # ------------------------------------------------------------------ order, amount
    def _order(self, game: Game, req: ChoiceRequest, nested: bool) -> list:
        me = req.player
        of = req.extra.get("of", me)                        # whose cards the options are: ids mean cards only per owner
        cards = game.cards_by_id(of)
        if req.extra.get("zone") == "deck" or set(req.options) <= set(cards):
            mine = of == me
            sign = -1 if mine else 1
            if req.extra.get("position") == "bottom":       # the very bottom is the last: the card that comes back
                return sorted(req.options, key=lambda i: (mine and bounces_back(game, me, cards[i]),
                                                          sign * card_worth(cards[i]), i))
            return sorted(req.options, key=lambda i: (sign * card_worth(cards[i]), i))
        fighters = game.fighters
        return sorted(req.options, key=lambda i: (-self.blow_value(fighters[i], DEFAULT_BLOW, game), i))

    def _amount(self, game: Game, req: ChoiceRequest, nested: bool) -> list:
        if req.extra.get("name_value"):    # Sherlock's Confirm Suspicion: the value to name (ai_sherlock)
            return [ai_sherlock.name_value(game, req.player)]
        if req.extra.get("blind_count"):
            return [self._blind_boost(game, req)]
        if req.extra.get("queens"):         # Queen Anne's Revenge: how many doubloons the rival pays (ai_blackbeard)
            return [ai_blackbeard.queens_amount(self, game, req)]
        if req.extra.get("assign"):         # Yennenga's ability: how much of the damage meant for her an Archer takes
            return [ai_yennenga.archer_share(game, req, None if nested else self.medusa(req.player))]
        top = max(req.options)
        if req.extra.get("zone") in (None, "deck") and top > 0:
            n = min(top, len(game.players[req.player].deck))      # drawing from an empty deck only hurts
            return [max(min(req.options), n)]
        return [top]

    # ------------------------------------------------------------------ simulated choices
    def _effect(self, game: Game, req: ChoiceRequest, nested: bool) -> list | None:
        if req.extra.get("tag") == "basket":      # Little Red's wild basket: which symbol it counts as (ai_little_red)
            return [ai_little_red.pick_symbol(game, req)]
        if req.extra.get("op") == PREDICT_OP:
            if req.extra.get("elementary"):        # Sherlock's Elementary: the attacker's printed value, from public information (ai_sherlock)
                return [ai_sherlock.predict_attack_value(game, req.player, req.extra.get("attacker"), req.extra.get("known_value"))]
            return [predict_value(game, req.player)]
        if req.extra.get("future") == "deck":
            return [self._future_deck(game, req)]
        if req.extra.get("future") == "peek":
            return [self._future_peek(game, req)]
        if req.extra.get("tag") == "gadget":
            return [self._gadget(game, req)]
        if req.extra.get("tag") == "showdown":      # Wyatt Earp: draw, a free action to attack or a step, by what each is worth now
            return [ai_wyatt.pick_showdown(self.medusa(req.player), game, req.player, list(req.options), req.extra.get("attacker"))]
        if req.extra.get("tag") == "discharge" and (tier := ai_tesla.pick_discharge(game, req)) is not None:      # Nikola Tesla: the tier of coils worth paying (ai_tesla)
            return [tier]
        if req.extra.get("tag") == "zone":
            return [self._zone(game, req)]
        if req.extra.get("tag") == "broken_glass":      # Bloody Mary: make the two totals match when a step of 1 can, else a point more
            return [ai_mary.pick_broken_glass(req.extra["values"], list(req.options), req.extra["labels"])]
        found = self._locate(game, req)
        if nested or found is None:
            return None
        op, card, owner, label = found
        options = op.get("options") or []
        base = self._base(game, req)
        before = self.evaluate(base, req.player)
        scored = []
        for k in req.options:
            if not 0 <= k < len(options):
                return None
            value = self._simulate(base, options[k].get("ops", []), card, owner, label, req.player)
            gain = round(value - before, 6) if value is not None else 0.0
            worth = SyntheticChooser._option_worth(game, req.player, options[k])
            if self._draws_past_limit(game, req.player, options[k]):
                gain, worth = min(gain, 0.0), 0
            scored.append((gain, worth, -k, k))   # a tie: the one that does something
        return [max(scored)[3]]

    @staticmethod
    def _draws_past_limit(game: Game, me: int, option: dict) -> bool:
        """The option only draws, with the hand already at its limit and no action left to play a card before the limit falls
        (`hand_room`): each card drawn is one the limit discards at once. It counts as doing nothing, like the draw `_free_draw`
        refuses: the better card the simulation happened to draw is one sample of an unknown deck, not a reason to spend the deck."""
        ops, room = option.get("ops", []), hand_room(game, me)
        if not ops or room is None or game.actions_left > 0 or len(game.players[me].hand) < room:
            return False
        return all(o["op"] == "draw" and o.get("player") == "owner" for o in ops)

    def _gadget(self, game: Game, req: ChoiceRequest) -> int:
        """Jill Trent's gadget for the turn: 0 Hypnoray Blaster, 1 Ultrabiotic Tonic (Iván, 2026-11-08). The Blaster almost always;
        the Tonic only when the bot expects to attack WITH JILL this turn and either the rival cannot defend (an empty hand, or a
        hand fully seen with no defense card in it) or the attack is Energizing Spray, the 5."""
        me = req.player
        hero = game.hero(me)
        if not self._jill_will_attack(game, me, hero):
            return 0
        if any(c.title == "Energizing Spray" and c.can_attack and c.usable_by(hero.name) for c in game.players[me].hand):
            return 1
        return 1 if self._rival_cannot_defend(game, me) else 0

    @staticmethod
    def _jill_will_attack(game: Game, me: int, hero) -> bool:
        """Jill is alive, holds a card she can attack with and can reach a rival fighter after moving."""
        if not hero.alive or not any(c.can_attack and c.usable_by(hero.name) for c in game.players[me].hand):
            return False
        spots = game.legal_moves(hero, hero.move)
        return any(game.board.can_reach_target(pos, foe.pos, hero.ranged, hero.reach) for pos in spots for foe in game.foes(me) if foe.alive)

    @staticmethod
    def _rival_cannot_defend(game: Game, me: int) -> bool:
        """Only what the bot may know: the rival's hand size, and the cards it has seen when it has seen the whole hand."""
        rival = game.players[1 - me]
        if not rival.hand:
            return True
        seen = [c for c in rival.full_set if c.card_id in game.players[me].known.seen]
        return len(seen) == len(rival.hand) and not any(c.can_defend for c in seen)

    def _future_deck(self, game: Game, req: ChoiceRequest) -> int:
        """The future of Ninjutsu, which deck to look at: 0 own, 1 the rival's. Decided before the rival's top card can be
        known. The own deck when its top card is worth less than the average card still to come (burying it is a sure gain);
        otherwise the rival's, where the best card of the human can be put out of their reach."""
        top = req.extra.get("own_top")
        if top is None:
            return 1
        card = game.cards_by_id(req.player).get(top)
        return 0 if card is not None and keep_value(card, [card]) < self.medusa(req.player).avg_unseen_keep(game) else 1

    def _future_peek(self, game: Game, req: ChoiceRequest) -> int:
        """The future of Ninjutsu on the rival's deck: 1 (bottom) when the card is worth more to the human than the average
        card they still hold in their deck or hand, 0 (leave) otherwise. What they already played is out of the average."""
        rival = 1 - req.player
        st = game.players[rival]
        card = game.cards_by_id(rival)[req.extra["top"]]
        left = [c for c in st.full_set if c not in st.gone]
        average = sum(card_worth(c) for c in left) / len(left) if left else 0.0
        return 1 if card_worth(card) > average else 0

    def _optional(self, game: Game, req: ChoiceRequest, nested: bool) -> list | None:
        if "rival_value" in req.extra:       # Deduce Strategy: the rival's printed value becomes its BOOST, when that is lower (ai_sherlock)
            return [ai_sherlock.deduce_pays(req.extra["rival_value"])]
        if "ransom" in req.extra:            # Blackbeard's "unless N doubloons": paid when the line costs more than the doubloons (ai_blackbeard)
            return [ai_blackbeard.ransom_pays(self, game, req)]
        if "doubloon_action" in req.extra:   # Blackbeard's start of turn: a doubloon to the Treasury for an action (ai_blackbeard)
            return [ai_blackbeard.action_pays(self, game, req)]
        if str(req.key).startswith(ai_pandora.BOX_KEY) and req.extra.get("box") == "open":       # Pandora's Box: keep revealing Miseries or stop, priced in ai_pandora (not another optional of that run: Baba Yaga's redirect of the stop's damage)
            return [ai_pandora.keep_revealing(self, game, req)]
        if str(req.key).startswith(ai_wukong.CLONES_KEY):     # Sun Wukong's CLONES: 1 hit point for a Clone, priced in ai_wukong
            return [ai_wukong.summon_pays(self, game, req)]
        if "washington" in req.extra:        # ESPIONAGE: a ruse token on the attack, or the discard that takes it off (ai_washington)
            return [ai_washington.use_ruse(self, game, req) if req.extra["washington"] == "use" else ai_washington.remove_ruse(self, game, req)]
        if "damage_buys" in req.extra:      # The Day of Your Doom: 2 damage to Patroclus for the points the new value really adds (ai_achilles)
            buys = req.extra["damage_buys"]
            return [ai_achilles.doom_pays(game, game.fighters.get(buys["fighter"]), buys["gain"], game.fighters.get(buys["target"]))]
        if "pact" in req.extra:
            return [self._dark_pact(game, req)]
        if "shield" in req.extra:           # A Magician Never Reveals His Secrets: showing one card costs less than a look at the hand
            return [True]
        if "replaces_combatant" in req.extra:
            return [self._swap_combatant(game, req)]
        if "defeats" in req.extra:          # a fighter given up for the effect (Eredin: a Red Rider for Icy Guile or Foul Purpose)
            return [self._fighter_pays(game, req)]
        if "bury_rival" in req.extra:       # Better Swear Me In: the rival's top card goes to the bottom if it is worth more to them than their average card
            return [ai_wyatt.bury_rival(game, req.player, req.extra["bury_rival"])]
        if "bury" in req.extra:             # The future of Ninjutsu: the top card goes to the bottom if it is worse than the average card to come
            top = {c.card_id: c for c in game.players[req.player].full_set}[req.extra["bury"][0]] if req.extra["bury"] else None
            return None if top is None else [keep_value(top, [top]) < self.medusa(req.player).avg_unseen_keep(game)]
        if "gains_action" in req.extra or "cancels" in req.extra:
            return [self._card_from_hand_pays(game, req)]
        if "draws" in req.extra:
            return [self._free_draw(game, req)]
        if "action_buys" in req.extra:      # an action spent for a value (The Savage She-Hulk)
            return [self._action_for_value(game, req)]
        if "returns_card" in req.extra:     # Five Against Thousands: a card given up to take the one just played back
            return [self._returns_card_pays(game, req)]
        if ai_robin.is_steal(game, req):     # Steal From the Rich: the rival discards its least useful card or lets Robin Hood draw one more (ai_robin)
            return [ai_robin.steal_pays(game, req)]
        if "cost_cards" in req.extra:      # a price in cards: the interpreter sends the combat context, one policy
            return [worth_paying(req)]
        if "to" in req.extra:               # a redirect passive (FATEFUL BARGAINS): whoever loses the bot less takes it
            hit, to = game.fighters.get(req.extra.get("fighter")), game.fighters.get(req.extra["to"])
            if hit is None or to is None:
                return None
            n = req.extra.get("amount", DEFAULT_BLOW)
            return [self.hp_change(to, to.hp - n, req.player, game) >= self.hp_change(hit, hit.hp - n, req.player, game)]
        if req.extra.get("discards") and req.extra.get("else_fighter") in game.fighters:
            return [self._discard_or_take(game, req)]
        found = self._locate(game, req)
        if found is not None and ai_moonknight.is_change(found[0]):     # I'm Not Real: the identity cycle is priced in ai_moonknight, not by the world after the plugin
            return [ai_moonknight.change_pays(game, req.player)]
        if nested or found is None:
            return None
        op, card, owner, label = found
        cost, ops, other = op.get("cost") or [], op.get("ops") or [], op.get("else") or []
        if cost and all(c.get("op") == "reveal" for c in cost) and any(o.get("op") == "set_value" for o in ops):
            return [True]           # a card shown for a higher value (Intercept resurrected: reveal a Sai for a 5): showing it costs no card
        base = self._base(game, req)
        me = req.player
        yes = self._simulate(base, list(cost) + list(ops), card, owner, label, me)
        no = self._simulate(base, other, card, owner, label, me) if other else self.evaluate(base, me)
        if yes is None and no is not None and other and not cost:
            yes = self.evaluate(base, me) - CARD_FLAT      # an effect that names a card we cannot see: one average card
        if yes is None or no is None:
            return [not cost]
        return [yes >= no - 1e-9] if not cost else [yes > no + PAY_MARGIN]

    @staticmethod
    def _free_draw(game: Game, req: ChoiceRequest) -> bool:
        """An optional draw that costs nothing (an ability's "you may draw"). At the END of the turn (Bigfoot) it is refused when the
        deck holds fewer cards than the draw (an empty deck hurts every own fighter: exhaustion) or the hand is already at its
        limit (the card would only be discarded by the hand limit that follows at once). Anywhere else (OCCULT DETECTIVE at the start of
        the turn, when the hand limit has not been reached yet and the cards can be played) it is always taken, as before."""
        if req.extra.get("draws_at") != "end_of_turn":
            return True
        mine = game.players[req.player]
        return len(mine.deck) >= req.extra["draws"] and len(mine.hand) < game.hand_cap(req.player)

    def _dark_pact(self, game: Game, req: ChoiceRequest) -> bool:
        """DARK PACT: 1 hit point for the card it recycles and a draw. Never when the hit point kills the hero, and never
        when it raises the chance of dying in the rival's next turn (`MedusaAI.death_risk`) to SURVIVAL_P or by more than
        PACT_RISK_STEP, nor below PACT_FLOOR hit points. Otherwise it is paid when what it brings (the draw: an average unseen card, the recycled card:
        its keep value, weighted by how soon the deck brings it back) outweighs the hit point (`W_MEDUSA_HP`)."""
        pact, me = req.extra["pact"], req.player
        hero = game.fighters[pact["fighter"]]
        # Price the effect's actual public cost, including ongoing
        # modifiers and prevention, before evaluating the optional draw.
        dmg = (0 if game.effect_shield.get(hero.owner) == game.turn_no
               else max(0, game.fx.adjust_damage(hero, pact["damage"], "effect")))
        left = hero.hp - dmg
        if left < PACT_FLOOR:
            return False
        ai, model = self.medusa(me), Model(game, me)
        now, after = ai.death_risk(game, model, hero, hero.hp), ai.death_risk(game, model, hero, hero.hp - dmg)
        if after >= SURVIVAL_P or after > now + PACT_RISK_STEP:
            return False
        mine = game.players[me]
        card = {c.card_id: c for c in mine.full_set}.get(pact["card"])
        recycle = 0.0 if card is None else keep_value(card, mine.hand) * min(1.0, PACT_RECYCLE / (len(mine.deck) + 1))
        # with an empty deck the card itself comes straight back: the draw adds nothing new
        draw = ai.avg_unseen_keep(game) * pact["draws"] if mine.deck else 0.0
        cost = W_MEDUSA_HP * dmg * (1 + PACT_URGENCY * max(0, PACT_COMFORT - left)) + LETHAL * (after - now)
        return draw + recycle - cost > PACT_MARGIN

    def _blind_boost(self, game: Game, req: ChoiceRequest) -> int:
        """BLIND BOOST, declared up front: how many cards (0..N) to discard from the top of the deck. The bot knows what its
        deck holds, so each count is scored by the expected blow over every set of that many cards it can still turn up;
        a card that ignores a value above its `limit` (Seven Suns) counts 0 for a total over it, so the overshoot of the
        second card weighs in before anything is seen. Each card milled costs BLIND_COST; a tie keeps the smaller count."""
        x, me = req.extra, req.player
        mine = game.players[me]
        pool = [c.boost for c in mine.full_set if c not in mine.hand and c not in mine.gone]    # its own deck: it knows what is in it
        target = game.fighters.get(x["target"])
        if not pool or target is None:
            return min(req.options)
        value, margin, limit = x["value"], x["margin"], x["limit"]
        card = None if req.card_id is None else game.card_of(req.card_id, me)
        emptied = DEVIL_EMPTY_VALUE - card.value if card is not None and card.title == DEVIL_TITLE else 0      # the ability always resolves first

        @lru_cache(maxsize=None)
        def score(total: int) -> float:
            if limit is not None and total > limit:
                total = 0
            net = margin + total - value
            if x["attacking"]:
                return self.blow_value(target, max(0, net), game)
            return self.hp_change(target, target.hp - max(0, -net), me, game)

        def worth(n: int) -> float:
            n = min(n, len(pool), len(mine.deck))
            if n == 0:
                return score(value)
            totals = [value + sum(boosts) + (emptied if n >= len(mine.deck) else 0) for boosts in combinations(pool, n)]
            return sum(map(score, totals)) / len(totals) - BLIND_COST * n
        return max(req.options, key=lambda n: (worth(n), -n))

    @staticmethod
    def _fighter_pays(game: Game, req: ChoiceRequest) -> bool:
        """A fighter defeated as the price of an effect. Ignoring the rival's value (Icy Guile) is worth the damage it swings in the combat
        (`at_stake`, or the kill it decides) and pays when that reaches RIDER_PRICE; taking the card back to the hand (Foul Purpose) pays
        only while few of them are left. Giving up the last one is worth more: it enrages the hero (+1 to every card, a longer move)."""
        info, x, me = req.extra["defeats"], req.extra, req.player
        left = [i for i in info["fighters"] if i in game.fighters]
        if not left:
            return False
        enrages = enraged.passive(game, me) is not None and len(left) == 1
        bonus = ENRAGE_BONUS if enrages else 0.0
        if info["ignores"]:
            stake = x.get("at_stake", 0)
            return stake + bonus >= RIDER_PRICE or (stake > 0 and stake >= x.get("hp", float("inf")))
        return enrages or len(left) <= RIDER_KEEP

    def _swap_combatant(self, game: Game, req: ChoiceRequest) -> bool:
        """Smoke And Mirrors: swap Houdini and Bess so the other one fights in this combat. Defending, the one that loses the
        less to the blow as things stand takes it (a sidekick that the blow would only overkill soaks it for the hero;
        the hero takes it rather than lose the sidekick for a few points). Attacking, the damage is the same: no swap."""
        info, me = req.extra["replaces_combatant"], req.player
        if info["role"] != "defense":
            return False
        this = game.fighters[info["this"]]
        mates, margin = [f for f in game.own(me) if f is not this], 1e-9
        if game.players[me].hero.slug == "george-washington":                  # Washington's Undercover Agent: only a Spy next to him can take his place, and a Spy is worth keeping
            mates = [f for f in mates if this.pos is not None and f.pos in game.board.adj[this.pos]]
            margin = SPY_SWAP_MARGIN
        blow = req.extra.get("at_stake", 0)
        if ai_elektra.snakeroot_hand(game, me) is not None:          # Snakeroot Clan: a Hand takes every blow that would hurt her (ai_elektra)
            return ai_elektra.swap_pays(game, this, blow)
        lose = lambda f: -self.hp_change(f, f.hp - game.combat_damage_taken(f, blow), me, game)     # Luke Cage takes 2 less
        return any(lose(other) < lose(this) - margin for other in mates)

    def _card_from_hand_pays(self, game: Game, req: ChoiceRequest) -> bool:
        """A card put on the bottom of the deck (it comes back when the deck cycles) for an extra action (Hi-Yaaaaah!!)
        or for cancelling the rival's card effects (Guaranteed Delivery). The least useful card is the one given up;
        the action is worth it while a card that can use it stays in the hand, the cancel while the card given up is
        below the average (`CANCEL_MAX_KEEP`) and the rival's card has effects to cancel."""
        hand = game.players[req.player].hand
        if not hand:
            return False
        junk = min(hand, key=lambda c: (keep_value(c, hand), c.card_id))
        rest = [c for c in hand if c is not junk]
        if "gains_action" in req.extra:
            return game.fx.can_gain_actions(game.turn) and any(c.can_attack or c.is_scheme for c in rest)
        return req.extra["cancels"] > 0 and keep_value(junk, hand) <= CANCEL_MAX_KEEP

    @staticmethod
    def _returns_card_pays(game: Game, req: ChoiceRequest) -> bool:
        """The card just played comes back to the hand for one card of the hand: worth it while the card that comes back is
        worth more to keep than the least useful card of the hand that pays for it."""
        hand = game.players[req.player].hand
        card = game.cards_by_id(req.player).get(req.extra["returns_card"])
        if not hand or card is None:
            return False
        junk = min(hand, key=lambda c: (keep_value(c, hand), c.card_id))
        return keep_value(card, [*hand, card]) > keep_value(junk, hand) + RETURN_MARGIN

    def _discard_or_take(self, game: Game, req: ChoiceRequest) -> bool:
        """Remove A Painful Memory's "discard it or take N": the named cards are the bot's own and known, so the
        price of each answer is exact (the simulation cannot run the damage, which names the combat's opposing
        fighter). True (discard) when the hit points the damage costs outweigh what the cards are worth in hand;
        a card that Wildfire returns costs nothing to discard."""
        me, hand = req.player, game.players[req.player].hand
        named = [c for c in hand if c.card_id in req.extra["discards"]]
        price = sum(0.0 if bounces_back(game, me, c) else keep_value(c, hand) for c in named)
        f = game.fighters[req.extra["else_fighter"]]
        return -self.hp_change(f, f.hp - req.extra["else_damage"], me, game) > price

    # ------------------------------------------------------------------ clones and evaluation
    def _base(self, game: Game, req: ChoiceRequest) -> Game:
        rng = random.Random(f"{self.seed}:{game.turn_no}:{req.player}:{req.card_id}:{req.key}")
        return blind_clone(game, req.player, rng)

    def _simulate(self, base: Game, ops: list, card, owner: int, label: str, me: int) -> float | None:
        """Evaluation after `ops` on a copy of `base`; None when the ops cannot be run out of their context (a
        combat op outside a combat, a rule the clone breaks, a pending phase). Anything else is a bug and surfaces."""
        if not ops:
            return self.evaluate(base, me)
        g = base.clone()
        g.rng = random.Random(0)
        g.controllers = {0: _SimulationController(), 1: _SimulationController()}
        try:
            ctx = Ctx(owner=owner, this_fid=g.hero(owner).fid, card_id=card.card_id if card else None, moment=label)
            run = EffectRun(copy.deepcopy(ops), ctx, label="sim")
            run.run(g, _SimChooser(self))
        except (RuleError, EffectError, NotImplementedError):
            return None
        return self.evaluate(g, me)

    def evaluate(self, g: Game, me: int) -> float:
        """The bot's view of `g`: material (hit points by weight, the ONGOING in play), the cards in hand that the hand
        limit will leave there (`kept_hand_value`), deck clock and position."""
        if g.winner is not None:
            return SIM_WIN if g.winner == me else -SIM_WIN
        score = self.material(g, me)
        mine = g.players[me]
        score += kept_hand_value(g, me)
        if mine.deck and bounces_back(g, me, mine.deck[-1]):      # it returns at the start of the turn (Wildfire)
            score += keep_value(mine.deck[-1], mine.hand) + BOUNCE_BONUS
        score -= CARD_FLAT * len(g.players[1 - me].hand)
        score -= DECK_SCARCITY.get(len(mine.deck), 0.0)
        ai = self.medusa(me)
        try:
            score += ai.position_value(g, Model(g, me))
        except (KeyError, StopIteration):       # a hero down or off the board: material already says it
            pass
        return score

    @staticmethod
    def material(g: Game, me: int) -> float:
        """Hit points on the board by the evaluation's weights, plus what each side's ONGOING is worth."""
        score = 0.0
        for f in g.fighters.values():
            if not f.alive:
                continue
            if f.owner == me:
                score += (W_MEDUSA_HP if f.hero else HARPY_VALUE) * f.hp
            else:
                score -= (W_HERO if f.hero else W_SIDEKICK) * f.hp
        return score + W_MEDUSA_HP * ongoing.worth(g, me) - W_HERO * ongoing.worth(g, 1 - me)

    @staticmethod
    def material_delta(before: Game, after: Game, me: int) -> float:
        """What `me` gained from `before` to `after` in hit points, kills included (`hp_change`), and in the ONGOING
        slots. A hero's death is not counted here: the caller reads `after.winner`."""
        delta = 0.0
        for fid, f in before.fighters.items():
            now = after.fighters[fid]
            if f.alive and (now.alive or not now.hero):
                delta += EffectAI.hp_change(f, now.hp if now.alive else 0, me, before)
            elif not f.alive and now.alive:
                delta += (HARPY_VALUE if now.owner == me else -W_SIDEKICK) * now.hp + (1 if now.owner == me else -1) * kill_value(after, now)
        delta += W_MEDUSA_HP * (ongoing.worth(after, me) - ongoing.worth(before, me))
        delta -= W_HERO * (ongoing.worth(after, 1 - me) - ongoing.worth(before, 1 - me))
        return delta

    # ------------------------------------------------------------------ a whole scheme, simulated
    def scheme_outcome(self, game: Game, card, me: int, fid: str | None = None) -> Game | None:
        """The game after `me` plays `card` (a scheme) on a blind clone, deciding inside with these same rules: what
        the heuristic values a scheme by. None when the card cannot be played there."""
        rng = random.Random(f"{self.seed}:{game.turn_no}:{me}:{card.card_id}:scheme")
        g = blind_clone(game, me, rng)
        card = next(c for c in g.players[me].hand if c.card_id == card.card_id)
        chooser = _SimChooser(self)
        g.pre_play_signature = play_signature(g, me, card)       # `MedusaAI.scheme_changed_nothing` compares to it
        try:
            if g.play_scheme(me, g.fighters[fid] if fid else g.hero(me), card, choosers={0: chooser, 1: chooser}) is not None:
                return None
        except (RuleError, EffectError, NotImplementedError):
            return None
        return g

    # ------------------------------------------------------------------ the op behind a request
    @staticmethod
    def _locate(game: Game, req: ChoiceRequest):
        """(op, card, owner, moment) for the card effect that asked, found through the request key
        `moment/path:ask`; None for anything that is not a card moment (ability triggers, unknown cards)."""
        if req.card_id is None or "/" not in req.key:
            return None
        card = None if req.card_owner is None else game.card_of(req.card_id, req.card_owner)
        found = [] if card is None else [(req.card_owner, card)]       # decks share CardIDs: the request names the owner
        label, _, rest = req.key.partition("/")
        segs = rest.rsplit(":", 1)[0].split("/")
        for owner, card in found:
            try:
                node = load_effects(game.players[owner].hero.slug).moment_ops(card.title, label)
                for seg in segs:
                    seg = seg.split("@")[0]
                    node = node[int(seg)] if isinstance(node, list) else node[seg]
            except Exception:
                continue
            if isinstance(node, dict):
                return node, card, owner, label
        return None
