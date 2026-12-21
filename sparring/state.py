from __future__ import annotations

import random
from dataclasses import dataclass, field, replace
from typing import Callable

from .board import Board
from .cards import Card, can_be_boost
from .controller import Controller
from . import enraged, foot, heart, off_board, pack, tracks, tricks, vengeance
from .effects import inventions, ongoing, table
from .effects.state import EffectState, default_dsl_heroes
from .heroes import DEFAULT_HAND_LIMIT, DEFAULT_START_HAND, HeroDef, load_hero
from .i18n import t

HAND_LIMIT = DEFAULT_HAND_LIMIT       # the defaults; a hero's own sizes are `Game.start_hand` / `Game.hand_cap`
START_HAND = DEFAULT_START_HAND
EXHAUST_DAMAGE = 2
DETECTIVE = "OCCULT DETECTIVE"      # names of Hellboy's forms exactly as in data/heroes/hellboy.json
ANUNG = "ANUNG UN RAMA"             # (the session's announcements use them; the rule lives in the data)
DEFAULT_HEROES = ("medusa", "hellboy")     # (bot hero, human hero)


class RuleError(Exception):
    pass


@dataclass
class Fighter:
    fid: str
    name: str
    owner: int
    hero: bool
    hp: float
    max_hp: int
    move: int
    ranged: bool
    pos: int | None = None
    alive: bool = True
    died_at: int | None = None     # space where it fell: an HP mistake is undone by putting it back there
    reach: int = 0                 # attacks anyone up to this many spaces away, zones ignored (Bullseye: 5); 0 = the usual rule
    large: bool = False            # a large fighter (T. Rex): its base covers two adjacent spaces, `pos` (the head) and `tail`
    tail: int | None = None        # the second space of a large fighter on the board (None for any other, and while it is off the board)
    off_board: bool = False        # taken off the board by an effect but NOT defeated (Elektra's first life, sparring/off_board.py): alive False, pos None


@dataclass
class KnownHand:
    """What a player knows about the RIVAL's hand and deck top, learned only through card effects.

    Only legitimately seen cards enter (`observe`, `add`, `set_top`), never the real human hand. Every seen card is
    forgotten (`forget`) when it leaves the rival hand by any route; `Game.card_left_hand` is the single place that
    does it, so a seen card that is gone is never counted as playable. Search (F09) samples the hidden hand with
    `Game.hidden_hand`: the known cards fixed and the rest drawn from the multiset of cards not seen in a public pile.

    Three levels of certainty:
    - `seen`: certainly in the rival hand (looked at, or revealed).
    - `possible` with `possible_lo`..`possible_hi`: cards that were seen but may have left face down (Glimpse Of
      Hell, Pyrotechnics, Pact Of Secrecy); between lo and hi of them are still in the hand. They stay in the
      sampling pool, no longer as certainty.
    - `top_of_deck`: the rival deck's known prefix, top first (Every Possible Angle puts a chosen card on top)."""
    seen: list[int] = field(default_factory=list)       # CardID of the seen cards still in the rival hand
    turn_no: int | None = None                          # turn when it was looked at (information ages)
    possible: list[int] = field(default_factory=list)   # seen cards that may have left face down
    possible_lo: int = 0
    possible_hi: int = 0
    top_of_deck: list[int] = field(default_factory=list)
    foreign: list[int] = field(default_factory=list)   # Loki: CardIDs of HIS OWN TRICKs that lie in the rival's hand (public: played or discarded face up); never the rival's ids
    public_top_to_holder: int | None = None  # explicit shared reveal/placement only

    def observe(self, cards: list[Card], turn_no: int) -> None:
        """Replaces what was known: a new look is the complete snapshot of the hand at that moment."""
        self.seen = [c.card_id for c in cards]
        self.possible, self.possible_lo, self.possible_hi = [], 0, 0
        self.turn_no = turn_no if self.seen else None

    def add(self, card: Card, turn_no: int) -> None:
        """A concrete card came into view in the rival hand (Wildfire: the burning card returns). Card ids are one per copy, so an id
        already seen is not counted twice (a known deck top that still named a card seen in hand made the search deal it twice)."""
        if card.card_id not in self.seen:
            self.seen.append(card.card_id)
        if self.turn_no is None:
            self.turn_no = turn_no

    def forget(self, card: Card) -> bool:
        """Discounts ONE copy of that card (two Second Shot seen, one played: one left). True if it was known."""
        if card.card_id in self.foreign and "trick" in card.tags:        # one of Loki's TRICKs, never one of the rival's own cards with the same id
            self.foreign.remove(card.card_id)
            return True
        try:
            self.seen.remove(card.card_id)
            found = True
        except ValueError:
            found = False
        if not found and card.card_id in self.possible:     # it was in the hand: one fewer of the possible ones
            self.possible.remove(card.card_id)
            self.possible_lo, self.possible_hi = max(0, self.possible_lo - 1), max(0, self.possible_hi - 1)
            found = True
            self._settle()
        if not self.seen and not self.possible:
            self.turn_no = None
        return found

    def degrade(self, removed: int, hand_after: int) -> None:
        """`removed` cards left the rival hand face down (it now has `hand_after`): which ones is unknown, so
        everything seen becomes "possible" with the count bounds that follow."""
        pool = self.seen + self.possible
        if not pool or removed <= 0:
            return
        certain = len(self.seen) + self.possible_lo
        in_hand_max = len(self.seen) + self.possible_hi
        self.possible = pool
        self.possible_lo = max(0, certain - removed)
        self.possible_hi = max(self.possible_lo, min(len(pool), hand_after, in_hand_max))
        self.seen = []
        self._settle()

    def _settle(self) -> None:
        """Bounds that pin the set down: all of them certainly in (promote), none in (drop)."""
        n = len(self.possible)
        self.possible_hi = min(self.possible_hi, n)
        self.possible_lo = min(self.possible_lo, self.possible_hi)
        if self.possible_hi == 0:
            self.possible, self.possible_lo = [], 0
        elif self.possible_lo == n:
            self.seen, self.possible, self.possible_lo, self.possible_hi = self.seen + self.possible, [], 0, 0

    def clear(self) -> None:
        self.seen, self.turn_no = [], None
        self.possible, self.possible_lo, self.possible_hi = [], 0, 0

    def foreign_cards(self, own: "PlayerState") -> list[Card]:
        """Loki's TRICKs known to lie in the rival's hand, as cards of `own` (the viewer's own deck)."""
        by_id = {c.card_id: c for c in own.full_set}
        return [by_id[i] for i in self.foreign if i in by_id]

    # ---- known deck top
    def set_top(self, ids: list[int], *, visible_to_holder:bool=False) -> None:
        self.top_of_deck = list(ids)
        self.public_top_to_holder = ids[0] if ids and visible_to_holder else None

    def push_top(self, ids: list[int]) -> None:
        """`ids` (top first) were put on top of the deck in plain sight."""
        self.top_of_deck = list(ids) + self.top_of_deck
        if ids:
            self.public_top_to_holder=None

    def drop_top(self, card_id: int) -> None:
        """A card left the deck by a route that is not a draw: it is no longer part of the known prefix."""
        if card_id in self.top_of_deck:
            self.top_of_deck.remove(card_id)
        if card_id==self.public_top_to_holder:
            self.public_top_to_holder=None

    def clear_top(self) -> None:
        self.top_of_deck = []
        self.public_top_to_holder=None

    def drawn(self, card: Card, turn_no: int) -> None:
        """The rival drew `card`; if it was the known top, it is now a seen card in their hand."""
        self.public_top_to_holder=None
        if self.possible:        # a blind draw may bring back one of them; the identity is not looked at
            self.possible_hi = min(len(self.possible), self.possible_hi + 1)
        if not self.top_of_deck:
            return
        if self.top_of_deck[0] == card.card_id:
            self.top_of_deck.pop(0)
            self.add(card, turn_no)
        else:
            self.top_of_deck = []        # an unknown card was on top: the known prefix cannot be trusted

    def cards(self, rival: "PlayerState") -> list[Card]:
        """The seen cards that can still be in the rival hand. Defends against routes that move cards without
        notice (table reconciliation, adoption): what is already in their discard (public) is out, per copy. It
        never looks at the rival hand or deck."""
        return self._resolve(self.seen, rival)

    def possible_cards(self, rival: "PlayerState") -> list[Card]:
        return self._resolve(self.possible, rival)

    def top(self, rival: "PlayerState") -> list[Card]:
        """The known prefix of the rival deck as cards, top first."""
        by_id = {c.card_id: c for c in rival.full_set}
        return [by_id[i] for i in self.top_of_deck if i in by_id]

    @staticmethod
    def _resolve(ids: list[int], rival: "PlayerState") -> list[Card]:
        by_id = {c.card_id: c for c in rival.full_set}
        public = {c.card_id for c in rival.gone}
        return [by_id[i] for i in ids if i in by_id and i not in public]

    def copy(self) -> "KnownHand":
        return KnownHand(list(self.seen), self.turn_no, list(self.possible), self.possible_lo, self.possible_hi,
                         list(self.top_of_deck), list(self.foreign), self.public_top_to_holder)

    def is_empty(self) -> bool:
        return not (self.seen or self.possible or self.top_of_deck or self.foreign)

    def to_dict(self) -> dict:
        """Only what is non-empty, so a game that never looked at a hand saves byte-identical to before."""
        out: dict = {}
        if self.seen:
            out["seen"] = list(self.seen)
        if self.seen or self.possible:
            out["turn_no"] = self.turn_no
        if self.possible:
            out["possible"] = {"ids": list(self.possible), "lo": self.possible_lo, "hi": self.possible_hi}
        if self.top_of_deck:
            out["top"] = list(self.top_of_deck)
            if self.public_top_to_holder==self.top_of_deck[0]:
                out["public_top_to_holder"]=self.public_top_to_holder
        if self.foreign:
            out["foreign"] = list(self.foreign)
        return out

    @classmethod
    def from_dict(cls, raw: dict | None) -> "KnownHand":
        raw = raw or {}
        poss = raw.get("possible") or {}
        return cls([int(i) for i in raw.get("seen", [])], raw.get("turn_no"), [int(i) for i in poss.get("ids", [])],
                   int(poss.get("lo", 0)), int(poss.get("hi", 0)), [int(i) for i in raw.get("top", [])],
                   [int(i) for i in raw.get("foreign", [])],
                   int(raw["public_top_to_holder"]) if raw.get("public_top_to_holder") is not None else None)


@dataclass
class PlayerState:
    hero: HeroDef
    deck: list[Card]
    full_set: list[Card]
    hand: list[Card] = field(default_factory=list)
    discard: list[Card] = field(default_factory=list)
    known: KnownHand = field(default_factory=KnownHand)   # what THIS player knows of the rival's hand
    tucked: list[Card] = field(default_factory=list)      # inventions tucked under the hero card (Donatello): public, in force
    removed: list[Card] = field(default_factory=list)     # removed from the game: public and gone for good

    @property
    def hero_name(self) -> str:
        return self.hero.name

    @property
    def gone(self) -> list[Card]:
        """Every card of the set that is public and in no hidden pile: the discard pile, the tucked inventions and the
        cards removed from the game. What the rival's unseen pool and the deck count leave out."""
        if not (self.tucked or self.removed):
            return self.discard
        return self.discard + self.tucked + self.removed


class Game:
    def __init__(self, board: Board, fighters: list[Fighter], players: list[PlayerState], rng: random.Random,
                 controllers: dict[int, Controller] | None = None, first: int = 0,
                 start_spaces: dict[int, int] | None = None):
        self.board = board
        self.fighters = {f.fid: f for f in fighters}
        self.players = players
        self.rng = rng
        self.controllers = controllers or {}
        self.start_spaces = start_spaces or {}
        self.turn = first
        self.turn_no = 1
        self.actions_left = 2
        self.kite_floor: int | None = None          # Pandora's R4 (`ai_pandora_cards`): the slack she had right after the Forged she played this turn; None before it and on every other turn
        self.free_attacks: list[str | None] = []   # of those actions, the ones only an attack can spend (Wyatt Earp): the fid they must attack, None = anyone
        self.attack_grants = 0                     # how many free actions to attack were ever granted (the session tells a new grant from a repeated End action)
        self.winner: int | None = None
        self.bot_player: int | None = None     # who the bot plays: its not yet coded effects are not resolved by the human
        self.effect_shield: dict[int, int] = {}
        self.hazard_taken: set[str] = set()    # fighters already hurt by a hazard edge this turn (once per turn in all)
        self.hazard_hits: list[tuple[str, tuple[int, int], float, float]] = []  # (fighter, edge, damage dealt, hp before) not yet announced
        self.hazard_hook = None      # called after a walk that hurt someone (the session announces and writes the dials)
        self.placing: set[str] = set()      # fighters a table player puts down by hand now: a new position read for them is a placement
        self.hand_moves: dict[str, dict] = {}   # fighter -> {"steps", "up_to", "through"}: what an effect lets the table player walk by hand; the session checks the position it reads against it
        self.drawn = [0, 0]
        self.draw_events = [0, 0]      # cards drawn since the start, never reset (`drawn` is: the deal settles it); for the game log
        self.phantom_draws = 0   # draws the AI expects when simulating (unknown cards), never in a real game
        # the live session's reader of a hand `look_hand` wants (the real table hand, D3); None = the engine's hand.
        # Never copied into clones: a simulation determinizes and must not read the table.
        self.hand_reader: Callable[[int], list[Card]] | None = None
        # the same for the top card of the table player's real deck (The future of Ninjutsu): its CardID or None; never in clones
        self.deck_reader: Callable[[int], int | None] | None = None
        # the cards the table player really holds in their hand (a condition on its size, Daredevil's ability: the engine's
        # hand is a virtual one that may lag a read behind); None = the engine's hand. Never in clones.
        self.hand_counter: Callable[[int], int | None] | None = None
        self.log: list[str] = []
        self.fx = EffectState()    # DSL interpreter state and hooks (docs/effects-dsl.md); inert unless fx.dsl_heroes
        self.fx.dsl_heroes = default_dsl_heroes(self)   # the bot is not known yet: Game.new recomputes it
        self.fx.attach(self)

    @classmethod
    def new(cls, board: Board, seed: int, controllers: dict[int, Controller] | None = None,
            bot_player: int = 0, starts: tuple[str, str] = ("1", "2"),
            heroes: tuple[str, str] = DEFAULT_HEROES, card_shifts: tuple[int, int] = (0, 0)) -> "Game":
        """`heroes`: (slug of `bot_player`'s hero, slug of the other); each comes from data/heroes/<slug>.json.
        `starts`: starting space of each one's map, in that same order.
        `card_shifts`: CardID shift of each one's deck, in that same order (TTS renumbered its DeckID)."""
        rng = random.Random(seed)
        other = 1 - bot_player
        defs = {bot_player: load_hero(heroes[0]), other: load_hero(heroes[1])}
        if {f.fid for f in defs[bot_player].fighters()} & {f.fid for f in defs[other].fighters()}:     # also the two variants of one hero (Yennefer & Triss)
            raise RuleError(t("err.same_hero", slug=heroes[0]))
        players: list[PlayerState | None] = [None, None]
        shifts = {bot_player: card_shifts[0], other: card_shifts[1]}
        for owner, h in defs.items():
            players[owner] = PlayerState(h, [], h.deck(shifts[owner]))
        start_spaces = {bot_player: board.starts[starts[0]], other: board.starts[starts[1]]}
        fighters, taken = [], set()
        for owner in (bot_player, other):
            for spec in defs[owner].fighters():
                if not spec.on_board:       # starts in reserve: off the board until an effect summons it
                    fighters.append(Fighter(spec.fid, spec.name, owner, spec.hero, spec.hp, spec.hp, spec.move,
                                            spec.ranged, None, alive=False, reach=spec.reach, large=spec.large))
                    continue
                pos = board.nearest_free(start_spaces[owner], taken, zone_of=start_spaces[owner])
                taken.add(pos)
                tail = board.nearest_free(pos, taken, zone_of=pos, adjacent_to=pos) if spec.large else None
                if tail is not None:
                    taken.add(tail)
                fighters.append(Fighter(spec.fid, spec.name, owner, spec.hero, spec.hp, spec.hp, spec.move,
                                        spec.ranged, pos, reach=spec.reach, large=spec.large, tail=tail))
        for p in players:
            p.deck = list(p.full_set)
            rng.shuffle(p.deck)
        game = cls(board, fighters, players, rng, controllers, first=rng.randrange(2), start_spaces=start_spaces)
        game.bot_player = bot_player
        game.fx.dsl_heroes = default_dsl_heroes(game)
        for pl in (0, 1):
            game.draw(pl, game.start_hand(pl), log=False)
        game.drawn = [0, 0]
        return game

    def clone(self) -> "Game":
        g = Game.__new__(Game)
        g.board, g.rng, g.controllers, g.start_spaces = self.board, self.rng, self.controllers, self.start_spaces
        g.fighters = {k: replace(f) for k, f in self.fighters.items()}
        g.players = [PlayerState(p.hero, list(p.deck), p.full_set, list(p.hand), list(p.discard), p.known.copy(),
                                 list(p.tucked), list(p.removed))
                     for p in self.players]
        g.turn, g.turn_no, g.actions_left, g.winner = self.turn, self.turn_no, self.actions_left, self.winner
        g.free_attacks, g.attack_grants = list(self.free_attacks), self.attack_grants
        g.kite_floor = self.kite_floor
        g.bot_player = self.bot_player
        g.effect_shield = dict(self.effect_shield)
        g.hazard_taken, g.hazard_hits = set(self.hazard_taken), []
        g.placing, g.hazard_hook = set(self.placing), None      # a clone never announces
        g.hand_moves = {fid: dict(m) for fid, m in self.hand_moves.items()}
        g.drawn = [0, 0]
        g.draw_events = [0, 0]
        g.phantom_draws = self.phantom_draws
        g.hand_reader = None                   # a clone never reads the table: it looks at its determinized hand
        g.deck_reader = None
        g.hand_counter = None
        g.log = []
        g.fx = self.fx.copy()
        g.fx.attach(g)
        return g

    # queries
    def own(self, player: int, alive_only: bool = True) -> list[Fighter]:
        return [f for f in self.fighters.values() if f.owner == player and (f.alive or not alive_only)]

    def foes(self, player: int) -> list[Fighter]:
        return self.own(1 - player)

    def hero(self, player: int) -> Fighter:
        """The owner's hero fighter. The hero of a team (the Raptors) falls without ending the game while a team member stands: the
        first of them then takes his place (`Fighter.hero`), here as well for a game loaded from a save that does not keep the flag."""
        hero = next(f for f in self.fighters.values() if f.owner == player and f.hero)
        if not hero.alive and self.players[player].hero.team:
            self._succeed(hero)
            hero = next(f for f in self.fighters.values() if f.owner == player and f.hero)
        return hero

    def _succeed(self, fallen: Fighter) -> None:
        """A team's hero fell: the first team member still standing becomes the hero fighter (nobody when none stands)."""
        heir = next((f for f in self.own(fallen.owner) if f is not fallen), None)
        if heir is not None:
            fallen.hero, heir.hero = False, True

    def hero_named(self, name: str) -> Fighter:
        return next(f for f in self.fighters.values() if f.hero and f.name == name)

    def hero_def(self, player: int) -> HeroDef:
        return self.players[player].hero

    def card_of(self, card_id: int, owner: int) -> Card | None:
        """The card `card_id` of `owner`'s deck. Never look a card up by its bare CardID: Medusa and the TMNT heroes share
        17600-17629, so an id means a card only together with the player it belongs to (docs/card-identity.md). The
        rival's deck is the fallback, for a card that changed hands (a card taken from the rival's discard pile)."""
        for p in (self.players[owner], self.players[1 - owner]):
            for c in p.full_set:
                if c.card_id == card_id:
                    return c
        return None

    def cards_by_id(self, owner: int) -> dict[int, Card]:
        """CardID -> card for a request about `owner`'s cards: both decks, `owner`'s own winning where ids collide."""
        out = {c.card_id: c for c in self.players[1 - owner].full_set}
        out.update((c.card_id, c) for c in self.players[owner].full_set)
        return out

    def start_hand(self, player: int) -> int:
        """Cards of the opening hand (and of a mulligan): 5, or what the hero's card says (Michelangelo: 3)."""
        return self.players[player].hero.hand_start

    def hand_cap(self, player: int) -> int:
        """Most cards `player` keeps at the end of the turn: 7, or what the hero's card says (Michelangelo: 3)."""
        return self.players[player].hero.hand_max

    def occupied(self, player: int) -> set[int]:
        return {c for f in self.own(player) for c in self.cells(f)}

    @staticmethod
    def cells(fighter: Fighter) -> tuple[int, ...]:
        """The spaces a fighter covers: its own, plus the tail's for a large fighter (the head first); empty off the board."""
        if fighter.pos is None:
            return ()
        return (fighter.pos,) if fighter.tail is None else (fighter.pos, fighter.tail)

    def reaches(self, attacker: Fighter, target: Fighter) -> bool:
        """`attacker` is in reach of `target`: from any space either covers (a large fighter hits and is hit through head or tail)."""
        return (any(self.board.can_reach_target(a, b, attacker.ranged, attacker.reach)
                    for a in self.cells(attacker) for b in self.cells(target))
                or foot.exposed(self, attacker.owner, target))        # Shredder: a rival fighter next to one of his Foot soldiers is a target from anywhere

    def shares_zone(self, a: Fighter, b: Fighter) -> bool:
        """The two fighters stand in a common zone, counting both spaces of a large one."""
        return any(self.board.share_zone(x, y) for x in self.cells(a) for y in self.cells(b))

    def next_to(self, a: Fighter, b: Fighter) -> bool:
        """The two fighters are adjacent, counting both spaces of a large one."""
        return any(self.board.adjacent(x, y) for x in self.cells(a) for y in self.cells(b))

    def zone_mates(self, fighter: Fighter) -> list[Fighter]:
        return [f for f in self.fighters.values() if f.alive and f is not fighter and self.shares_zone(fighter, f)]

    def counter(self, player: int, name: str) -> int:
        """Hero counter (Hellboy: destinies): cards with its tag in its pile (`rival_hand`: in the rival's hand, Loki's TRICKs)."""
        c = self.players[player].hero.counters[name]
        pile = self.players[player].discard if c.pile == "discard" else self.players[1 - player].hand
        return sum(1 for card in pile if c.tag in card.tags)

    def counters(self, player: int) -> dict[str, int]:
        return {name: self.counter(player, name) for name in self.players[player].hero.counters}

    def maneuver_bonus(self, player: int, boost: Card | None = None, *, public: bool = False) -> int:
        """Spaces the hero's ability adds to each of `player`'s fighters in a Maneuver (Sinbad's VOYAGE cards); `boost` is the card
        a planner is about to spend, not yet in the discard pile."""
        from .effects.maneuver import maneuver_bonus
        return maneuver_bonus(self, player, boost, public=public)

    def planned_maneuver_extra(self, player: int, boost: Card | None = None, *, public: bool = False) -> int:
        """Extra steps at the moment of planning, before the BOOST is spent."""
        card_extra = boost.boost + self.fx.boost_bonus(player) if boost is not None else 0
        return card_extra + self.maneuver_bonus(player, boost, public=public)

    def destiny_count(self, player: int) -> int:
        return self.counter(player, "destiny") if "destiny" in self.players[player].hero.counters else 0

    def form(self, player: int) -> str | None:
        forms = self.players[player].hero.forms
        if forms is None:
            return None
        if forms.cycle:         # Moon Knight's identities: the position in the cycle is an ability counter, not a pile count
            return forms.of(self.fx.counter_value(player, forms.counter, 0))
        return forms.of(self.counter(player, forms.counter))

    def triggers(self, player: int, when: str) -> list[dict]:
        """Hero triggers active now: those of that moment whose form (if they require one) is the current one."""
        form = self.form(player)
        return [t for t in self.players[player].hero.triggers
                if t.get("when") == when and t.get("form", form) == form]

    def attack_bonus_parts(self, fighter: Fighter, target: Fighter | None = None) -> list[tuple[int, str]]:
        """(bonus, tag) of each active attack passive of the hero (Hellboy in ANUNG UN RAMA: (2, 'ANUNG UN RAMA')),
        plus the board's high ground when the `target` it hits is known."""
        parts = (self.players[fighter.owner].hero.attack_bonuses(self.form(fighter.owner), fighter.hero,
                                                                  self.fx.maneuvered(fighter.owner))
                 + self.combat_bonus_parts(fighter.owner) + inventions.bonus_parts(self, fighter.owner, "attack")
                 + enraged.bonus_parts(self, fighter.owner) + pack.bonus_parts(self, fighter, target)
                 + vengeance.bonus_parts(self, fighter) + heart.bonus_parts(self, fighter))
        high = self.board.attack_bonus(fighter.pos, target.pos) if target is not None else 0
        return parts + [(high, t("cf.high_ground"))] if high else parts

    def defense_bonus_parts(self, player: int) -> list[tuple[int, str]]:
        """(bonus, label) added to the card `player` defends with: the hero's own passive (Moon Knight as Mr. Knight), the live ONGOING and the tucked inventions."""
        return (self.players[player].hero.defense_bonuses(self.form(player)) + self.combat_bonus_parts(player)
                + inventions.bonus_parts(self, player, "defense") + enraged.bonus_parts(self, player))

    def defense_bonus_total(self, player: int) -> int:
        return sum(n for n, _ in self.defense_bonus_parts(player))

    @property
    def combat_bonus(self) -> list[list[tuple[int, str]]]:
        """(bonus, label) of each player's live ONGOING, to ALL their combat cards: a view over `fx.ongoing`."""
        return [self.combat_bonus_parts(0), self.combat_bonus_parts(1)]

    @combat_bonus.setter
    def combat_bonus(self, sides) -> None:
        ongoing.set_legacy_all(self, sides)

    def add_combat_bonus(self, player: int, n: int, label: str) -> str | None:
        """A scheme with ONGOING "add n to the value of your combat cards" enters play. Ivan's ruling (28/10): only one
        active ONGOING per player, the new one replaces the old. Returns the label of the replaced one (or None)."""
        return ongoing.set_legacy(self, player, n, label)

    def combat_bonus_parts(self, player: int) -> list[tuple[int, str]]:
        """(bonus, label) of `player`'s live ONGOING (at most one)."""
        return ongoing.bonus_parts(self, player)

    def combat_bonus_total(self, player: int) -> int:
        return sum(n for n, _ in self.combat_bonus_parts(player))

    def attack_bonus(self, fighter: Fighter, target: Fighter | None = None) -> int:
        """Bonus of `fighter`'s NEXT attack (used by the AI to measure threats; with `target`, the high ground too). A scheme's ONGOING expires when its
        owner's turn begins: if it is not their turn now, that bonus no longer reaches their next attack."""
        passives = self.players[fighter.owner].hero.attack_bonus(self.form(fighter.owner), fighter.hero,
                                                                 self.fx.maneuvered(fighter.owner))
        tucked = (sum(n for n, _ in inventions.bonus_parts(self, fighter.owner, "attack")) + enraged.bonus_total(self, fighter.owner)
                  + sum(n for n, _ in pack.bonus_parts(self, fighter, target))
                  + sum(n for n, _ in vengeance.bonus_parts(self, fighter)) + sum(n for n, _ in heart.bonus_parts(self, fighter)))
        high = self.board.attack_bonus(fighter.pos, target.pos) if target is not None else 0
        return passives + tucked + high + (self.combat_bonus_total(fighter.owner) if self.turn == fighter.owner else 0)

    def combat_damage_taken(self, victim: Fighter, blow: float) -> float:
        """The combat damage `victim` really takes from a blow of `blow` points: the hero's ability may take some off
        (Luke Cage: 2 less); never below 0."""
        return max(0, blow - self.fx.combat_damage_reduction(victim)) if blow > 0 else blow

    def passable_enemy_spaces(self, fighter: Fighter, through_enemies) -> frozenset[int]:
        """The rival spaces `fighter` may cross without ending there when `through_enemies` is "sidekicks" (a move "through
        sidekicks": Tomoe Gozen's Lord Kiso's Final Stand); empty for False and for True (which crosses every rival)."""
        if through_enemies != "sidekicks":
            return frozenset()
        return frozenset(f.pos for f in self.foes(fighter.owner) if not f.hero)

    def legal_moves(self, fighter: Fighter, steps: int, through_enemies: bool | str = False, over_tracks: bool = False) -> set[int]:
        """`through_enemies`: False, True (any rival may be crossed) or "sidekicks" (only the rivals' sidekicks). The spaces with a track
        token are not counted for John Henry (his ability); `over_tracks` (Power Through) frees the walk only for him too."""
        if not self.fx.can_move(fighter):
            return {fighter.pos}
        if fighter.large and fighter.tail is not None:
            return {head for head, _ in self.large_moves(fighter, steps, through_enemies is True)}
        return self.board.reachable(fighter.pos, steps, self.occupied(fighter.owner) - {fighter.pos},
                                    self.occupied(1 - fighter.owner), through_enemies is True,
                                    self.passable_enemy_spaces(fighter, through_enemies), tracks.free_spaces(self, fighter, over_tracks))

    def large_moves(self, fighter: Fighter, steps: int, through_enemies: bool = False) -> dict[tuple[int, int], int]:
        """The (head, tail) a large fighter can end on, with the space it started moving from (`Board.large_moves`): a rival can be crossed
        only if `through_enemies`; no fighter else is on the two end spaces."""
        foes = self.occupied(1 - fighter.owner)
        others = foes | {c for f in self.own(fighter.owner) if f is not fighter for c in self.cells(f)}
        return self.board.large_moves(self.cells(fighter), steps, set() if through_enemies else foes, others)

    def large_end(self, fighter: Fighter, dest: int, steps: int, through_enemies: bool = False,
                  tail: int | None = None) -> tuple[tuple[int, int], int]:
        """((head, tail), origin) of the move of a large fighter that puts its head on `dest`; `tail` picks one of the legal tails (the human's
        move read from the table), otherwise the first one in the order of `Board.large_moves` (starting from the head, the lowest tail)."""
        ends = self.large_moves(fighter, steps, through_enemies)
        options = [(end, origin) for end, origin in ends.items() if end[0] == dest and (tail is None or end[1] == tail)]
        if not options:
            raise RuleError(t("err.illegal_move", fid=fighter.fid, dest=dest, steps=steps))
        return min(options, key=lambda o: (o[1] != fighter.pos, o[0][1]))

    def can_attack(self, attacker: Fighter, target: Fighter, card: Card | None = None) -> bool:
        """`card`: the attack played; a card that targets any space while its owner is enraged (Foul Purpose) is not held to the reach."""
        return (attacker.alive and target.alive and attacker.owner != target.owner
                and self.fx.may_attack(attacker.owner)
                and (self.reaches(attacker, target)
                     or (card is not None and enraged.reaches_any_space(self, attacker.owner, card))))

    def can_declare_attack(self, attacker: Fighter, target: Fighter) -> bool:
        """The human names the target before the card is on the table (their hand is virtual): an enraged hero whose deck holds a card
        that targets any space may name a far one, and the Reveal refuses it when the card played does not reach."""
        return self.can_attack(attacker, target) or (
            attacker.alive and target.alive and attacker.owner != target.owner and self.fx.may_attack(attacker.owner)
            and enraged.may_name_any_space(self, attacker.owner))

    # known hand of the rival (effect "look at the hand"): see KnownHand
    def observe_hand(self, viewer: int, cards: list[Card]) -> None:
        """`viewer` has just seen the rival's whole hand through a card effect. The TRICKs of the viewer's own deck that lie there (Loki's) are
        kept apart (`KnownHand.foreign`): their CardIDs may repeat the rival's own cards'."""
        known = self.players[viewer].known
        away = [c for c in cards if tricks.borrowed(self, 1 - viewer, c)]
        known.observe([c for c in cards if c not in away], self.turn_no)
        known.foreign = [c.card_id for c in away]

    def card_left_hand(self, owner: int, card: Card) -> None:
        """A card has left `owner`'s hand (played, discarded, lost): their rival stops counting on it."""
        self.players[1 - owner].known.forget(card)

    def public_outside_hidden(self, player: int) -> list[Card]:
        """Copies that are publicly outside this player's hand and deck."""
        st = self.players[player]
        gone = st.gone
        active_id = self.fx.ongoing_card_id(player)
        if active_id is None:
            return gone
        active = next((c for c in st.full_set if c.card_id == active_id), None)
        return gone if active is None or active in gone else [*gone, active]

    def hidden_hand(self, viewer: int, hand_size: int | None = None) -> tuple[list[Card], list[Card], int]:
        """To sample `viewer`'s rival hand without cheating: (known cards, multiset of candidates
        for the rest, how many are left to draw). The candidates are the rival's cards that are in no
        public pile (discard) nor among the known ones; deck and hand are indistinguishable from outside."""
        rival = self.players[1 - viewer]
        gone = self.public_outside_hidden(1 - viewer)
        known = [c for c in self.players[viewer].known.cards(rival) if c not in gone]
        size = len(rival.hand) if hand_size is None else hand_size
        pool = list(rival.full_set)
        for c in (*gone, *known):
            if c in pool:
                pool.remove(c)
        return list(known), pool, max(0, size - len(known))

    # mutations
    def move_fighter(self, fighter: Fighter, dest: int, steps: int, through_enemies: bool = False, over_tracks: bool = False,
                     tail: int | None = None) -> None:
        """`tail`: where the tail of a large fighter ends (None: the first legal one for the head's `dest`)."""
        if fighter.large and fighter.tail is not None and self.fx.can_move(fighter) and (dest != fighter.pos or tail not in (None, fighter.tail)):
            end, origin = self.large_end(fighter, dest, steps, through_enemies, tail)
            self.walk(fighter, dest, steps, through_enemies, over_tracks, tail=end[1], origin=origin)
            return
        if dest == fighter.pos:
            # staying is a walk that ends where it began: John Henry may have looped over his tracks (his paths)
            tracks.record_walk(self, fighter, dest, dest, self.blocked_spaces(fighter, through_enemies), steps)
            return
        if dest not in self.legal_moves(fighter, steps, through_enemies, over_tracks):
            raise RuleError(t("err.illegal_move", fid=fighter.fid, dest=dest, steps=steps))
        self.walk(fighter, dest, steps, through_enemies, over_tracks)

    def blocked_spaces(self, fighter: Fighter, through_enemies: bool | str = False) -> frozenset[int]:
        """The rival spaces `fighter` cannot walk through on its way."""
        return frozenset() if through_enemies is True else frozenset(self.occupied(1 - fighter.owner)) - self.passable_enemy_spaces(fighter, through_enemies)

    def hazard_edges(self, fighter: Fighter, dest: int, steps: int | None, through_enemies: bool = False,
                     over_tracks: bool = False) -> list[tuple[int, int]]:
        """The hazard edge `fighter` would pay for going to `dest` now: at most one, none if it was already hurt this turn
        (see `Board.hazard_path` for the path assumed)."""
        if not self.board.hazards or fighter.pos is None:
            return []
        return self.board.hazard_path(fighter.pos, dest, steps, self.blocked_spaces(fighter, through_enemies), fighter.fid in self.hazard_taken,
                                      tracks.free_spaces(self, fighter, over_tracks))

    def hazard_damage(self, fighter: Fighter, dest: int, steps: int | None, through_enemies: bool = False, over_tracks: bool = False) -> int:
        """Damage `fighter` would take going to `dest` now: what the bot weighs before it moves."""
        return sum(self.board.hazards[e] for e in self.hazard_edges(fighter, dest, steps, through_enemies, over_tracks))

    def walk(self, fighter: Fighter, dest: int, steps: int | None, through_enemies: bool = False, over_tracks: bool = False,
             tail: int | None = None, origin: int | None = None) -> None:
        """Puts the fighter on `dest` (already known legal) and charges the first hazard edge of its path: a
        fighter takes hazard damage once per turn in all, whoever's turn it is, and the rest of its crossings are free; the damage can defeat it like any other.
        Every way a fighter walks along spaces (maneuver, move effects, a human's move read from the table) comes here."""
        large = fighter.large and fighter.tail is not None
        start = fighter.pos
        if large and origin is not None and origin != fighter.pos:      # it set off from its tail: the walk (and its hazard) begins there
            fighter.pos = origin
        crossed = self.hazard_edges(fighter, dest, steps, through_enemies, over_tracks)
        origin, fighter.pos = start, dest
        if large:
            fighter.tail = tail if tail is not None else start
        blocked = self.blocked_spaces(fighter, through_enemies)
        for edge in crossed:
            self.hazard_taken.add(fighter.fid)
            if fighter.alive:
                before = fighter.hp
                dealt = self.damage(fighter, self.board.hazards[edge], "hazard")
                if dealt:
                    self.hazard_hits.append((fighter.fid, edge, dealt, before))
        tracks.record_walk(self, fighter, origin, dest, blocked, steps)     # John Henry's paths, after the hazard he paid
        if self.hazard_hits and self.hazard_hook is not None:
            self.hazard_hook()
        self.departed(fighter, origin)

    def departed(self, fighter: Fighter, origin: int | None, *, moved: bool = True) -> None:
        """`fighter` has just left space `origin`: the event `left_zone` lets an ability that reacts to it (Tomoe Gozen's ATTACK OF
        OPPORTUNITY) look at the zones. Only a MOVE (a walk, an effect's move, a move read from the table) is a departure: a
        placement or a swap passes `moved=False` and raises nothing (Iván, 2026-11-08)."""
        if origin is not None and fighter.pos is not None and fighter.pos != origin:
            self.fx.note_left(fighter)
        if moved and origin is not None and fighter.alive and fighter.pos is not None and fighter.pos != origin:
            self.fx.emit("left_zone", fighter, origin)

    def place_fighter(self, fighter: Fighter, dest: int, tail: int | None = None) -> None:
        """Puts the fighter on any empty space (a placement, not a move: no path, no range). A large fighter's head goes to `dest` and
        its tail to the adjacent empty space `tail` (None: the nearest one, preferring the head's zone)."""
        if dest == fighter.pos and tail in (None, fighter.tail):
            return
        taken = {c for o in self.fighters.values() if o.alive and o is not fighter for c in self.cells(o)}
        free_tail = None
        if fighter.large and dest in self.board.spaces and tail is None:
            near = self.board.adj[dest] - taken
            free_tail = self.board.nearest_free(dest, taken | {dest}, zone_of=dest, adjacent_to=dest) if near else None
        if (dest not in self.board.spaces or dest in taken or not self.fx.can_move(fighter)
                or (fighter.large and tail is None and free_tail is None)
                or (tail is not None and (tail in taken or tail == dest or not self.board.adjacent(dest, tail)))):
            raise RuleError(t("err.illegal_place", fid=fighter.fid, dest=dest))
        origin, fighter.pos = fighter.pos, dest
        if fighter.large:
            fighter.tail = tail if tail is not None else free_tail
        self.departed(fighter, origin, moved=False)

    def damage(self, fighter: Fighter, n: float, source: str = "effect", by: Fighter | None = None, adjusted: bool = False) -> float:
        """`adjusted`: `n` already went through `fx.adjust_damage` (Yennenga's owner splits the adjusted blow among her fighters)."""
        if not fighter.alive or n <= 0:
            return 0
        if source == "effect" and self.effect_shield.get(fighter.owner) == self.turn_no:
            self.log.append(f"{fighter.fid}: effect damage prevented")
            return 0
        if source == "effect" and fighter.hero and self.players[fighter.owner].hero.effect_immune(self.form(fighter.owner)):
            self.log.append(f"{fighter.fid}: effect damage prevented ({self.form(fighter.owner)})")
            return 0
        n = n if adjusted else self.fx.adjust_damage(fighter, n, source)
        if n <= 0:
            return 0
        fighter.hp -= n
        self.log.append(f"{fighter.fid} -{n} ({fighter.hp:g} hp)")
        self.fx.on_damage(fighter, n, source, by)
        if fighter.hp <= 0:
            self._fall(fighter)
        return n

    def defeat(self, fighter: Fighter) -> None:
        """The fighter is defeated outright, not by taking damage (a price paid with a sidekick: Eredin's Icy Guile): its hit points go
        to 0 and nothing that stops or changes damage applies."""
        if fighter.alive:
            fighter.hp = 0
            self.log.append(f"{fighter.fid} defeated")
            self._fall(fighter)

    def _fall(self, fighter: Fighter) -> None:
        if off_board.intercept_defeat(self, fighter):      # Elektra's first defeat: removed from the board, not defeated, no winner
            return
        fighter.died_at = fighter.pos if fighter.pos is not None else fighter.died_at
        fighter.alive, fighter.pos, fighter.tail = False, None, None
        enraged.sync_move(self, fighter.owner)
        if fighter.hero or self.players[fighter.owner].hero.team:
            if not self.players[fighter.owner].hero.team or not self.own(fighter.owner):
                self.winner = 1 - fighter.owner      # a team (the Raptors) is beaten only when every one of them is defeated
            elif fighter.hero:
                self._succeed(fighter)
        self.fx.emit("fighter_defeated", fighter)

    def remove_from_game(self, player: int, card: Card) -> None:
        """A card of the discard pile leaves the game for good (Donatello's inventions): public, nothing brings it back."""
        self.players[player].discard.remove(card)
        self.players[player].removed.append(card)

    def heal(self, fighter: Fighter, n: int) -> None:
        if fighter.alive:
            fighter.hp = min(fighter.max_hp, fighter.hp + n)

    def draw(self, player: int, n: int = 1, log: bool = True) -> list[Card]:
        p, drawn = self.players[player], []
        if not self.fx.can_draw(player):
            return drawn
        for _ in range(n):
            if not p.deck:
                for f in self.own(player):
                    self.damage(f, EXHAUST_DAMAGE, "exhaustion")
                continue
            card = p.deck.pop(0)
            p.hand.append(card)
            drawn.append(card)
            self.drawn[player] += 1
            self.draw_events[player] += 1
            self.players[1 - player].known.drawn(card, self.turn_no)
        if log and drawn:
            self.log.append(f"P{player} draws {len(drawn)}")
        return drawn

    def take_from_hand(self, player: int, card: Card) -> None:
        """Takes the card out of the hand to play it (combat); it goes to the discard when the combat ends."""
        self.players[player].hand.remove(card)
        self.card_left_hand(player, card)

    def discard_card(self, player: int, card: Card, played: bool = False, cause: str | None = None) -> None:
        """`played`: the card is being used (a scheme), not discarded by an effect: no `card_discarded` event.
        `cause`: why it was discarded when that matters to a trigger ("hand_limit": Wildfire does not return it)."""
        self.take_from_hand(player, card)
        if not played and tricks.borrowed(self, player, card):       # an opponent's TRICK goes back to Loki (MISCHIEF-MONGER), never to this pile
            tricks.discarded(self, player, card, cause)
            return
        self.players[player].discard.append(card)
        if not played:
            self.fx.emit("card_discarded", player, card, "hand", cause)

    def force_discard(self, player: int, n: int, reason: str, source: int | None = None,
                      cause: str | None = None) -> list[Card]:
        """`n` is capped by the cards the player really has left to give: a table player's hand still holds, in the engine's
        copy, the cards they already owe to their discard pile (`table.discards_owed`), and those cannot be discarded twice."""
        hand = self.players[player].hand
        n = min(n, len(hand) - table.discards_owed(self, player))
        if n <= 0:
            return []
        if not self.fx.can_force_discard(player, player if source is None else source):
            return []
        self.fx.emit("force_discard", player, n)
        chosen = self.controllers[player].choose_discard(self, player, n, reason)[:n]
        for c in chosen:
            self.discard_card(player, c, cause=cause)
        return chosen

    def grant_actions(self, n: int) -> None:
        if not self.fx.can_gain_actions(self.turn):
            return
        self.actions_left += n

    def grant_free_attack(self, target: str | None = None) -> bool:
        """"Gain 1 free action to attack" (Wyatt Earp): one more action that only an attack can spend, against `target` (a fighter id)
        if given, else against anyone. False when a rule stops the player from gaining actions."""
        if not self.fx.can_gain_actions(self.turn):
            return False
        self.actions_left += 1
        self.attack_grants += 1
        self.free_attacks.append(target)
        return True

    @property
    def paid_actions(self) -> int:
        """The actions left that any kind of action can spend (`actions_left` less the attack-only ones)."""
        return self.actions_left - len(self.free_attacks)

    def free_attack_for(self, target: str) -> int | None:
        """Index in `free_attacks` of the free action an attack on `target` would spend: the one bound to it first, else a general one."""
        for wanted in (target, None):
            if wanted in self.free_attacks:
                return self.free_attacks.index(wanted)
        return None

    def prune_free_attacks(self, player: int) -> None:
        """The free attacks `player` can no longer use (no card in hand that attacks, nobody to attack them with) are lost, so a loop that
        plays "while actions are left" ends. Only a hand the engine knows (the bot's, a determinized one) can be judged."""
        if not self.free_attacks:
            return
        hand = self.players[player].hand
        usable = [target for target in self.free_attacks if any(
            self.can_declare_attack(f, foe) and any(enraged.may_attack_with(self, player, c) and c.usable_by(f.name)
                                                    and self.attack_card_reaches(f, foe, c) for c in hand)
            for f in self.own(player) for foe in self.foes(player) if target in (None, foe.fid))]
        lost = len(self.free_attacks) - len(usable)
        if lost:
            self.free_attacks = usable
            self.actions_left -= lost

    # turn
    def begin_turn(self, emit: bool = True) -> list[tuple[int, str]]:
        """Starts the turn of `self.turn`: 2 actions and its ONGOING schemes expire. Returns what expired. `emit=False`
        leaves out the start-of-turn triggers: the first turn of a session game, whose table is not set yet (the
        session fires them with `start_first_turn` once the game really begins)."""
        self.actions_left = 2
        self.kite_floor = None
        self.free_attacks.clear()
        self.hazard_taken.clear()
        self.placing.clear()
        self.hand_moves.clear()            # the session re-adds the human's pending permissions: see Session._begin_turn
        expired = ongoing.expiring_parts(self, self.turn)
        ongoing.expire_legacy(self, self.turn)
        if emit:
            self.start_first_turn()
        return expired

    def start_first_turn(self) -> None:
        """The start-of-turn triggers of `self.turn` (Wildfire, ANUNG UN RAMA...), on their own."""
        self.fx.emit("start_of_turn", self.turn)

    def attack_only(self) -> bool:
        """The actions left are all free actions that only an attack may spend (Wyatt Earp's and John Henry's free actions to attack)."""
        return tracks.attack_only(self)

    def use_action(self, attack: bool = False, attack_on: str | None = None) -> None:
        """Spends an action. `attack`: it is spent on an attack, which takes a free action to attack first (`attack_on`, the fighter id
        attacked: the one bound to that fighter, else a general one) and then an ordinary one. Anything else (a Maneuver, a scheme) needs
        an action that is not a free one to attack."""
        if self.actions_left <= 0:
            raise RuleError(t("err.no_actions"))
        if attack or attack_on is not None:
            if attack_on is not None:
                slot = self.free_attack_for(attack_on)
            else:
                slot = self.free_attacks.index(None) if None in self.free_attacks else None
            if slot is not None:
                del self.free_attacks[slot]
            elif self.free_attacks and self.paid_actions <= 0:
                if attack_on is None:
                    del self.free_attacks[0]
                else:           # only free actions bound to other fighters are left (You Die First)
                    raise RuleError(t("err.free_attack_target", fids=", ".join(sorted(f for f in self.free_attacks if f))))
            if self.fx.attack_credit:
                self.fx.attack_credit -= 1
        elif self.attack_only():
            raise RuleError(t("err.only_free_attacks" if self.free_attacks else "err.attack_only"))
        self.actions_left -= 1
        self.fx.count_action()

    def end_turn(self) -> None:
        self.fx.emit("end_of_turn", self.turn)
        hand = self.players[self.turn].hand
        limit = self.fx.hand_limit(self.turn, self.hand_cap(self.turn))
        if len(hand) > limit:
            self.force_discard(self.turn, len(hand) - limit, t("cause.hand_limit"), cause="hand_limit")
        self.turn = 1 - self.turn
        self.turn_no += 1

    # actions
    def maneuver(self, player: int, moves: dict[str, int], boost_card: Card | None = None) -> Card | None:
        """Draw, then BOOST if the selected card is still held; return the card actually spent.

        Validate the declared card and movers before spending the action. The
        draw can trigger a defeat and force discards before BOOST is possible.
        """
        if boost_card is not None and not can_be_boost(boost_card):
            raise RuleError(t("err.no_boost_value", title=boost_card.title))
        if boost_card is not None and boost_card not in self.players[player].hand:
            raise RuleError(t("err.not_in_hand", title=boost_card.title, fid=self.hero(player).fid))
        for fid in moves:
            f = self.fighters.get(fid)
            if f is None or f.owner != player or not f.alive:
                raise RuleError(t("err.cannot_move", fid=fid))
        self.use_action()
        if self.fx.can_draw(player):          # a Maneuver whose draw is prevented does not count; an empty deck still draws (exhaustion)
            self.fx.count_maneuver()
        alive0 = {fid for fid, f in self.fighters.items() if f.alive}
        self.draw(player)    # exhaustion can kill fighters (and end the game) before they are moved
        if self.winner is not None:
            return
        moves = {fid: d for fid, d in moves.items() if fid not in alive0 or self.fighters[fid].alive}
        extra = 0
        lost_boost = boost_card is not None and boost_card not in self.players[player].hand
        if lost_boost:
            boost_card = None
        if boost_card is not None:
            extra = boost_card.boost + self.fx.boost_bonus(player)
            self.discard_card(player, boost_card)
            self.fx.emit("card_boosted", player, boost_card)
            self.fx.boost_effects(player, boost_card)       # its BOOSTED WITH resolves before anything moves
            if self.winner is not None:
                return boost_card
            moves = {fid: d for fid, d in moves.items() if self.fighters[fid].alive}      # Misdirection may have felled a mover
        placing = boost_card is not None and self.fx.hero_rule(player, "maneuver_boost_places_hero")
        for fid, dest in moves.items():
            f = self.fighters[fid]
            if not f.alive or f.pos is None:        # taken off the board by an earlier move of this maneuver (an opportunity attack, a hazard: Elektra's first defeat)
                continue
            if placing and f.hero:
                self.place_fighter(f, dest)       # ESCAPE ARTIST: boosting, the hero goes to any space instead of moving
            else:
                origin, steps = f.pos, f.move + extra + self.maneuver_bonus(player)
                if lost_boost and dest != f.pos and dest not in self.legal_moves(f, steps):
                    continue  # actual unboosted maneuver: keep any still-legal destinations
                self.move_fighter(f, dest, steps)
                for edge in foot.maneuver_removed(self, f, origin, f.pos, steps, boost_card is not None):      # MASTER OF THE CLAN: a boosted Maneuver removes the Foot soldiers its hero crossed
                    table.intent(self, op="foot_remove", edge=list(edge))
        self.fx.emit("after_maneuver", player)
        return boost_card

    def play_scheme(self, player: int, fighter: Fighter, card: Card, target: Fighter | None = None,
                    choosers: dict | None = None):
        """`target`: the fighter the scheme hits when its effect picks one (A Momentary Glance: the AI plans it).
        `choosers` (player -> effects Chooser): who answers the card's other decisions; None = the controllers (and
        the panel, in a session). A hero of `fx.dsl_heroes` resolves the card through the interpreter (and returns
        the Await of a chooser that paused it); any other keeps the legacy path (the human resolves the text, the
        engine the ONGOING bonus)."""
        if not card.is_scheme or not card.usable_by(fighter.name) or card not in self.players[player].hand:
            raise RuleError(t("err.cannot_play", title=card.title, fid=fighter.fid))
        if self.players[player].hero.slug in self.fx.dsl_heroes:
            from .effects.driven import play_scheme
            return play_scheme(self, player, fighter, card, target, choosers)
        from .combat import resolve_scheme
        self.use_action()
        self.discard_card(player, card, played=True)
        resolve_scheme(self, player, fighter, card)
        return None

    def check_attack_card(self, fighter: Fighter, card: Card) -> None:
        if not enraged.may_attack_with(self, fighter.owner, card):
            raise RuleError(t("err.not_attack_type", title=card.title, type=card.type))
        if not card.usable_by(fighter.name):
            raise RuleError(t("err.wrong_fighter", title=card.title, fighter=card.fighter, name=fighter.name))

    def attack_card_reaches(self, attacker: Fighter, target: Fighter, card: Card) -> bool:
        """The card can be played by `attacker` against `target`: the target is within the attacker's reach (or the card, with its owner
        enraged, targets any space: Foul Purpose) and an attack that only targets an adjacent fighter (`adjacent_only`: Witness My Last
        Battle) needs the target next to the attacker."""
        from .effects.modifiers import adjacent_only
        if adjacent_only(card) and not (attacker.pos is not None and self.next_to(attacker, target)):
            return False
        return (self.reaches(attacker, target)
                or enraged.reaches_any_space(self, attacker.owner, card))        # Foul Purpose: the far shot needs the rage

    def check_attack_target(self, attacker: Fighter, target: Fighter, card: Card) -> None:
        if not self.attack_card_reaches(attacker, target, card):
            if self.reaches(attacker, target):      # in reach: the card wants it adjacent
                raise RuleError(t("err.adjacent_only", title=card.title, fid=attacker.fid, target=target.fid))
            raise RuleError(t("err.out_of_reach", attacker=attacker.fid, target=target.fid))

    def check_defense_card(self, fighter: Fighter, card: Card) -> None:
        if not (card.can_defend or self.fx.may_defend_with(fighter.owner, card)):
            if "defend_if_axe" in card.tags:          # What Big Ears You Have needs an axe on top of her pile: say so instead of a bare type error
                raise RuleError(t("err.big_ears_basket", title=card.title))
            raise RuleError(t("err.not_defense_type", title=card.title, type=card.type))
        if not card.usable_by(fighter.name):
            raise RuleError(t("err.wrong_fighter", title=card.title, fighter=card.fighter, name=fighter.name))

    def attack(self, attacker: Fighter, target: Fighter, card: Card, def_card="ask",
               values: tuple[int, int] = (0, 0), boost: Card | None = None):
        """Transactional: validates reach and both cards before spending the action."""
        from .combat import resolve_combat
        def_card = self._declare_attack(attacker, target, card, def_card)
        return resolve_combat(self, attacker, target, card, def_card, values, boost)

    def begin_attack(self, attacker: Fighter, target: Fighter, card: Card, def_card="ask",
                     values: tuple[int, int] = (0, 0), attacked: bool = True) -> "CombatFlow":
        """Like `attack`, but returns the combat as a flow the caller drives step by step (the session stops it at the
        panel when a card effect asks the human something). The action is already spent when it returns.
        `attacked=False`: the caller already raised the `attacked` event (the live session does, before the bot's
        defense is placed on the table)."""
        from .combat_flow import CombatFlow
        def_card = self._declare_attack(attacker, target, card, def_card, attacked)
        return CombatFlow(self, attacker, target, card, def_card, values)

    def _declare_attack(self, attacker: Fighter, target: Fighter, card: Card, def_card, attacked: bool = True) -> Card | None:
        """Everything before the cards resolve: checks, the action, the `attacked` event and the defense choice. The
        event comes first (UNCANNY INTUITION spends a token and draws before the defense, so the drawn card may be
        it) and a defense asked after an attack a rule turns face up is the one choice that may know the card."""
        if not self.fx.may_attack(attacker.owner):
            raise RuleError(t("err.cannot_attack_first", fid=attacker.fid))
        if not self.can_attack(attacker, target, card):
            raise RuleError(t("err.out_of_reach", attacker=attacker.fid, target=target.fid))
        self.check_attack_card(attacker, card)
        self.check_attack_target(attacker, target, card)
        if card not in self.players[attacker.owner].hand:
            raise RuleError(t("err.not_in_hand", title=card.title, fid=attacker.fid))
        if def_card not in ("ask", None):
            self.check_defense_card(target, def_card)
            if def_card not in self.players[target.owner].hand:
                raise RuleError(t("err.not_in_hand", title=def_card.title, fid=target.fid))
        self.use_action(attack=True, attack_on=target.fid)
        from .effects.events import attack_revealed
        from .effects.modifiers import plays_face_up
        revealed = attacked and (attack_revealed(self, target) or plays_face_up(card, self, attacker, target))      # judged before the trigger spends the token
        if attacked:
            self.fx.emit("attacked", attacker, target, card)
        if def_card == "ask":
            ctrl = self.controllers[target.owner]
            def_card = ctrl.choose_defense(self, attacker, target, attack_card=card) if revealed \
                else ctrl.choose_defense(self, attacker, target)
        return def_card

    # start-of-turn abilities
    def use_ability(self, player: int, trigger_id: str, target: Fighter | None = None):
        """Runs one ability trigger of `player`'s hero through the interpreter now, aimed at `target` (Medusa's gaze:
        the AI or the session decides when and on whom; the dispatcher leaves it to them). RuleError if `target` is
        not one the trigger may pick."""
        from .effects.driven import use_ability
        return use_ability(self, player, trigger_id, target)

    def hellboy_anung_start(self, player: int, card: Card, dest: int | None) -> None:
        if "hellboy" in self.fx.dsl_heroes:      # the DSL trigger anung_discard_move already ran at begin_turn
            return
        self.discard_card(player, card)
        if dest is not None:
            self.move_fighter(self.hero_named("Hellboy"), dest, card.boost)

    def hellboy_detective_draw(self, player: int) -> bool:
        """Start-of-turn draw at the rival's start space: the `draw` trigger active in the current form (Hellboy in
        OCCULT DETECTIVE: 2 cards) with the condition `hero_on_rival_start`; how many, the data say."""
        if "hellboy" in self.fx.dsl_heroes:      # the DSL trigger detective_draw already ran at begin_turn
            return False
        hero = self.hero(player)
        for t in self.triggers(player, "start_of_turn"):
            if t.get("effect") != "draw" or t.get("condition") != "hero_on_rival_start":
                continue
            if hero.alive and hero.pos == self.start_spaces[1 - player]:
                self.draw(player, int(t["n"]))
                return True
        return False
