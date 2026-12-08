"""Medusa's heuristic AI.

Evaluation function (points of "advantage" from Medusa's point of view)
-----------------------------------------------------------------------
A plan is up to 2 actions (maneuver, attack, scheme, pass). It is scored
    value(plan) = sum(value of each action) + position_value(expected final state)
and only the first action is executed; then it replans with the real result.

Value of an action
  * attack   = weight(target) * expected damage + bonus of "AFTER COMBAT" effects weighted by
               the probability of winning - card cost (+ penalty if it speeds up
               Hellboy's transformation with Clutching Claws / Hiss and Slither)
  * maneuver = draw (+CARD_VALUE) - cost of the boost card
  * scheme   = expected damage (A Momentary Glance) or repositioning (Winged Frenzy) - card cost
  * scheme of any other interpreted hero (D2) = what simulating it on a blind clone with EffectAI
               deciding inside allows (material, ONGOING entering or leaving, cards gained or lost, actions granted)
               - card cost; the real execution decides with the same rules.
  The rival is modelled with the hypergeometric: its hand is `h` random cards from those NOT in its
  discard pile; it plays its best eligible card. That yields P(win), expected damage and P(kill).

Position value (kiting)
  -threat of Hellboy and Lobster for the next turn, taking the best target as the attacker:
     steps to a space from which they can strike  vs  movement + possible boost
     (P(having a card with the needed boost), ANUNG UN RAMA adds ANUNG_FREE_MOVE for its free movement
     and +2 to the attack value), expected damage discounting my best defense in hand, and lethal risk.
  +PRESSURE for each rival in Medusa's zone (ability + shot without moving).
  Simplification: bodies do not block the rival's path (they only occupy attack spaces).

Survival (any hero)
  * A rival already in reach hits twice in its turn: the hero's threat counts its two best attacks (`Model.two_hit_dist`)
    against my two best defenses in hand (none: undefended), each landed blow one point heavier (EFFECT_MARGIN).
    The more likely that kills (continuous up to SURVIVAL_P), the less desperation eases the fear of dying, so running
    away (maneuver, with or without a boost, and the free move of ANUNG UN RAMA) outranks the "move to strike"
    preference whenever the strike square carries a SURVIVAL_P chance of death.
  * Lethal first (`lethal_attack`): an attack on the rival hero that kills with LETHAL_GO chance, or two attacks whose
    expected damage together clears its HP by TWO_ATTACK_MARGIN, is played before any survival consideration.

Exhaustion, hand limit and desperation
  * Drawing with an empty deck does EXHAUST_DAMAGE to each own fighter: `apply_expected` simulates it (a maneuver
    or a Snipe/Regroup that kills Medusa is worth -DEATH) and draws with a deck are counted as unknown cards
    (`Game.phantom_draws`).
  * At the end of the turn (`terminal_value`): cards beyond the hero's hand cap (`Game.hand_cap`) are discarded (those of lowest
    `keep_value`, and the unknown draw is worth its average) and each draw that eats the deck costs `DECK_SCARCITY`
    according to the draws Medusa can still afford (`draw_budget`). A maneuver without moving with a full hand only loses.
  * `desperation` (0..1) measures how badly the bot is losing: own HP against the rival hero's, fallen Harpies and
    the exhaustion clock. With it the prize for being in range of the rival hero goes up (expected progress toward winning
    x LETHAL, the same pattern as the penalty for dying) and the weight of fleeing goes down: fleeing only pays off if
    time plays in our favor.
  * The deck depends on the strategy (`race`, `deck_cost`): a draw is not worth the same with the game won in
    few turns as with a long game. The turns the bot takes to kill the rival hero are estimated
    (rival HP / average damage per turn), those the rival takes to kill it and the deck turns that remain. If the
    race is won before the deck runs out, drawing is almost free (scarcity drops to DECK_SCARCITY_FLOOR);
    if the game would last longer than the deck, each draw brings forward exhaustion draws and pays EXHAUST_BILL (soft,
    growing with the shortfall, up to x2 if the bot is also losing the race): attacks, schemes and
    maneuvers with a boost are preferred over drawing without moving anyone.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace
from collections import Counter
from math import ceil, comb

from . import ai_ciri as ciri_ai
from . import decision_log, enraged
from .cards import can_be_boost
from .ai_hazards import after_heal, attack_harm, during_bonus, zone_cover_factor, zone_hazard
from .combat import GAZE_DAMAGE, GLANCE_DAMAGE, ON_EARTH
from .controller import Controller
from .guard import guard_dest, hero_shielded, path_steps
from .effects.model import walk_ops
from .effects.modifiers import boost_limit, card_effects, defers_defeat, is_uncancelable
from .ai_profile import FINISHER_BOOSTS, STYLE_HIT_AND_RUN, derive_style
from . import ai_achilles, ai_chupacabra as chupa_ai, ai_double, ai_elektra, ai_leshen, ai_loki, ai_mary, ai_pandora_cards, ai_philippa, ai_robin, ai_rosie, ai_sinbad, ai_tesla, ai_washington, ai_wyatt, tracks
from .ai_sinbad import own_value as sinbad_own_value, voyage_count, voyage_extra
from .effects.select import defeated
from .state import ANUNG, EXHAUST_DAMAGE, Fighter, Game

GAZE = "medusa_gaze"      # Medusa's start-of-turn ability trigger (data/heroes/effects/medusa.json)

CARD_VALUE = 0.4
W_HERO = 1.0
W_SIDEKICK = 0.8
KILL_SIDEKICK = 3.0      # a sidekick without an AI profile (and the scale of protect_factor)
KILL_BASE = 2.0          # killing any sidekick: the body, before what its death costs the rival
STAKE_WEIGHT = 0.6       # share of the rival's still-to-come exclusive / dependent effects (the AI profile) a kill counts
THREAT_WEIGHT = 0.15     # per point of the sidekick's mean attack value (x RANGED_THREAT when it shoots)
RANGED_THREAT = 1.5
KILL_CAP = 6.0           # a sidekick never outweighs the hero: killing or protecting the hero comes first
STRIKE_PER_POINT = 0.2   # position reward per point of the best attack its owner holds, for a striker in strike range
STRIKE_MIN = 0.6         # least a striker gains from standing in strike range (what adjacency always gave a sidekick)
W_MEDUSA_HP = 1.2
HARPY_VALUE = 0.9
LETHAL = 60.0
HERO_KILL = 8.0          # the hero's kill bonus before the game itself (LETHAL): no sidekick kill (<= KILL_CAP + its hit points) outranks it
PRESSURE = 0.3
BOOST_DISCOUNT = 0.65   # reaching with a boost costs him a card and both actions
DOUBLE_ATTACK = 1.5     # already in reach: he can attack twice without moving
ANUNG_FREE_MOVE = 2
BOOST_RELIANCE = 0.6
TRANSFORM_PENALTY = {1: 3.0, 2: 1.8, 3: 0.8}
MAX_ENEMY_STEPS = 9
WALL_MIN_HP = 2         # fewest hit points of a sidekick that closes a path to the rivals (position_value)
# The heuristic's sidekick cover (walls in the rival's path, the shield price of a blocking sidekick, the guard placement)
# is off for the 0.7 release: three reviews found it trading attacks for blocks (Hellboy behind Lobster against Baba Yaga,
# Eredin's Riders left bare). The search (ISMCTS) keeps its own guard policy. Turned back on by its own feature.
HEURISTIC_GUARD = False
TOP_FIRST = 6
TOP_FIRST_DESPERATE = 14   # when every action counts, a wider look is taken before committing
TOP_SECOND = 4
ADJACENT_BASE = 0.5        # how much `harpy_score` a sidekick gives up to stand next to the hero, from the deck alone (8 of Strange's 30 cards want it: it is the plan)
ADJACENT_PER_CARD = 0.125  # ... and for each card of NEXT_TO_HERO in hand on top
APPROACH_PULL = 0.1        # position value lost per space between a non-Medusa hero and the nearest rival
BLOW_FIRSTS = 3               # extra first actions that attack from where the fighter stands (the second action may still walk away). One is not enough: the blow to open with can be the second ranked (tests/test_sinbad_live_flee.py); 2 against 3 is told apart by no test, 3 is what the simulations ran with
APPROACH_TOP = 3           # extra first actions that walk into reach of a rival (non-Medusa heroes)
DEATH = 120.0           # losing the game (more than LETHAL, which is weighted by probability)
DECK_SCARCITY = {0: 3.0, 1: 1.8, 2: 1.0, 3: 0.5, 4: 0.25}   # cost of being left with few draws to pay
DESPERATE_FEAR_DROP = 0.8   # with total desperation fleeing weighs 20 % less
WIN_PRIZE = 60.0            # winning is worth what losing costs: expected progress x prize
PROGRESS_DISCOUNT = 0.8     # the rival can step aside before my next turn
CLOCK_HORIZON = 8           # with 8 or more draws to pay the deck clock does not press
IDLE_MANEUVER = 0.5         # (not Medusa, whose kiting is standing clear) a maneuver that moves nobody and spends no boost is only a draw: it gives way to a decent attack
EFFECT_MARGIN = 1           # survival: a blow that lands is counted one point heavier (effects after or during the combat: Crowd control, Unbridled rage)
SURVIVAL_P = 0.25           # survival: from this chance of dying next turn the fear of the rival is no longer eased by desperation
TWO_ATTACK_MARGIN = 3       # two attacks only open the turn when their expected damage together exceeds the rival's hit points by this much (a coin flip is left to the ranking)
LETHAL_GO = 0.5             # an attack on the rival hero that kills with at least this chance is played before anything else
ATTACKS_PER_TURN = 1.0      # measured in simulation: about one attack and one draw per own turn
DRAWS_PER_TURN = 1.0
LONG_GAME = 12              # turns: a race longer than this is "the game will not end soon" (also caps the estimate)
EXHAUST_BILL = 3.5          # ~ a round of exhaustion (EXHAUST_DAMAGE to the hero and to each sidekick), in position points
BILL_SPAN = 4.0             # draws of shortfall (game longer than deck) at which one more draw pays the whole EXHAUST_BILL
DECK_SCARCITY_FLOOR = 0.25  # share of DECK_SCARCITY still charged when the race is won well before the deck runs out
MIN_NET = 0.25              # floor of the expected net damage per attack, so no estimate divides by zero
ACTION_VALUE = 1.0          # an action that gives away a scheme: at least the draw of a maneuver, often an attack

BLIND_BOOST = {"Bolts of Balthakk": (1, None), "Seven Suns of Cinnibus": (2, 7)}   # Doctor Strange: (blind boosts allowed, total above which the value is ignored)
MASTER, CLOAK, RINGS, MISTS = "Master of Kamar-Taj", "Cloak of Levitation", "The Rings of Raggadorr", "The Mists of Munnopor"
NEXT_TO_HERO = frozenset({MASTER, RINGS, "No, Really, I'm a Doctor"})      # Doctor Strange's cards that pay when a friendly fighter stands beside him
DAUGHTER, SKIN, GOT_MY_BACK = "Daughter of the Dragon", "Skin Like Titanium", "Got My Back?"     # Luke Cage
SKIN_RETURN = 0.8         # Skin Like Titanium: a lost combat sends back the damage taken, but only a lost combat does (the blow it replies to already hurt)
ASSASSIN, BETTER, PLANNED, EYES = "World's Greatest Assassin", "I'm Better And I'll Prove It", "I Planned To Be Here", "Right Between The Eyes"   # Bullseye: conditions read from the turn's record
SAVAGE, CEASE, LADY = "The Savage She-Hulk", "Cease and Desist", "Lady Justice"     # She-Hulk: values the card's own text sets
SAVAGE_VALUE = 9          # The Savage She-Hulk with an additional action spent (op spend_action)
WORTHY, DEEDS, WITNESS = "A Worthy Opponent", "Deeds of Valor", "Witness My Last Battle"      # Tomoe Gozen: 5 against a hero, a cap of 2 combat damage, ends the turn
DEEDS_CAP = 2
MISTS_EDGE = 0.4          # the Mists also cancel the effects of the attack that was played and replace it with a card nobody chose
BOOST_ACTION = 0.9        # a BOOSTED WITH that gains an action (it only pays on the bot's own turn)
STRIP_VALUE = 1.0         # a card the rival loses to a BOOSTED WITH that picks one from their hand
LOOK_VALUE = 0.5          # what looking at the rival's hand is worth by itself
KEEP_PER_POINT = 0.25     # keep value of one point of attack value (`keep_value`'s slope over the printed value)
HERA_LOOK_KEEP = 0.2      # Pandora's Hera's Curiosity: its AFTER look at the rival's hand, in keep value (`hera_keep`)
RESCUE_SHARE = 0.9        # share of the cost of dying a card that brings the hero back (All Part of the Show) takes away
RESCUE_KEEP_URGENT = 4.0  # a card that brings the hero back is kept this much more at full urgency (low health or a rival blow that could finish him)
RESCUE_REVIVE_HP = 4      # health the hero comes back with: urgency is full at this health
RESCUE_LETHAL_P = 0.5     # a rescue card is played as a defense only when the blow kills the hero with at least this chance
RESCUE_GATE = 1000.0      # ... below it (or for a sidekick: Bess's defeat does not save Houdini) the card is not an option at all
SLEIGHT, MAGICIAN = "Sleight of Hand", "A Magician Never Reveals His Secrets"
SETUP_CARDS = {SLEIGHT: (1.6, 0.6), MAGICIAN: (2.2, 1.0)}   # kept for the finisher plan: (extra while a finisher is in the hand, extra while one is still in the deck). The Magician is the biggest boost (4) of a Big Reveal: rarely played as a scheme
SETUP_EDGE = 1.0          # opening a finisher with Sleight Of Hand is worth this more than playing it cold: the rival's card is face up before the swap
CANCEL_BAIT = 1.2         # Sleight Of Hand is a bait: a rival that answers it with a Feint (or any cancel) spends that card, which then cannot cancel the finisher
ELECTRO_GRENADE = "Electro grenade"
UNTESTED = "Untested enhancements"
INVENTION_PLAY = 1.2      # what playing an invention early is worth: its bonus (tucked) lasts the rest of the game

AFTER_BONUS = {
    "Quick strike": (CARD_VALUE, 0.0),                       # Donatello: draws one
    "Bo staff": (CARD_VALUE + 0.5, 0.0),                     # draws one and hits an adjacent rival for 1
    "Thinking ahead": (0.0, 0.2),
    "Shift focus": (0.1, 0.0),
    "Short circuit": (0.2, 0.0),
    "Self defense grid": (0.5, 0.0),                         # heals what it removes
    "Regroup": (CARD_VALUE, CARD_VALUE),       # (always, extra if it wins)
    "Snipe": (CARD_VALUE, 0.0),
    "Dash": (0.5, 0.0),
    "The Hounds of Mighty Zeus": (0.4, 0.0),
    "Clutching Claws": (0.7, 0.0),
    "Hiss and Slither": (0.7, 0.0),
    "Let's do this!": (CARD_VALUE, CARD_VALUE),     # Raphael: draws 1, 2 if it wins
    "Crowd control": (0.5, 0.0),                    # draws and hurts every adjacent rival
    "Batter up!": (0.0, 0.3),                       # pushes the loser away
    "Relentless": (0.6, 0.0),                       # the card comes back to the deck and 1 is drawn
    "Break something": (0.5, 0.0),                  # cancels the rival card's effects
    "Unbridled rage": (0.8, 0.0),                   # expected bonus of the cards it can give up
    "Bolts of Balthakk": (0.0, 0.7),                # Doctor Strange: gains an action when it wins
    "Steadfast Disciple": (0.5, 0.0),               # Wong: draws and hits 1 when he is beside the target
    "For My Next Trick": (CARD_VALUE + 0.9, 0.0),   # Houdini: moves a fighter, draws one and gains an action
    "Vanishing Act": (0.3, 0.0),                    # moves one of the two fighters up to 3 spaces
    "Grand Escape": (0.0, 0.3),                     # the winner goes to any space
    "The Big Reveal": (0.3, 0.0),                   # a boosted card comes back to the hand
    "Misdirection": (0.4, 0.0),                     # cancels the rival card's effects
    "Get Paid": (0.0, 2 * CARD_VALUE),              # Luke Cage: draws 2 when it wins
    "Commanding Impact": (CARD_VALUE, 0.0),         # draws 1
    "Still Standing": (0.0, 0.6),                   # two cards from the discard back into the deck when it wins
    "Pushback": (0.2, 0.0),                         # moves the opposing fighter up to 3 spaces
    "Power Man": (0.8, 0.0),                        # moves the opposing fighter, 1 damage to it and to each fighter it crossed
    "Trash Talk": (0.0, 0.7),                       # cancels the rival card's effects; a win ends the rival's turn
    "I Never Miss": (0.5 * CARD_VALUE, 0.0),        # Bullseye: the card it draws when it is not boosted (the boost decision prices it)
    "Arrogant But Effective": (0.4, 0.0),           # moves up to 2 and counts as a win for the cards that read "already won this turn"
    "Master Strategist": (0.3, 0.0),                # exactly 4 spaces, through rivals
    "Ricochet": (0.8, 0.0),                         # 1 damage to a fighter in the zone of a rival that was not defeated
    "Tactical Retreat": (0.3, 0.0),                 # puts him in a space that shares no zone
    "Energizing Spray": (0.9 * ACTION_VALUE, 0.0),  # Jill Trent: gains an action
    "Utility Belt": (0.8 * CARD_VALUE, 0.0),        # one of: recover 1, move 1, draw 1
    "Battle of Wits": (0.9, 0.0),                   # 3 damage when her top card has the higher BOOST (about one time in three)
    "Laser Pen": (1.0, 0.0),                        # 1 damage to the opposing fighter, always
    "Insightful Deduction": (0.4, 0.0),             # buries the rival's best top card of three
    "Caught Red-Handed": (0.5 * CARD_VALUE, 0.5 * CARD_VALUE),   # the rival discards 1, 2 if it wins
    "Gyroscopic Jetpack": (0.3, 0.0),               # moves her up to 2 spaces, through rivals
    "Ace Fighter": (CARD_VALUE, 0.0),               # draws 1
    "Omega-Level Threat": (0.0, 0.8),               # She-Hulk: 2 random cards of the rival's hand when it deals 2 or more
    "Sensational": (0.0, 0.5),                      # one card of the discard pile back into the deck when it wins
    "Cease and Desist": (0.5, 0.0),                 # cancels the rival card's effects
    "Nerve Cluster Strike": (0.3, 0.0),             # the opposing fighter may not leave its space this turn
    "Green Energy": (0.0, 0.5),                     # 1 damage to each fighter next to her when it wins
    "Legalese": (0.3, 0.0),                         # the pick between both drawing and both discarding
    "The Defense Rests": (0.5, 0.0),                # draws as many cards as the damage it took
    "Piercing Shot": (2 * CARD_VALUE, 0.0),         # Tomoe Gozen: draws 2
    "A Warrior's Way": (0.4, 0.0),                  # moves the opposing fighter and, if it is a hero, puts her next to it
    "Five Against Thousands": (0.5, 0.0),           # may come back to the hand for a discard (the cost is the other card's keep value)
    "Fearsome Strength": (0.6, 0.0),                # may swap with an adjacent fighter, 1 damage to an adjacent one
    "Flash of Steel": (0.6, 0.0),                   # cancels a hero's effects, 1 damage to an adjacent opposing fighter
    "Refuse to Retreat": (0.4, 0.0),                # the rival discards a card when it is adjacent (she is pinned for the turn)
}
DISCARD_EFFECTS = ("Clutching Claws", "Hiss and Slither")

KEEP_BASE = {"attack": 1.0, "defense": 0.8, "versatile": 1.1, "scheme": 0.9}
INVENTION_KEEP = 1.5
KEEP_SPECIAL = {"Gaze of Stone": 3.0, "Feint": 1.4, "A Momentary Glance": 1.6, "Hiss and Slither": 1.8,
                "Winged Frenzy": 1.0, "All Part of the Show": 3.0, "The Big Reveal": 3.0, "Set the Stage": 2.0, "A Magician Never Reveals His Secrets": 2.0}


CANCEL_KEEP = 1.6         # keep value a card that cancels the rival card's effects gains against a rival whose deck lives on effects
RELIANCE_LOW, RELIANCE_HIGH = 0.68, 0.80    # share of the rival's combat cards with effects: at or below LOW the cancel is worth nothing, at HIGH full
RUN_FEAR = 2.2            # hit and run: the fear of standing where the rival reaches next turn weighs this much more (the hero can always blink out again, so standing in reach must pay)
OPPORTUNITY_FLOOR = 3.0   # hit and run: a blow expected to land less than this (after the chance of a cancel) is not an opportunity: it is not worth standing in reach for
OPPORTUNITY_PER_POINT = 6.0   # hit and run: bonus per point of expected blow above the floor (the surprise: the rival is least able to answer it)
STRIKE_FIRSTS = 3         # hit and run: placements next to a rival the planner always looks at, besides the best ranked ones
POKE_FLOOR = {"Flourish": 1.5, "An Illusion of My Own Design": 2.0}   # hit and run: these attacks are worth a small risk at a lower floor than OPPORTUNITY_FLOOR (Illusion's is higher: the rival gets a free boost, and it passes for a Big Reveal)
POKE_SHARE = 0.5          # hit and run: a poke pays this share of the opportunity bonus per point (it is a nibble, not the surprise)
CHIP_DISCOUNT = 0.25       # a BOOSTED WITH hit that does not kill is worth this much less (at most) the healthier the target is: early chip damage


def own_value(game, fighter, card) -> float | None:
    """The value a card will have when its DURING is known now, by name: Sinbad's VOYAGE cards and Momentous Shift, Rosie's Full Metal."""
    value = sinbad_own_value(game, fighter, card)
    return value if value is not None else ai_rosie.own_value(game, fighter, card)


def cancels_effects(card) -> bool:
    """The card's IMMEDIATELY / DURING cancels ALL the effects of the opponent's card (read from the effects data): Feint,
    Misdirection. A partial cancel (Raphael's Break something: only DURING and AFTER, its IMMEDIATELY stays) does not
    count: such a card is an attack first, and hoarding it as an anti-effects answer starves the attacks."""
    fx = card_effects(card)
    return fx is not None and any(op["op"] == "cancel_effects"
                                  and (not op.get("moments") or "immediately" in op["moments"])   # same rule as ops_combat
                                  for m in ("immediately", "during") for op in walk_ops(fx.moments.get(m) or []))


def uncancelable_harm(game: Game, card, fighter: Fighter) -> tuple[float, float, float]:
    """`attack_harm` of a card played by `fighter` whose effects cannot be canceled (the card's own rule, or its hero's: Ciri
    herself at SOURCE 7, not her sidekick), nothing for any other: what a cancel-effects defense does not prevent."""
    return attack_harm(card) if is_uncancelable(card, game, fighter) else (0.0, 0.0, 0.0)


def effect_reliance(game: Game, me: int) -> float:
    """0..1: how much the rival's deck relies on card effects, from public data: the share of its attack / defense / versatile
    cards still to come (its full set minus what is in its discard pile; its whole set when that is empty) with an
    IMMEDIATELY / DURING / AFTER effect, weighted by the card's printed value (a strong card with an effect hurts more)."""
    st = game.players[1 - me]
    pool = [c for c in st.full_set if c not in st.gone and c.type != "scheme"] or [c for c in st.full_set if c.type != "scheme"]
    weight_of = lambda c: 1.0 + (c.value or 0)
    total = sum(weight_of(c) for c in pool)
    if not total:
        return 0.0
    withfx = 0.0
    for c in pool:
        fx = card_effects(c)
        if fx is not None and any(fx.moments.get(m) for m in ("immediately", "during", "after")):
            withfx += weight_of(c)
    return min(1.0, max(0.0, (withfx / total - RELIANCE_LOW) / (RELIANCE_HIGH - RELIANCE_LOW)))


def finishers_in(cards, hero_name: str) -> list:
    """The cards among `cards` a hero named `hero_name` may play as a finisher: an attack it may BOOST FINISHER_BOOSTS times or more."""
    return [c for c in cards if c.can_attack and c.usable_by(hero_name) and boost_limit(c) >= FINISHER_BOOSTS]


def rescue_urgency(game: Game, me: int) -> float:
    """0..1: how soon `me`'s hero may need the card that brings him back from a defeat. From his health (full urgency at the
    health he comes back with) and from the best attack the rival's deck still holds (public): twice its value less the
    defender's likely 2, over his health. The higher, the more such a card is worth in the hand."""
    hero = game.hero(me)
    if not hero.alive:
        return 0.0
    low = (hero.max_hp - hero.hp) / max(1, hero.max_hp - RESCUE_REVIVE_HP)
    st, rival = game.players[1 - me], game.hero(1 - me)
    best = max((c.value or 0 for c in st.full_set if c not in st.gone and c.can_attack and c.usable_by(rival.name)), default=0)
    threat = 2 * max(0, best + game.attack_bonus(rival, hero) - 2) / max(1, hero.hp)
    return min(1.0, max(low, threat, 0.0))


def situational_keep(game: Game, me: int, card, hand, spending_on_finisher: bool = False) -> float:
    """What the position adds to `keep_value`: a card that brings the hero back (All Part of the Show) is worth more the closer he is
    to dying; Sleight Of Hand and the Magician serve the finisher (kept while one is in the hand, less while one is still to come;
    `spending_on_finisher`: the card is being spent as a boost of that very finisher, so the plan costs nothing)."""
    extra = hera_keep(game, me, card)
    if defers_defeat(card):
        extra += RESCUE_KEEP_URGENT * rescue_urgency(game, me)
    if card.title in SETUP_CARDS and not spending_on_finisher:
        where = finisher_plan(game, me, card, hand)
        if where:
            extra += SETUP_CARDS[card.title][0 if where == "hand" else 1]
    return extra


def hera_keep(game: Game, me: int, card) -> float:
    """What Pandora's Hera's Curiosity is worth in her hand beyond its printed 3 (`keep_value`): the Miseries it will add to its value
    (`ai_pandora_cards.hera_miseries`) and its look at the rival's hand. 0 for any other card or hero."""
    if not ai_pandora_cards.holds_hera(game, me, card):
        return 0.0
    return KEEP_PER_POINT * ai_pandora_cards.hera_miseries(game, me) + HERA_LOOK_KEEP


def held_for_plan(game: Game, me: int, card, hand) -> bool:
    """The card serves the finisher (Sleight Of Hand, the Magician) and a Big Reveal may still come, or it is Bloody Mary's Speak Three
    Times waiting for her third action, Elektra's held combo (`ai_elektra.holds`), or Pandora's Hera's Curiosity (Ivan 29/11/2026: never a
    scheme or a Maneuver boost; a combat boost only when it saves her life, `ai_pandora_cards`): the bot does not play it as a scheme or spend
    it as a Maneuver boost (a hard gate: the weights lost to the position value and the two-action planner)."""
    return ((card.title in SETUP_CARDS and finisher_plan(game, me, card, hand) is not None) or ai_mary.holds_for_third(game, me, card)
            or ai_elektra.holds(game, me, card) or ai_pandora_cards.holds_hera(game, me, card))


def finisher_plan(game: Game, me: int, card, hand) -> str | None:
    """Where a finisher the hero may play is still to be had besides `card`: "hand", else "deck" (unseen: not in the hand, not
    in the discard pile), else None (the plan is dead)."""
    mine, name = game.players[me], game.hero(me).name
    if finishers_in([c for c in hand if c is not card], name):
        return "hand"
    if finishers_in([c for c in mine.full_set if c not in mine.gone and c not in hand], name):
        return "deck"
    return None


def keep_value(card, hand, reliance: float = 0.0) -> float:
    """What the card is worth in the hand. `reliance` (effect_reliance of the rival) adds CANCEL_KEEP x reliance to a card
    that cancels the rival's card effects: it stays in the hand against an effect-heavy deck."""
    v = KEEP_SPECIAL.get(card.title, KEEP_BASE[card.type] + 0.25 * (card.value or 0)) + 0.1 * card.boost
    if "invention" in card.tags:       # worth playing early, never worth discarding (Donatello): its bonus lasts the game
        v += INVENTION_KEEP
    if reliance and cancels_effects(card):
        v += CANCEL_KEEP * reliance
    return v - 0.4 * (sum(1 for c in hand if c.title == card.title) - 1)


_REVIVERS: dict[tuple[str, int], list] = {}


def revivers(game: Game, player: int) -> list:
    """The cards of `player`'s set that bring a fighter back, as (card, names it revives from the dead, names it summons from the reserve),
    by their ops: a revive that names none (Pact Of Mortality) is {"*"}; a `role` target (Houdini's own card) and a rival's fighter are not
    counted, the first needs its fighter alive to play it. Cached by hero and the set's first CardID: the cards of two heroes can share a title."""
    mine = game.players[player]
    key = (mine.hero.slug, min((c.card_id for c in mine.full_set), default=0))
    if key not in _REVIVERS:
        out = []
        for card in mine.full_set:
            fx, revive, summon = card_effects(card), set(), set()
            for op in walk_ops(fx.moments) if fx is not None else ():
                if op["op"] == "summon":
                    summon.add(op["name"])
                elif op["op"] == "revive" and "role" not in op["target"] and op["target"].get("side") != "opponent":
                    revive.add(op["target"].get("name", "*"))
            if revive or summon:
                out.append((card, revive, summon))
        _REVIVERS[key] = out
    return _REVIVERS[key]


def can_return(game: Game, player: int, fighter, *, public: bool = False) -> bool:
    """The not-alive `fighter` of `player` can still come back: a card in the deck or the hand revives it (one fallen on the board) or summons
    it (one still in the reserve, `select.defeated` tells them apart) and a living fighter can play that card. An ONGOING in play or a card in
    the discard pile is spent: only the deck and the hand count."""
    mine = game.players[player]
    fallen = defeated(game, fighter)
    ids = None
    for card, revive, summon in revivers(game, player):
        names = revive if fallen else summon
        if fighter.name not in names and "*" not in names:
            continue
        if ids is None:
            if public:
                spent = {c.card_id for c in mine.gone} | {game.fx.ongoing_card_id(player)}
                ids = {c.card_id for c in mine.full_set if c.card_id not in spent}
            else:
                ids = {c.card_id for c in mine.deck} | {c.card_id for c in mine.hand}
        if card.card_id in ids and any(card.usable_by(f.name) for f in game.own(player)):
            return True
    return False


def can_use(game: Game, player: int, card, *, public: bool = False) -> bool:
    """Some fighter of `player` can play the card: a living one, or one that can still come back (`can_return`). Otherwise it is dead weight
    (a card of The Porter once he has fallen)."""
    if card.fighter == "any" or any(card.usable_by(f.name) for f in game.own(player)):
        return True
    return any(card.usable_by(f.name) and can_return(game, player, f, public=public) for f in game.own(player, alive_only=False) if not f.alive)


def defence_keeper(game: Game, player: int, cards, key):
    """Of `cards`, the one able to defend that the hand keeps: the usable defender the caller prices highest by `key` (None when there is none)."""
    return max((c for c in cards if c.can_defend and can_use(game, player, c)), key=lambda c: (key(c), -c.card_id), default=None)


def is_reserved(card) -> bool:
    """A card the owner never gives up for another: a finisher (The Big Reveal, Iván 3/11), the one that brings the hero back, an invention
    (Donatello: its bonus lasts the game). `discard_cut` never throws one away to save a defender."""
    return boost_limit(card) >= FINISHER_BOOSTS or defers_defeat(card) or "invention" in card.tags


def discard_cut(game: Game, player: int, cards, key, n: int, hand=None) -> list:
    """The `n` cards of `cards` given up: those no living fighter can use first, then the rest by `key` (the caller's price, the cheapest
    first), as before. Only when that would leave the hand without a usable card able to defend does it change: the defender the caller
    prices highest stays and the cheapest kept ordinary card (not `is_reserved`) goes instead; with no such card the cut stands. `hand` is
    the whole hand when only some of its cards are offered (a defender left out of the offer still defends); `cards` by default."""
    by_key = lambda group: sorted(group, key=lambda c: (key(c), c.card_id))
    live = [c for c in cards if can_use(game, player, c)]
    order = by_key(c for c in cards if c not in live) + by_key(live)
    order = [c for c in order if not ai_elektra.combo_piece(game, player, c)] + [c for c in order if ai_elektra.combo_piece(game, player, c)]    # Elektra's combo goes last (Ivan 26/11/2026: the limit threw both Mesmerize away)
    out, kept = order[:n], order[n:]
    defends = lambda c: c.can_defend and can_use(game, player, c)
    left = list(cards if hand is None else hand)       # what stays, by position: a hand may hold one card object twice (a search clone)
    for c in out:
        i = next((i for i, x in enumerate(left) if x is c), None)
        if i is not None:
            del left[i]
    if any(defends(c) for c in left) or not any(defends(c) for c in out):
        return out
    swap = next((c for c in kept if not is_reserved(c)), None)
    if swap is None:
        return out
    save = defence_keeper(game, player, out, key)
    at = next(i for i, c in enumerate(out) if c is save)        # one entry only: the same object twice must not both turn into the swap
    return out[:at] + [swap] + out[at + 1:]


SETTLED_OPS = {"choose_effect", "heal", "draw", "return_to_deck"}    # what a simulated scheme resolves as the bot will: no fighter or space to pick


def settled_in_simulation(card) -> bool:
    """Every op of the scheme is one of `SETTLED_OPS`: what the simulation of `scheme_act` saw it do is what it will do."""
    fx = card_effects(card)
    ops = list(walk_ops(fx.moments.get("scheme") or [])) if fx is not None else []
    return bool(ops) and all(op["op"] in SETTLED_OPS for op in ops)


def hand_room(game, player: int) -> int | None:
    """Cards `player` still holds once the hand limit closes the turn being played (`Game.end_turn`: the hero's cap, or
    less under an ONGOING). None on the rival's turn: the limit only falls at the end of `player`'s own turn, after it
    has had its actions to play what it holds. An action still to play this turn counts for nothing either way: a
    maneuver draws one more card, an attack or a scheme spends at least one."""
    return game.fx.hand_limit(player, game.hand_cap(player)) if game.turn == player else None


def kept_hand_value(game, player: int) -> float:
    """What the hand of `player` is worth: the keep value of the cards that survive the hand limit (`hand_room`), which
    discards the worst ones. A card drawn past the limit is worth only the worse card it pushes out."""
    hand = game.players[player].hand
    return (sum(sorted((keep_value(c, hand) + hera_keep(game, player, c) for c in hand), reverse=True)[:hand_room(game, player)])
            + ai_mary.kept_cards_bonus(game, player))


def exhaustion_owed(shortfall: float) -> float:
    """Draws owed to exhaustion for a shortfall of `shortfall` draws (the game lasts longer than the deck): quadratic up to BILL_SPAN
    draws (the marginal draw costs 0, then the whole bill), linear after. Shared with the search's evaluation."""
    return shortfall * shortfall / (2 * BILL_SPAN) if shortfall < BILL_SPAN else shortfall - BILL_SPAN / 2


@dataclass
class Act:
    kind: str                       # attack | maneuver | glance | frenzy | scheme (any other interpreted hero's)
    value: float = 0.0
    fid: str = ""
    target: str = ""
    card: object = None
    moves: dict = field(default_factory=dict)
    boost: object = None
    spot: int | None = None
    total: float = 0.0
    exp_damage: float = 0.0
    p_win: float = 0.0
    p_kill: float = 0.0
    via: object = None              # attack: the card whose blow this act stands for (Sleight Of Hand swaps into it)
    variant: str | None = None      # scheme: the SyntheticChooser policy the search evaluated it with (D2)
    sim: object = None              # scheme: the game the heuristic's simulation left (its expected state)


class Model:
    """What Medusa knows of the rival: composition of its deck minus what is already in the discard pile."""

    def __init__(self, game: Game, me: int):
        self.game, self.me, self.opp = game, me, 1 - me
        st = game.players[self.opp]
        gone = game.public_outside_hidden(self.opp)
        self.pool = [c for c in st.full_set if c not in gone]
        self.n, self.h = len(self.pool), len(st.hand)
        self.voyages = voyage_count(game, self.opp)       # the rival's VOYAGE cards in its discard pile: +1 to each VOYAGE attack it plays
        self._cache: dict = {}
        self._zone: dict = {}

    def zone_hazard(self, game: Game) -> tuple[float, float]:
        """(damage, cards the rival pays) of the rival hero's start-of-turn damage to a fighter in its zone (Medusa's gaze), in
        `game`: the position being valued, which may have emptied the rival's hand or deck since this model was built. Kept per
        what the reading depends on, so a stale value never outlives a change of hand, deck or discard pile."""
        st = game.players[self.opp]
        key = (game.hero(self.opp).alive, bool(st.hand), bool(st.deck), tuple(c.card_id for c in st.gone))
        if key not in self._zone:
            self._zone[key] = zone_hazard(game, self.opp)
        return self._zone[key]

    @property
    def zone_dmg(self) -> float:
        return self.zone_hazard(self.game)[0]

    def best_dist(self, key, value_fn, hand_size: int | None = None) -> list[tuple[float, int | None]]:
        key = (key, hand_size)
        if key in self._cache:
            return self._cache[key]
        vals = sorted((value_fn(c) for c in self.pool), key=lambda v: -1 if v is None else v, reverse=True)
        n, h = self.n, min(self.h if hand_size is None else hand_size, self.n)
        out: dict = {}
        if h == 0 or n == 0:
            out[None] = 1.0
        else:
            tot = comb(n, h)
            for i in range(n - h + 1):
                p = comb(n - 1 - i, h - 1) / tot
                out[vals[i]] = out.get(vals[i], 0) + p
        res = sorted(((p, v) for v, p in out.items()), key=lambda x: (x[1] is None, -(x[1] or 0)))
        self._cache[key] = res
        return res

    def attack_dist(self, f: Fighter):
        bonus = self.game.attack_bonus(f)
        return self.best_dist(("atk", f.name, bonus, self.voyages, self.counters_key(f)), self.attack_value_fn(f, bonus))

    def counters_key(self, f: Fighter) -> tuple:
        """The ability counters of `f`'s owner, public on the table: a DURING bonus that counts them (Hera's Curiosity) changes the values."""
        return tuple(sorted(self.game.fx.counters[f.owner].items()))

    def attack_value_fn(self, f: Fighter, bonus: int):
        """The value of each attack card of `f`'s hero: printed, plus the bonus, plus what the card counts DURING COMBAT (`during_bonus`)."""
        return lambda c: (c.value + bonus + voyage_extra(c, self.voyages) + during_bonus(self.game, f.owner, c)
                          if c.can_attack and c.usable_by(f.name) else None)

    def committed_harm_by_value(self, f: Fighter, target: Fighter | None = None, uncancelable: bool = False) -> dict:
        """value -> (discards, damage, direct) the committed attack's card effects do to the defender, averaged over the
        cards of the rival's pool that attack with that value (the committed card is, by symmetry, any of them).
        `uncancelable`: only the harm a cancel leaves standing (`uncancelable_harm`)."""
        fn = self.attack_value_fn(f, self.game.attack_bonus(f, target))
        game = self.game

        def harm(c):
            if uncancelable and not is_uncancelable(c, game, f):
                return (0.0, 0.0, 0.0)
            discards, damage, direct = attack_harm(c)
            return discards, damage, direct + after_heal(game, f.owner, c)      # the rival hero's heal (Aphrodite's Beauty) is a gain for it

        by_value: dict = {}
        for c in self.pool:
            v = fn(c)
            if v is not None:
                by_value.setdefault(v, []).append(harm(c))
        return {v: tuple(sum(h[i] for h in hs) / len(hs) for i in range(3)) for v, hs in by_value.items()}

    def committed_cards_by_value(self, f: Fighter, target: Fighter | None = None) -> dict:
        """The cards the rival may have played as its committed attack, by the attack value they give (what `committed_attack_dist` weighs)."""
        fn = self.attack_value_fn(f, self.game.attack_bonus(f, target))
        by_value: dict = {}
        for c in self.pool:
            if (v := fn(c)) is not None:
                by_value.setdefault(v, []).append(c)
        return by_value

    def committed_printed_values(self, f: Fighter, target: Fighter | None = None) -> dict:
        """value -> the values those cards have once their effects are canceled (no DURING bonus: Hera's Curiosity is a 3 again), one per card
        of the rival's pool that attacks with that value. What a cancel-effects defense meets instead of the value `committed_attack_dist` gives."""
        fn = self.attack_value_fn(f, self.game.attack_bonus(f, target))
        by_value: dict = {}
        for c in self.pool:
            if (v := fn(c)) is not None:
                by_value.setdefault(v, []).append(v if is_uncancelable(c, self.game, f) else v - during_bonus(self.game, f.owner, c))
        return by_value

    def committed_attack_dist(self, f: Fighter, target: Fighter | None = None):
        """Value of the attack given that the rival has already played a card: without the "has no card" mass, renormalized."""
        bonus = self.game.attack_bonus(f, target)
        fn = self.attack_value_fn(f, bonus)
        dist = [(p, v) for p, v in self.best_dist(("commit", f.name, bonus, self.voyages, self.counters_key(f)), fn, max(self.h, 1)) if v is not None]
        total = sum(p for p, _ in dist)
        if total == 0:
            return [(1.0, 0)]
        return [(p / total, v) for p, v in dist]

    def two_hit_dist(self, f: Fighter) -> list[tuple[float, int, int]]:
        """(probability, best, second best attack value) of the rival's hand for `f`, over the hands it can hold
        (0 where it has no second attack): what two actions in a row can hit with. The lowest-ranked chosen card of
        the sorted pool is the best of the hand, the next one the second best."""
        bonus = self.game.attack_bonus(f)
        key = ("two", f.name, bonus, self.h)
        if key in self._cache:
            return self._cache[key]
        vals = sorted((c.value + bonus if c.can_attack and c.usable_by(f.name) else 0 for c in self.pool), reverse=True)
        n, h = self.n, min(self.h, self.n)
        out: dict = {}
        if h == 0:
            out[(0, 0)] = 1.0
        elif h == 1:
            for i in range(n):
                out[(vals[i], 0)] = out.get((vals[i], 0), 0) + 1 / n
        else:
            tot = comb(n, h)
            for i in range(n - 1):
                for j in range(i + 1, n - h + 2):
                    p = comb(n - 1 - j, h - 2) / tot
                    if p:
                        out[(vals[i], vals[j])] = out.get((vals[i], vals[j]), 0) + p
        res = [(p, a, b) for (a, b), p in out.items()]
        self._cache[key] = res
        return res

    def defense_dist(self, t: Fighter):
        destiny = self.game.destiny_count(self.opp)
        bonus = self.game.defense_bonus_total(t.owner)    # the rival's public ONGOING (Fight Or Flight) and tucked inventions
        return self.best_dist(("def", t.name, destiny, bonus),
                              lambda c: (destiny if c.title == ON_EARTH else c.value) + bonus
                              if c.can_defend and c.usable_by(t.name) else None)

    def p_boost(self, need: int) -> float:
        if need <= 0:
            return 1.0
        if self.h == 0 or self.n == 0:
            return 0.0
        k = sum(1 for c in self.pool if c.boost >= need)
        return 1 - comb(self.n - k, min(self.h, self.n)) / comb(self.n, min(self.h, self.n))

    def p_holds(self, pred) -> float:
        """Chance that the rival's hand holds at least one card satisfying `pred`: hypergeometric over the cards it may still
        have (its set minus its public discard pile), its hand a random draw of them."""
        k = sum(1 for c in self.pool if pred(c))
        h = min(self.h, self.n)
        if k == 0 or h == 0:
            return 0.0
        return 1 - comb(self.n - k, h) / comb(self.n, h)

    def destinies_unseen(self) -> int:
        return sum(1 for c in self.pool if c.destiny)


def play_signature(g: Game, me: int, card, *, public: bool = False) -> tuple:
    """What a scheme may change, as comparable data, with the played card ignored (it moves from the hand to the
    discard pile): both players' cards (decks sorted: a shuffle that moved nothing is no change, but a rival deck top
    that was reordered does show up through the rival's unsorted deck), the pieces, the ONGOINGs, the statuses,
    modifiers and counters, and the draws."""
    ids = lambda cards: [c.card_id for c in cards if c.card_id != card.card_id]
    mine, rival = g.players[me], g.players[1 - me]
    # The opt-in live view is for narration, not search simulations. Never
    # compare the hidden/virtual rival card identities or deck order there.
    rival_zones = (len(rival.hand), len(rival.deck)) if public else (ids(rival.hand), ids(rival.deck))
    snapshot = (ids(mine.hand), sorted(ids(mine.deck)), ids(mine.discard), g.drawn[me],
                *rival_zones, ids(rival.discard),
                [(fid, f.hp, f.pos, f.alive) for fid, f in sorted(g.fighters.items())],
                [g.fx.ongoing_card_id(p) for p in (0, 1)], repr(g.fx.statuses), repr(g.fx.modifiers), repr(g.fx.counters))
    if not public:
        return snapshot
    known = mine.known
    seen = (tuple(sorted(known.seen)), tuple(sorted(known.possible)),
            known.possible_lo, known.possible_hi, tuple(known.top_of_deck),
            tuple(sorted(known.foreign)))
    return snapshot + (seen,)


def weight(t: Fighter) -> float:
    return W_HERO if t.hero else W_SIDEKICK


def unseen_copies(game: Game, owner: int) -> Counter:
    """Copies per title of `owner`'s cards that are not in their public discard: still in hand or deck, still to
    come for them (for the rival: what the Model also treats as possible)."""
    st = game.players[owner]
    left = Counter(c.title for c in st.full_set)
    left.subtract(c.title for c in st.gone)
    return left


def fighter_profile(game: Game, f: Fighter) -> dict | None:
    return None if f.hero else game.players[f.owner].hero.fighter_profile(f.name)


def stake(game: Game, f: Fighter, prof: dict) -> float:
    """What the owner of sidekick `f` still stands to lose with it (AI profile, sparring/ai_profile.py): the
    exclusive cards it alone can play and the effects that need it alive, counted by the copies not yet in the
    owner's discard. The living pieces of a group (3 Harpies) share it: each carries 1/n^2 of it, so killing the
    first barely matters and the last one alive carries all (the cards die with it). Their attack threat is not
    shared (`kill_value`): each piece killed is one attacker less."""
    # A fighter may already have fallen as a DURING cost before a late
    # combat BOOST is offered. There is no remaining stake in that piece.
    if not f.alive:
        return 0.0
    left = unseen_copies(game, f.owner)
    total = sum(e["impact"] * max(0, min(e["copies"], left[e["title"]])) for e in prof["exclusive"] if e["impact"] > 0)
    # A revived former team leader now acts as a sidekick, but still
    # carries its printed leader profile, without sidekick-only metadata.
    total += sum(r["impact"] * (1 if r["kind"] == "ability" else max(0, min(r["copies"], left[r["source"]])))
                 for r in prof.get("requires_alive", ()))
    alive = sum(1 for x in game.own(f.owner) if x.name == f.name)
    return total / (alive * alive)


def kill_value(game: Game, f: Fighter) -> float:
    """What killing sidekick `f` is worth to its rival (and costs its owner): the body, a share of its stake and
    its attack threat; at most KILL_CAP. Finishing the rival hero is worth HERO_KILL + LETHAL in `attack_eval`, so
    no sidekick kill outranks it; a big hit on the hero that does not finish it may lose to a valuable kill."""
    prof = fighter_profile(game, f)
    if prof is None:
        return KILL_SIDEKICK - ai_achilles.fall_net(game, f)
    threat = THREAT_WEIGHT * prof["attack"]["mean"] * (RANGED_THREAT if prof["ranged"] else 1.0)
    return min(KILL_CAP, KILL_BASE + STAKE_WEIGHT * stake(game, f, prof) + threat) - ai_achilles.fall_net(game, f)     # Patroclus' fall arms Achilles (ai_achilles)


def protect_factor(game: Game, f: Fighter) -> float:
    return max(1.0, kill_value(game, f) / KILL_SIDEKICK)


def scheme_fighter(game: Game, me: int, card) -> Fighter | None:
    """The fighter that plays a scheme: the hero if the card lets him, else the first living fighter it does (Houdini's Set
    the Stage is Bess's). None when nobody can (the Leshen's Vanish into Murder, while it would leave actions to plan: `ai_leshen.holds_back`)."""
    if ai_leshen.holds_back(game, card):
        return None
    return next((f for f in sorted(game.own(me), key=lambda f: (not f.hero, f.fid)) if card.usable_by(f.name)), None)


def chip_factor(f: Fighter, n: int) -> float:
    """1 for a blow that kills; otherwise it shrinks with the health the target keeps (a hit on a fighter at full health is
    worth CHIP_DISCOUNT less than the same hit on one that is nearly dead)."""
    if f.hp <= n or not f.max_hp:
        return 1.0
    return 1.0 - CHIP_DISCOUNT * (f.hp - n) / f.max_hp


def boost_effect_value(game: Game, me: int, card) -> float:
    """What the BOOSTED WITH of `card` is worth to `me` if the card is spent as a boost now (0 for a card without one), read
    from the card's `boost` moment: the cards it draws (unknown: CARD_VALUE each), the action it gains (only on the own turn),
    the hit points it heals or deals (the best blow on a rival, a kill and the hero's finishing blow included) and the
    look at the rival's hand that strips a card from it. Whoever spends the card still pays its keep value."""
    fx = card_effects(card)
    ops = fx.moments.get("boost") if fx is not None else None
    if not ops:
        return 0.0
    hero = game.hero(me)
    total = 0.0
    for op in walk_ops(ops):
        kind = op["op"]
        n = op["amount"] if isinstance(op.get("amount"), int) else 1
        if kind == "draw" and op["player"] == "owner":
            total += CARD_VALUE * n
        elif kind == "gain_action" and game.turn == me:
            total += BOOST_ACTION * n
        elif kind == "heal" and hero.alive:
            total += W_MEDUSA_HP * min(n, hero.max_hp - hero.hp)
        elif kind == "damage":
            total += max((weight(f) * min(n, f.hp) * chip_factor(f, n) + ((HERO_KILL + LETHAL if f.hero else kill_value(game, f)) if f.hp <= n else 0.0)
                          for f in game.foes(me)), default=0.0)
        elif kind == "look_hand" and game.players[1 - me].hand:
            total += LOOK_VALUE + STRIP_VALUE
    return total


def bot_may_spend(card) -> bool:
    """The bot spends this card as a boost: any card with a boost value except a finisher (The Big Reveal, Iván 3/11: never, with no
    last resort). It is not a rule of the game: the human may boost with it, and the engine accepts it."""
    return can_be_boost(card) and boost_limit(card) < FINISHER_BOOSTS


def maneuver_may_spend(card) -> bool:
    """... and in a Maneuver (ESCAPE ARTIST included) never the card that brings the hero back (All Part of the Show: Iván, "very
    rarely a boost"): a hard gate, because the heal in the position value outweighed any keep price."""
    return bot_may_spend(card) and not defers_defeat(card)


def declined_draws(card) -> int:
    """Cards the card draws when its free BOOST is declined (I Never Miss), read from its `unboosted` ops."""
    fx = card_effects(card)
    ops = fx.moments.get("unboosted") if fx is not None else None
    return sum(op["amount"] for op in walk_ops(ops or []) if op["op"] == "draw" and isinstance(op.get("amount"), int))


def free_boosts(game: Game, me: int, card, hand, ctx=None) -> list:
    """The cards the hand would spend to BOOST `card` with by its own text (`may_boost`, `max_boosts`): the biggest boosts,
    best BOOSTED WITH first on a tie. Empty when the card has no free BOOST or nothing in the hand can be spent. Pandora's Hera's Curiosity
    (R1, `ai_pandora_cards`) is in it only for a blow `ctx` (`target`, `atk_value`, `def_value`: the card's value before any boost) that she
    survives with Hera alone (`hera_may_boost`, what `choose_combat_boost` then spends); without `ctx`, never."""
    limit = boost_limit(card)
    spare = [x for x in hand if x is not card and bot_may_spend(x)]
    if any(ai_pandora_cards.holds_hera(game, me, x) for x in spare) and not (
            ctx is not None and limit and ai_pandora_cards.hera_may_boost(game, me, ctx, spare, bot_may_spend)):
        spare = [x for x in spare if not ai_pandora_cards.holds_hera(game, me, x)]
    return sorted(spare, key=lambda x: (-x.boost, -boost_effect_value(game, me, x), x.card_id))[:limit]


def is_striker(game: Game, f: Fighter) -> bool:
    prof = fighter_profile(game, f)
    return prof is not None and prof["role"] == "striker"


def beside_stake(game: Game, player: int) -> float:
    """What a sidekick standing next to the hero is worth: ADJACENT_BASE for the deck, plus ADJACENT_PER_CARD for each card of
    NEXT_TO_HERO in hand. Zero when the hero's deck has none of them (shared by the heuristic and the search)."""
    st = game.players[player]
    if not any(c.title in NEXT_TO_HERO for c in st.full_set):
        return 0.0
    return ADJACENT_BASE + ADJACENT_PER_CARD * sum(c.title in NEXT_TO_HERO for c in st.hand)


class MedusaAI(Controller):
    """No randomness of its own: ties are broken by id, so given the game (seed) it is deterministic."""

    revive_allies_only = True

    def __init__(self, me: int = 0):
        self.me = me
        self._plan_moves: dict[str, int] = {}
        self._plan_spot: int | None = None
        self._strike_cache: dict = {}
        self._effect_ai = None
        self.journal = None                 # decision_log.DecisionJournal: set by whoever wants the decisions written
        self._ranked: list = []             # the candidates of the last plan and the scores of the last defence: for the journal
        self._decided: dict[int, float] = {}    # last plan: the value that decided each first action it weighed (act id -> value), when it chose by the plan of two actions
        self._decided_via = "ranked"        # how the last plan chose: ranked (the first of the ranking), lethal (the finishing blow) or two_actions (the best first action plus the best second)
        self._defense_scores: list = []

    # ---------- game setup ----------
    def style(self, game: Game) -> frozenset:
        """Play style of the bot's hero, derived from its data (`ai_profile.derive_style`) and cached per hero."""
        hero = game.hero(self.me)
        if not hasattr(self, "_styles"):
            self._styles = {}
        if hero.name not in self._styles:
            places = game.fx.hero_rule(self.me, "maneuver_boost_places_hero")
            most = max((boost_limit(c) for c in game.players[self.me].full_set if c.usable_by(hero.name)), default=0)
            self._styles[hero.name] = derive_style(places, most)
        return self._styles[hero.name]

    def hit_and_run(self, game: Game) -> bool:
        return STYLE_HIT_AND_RUN in self.style(game)

    def holds_defense(self, game: Game) -> bool:
        """The bot's hand has a card its hero can defend with."""
        hero = game.hero(self.me)
        return any(c.can_defend and c.usable_by(hero.name) for c in game.players[self.me].hand)

    def keep(self, game: Game, card, hand, reliance: float = 0.0, spending_on_finisher: bool = False) -> float:
        """`keep_value` plus what the position adds (`situational_keep`)."""
        return keep_value(card, hand, reliance) + situational_keep(game, self.me, card, hand, spending_on_finisher)

    def should_mulligan(self, game: Game, hand) -> bool:
        """Bad opening hand: no card to attack with, or three or more that are no use for attacking (schemes and
        pure defenses). The mulligan is once only (the session applies it)."""
        attackers = sum(1 for c in hand if c.can_attack)
        return attackers == 0 or len(hand) - attackers >= 3

    def choose_setup(self, game: Game, hand) -> dict[str, int]:
        """Starting spaces: Medusa on her start space and the Harpies in their start zone. With Clutching Claws or The
        Hounds of Mighty Zeus in hand they move forward (the best `harpy_score` against the rival pieces already
        placed); without them they stay back, as far as possible from Hellboy and close to Medusa."""
        me, b = self.me, game.board
        start = game.start_spaces[me]
        taken = {f.pos for f in game.foes(me)} | {start}
        zone = [s for s in sorted(b.spaces) if b.share_zone(start, s) and s not in taken]
        forward = any(c.title in ("Clutching Claws", "The Hounds of Mighty Zeus") for c in hand)
        plan = {game.hero(me).fid: start}
        for h in sorted((f for f in game.own(me) if not f.hero), key=lambda f: f.fid):
            pool = zone or [s for s in sorted(b.spaces) if s not in taken]
            if forward:
                best = max(pool, key=lambda s: (self.harpy_score(game, h, s), -s))
            else:
                beside = self.beside_hero_stake(game) > 0
                best = max(pool, key=lambda s: (beside and s in b.adj[start], -self.harpy_score(game, h, s), -b.distance(start, s), -s))
            plan[h.fid] = best
            taken.add(best)
            zone = [s for s in zone if s != best]
        return plan

    # ---------- start of turn ----------
    def pick_ability_target(self, game: Game) -> Fighter | None:
        """Target of Medusa's start-of-turn ability; with any other hero there is (as yet) no ability."""
        medusa = game.hero(self.me)
        if medusa.name != "Medusa":
            return None
        targets = [f for f in game.foes(self.me) if game.board.share_zone(medusa.pos, f.pos)]
        if not targets:
            return None
        kills = [f for f in targets if f.hp <= 1]
        if kills:
            return min(kills, key=lambda f: (not f.hero, f.fid))
        side = [f for f in targets if not f.hero]
        if side and min(f.hp for f in side) <= 3:
            return min(side, key=lambda f: (f.hp, f.fid))
        heroes = [f for f in targets if f.hero]
        return heroes[0] if heroes else side[0]

    def take_turn(self, game: Game) -> None:
        target = self.pick_ability_target(game)
        if target:
            game.use_ability(self.me, GAZE, target)
        while tracks.turn_goes_on(game) and game.winner is None and game.hero(self.me).alive:
            self.execute(game, self.plan(game))

    # ---------- planning ----------
    def plan(self, game: Game) -> Act:
        act = self._plan(game)
        decision_log.emit(self, game, "plan", lambda: {**self.plan_journal(act), **ai_double.journal_note(game, self.me, act)})
        return act

    def plan_journal(self, act: Act) -> dict:
        """The decision journal's view of the last `plan`: the scored candidates, the chosen one flagged (it can be an act the
        ranking did not put first), same shape as the search's. Built only when a journal is attached."""
        deciding = self._decided_via == "two_actions"
        # the score is the one the choice was made with: the plan of two actions weighs only the first actions it tried (the rest of the ranking
        # is scored one step ahead and is not comparable), so those alone are listed; `one_step` is the ranking's own score of each
        shown = [a for a in self._ranked if id(a) in self._decided] if deciding else self._ranked
        alternatives = [{"move": decision_log.describe_act(a), "score": round(self._decided[id(a)] if deciding else a.total, 4),
                         "one_step": round(a.total, 4), "exp_damage": round(a.exp_damage, 3), "p_kill": round(a.p_kill, 3),
                         **({"chosen": True} if a is act else {})} for a in shown]
        if not any(a.get("chosen") for a in alternatives):
            alternatives.append({"move": decision_log.describe_act(act), "score": round(act.total, 4), "one_step": round(act.total, 4), "chosen": True})
        value = self._decided.get(id(act), act.total) if deciding else act.total
        return {"chosen": decision_log.describe_act(act), "alternatives": alternatives, "expected": value, "via": self._decided_via}

    def _plan(self, game: Game) -> Act:
        model = Model(game, self.me)
        ranked = self._ranked = self.candidates(game, model)
        self._decided, self._decided_via = {}, "ranked"
        kill = self.lethal_attack(game, ranked)
        # an act the ranking already sees winning the game (Pact Of Peace on a 1 HP hero) beats the shortcut
        if kill is not None and not (ranked[0] is not kill and ranked[0].total >= DEATH / 2):
            self._decided_via = "lethal"
            return kill
        forged = self.kiting_forged(game)
        if forged is not None:
            self._decided_via = "kite"
            return forged
        width = TOP_FIRST_DESPERATE if self.desperation(game) >= 0.3 else TOP_FIRST
        firsts = (ranked[:width] + self.approach_acts(game, ranked[width:]) + self.strike_firsts(game, ranked[width:])
                  + self.blow_firsts(game, ranked[width:]))
        if game.actions_left < 2:
            return firsts[0]
        self._decided_via = "two_actions"
        best, best_v = None, None
        blow = self.holds_a_blow(game, ranked)
        for a1 in firsts:
            g1 = self.apply_expected(game, a1)
            if g1.winner is not None:
                second = self.outcome(g1)
            elif not g1.own(self.me) or not g1.hero(self.me).alive:     # the first action took every fighter, or the hero alone (the Leshen's Vanish into Murder), off the board: no second action
                second = 0.0
            else:       # what the first action did with the hero's blow goes on counting for the second one
                rest = self.candidates(g1, model, walked_out=blow and self.walks_out(game, a1),
                                       struck=a1.kind == "attack" and a1.fid == game.hero(self.me).fid)
                second = rest[0].total if rest else 0.0      # nothing: all that is left is a free action to attack and no attack is possible
            total = a1.value + second
            self._decided[id(a1)] = total
            if best_v is None or total > best_v + 1e-9:
                best, best_v = a1, total
        return best

    def kiting_forged(self, game: Game) -> Act | None:
        """Pandora's R4 (`ai_pandora_cards.kite_pays`, Ivan 29/11/2026): few cards, the rival many more, nothing to defend with: Forged by Hephaestus
        is played now as a scheme (a hard gate: no ranking of Maneuvers is looked at, and `maneuver_acts` never boosts with it). The space is
        `EffectAI._space`'s, the action it gives back the next plan's."""
        hand = game.players[self.me].hand
        card = next((c for c in hand if ai_pandora_cards.forged_is_kiting(game, self.me, c)), None)
        if card is None or self.survives_two_attacks(game):
            return None
        return Act("scheme", 0.0, game.hero(self.me).fid, "", card)

    def lethal_blows(self, game: Game, model: Model | None = None) -> set[tuple[str, str]]:
        """(attacker, target) of the attacks on the rival hero that kill it with at least LETHAL_GO chance: the one notion of a "lethal attack"
        (`lethal_attack`'s first rule) that Pandora's R4 lets beat Forged in both AIs."""
        rival = game.hero(1 - self.me)
        return {(a.fid, a.target) for a in self.attack_acts(game, model or Model(game, self.me)) if a.target == rival.fid and a.p_kill >= LETHAL_GO}

    def survives_two_attacks(self, game: Game, model: Model | None = None) -> bool:
        """Ivan 29/11/2026: "if she can defend or survive 2 attacks, she may attack". The chance that the worst rival fighter kills her with its two
        blows of the next turn (`two_hit_threat`: her defenses in hand count, wherever she stands) is under SURVIVAL_P, the project's own line
        for the fear of dying. Pandora's R4 lets an attack beat Forged (and follow it) only then."""
        hero, model, hand = game.hero(self.me), model or Model(game, self.me), game.players[self.me].hand
        risk = max((self.two_hit_threat(model, e, hero, hand)[1] for e in game.foes(self.me) if e.pos is not None), default=0.0)
        return risk < SURVIVAL_P

    def kite_after(self, game: Game) -> bool:
        """Pandora's R4 after the Forged she played this turn, with nothing that lets her fight (`survives_two_attacks`): no attack but a lethal one
        and no Maneuver that ends nearer to the rival than where Forged left her (`ai_pandora_cards.keeps_the_floor`)."""
        return ai_pandora_cards.kite_floor(game, self.me) is not None and not self.survives_two_attacks(game)

    def lethal_attack(self, game: Game, ranked: list[Act]) -> Act | None:
        """The attack to open with when this turn can finish the rival hero: one that kills with LETHAL_GO or more
        chance, or (two actions) the biggest of two different attacks whose expected damage together clears its hit points
        by TWO_ATTACK_MARGIN.
        Survival terms never hold it back: a win now needs no defense next turn."""
        rival = game.hero(1 - self.me)
        hits = [a for a in ranked if a.kind == "attack" and a.target == rival.fid]
        sure = [a for a in hits if a.p_kill >= LETHAL_GO]
        if sure:
            return max(sure, key=lambda a: (a.p_kill, a.value))
        if game.actions_left >= 2:
            ordered = sorted(hits, key=lambda a: -a.exp_damage)
            for i, first in enumerate(ordered):
                second = next((b for b in ordered[i + 1:] if b.card.title != first.card.title), None)
                if second is not None and first.exp_damage + second.exp_damage >= rival.hp + TWO_ATTACK_MARGIN:
                    return first
        return None

    def approach_acts(self, game: Game, rest: list[Act]) -> list[Act]:
        """Maneuvers outside the top acts that end in reach of a rival when none is in reach now and the hand has an
        attack: their worth is the attack the second action makes of them, which the one-step ranking cannot see
        (a hero with fear of the rival's hits would otherwise stand still and draw until the hand overflows)."""
        hero = game.hero(self.me)
        if hero.name == "Medusa" or self.hit_and_run(game) or any(game.can_attack(hero, e) for e in game.foes(self.me)):
            return []
        if not any(c.can_attack and c.usable_by(hero.name) for c in game.players[self.me].hand):
            return []
        board, foes = game.board, game.foes(self.me)
        return [a for a in rest if a.kind == "maneuver" and hero.fid in a.moves
                and any(board.can_reach_target(a.moves[hero.fid], e.pos, hero.ranged, hero.reach) for e in foes)][:APPROACH_TOP]

    def blow_firsts(self, game: Game, rest: list[Act]) -> list[Act]:
        """The best attacks outside the top acts, with a second action left: the one-step ranking prices each of them where
        the attacker stands (in reach of the rival, both its blows to come) and buries them under every maneuver that walks
        away, but the second action can walk away just the same after the blow has landed. Without them a hero next to a
        rival that chases it never struck: it only stepped back (live, Sinbad against Hellboy: one attack in nine turns)."""
        if game.actions_left < 2:
            return []
        return [a for a in rest if a.kind == "attack"][:BLOW_FIRSTS]

    def strike_firsts(self, game: Game, rest: list[Act]) -> list[Act]:
        """Hit and run: placements (boosted Maneuvers) that end in reach of a rival hero with an attack still to play. The
        one-step ranking buries them under the fear of standing in reach; their worth is the blow the second action lands
        (`opportunity_bonus`), which only the two-action plan sees."""
        hero = game.hero(self.me)
        if not self.hit_and_run(game) or game.actions_left < 2 or any(game.can_attack(hero, e) for e in game.foes(self.me)):
            return []
        board, rivals = game.board, [e for e in game.foes(self.me) if e.hero]
        return [a for a in rest if a.kind == "maneuver" and a.boost is not None and hero.fid in a.moves
                and any(board.can_reach_target(a.moves[hero.fid], e.pos, hero.ranged, hero.reach) for e in rivals)][:STRIKE_FIRSTS]

    def opportunity_bonus(self, game: Game, model: Model, a: Act) -> float:
        """Hit and run: what an attack of the hero on a rival hero is worth beyond its own value when it is the real chance to
        strike: OPPORTUNITY_PER_POINT for each point of expected blow over OPPORTUNITY_FLOOR. The blow counts the boosts the
        card takes at their full printed value (they are in the hand: no guess, unlike `attack_outcome`'s discount for
        unknown cards), against the rival's likely defense, and is shrunk by the chance the rival holds a card that cancels the
        effects of the attack (the Big Reveal's boosts and its return). A small or doubtful blow gets nothing: the bot would
        rather stay out of reach than trade it."""
        if a.kind != "attack" or not self.hit_and_run(game):
            return 0.0
        f, t, c = game.fighters[a.fid], game.fighters[a.target], a.via or a.card
        poke = POKE_FLOOR.get(c.title)
        if not (f.hero and t.hero) and poke is None:      # only the hero's blow on a rival hero is "the chance"; a nibble is allowed to a sidekick too
            return 0.0
        atk = self.card_value(game, f, t, c) + game.attack_bonus(f, t) + self.during_gain(game, c)
        atk += sum(x.boost for x in free_boosts(game, self.me, c, game.players[self.me].hand))
        blow = sum(p * min(t.hp, max(0.0, atk - (dv or 0))) for p, dv in model.defense_dist(t))
        blow *= 1 - model.p_holds(cancels_effects)
        chance = OPPORTUNITY_PER_POINT * max(0.0, blow - OPPORTUNITY_FLOOR) if f.hero and t.hero else 0.0
        nibble = POKE_SHARE * OPPORTUNITY_PER_POINT * max(0.0, blow - poke) if poke is not None else 0.0     # a small blow with a card worth a nibble (it also bluffs a finisher)
        return max(chance, nibble)

    def holds_a_blow(self, game: Game, acts: list[Act]) -> bool:
        """My hero has an attack among `acts` (it can play it now) and has not attacked this turn."""
        hero = game.hero(self.me)
        return hero.fid not in game.fx.attacked and any(a.kind == "attack" and a.fid == hero.fid for a in acts)

    def walks_out(self, game: Game, a: Act) -> bool:
        """The maneuver `a` leaves my hero where its attack reaches no rival."""
        hero = game.hero(self.me)
        return (a.kind == "maneuver" and hero.fid in a.moves and
                not any(game.board.can_reach_target(a.moves[hero.fid], e.pos, hero.ranged, hero.reach) for e in game.foes(self.me)))

    def candidates(self, game: Game, model: Model, walked_out: bool = False, struck: bool = False) -> list[Act]:
        """Legal actions ordered by own value + value of the position they leave. Passing does not exist: a maneuver without moving still draws.
        A maneuver that walks the hero out of a blow it holds and has not played this turn (`holds_a_blow`, `walks_out`) is valued
        without the cover of its sidekicks (`position_value`): hiding behind them is not worth giving the blow up. `walked_out`
        and `struck` say what an earlier action of this same turn, only played in the plan, did: it already walked out (no act
        gets the cover) or the hero already struck (every act does)."""
        if tracks.attack_only(game):                 # only free actions to attack are left (John Henry, Wyatt Earp): nothing else may be played
            acts = [a for a in self.attack_acts(game, model) if game.paid_actions > 0 or game.free_attack_for(a.target) is not None or not game.free_attacks]
        else:
            acts = self.attack_acts(game, model) + self.scheme_acts(game, model) + self.maneuver_acts(game, model)
            if self.kite_after(game):       # Pandora's R4: nothing to fight with after Forged: only a lethal attack is left of the attacks
                rival = game.hero(1 - self.me).fid
                acts = [a for a in acts if a.kind != "attack" or (a.target == rival and a.p_kill >= LETHAL_GO)]
        blow = not struck and self.holds_a_blow(game, acts)
        for a in acts:
            g = self.apply_expected(game, a)
            if g.winner is not None:
                a.total = a.value + self.outcome(g)
                continue
            cover = not walked_out and not (blow and self.walks_out(game, a))
            a.total = a.value + self.position_value(g, model, cover=cover) + self.opportunity_bonus(game, model, a)
            if g.actions_left == 0:
                a.total += self.terminal_value(g, model)
        unique = {(a.kind, a.fid, a.target, a.card and a.card.card_id, a.boost and a.boost.card_id,
                   tuple(sorted(a.moves.items())), a.spot, a.variant): a for a in reversed(acts)}   # the 1st of each one
        return sorted(unique.values(), key=lambda a: -a.total)

    def outcome(self, g: Game) -> float:
        """A game finished in the expected state: lost (exhaustion) or won (a scheme that finishes the rival)."""
        return DEATH if g.winner == self.me else -DEATH

    # ----- attacks -----
    def attack_acts(self, game: Game, model: Model) -> list[Act]:
        hand = game.players[self.me].hand
        out = []
        for f in game.own(self.me):
            for t in game.foes(self.me):
                if not game.can_declare_attack(f, t):
                    continue
                seen = set()
                for c in hand:
                    if (c.title in seen or not enraged.may_attack_with(game, self.me, c) or not c.usable_by(f.name)
                            or not game.attack_card_reaches(f, t, c) or ai_mary.holds_for_third(game, self.me, c) or ai_elektra.holds(game, self.me, c)):
                        continue
                    seen.add(c.title)
                    value, dmg, kill = self.attack_outcome(game, model, f, t, c)
                    act = Act("attack", value, f.fid, t.fid, c, exp_damage=dmg, p_win=self.p_win_of(game, model, f, t, c),
                              p_kill=kill)
                    out.append(self.setup_act(game, model, f, t, act) if c.title == SLEIGHT else act)
        return out

    def setup_act(self, game: Game, model: Model, f: Fighter, t: Fighter, act: Act) -> Act:
        """Sleight Of Hand with a finisher (The Big Reveal) in the hand: playing it is the way to launch the finisher. The rival's
        card is face up when the swap is decided, so the finisher is played only against a defense it beats (and Sleight Of Hand, back
        in the hand, boosts it). Worth the finisher's blow plus SETUP_EDGE; when the rival holds a card that cancels the effects of the
        attack (Feint) no swap is offered and the blow stays a 1, but the bait worked: the cancel is spent (CANCEL_BAIT) and cannot
        cancel the finisher later. The act stays Sleight Of Hand; `via` is the finisher."""
        from .ai_effects import SWAP_MARGIN, _KnownDefense
        finishers = finishers_in(game.players[self.me].hand, f.name)
        if not finishers:
            return act
        cancel = model.p_holds(cancels_effects)
        best = None
        for card in finishers:
            value = dmg = kill = win = 0.0
            for p, dv in model.defense_dist(t):          # the swap is taken only against a defense the finisher beats by the margin (as `EffectAI._swap_attack`)
                known = _KnownDefense(game, self.me, dv or 0)
                kept = self.attack_outcome(game, known, f, t, act.card)[0]
                swapped = self.attack_outcome(game, known, f, t, card)
                if swapped[0] - kept > SWAP_MARGIN:
                    value += p * (swapped[0] + SETUP_EDGE)
                    dmg, kill, win = dmg + p * swapped[1], kill + p * swapped[2], win + p * (swapped[1] > 0)
                else:
                    value += p * kept
            if best is None or value > best[1]:
                best = (card, value, dmg, kill, win)
        card, value, dmg, kill, win = best
        if value <= act.value and not cancel:
            return act
        return Act("attack", (1 - cancel) * value + cancel * (act.value + CANCEL_BAIT), f.fid, t.fid, act.card,
                   exp_damage=(1 - cancel) * dmg, p_win=(1 - cancel) * win, p_kill=(1 - cancel) * kill, via=card)

    def eval_attack(self, game: Game, model: Model, f: Fighter, t: Fighter, c) -> float:
        return self.attack_eval(game, model, f, t, c)[0]

    def card_value(self, game: Game, f: Fighter, t: Fighter, c) -> float:
        """The value an attack card will have against `t`: the printed one, or the one its DURING sets when that is
        known now (Raphael's Slapshot with Casey next to the target, Payback time! after a lost combat)."""
        if c.title == "Slapshot" and any(o.name == "Casey Jones" and o.pos in game.board.adj[t.pos]
                                         for o in game.own(f.owner) if o.pos is not None):
            return 6.0
        if c.title == "Payback time!" and game.fx.lost[f.owner]:
            return 5.0
        if c.title == MASTER and self.strange_with_wong(game, f.owner):
            return 4.0
        if c.title == DAUGHTER and f.pos is not None and t.pos is not None and t.pos in game.board.adj[f.pos]:
            return 6.0                  # Misty Knight (the only fighter that plays it) is next to the target
        if c.title == BETTER and game.fx.won[f.owner]:
            return 6.0
        if c.title == WORTHY and t.hero:
            return 5.0                  # Tomoe Gozen: against a hero this card is worth 5
        if (regicide := ai_philippa.attack_value(c, t)) is not None:
            return regicide             # Philippa: Regicide is 6 against a hero
        if (doom := ai_achilles.attack_value(game, f, c)) is not None:
            return doom                 # Achilles: The Day of Your Doom is 5 when Patroclus can pay its 2 damage
        if (chupa_value := chupa_ai.attack_value(game, f.owner, c)) is not None:
            return chupa_value        # Chupacabra: The More They Struggle, Ambush, Wounded Beast
        if (robin_value := ai_robin.attack_value(game, f.owner, c)) is not None:
            return robin_value        # Robin Hood: Ambush adds the BOOST of a card of the rival's hand
        if (tesla_value := ai_tesla.attack_value(game, f.owner, c)) is not None:
            return tesla_value        # Nikola Tesla: Death Ray at the tier his coils pay for, X-Ray Radiation's BOOST
        if (loki_value := ai_loki.attack_value(game, f.owner, c)) is not None:
            return loki_value         # Loki: Ragnarök per TRICK in their hand, Shapeshifter per card, Underhanded's 6, Laevateinn's revealed BOOST
        if (mary_value := ai_mary.attack_value(game, f.owner, c, f)) is not None:
            return mary_value         # Bloody Mary: Speak Three Times as the third action, Jump Scare away from her start, Out Of The Mirror's BOOST
        own = own_value(game, f, c)
        if own is not None:
            return own                  # Sinbad: a VOYAGE card's +1 per VOYAGE card in the pile, Momentous Shift's 5
        if (own := ai_washington.own_value(game, f, c)) is not None:
            return own                  # Washington: Make A Stand's 5 standing still, Network Of Spies' friends in his zone
        if c.title == PLANNED and f.pos is not None and game.fx.turn_start_pos.get(f.fid) == f.pos:
            return 5.0
        if (source_value := ciri_ai.attack_value(game, f.owner, c)) is not None:
            return source_value         # Ciri: the value the SOURCE gives the card
        if c.title == CEASE:
            return 4.0                  # attacking (this is only asked of attacks)
        if c.title == SAVAGE and game.actions_left >= 2 and game.turn == f.owner:
            return float(SAVAGE_VALUE)  # the action after this one pays for the 9 (EffectAI decides it in the combat)
        return float(c.value)

    def room_after_play(self, game: Game) -> int | None:
        """Cards the hand can take once the card being played has left it (`hand_room`); None without a limit to respect."""
        room = hand_room(game, self.me)
        return None if room is None else room - (len(game.players[self.me].hand) - 1)

    def rival_average_boost(self, game: Game) -> float:
        """The BOOST of the card on top of the rival's deck, as far as public information goes: the average of the cards it has not
        played yet (its composition minus its discard pile)."""
        st = game.players[1 - self.me]
        left = [c for c in st.full_set if c not in st.gone]
        return sum(c.boost for c in left) / len(left) if left else 0.0

    @staticmethod
    def strange_with_wong(game: Game, owner: int) -> bool:
        """Doctor Strange and Wong stand next to each other (Master of Kamar-Taj is worth 4)."""
        hero = game.hero(owner)
        return hero.pos is not None and any(o.name == "Wong" and o.pos in game.board.adj[hero.pos] for o in game.own(owner))

    @staticmethod
    def ignores_defense(game: Game, f: Fighter, t: Fighter, c) -> bool:
        """The card makes the rival's card count for nothing: Cloak of Levitation with Doctor Strange himself next to the opposing
        fighter, World's Greatest Assassin after a combat won this turn."""
        if c.title == ASSASSIN:
            return bool(game.fx.won[f.owner])
        if ai_washington.circumvents(game, f, c):
            return True                 # Washington's Circumvent with a ruse token on it
        if ai_robin.ignores_defense(game, f.owner, c):
            return True                 # Robin Hood's Highway Robbery
        hero = game.hero(f.owner)
        return c.title == CLOAK and hero.pos is not None and t.pos is not None and t.pos in game.board.adj[hero.pos]

    def p_win_of(self, game: Game, model: Model, f: Fighter, t: Fighter, c) -> float:
        atk = self.card_value(game, f, t, c) + game.attack_bonus(f, t)
        atk += BOOST_RELIANCE * sum(x.boost for x in free_boosts(game, self.me, c, game.players[self.me].hand))
        atk += self.during_gain(game, c)
        ignore = self.ignores_defense(game, f, t, c)
        return sum(p for p, dv in model.defense_dist(t) if game.combat_damage_taken(t, atk - (0 if ignore else (dv or 0))) >= 1)

    def during_gain(self, game: Game, c) -> float:
        """What the DURING of a Donatello attack is expected to add to its value: Electro grenade removes up to 4
        attack or versatile cards of the own discard pile (+1 each), Untested enhancements adds the boost of the
        bottom card of the deck (the average of the cards still to come, discounted: it is unknown)."""
        mine = game.players[self.me]
        if c.title == ciri_ai.CHANNEL:
            return ciri_ai.during_gain(game, self.me, c, mine.hand)
        if c.title == ELECTRO_GRENADE:
            return min(4, sum(1 for x in mine.discard if x.can_attack))
        if c.title == UNTESTED:
            unseen = [x for x in mine.full_set if x not in mine.hand and x not in mine.gone]
            return BOOST_RELIANCE * sum(x.boost for x in unseen) / len(unseen) if unseen else 0.0
        if c.title in BLIND_BOOST:      # free boosts from the top of the deck: the bot knows what its deck still holds
            times, limit = BLIND_BOOST[c.title]
            unseen = [x for x in mine.full_set if x not in mine.hand and x not in mine.gone]
            gain = BOOST_RELIANCE * times * sum(x.boost for x in unseen) / len(unseen) if unseen else 0.0
            return gain if limit is None else min(gain, max(0.0, limit - (c.value or 0)))
        return 0.0

    def attack_eval(self, game: Game, model: Model, f: Fighter, t: Fighter, c) -> tuple[float, float]:
        return self.attack_outcome(game, model, f, t, c)[:2]

    def attack_outcome(self, game: Game, model: Model, f: Fighter, t: Fighter, c) -> tuple[float, float, float]:
        """(value, expected damage, probability of killing `t`) of attacking `t` with `f` and card `c`."""
        hand = game.players[self.me].hand
        atk, cost = self.card_value(game, f, t, c) + game.attack_bonus(f, t), CARD_VALUE + 0.05 * c.boost    # ANUNG UN RAMA's +2, a live ONGOING
        boosts = free_boosts(game, self.me, c, hand)
        atk += BOOST_RELIANCE * sum(x.boost for x in boosts)
        cost += CARD_VALUE * len(boosts)
        effects = BOOST_RELIANCE * sum(boost_effect_value(game, self.me, x) for x in boosts)     # what spending them also does
        atk += self.during_gain(game, c)
        if c.title == SAVAGE and game.actions_left >= 2:
            cost += ACTION_VALUE                    # the 9 costs an additional action
        if "invention" in c.tags:
            cost -= INVENTION_PLAY
        e_net = p_win = p_kill = gaze_dmg = 0.0
        ignore = self.ignores_defense(game, f, t, c)
        dist = model.defense_dist(t)
        double = ai_double.has_second(game, f.owner, c)
        for p, dv in dist:
            net = game.combat_damage_taken(t, max(0.0, atk - (0 if ignore else (dv or 0))))     # Luke Cage: 2 less
            won = net >= 1
            e_net += p * min(net, t.hp)
            p_win += p * won
            extra = min(GAZE_DAMAGE, max(0.0, t.hp - net)) if (c.title == "Gaze of Stone" and won) else 0.0
            gaze_dmg += p * extra
            p_kill += p * (net + extra >= t.hp)
            if double:                  # DOUBLE ATTACK: the second part, against what is left of the target and a new defense
                second_dmg, second_kill = ai_double.second_part(game, f, t, c, dv, min(net, t.hp), dist)
                e_net += p * second_dmg
                p_kill += p * second_kill
        w = weight(t)
        value = w * (e_net + gaze_dmg) - cost + effects
        if p_kill > 0:      # the kill prize is only looked up when the blow can kill (it scans both decks)
            value += (HERO_KILL + LETHAL if t.hero else kill_value(game, t)) * p_kill   # finishing the hero wins the game
        if t.hero and f.owner == self.me:
            # damage already done is worth more than what could only be done later (`win_progress` discounts it)
            value += self.desperation(game) * WIN_PRIZE * (e_net + gaze_dmg) / max(t.hp, 1)
        always, on_win = AFTER_BONUS.get(c.title, (0.0, 0.0))
        value += always + on_win * p_win
        value += ciri_ai.after_value(game, self.me, c, p_win, w, CARD_VALUE)
        value += ai_sinbad.after_value(game, self.me, c, p_win, w, CARD_VALUE, W_MEDUSA_HP, self.room_after_play(game), t.hp)
        value += chupa_ai.after_value(game, self.me, c, p_win, w, CARD_VALUE, W_MEDUSA_HP, ACTION_VALUE)
        value += ai_loki.after_value(game, self.me, c, p_win, w, CARD_VALUE, W_MEDUSA_HP)
        value += ai_robin.after_value(game, self.me, c, p_win, w, CARD_VALUE, f)
        value += ai_tesla.after_value(game, self.me, c, p_win, w, CARD_VALUE)
        value += ai_mary.after_value(game, self.me, c, CARD_VALUE, W_MEDUSA_HP)
        value += ai_rosie.after_value(game, self.me, c, p_win, w, CARD_VALUE, W_MEDUSA_HP, t.hp)
        value += ai_washington.after_value(game, self.me, c, p_win, w, CARD_VALUE, W_MEDUSA_HP, t.hp, ACTION_VALUE, HARPY_VALUE)
        value += ai_philippa.after_value(game, self.me, c, p_win, w, CARD_VALUE)
        value += ai_wyatt.after_value(game, self.me, c, p_win, w, CARD_VALUE, self.room_after_play(game), p_kill)
        if f.owner == self.me:
            value += ai_wyatt.showdown_edge(game, self.me, p_win, CARD_VALUE, self.room_after_play(game))     # winning opens SHOWDOWN
        if ai_philippa.ends_turn(c):     # Spellbreaker's AFTER ends the turn: the actions still to spend are lost
            value -= ACTION_VALUE * max(0, game.actions_left - 1)
        if c.title == WITNESS:           # the AFTER ends the turn: the actions still to spend are lost
            value -= ACTION_VALUE * max(0, game.actions_left - 1)
        if c.title == RINGS:             # the damage dealt heals the fighter and the friendly ones beside it (only what is missing counts)
            near = [o for o in game.own(f.owner) if o is f or (o.pos is not None and f.pos is not None and o.pos in game.board.adj[f.pos])]
            value += W_MEDUSA_HP * min(e_net, sum(o.max_hp - o.hp for o in near)) * p_win
        if c.title == EYES and game.fx.won[f.owner] and game.players[1 - f.owner].hand:       # the rival discards a card of their choice
            value += STRIP_VALUE
        if c.title in DISCARD_EFFECTS:
            decisive = p_kill >= 0.5 or (p_win >= 0.85 and e_net >= 5)
            if not decisive:
                value -= self.transform_penalty(game, model)
        return value, e_net + gaze_dmg, p_kill

    def transform_penalty(self, game: Game, model: Model) -> float:
        opp = 1 - self.me
        if game.form(opp) == ANUNG or model.destinies_unseen() == 0:
            return 0.0
        remaining = 6 - game.destiny_count(opp)
        return TRANSFORM_PENALTY.get(remaining, 0.0)

    # ----- planes -----
    def scheme_acts(self, game: Game, model: Model) -> list[Act]:
        """Medusa's two schemes keep their planned targets (C5 presets); any other interpreted hero's scheme is
        valued by simulating it (`scheme_act`), one act per title."""
        medusa = game.hero(self.me)
        interpreted = game.fx.interprets(self.me)
        out, seen = [], set()
        for c in game.players[self.me].hand:
            if not c.is_scheme or c.title in seen:
                continue
            fighter = scheme_fighter(game, self.me, c)
            if fighter is None:
                continue
            if held_for_plan(game, self.me, c, game.players[self.me].hand):
                continue      # a boost of the finisher (the Magician) is not played as a scheme while a Big Reveal may still come (Iván: almost never)
            if ai_pandora_cards.zeus_waits(game, self.me, c):
                continue      # Pandora's Zeus's Mischief: two Miseries revealed and room for the cards it draws first (Ivan 29/11/2026)
            seen.add(c.title)
            if c.title == "A Momentary Glance":
                for t in game.foes(self.me):
                    if game.board.share_zone(medusa.pos, t.pos):
                        dmg = min(GLANCE_DAMAGE, t.hp)
                        v = weight(t) * dmg + (kill_value(game, t) if not t.hero and t.hp <= GLANCE_DAMAGE else 0) - CARD_VALUE
                        out.append(Act("glance", v, medusa.fid, t.fid, c))
            elif c.title == "Winged Frenzy":
                out.append(self.frenzy_act(game, model, c))
            elif interpreted:
                out.append(self.scheme_act(game, c, fighter))
        return [a for a in out if a is not None]

    def scheme_act(self, game: Game, card, fighter: Fighter | None = None) -> Act | None:
        """A scheme played on a blind clone with EffectAI deciding inside (`EffectAI.scheme_outcome`): its value is
        the material it swings (kills, the ONGOING it brings in or replaces), the cards it draws (unknown: CARD_VALUE
        each, only those the hand limit leaves room for: `hand_room`) minus those it gives up (their keep_value) and
        the card itself, plus the actions it grants. A scheme that would change nothing and hand no action back is not an
        act while the deck holds cards: it spends a card and an action for nothing (with an empty deck it is the pass that
        does not exhaust). Only a scheme of `SETTLED_OPS` is judged that way: a move the simulation left where it was
        (a neutral answer) says nothing of where the bot would move."""
        me = self.me
        fighter = fighter or game.hero(me)
        after = self.effect_ai().scheme_outcome(game, card, me, fighter.fid)
        if after is None:
            return None
        if (game.players[me].deck and after.actions_left < game.actions_left and self.scheme_changed_nothing(game, after, card)
                and settled_in_simulation(card)):
            return None
        hand, hand_after = game.players[me].hand, after.players[me].hand
        lost = [c for c in hand if c is not card and c not in hand_after]
        gained = sum(1 for c in hand_after if c not in hand)
        room = hand_room(after, me)
        if room is not None:
            gained = min(gained, max(0, room - (len(hand_after) - gained)))
        value = self.effect_ai().material_delta(game, after, me) - CARD_VALUE
        value += CARD_VALUE * gained - sum(keep_value(c, hand) for c in lost)
        value -= situational_keep(game, me, card, hand)       # the Magician as a scheme gives up the boost of a Big Reveal
        after.prune_free_attacks(me)             # a free action to attack that nothing in the hand can use is worth nothing
        gained = after.actions_left - (game.actions_left - 1)
        if not self.scheme_changed_nothing(game, after, card):
            value += ACTION_VALUE * gained       # an action handed back is only worth something when the card did more
        return Act("scheme", value, fighter.fid, "", card, sim=after)

    def scheme_changed_nothing(self, game: Game, after: Game, card) -> bool:
        """The scheme left everything but its own action where it was (`play_signature`): Searing Clarity with no
        non-scheme card in the discard pile shuffles nothing and only returns its own action. `after` carries the
        signature of the (blind) game it was played on, taken just before the play."""
        before = getattr(after, "pre_play_signature", None) or play_signature(game, self.me, card)
        return before == play_signature(after, self.me, card)

    def frenzy_act(self, game: Game, model: Model, card) -> Act | None:
        g = game.clone()
        moves = {}
        for f in sorted(g.own(self.me), key=lambda x: x.fid):
            dest = self.best_dest(g, model, f, 3, True)
            moves[f.fid] = dest
            f.pos = dest
        dead = [f for f in g.own(self.me, alive_only=False) if f.name == "Harpy" and not f.alive]
        spot, value = None, -CARD_VALUE
        if dead:
            medusa = g.hero(self.me)
            taken = {f.pos for f in g.fighters.values() if f.alive}
            options = sorted(s for s in g.board.spaces if s not in taken and g.board.share_zone(medusa.pos, s))
            if options:
                spot = max(options, key=lambda s: (self.harpy_score(g, dead[0], s), -s))
                value += HARPY_VALUE
        return Act("frenzy", value, "medusa", "", card, moves=moves, spot=spot)

    # ----- maneuver -----
    def maneuver_acts(self, game: Game, model: Model) -> list[Act]:
        hand = game.players[self.me].hand
        medusa = game.hero(self.me)
        variants: list = [(None, 0.0)]
        seen = set()
        rel = effect_reliance(game, self.me)
        # its BOOSTED WITH pays part of the price; a card that brings the hero back is never given up for a reach (the full price)
        net = lambda c: self.keep(game, c, hand, rel) * (1.0 if defers_defeat(c) else 0.5) - boost_effect_value(game, self.me, c)
        kite_after = self.kite_after(game)
        for c in sorted(hand, key=lambda c: (net(c), -c.boost, c.card_id)):
            if (maneuver_may_spend(c) and not held_for_plan(game, self.me, c, hand) and not ai_pandora_cards.forged_is_kiting(game, self.me, c)
                    and c.boost not in seen):    # for each reach, the card that hurts least to spend
                seen.add(c.boost)
                variants.append((c, net(c)))
        out = []
        beside = self.beside_hero_stake(game) > 0 and not self.can_hit_now(game)     # an attack to make now always beats standing next to the hero
        by_extra: dict[tuple, list[int]] = {}    # the best destinations depend only on the reach, not on the card
        for boost, cost in variants:
            extra = game.planned_maneuver_extra(self.me, boost)        # + the hero's ability (Sinbad's VOYAGE cards)
            places = boost is not None and game.fx.hero_rule(self.me, "maneuver_boost_places_hero")     # ESCAPE ARTIST
            if (extra, places) not in by_extra:
                if places:
                    taken = {f.pos for f in game.fighters.values() if f.alive and f is not medusa}
                    options = ({s for s in game.board.spaces if s not in taken} if game.fx.can_move(medusa) else set()) | {medusa.pos}
                else:
                    options = game.legal_moves(medusa, medusa.move + extra) | {medusa.pos}
                if kite_after:
                    options = {d for d in options if ai_pandora_cards.keeps_the_floor(game, self.me, d)}
                ranked = sorted(((-self.position_value(game, model, {medusa.fid: d}) + self.exit_cost(game, medusa, d), d) for d in options))
                # besides the best by position, those that leave Medusa within range of a rival: moving and attacking
                # in the same double action (position alone would never choose them if the rival is dangerous)
                striking = [x for x in ranked if any(game.board.can_reach_target(x[1], e.pos, medusa.ranged, medusa.reach)
                                                     for e in game.foes(self.me))]
                # ... and those that reach a rival HERO: a spot that only reaches a sidekick can outrank them all by a hair
                hero_hits = [x for x in striking if any(game.board.can_reach_target(x[1], e.pos, medusa.ranged, medusa.reach)
                                                        for e in game.foes(self.me) if e.hero)]
                by_extra[(extra, places)] = list(dict.fromkeys(d for _, d in ranked[:3] + striking[:2] + hero_hits[:2]))
            scored = by_extra[(extra, places)]
            for d in dict.fromkeys(scored + [medusa.pos]):
                tried = []
                # the covering placement is offered on the card-free maneuver (a boosted one pays a card) and `position_value`
                # decides whether the block is worth it. A hit-and-run hero that holds both an attack card and a defense does
                # not get it: its pokes (POKE_FLOOR) are calibrated against lines that do not trade a position gain for them
                covers = HEURISTIC_GUARD and boost is None and (not self.hit_and_run(game) or not self.holds_defense(game) or
                                            not any(c.can_attack and c.usable_by(f.name) for c in hand for f in game.own(self.me)))
                modes = ("advance", "stay", "guard") if covers else ("advance", "stay")
                if beside:
                    modes += ("beside",)
                for sidekicks in modes:
                    g = game.clone()
                    g.fighters[medusa.fid].pos = d
                    moves = {medusa.fid: d}
                    exhausting = not g.players[self.me].deck
                    for h in sorted((x for x in g.own(self.me) if not x.hero), key=lambda x: x.fid):
                        if exhausting and h.hp <= EXHAUST_DAMAGE:
                            continue    # drawing with an empty deck kills her before she moves
                        if sidekicks != "stay" and g.fx.can_move(h):
                            opts = g.legal_moves(h, h.move + extra) | {h.pos}
                            if sidekicks == "beside":
                                h.pos = self.sidekick_dest(g, h, opts, lambda s, h=h: self.harpy_score(g, h, s))
                            elif sidekicks == "advance" or h.hp < WALL_MIN_HP:      # one blow from dead it blocks nothing (`position_value`)
                                h.pos = max(opts, key=lambda s: (self.harpy_score(g, h, s), -s))
                            else:       # stand where the rivals' paths to the hero are blocked (shared with the search)
                                own = {x.fid: x.pos for x in g.own(self.me)}
                                h.pos = guard_dest(g, d, opts, h.fid, own)
                        moves[h.fid] = h.pos
                    if moves in tried:
                        continue
                    tried.append(moves)
                    idle = medusa.name != "Medusa" and boost is None and all(game.fighters[fid].pos == dest for fid, dest in moves.items())
                    out.append(Act("maneuver", CARD_VALUE - cost - (IDLE_MANEUVER if idle else 0.0), medusa.fid, "", None,
                                   moves=moves, boost=boost))
        return out

    # ---------- expected state ----------
    def expected_draw(self, g: Game, n: int = 1) -> None:
        """Simulated draw: with a deck, an unknown card (`phantom_draws`); without a deck, the engine's exhaustion."""
        p = g.players[self.me]
        for _ in range(n):
            if g.winner is not None:
                return
            if p.deck:
                p.deck.pop()
                g.phantom_draws += 1
            else:
                for f in g.own(self.me):
                    g.damage(f, EXHAUST_DAMAGE, "exhaustion")

    def apply_expected(self, game: Game, a: Act) -> Game:
        g = game.clone()
        hand = g.players[self.me].hand
        if a.kind == "attack":
            hand.remove(a.card)
            g.players[self.me].discard.append(a.card)
            ai_leshen.arms(g, self.me)
            t = g.fighters[a.target]
            t.hp -= a.exp_damage
            if t.hp <= 0 and not t.hero:
                t.alive, t.pos = False, None
            if a.card.title == "Snipe":
                self.expected_draw(g, 1)
            elif a.card.title == "Regroup":
                self.expected_draw(g, 2 if a.p_win > 0 else 1)   # pessimistic: exhaustion is not played on a coin flip
        elif a.kind == "maneuver":
            self.expected_draw(g, 1)
            bonus_actions = 0
            if a.boost is not None:
                hand.remove(a.boost)
                g.players[self.me].discard.append(a.boost)
                bonus_actions = self.expected_boost_effect(g, a.boost)
            for fid, d in a.moves.items():
                if g.fighters[fid].alive:
                    g.fighters[fid].pos = d
        elif a.kind == "glance":
            hand.remove(a.card)
            t = g.fighters[a.target]
            t.hp = max(0.0, t.hp - GLANCE_DAMAGE)
        elif a.kind == "frenzy":
            hand.remove(a.card)
            for fid, d in a.moves.items():
                g.fighters[fid].pos = d
        elif a.kind == "scheme":        # the simulation already spent the action and granted what the card gives
            return a.sim.clone()
        if a.kind == "attack":
            slot = g.free_attack_for(a.target)       # an attack spends a free action to attack before an ordinary one
            if slot is not None:
                del g.free_attacks[slot]
            elif g.fx.attack_credit:                 # John Henry's free action to attack, spent first as `Game.use_action` does
                g.fx.attack_credit -= 1
        g.actions_left -= 1
        if a.kind == "maneuver":
            g.actions_left += bonus_actions
        return g

    def expected_boost_effect(self, g: Game, card) -> int:
        """The BOOSTED WITH of a card spent in the maneuver, applied to the expected state: draws (unknown cards) and heals;
        returns the actions it gains (the blow of a damage is valued, not simulated)."""
        fx = card_effects(card)
        gained = 0
        for op in walk_ops(fx.moments.get("boost", [])) if fx is not None else ():
            n = op["amount"] if isinstance(op.get("amount"), int) else 1
            if op["op"] == "draw" and op["player"] == "owner":
                self.expected_draw(g, n)
            elif op["op"] == "gain_action" and g.turn == self.me:
                gained += n
            elif op["op"] == "heal" and g.hero(self.me).alive:
                g.heal(g.hero(self.me), n)
        return gained

    # ---------- time: deck, hand and desperation ----------
    def draw_budget(self, game: Game) -> int:
        """Draws Medusa can still afford without dying: the deck and the exhaustions her HP can bear."""
        medusa = game.hero(self.me)
        return max(0, len(game.players[self.me].deck) + ceil(medusa.hp / EXHAUST_DAMAGE) - 1)

    def avg_unseen_keep(self, game: Game) -> float:
        p = game.players[self.me]
        unseen = list(p.full_set)
        for c in p.hand + p.gone:
            if c in unseen:
                unseen.remove(c)
        return sum(keep_value(c, [c]) for c in unseen) / len(unseen) if unseen else KEEP_BASE["attack"]

    def terminal_value(self, game: Game, model: Model | None = None) -> float:
        """Cost of closing the turn like this: discarding what exceeds the hand limit and spending scarce draws."""
        p = game.players[self.me]
        over = len(p.hand) + game.phantom_draws - game.fx.hand_limit(self.me, game.hand_cap(self.me))
        cost = 0.0
        if over > 0:
            pool = sorted([keep_value(c, p.hand) + hera_keep(game, self.me, c) for c in p.hand] + [self.avg_unseen_keep(game)] * game.phantom_draws)
            cost = sum(pool[:over])
        return -cost - self.deck_cost(game, model or Model(game, self.me))

    def race(self, game: Game, model: Model) -> tuple[float, float]:
        """(turns until the bot kills the rival hero, turns until the rival hero kills the bot's), from the average
        card of each deck against the other's likely best answer. Sidekicks are left out: they decide fights, not games."""
        me, rival = game.hero(self.me), game.hero(1 - self.me)
        mine = game.players[self.me].full_set
        atk = [c.value + game.attack_bonus(me) for c in mine if c.can_attack and c.usable_by(me.name)]
        dfn = [c.value for c in mine if c.can_defend and c.usable_by(me.name)]
        avg_atk, avg_def = (sum(atk) / len(atk) if atk else 0.0), (sum(dfn) / len(dfn) if dfn else 0.0)
        out = sum(p * max(0.0, avg_atk - (dv or 0)) for p, dv in model.defense_dist(rival))
        inc = sum(p * max(0.0, v - avg_def) for p, v in model.attack_dist(rival) if v is not None)
        return (rival.hp / (ATTACKS_PER_TURN * max(out, MIN_NET)), me.hp / (ATTACKS_PER_TURN * max(inc, MIN_NET)))

    def deck_cost(self, game: Game, model: Model) -> float:
        """What the deck left costs at the end of the turn, by strategy (see the module docstring): the scarcity
        table scaled down when the race is won before the deck runs out, plus the exhaustion that a game longer
        than the deck will bring, growing smoothly with the shortfall."""
        me, rival = game.hero(self.me), game.hero(1 - self.me)
        if not me.alive or not rival.alive:
            return 0.0
        t_kill, t_die = self.race(game, model)
        length = min(t_kill, LONG_GAME)
        deck = len(game.players[self.me].deck)
        scale = min(1.0, max(DECK_SCARCITY_FLOOR, length / (deck / DRAWS_PER_TURN + 1)))
        owed = exhaustion_owed(max(0.0, length * DRAWS_PER_TURN - deck))
        losing = 1 + max(0.0, 1 - t_die / max(t_kill, MIN_NET))     # up to x2: exhaustion on top of a lost race
        return DECK_SCARCITY.get(self.draw_budget(game), 0.0) * scale + EXHAUST_BILL * losing * owed

    def desperation(self, game: Game) -> float:
        """0 (no problem) to 1 (clearly losing): own HP against the rival hero's, fallen Harpies and
        the exhaustion clock."""
        me, rival = game.hero(self.me), game.hero(1 - self.me)
        if not me.alive or not rival.alive:
            return 0.0
        hp_c = min(1.0, max(0.0, (1 - me.hp / max(rival.hp, 0.5)) / 0.6))
        harpies = [f for f in game.own(self.me, alive_only=False) if not f.hero]
        side_c = sum(1 for f in harpies if not f.alive) / len(harpies) if harpies else 0.0
        clock_c = min(1.0, max(0.0, 1 - self.draw_budget(game) / CLOCK_HORIZON))
        return min(1.0, max(0.0, ((hp_c + side_c + clock_c) / 3 - 0.25) / 0.75))

    def win_progress(self, game: Game, model: Model, medusa: Fighter, rival: Fighter) -> float:
        """Fraction of the rival hero's HP that my two best attacks in hand would take away."""
        hand = game.players[self.me].hand
        dmgs = sorted((self.attack_eval(game, model, medusa, rival, c)[1] for c in hand
                       if c.can_attack and c.usable_by(medusa.name)), reverse=True)
        return min(1.0, sum(dmgs[:2]) / rival.hp) if rival.hp > 0 else 1.0

    def strike_spots(self, board, pos: int, ranged: bool, reach: int = 0) -> list[int]:
        key = (board.key, pos, ranged, reach)
        if key not in self._strike_cache:
            self._strike_cache[key] = [s for s in board.spaces if board.can_reach_target(s, pos, ranged, reach)]
        return self._strike_cache[key]

    def position_value(self, game: Game, model: Model, override: dict | None = None, cover: bool = True) -> float:
        """Value of the end-of-turn position (`override`: fighters standing elsewhere). `cover=False` prices my sidekicks' danger
        in full even where they shield my hero: for a position the hero reached by giving up a blow (`candidates`)."""
        pos = {f.fid: f.pos for f in game.fighters.values() if f.alive}
        if override:
            pos.update(override)
        mine = [f for f in game.own(self.me) if f.fid in pos]
        foes = [e for e in game.foes(self.me) if e.fid in pos]   # a foe killed in the projection has no square
        board = game.board
        occupied = set(pos.values())
        hand = game.players[self.me].hand
        despair = self.desperation(game)
        score = 0.0
        despair_fear = 1 - DESPERATE_FEAR_DROP * despair
        runner = self.hit_and_run(game)
        run = RUN_FEAR if runner else 1.0
        hero_pos = next((pos[x.fid] for x in mine if x.hero), None)
        # the fighters a rival has to walk around: my sidekicks that hold. One at its last hit point is no wall: any blow that
        # lands kills it and the way is open again, so standing in the way only delays the rival by that blow (three Harpies
        # around Hellboy do not keep him off Medusa, and are not worth a boost card to put there). The hero is none either:
        # it does not stand in front of its sidekicks to cover them (Medusa gave up her first attack for that)
        walls = frozenset(pos[x.fid] for x in mine if HEURISTIC_GUARD and not x.hero and x.hp >= WALL_MIN_HP)
        for e in foes:
            extra = game.form(1 - self.me) == ANUNG and e.hero
            best = 0.0
            # a sidekick that lengthens this rival's walk to my hero is doing its job: see its danger below. Not for a hit-and-run
            # hero: with its sidekick's danger priced down it hides behind it instead of playing its pokes (Flourish, An Illusion)
            shielded = (HEURISTIC_GUARD and cover and not runner and hero_pos is not None and
                        hero_shielded(board, pos[e.fid], e.ranged, e.reach, hero_pos, walls, walls, frozenset(occupied), MAX_ENEMY_STEPS))
            for t in mine:
                spots = frozenset(s for s in self.strike_spots(board, pos[t.fid], e.ranged, e.reach) if s == pos[e.fid] or s not in occupied)
                steps = path_steps(board, pos[e.fid], spots, walls, MAX_ENEMY_STEPS)      # the rival walks around my sidekicks that hold, not through them
                if steps >= MAX_ENEMY_STEPS:
                    continue
                need = steps - e.move - (ANUNG_FREE_MOVE if extra else 0)
                p_reach = model.p_boost(need) * (BOOST_DISCOUNT if need > 0 else 1.0)
                if p_reach <= 0:
                    continue
                twice = DOUBLE_ATTACK if steps == 0 else 1.0     # already in reach: the rival has an action to spare for a second blow
                my_def = max((c.value for c in hand if c.can_defend and c.usable_by(t.name)), default=0)
                exp = p_dead = 0.0
                for p, v in model.attack_dist(e):
                    if v is None:
                        continue
                    dmg = game.combat_damage_taken(t, max(0, v - my_def))
                    exp += p * min(dmg, t.hp)
                    p_dead += p * (dmg >= t.hp)
                if not t.hero:
                    p_hit = sum(p for p, v in model.attack_dist(e) if v is not None and v > my_def)
                    danger = HARPY_VALUE * t.max_hp * p_hit      # positional fear is not scaled for a single prized piece (Lobster, Koschei): it must still go and shoot (scaling it cost 2-9 wins of 30 in the simulator); the last piece of a group (Agents, Harpies) is shielded more because the cards that need any of them die with it. Defense and boost decisions scale for all
                    if shielded:        # blocking the way to the hero is worth what the blow really takes from the sidekick, not the lump
                        danger = min(danger, HARPY_VALUE * exp + kill_value(game, t) * p_dead)
                    if sum(1 for x in mine if x.name == t.name) == 1 and (fighter_profile(game, t) or {}).get("count", 1) > 1:
                        danger *= protect_factor(game, t)
                    danger *= despair_fear * twice
                else:
                    held = 0.0
                    if steps == 0:      # the chance of dying comes from the two blows, not from DOUBLE_ATTACK times one
                        p_dead = self.two_hit_threat(model, e, t, hand)[1]
                        held = self.survival_weight(p_dead) * (1 - despair)     # dying loses the game: desperation eases its fear less
                    danger = (W_MEDUSA_HP * exp * twice * despair_fear + LETHAL * p_dead * (1 - DESPERATE_FEAR_DROP * despair * (1 - held))) * run
                best = max(best, p_reach * danger)
            score -= best
        score -= self.zone_hazard_cost(game, model, pos, mine)
        medusa = game.hero(self.me)
        hero_on_board = medusa.fid in pos       # the hero can be dead mid-combat (an after-effect move is still being chosen)
        for e in foes if hero_on_board else ():
            if board.share_zone(pos[medusa.fid], pos[e.fid]):
                score += PRESSURE
            if despair > 0 and e.hero and board.can_reach_target(pos[medusa.fid], pos[e.fid], medusa.ranged, medusa.reach):
                score += despair * WIN_PRIZE * PROGRESS_DISCOUNT * self.win_progress(game, model, medusa, e)
        if hero_on_board and medusa.name != "Medusa" and foes and not self.hit_and_run(game):     # a fighter that fears the rival's blows still has to close in to hit back
            if medusa.ranged:       # a shooter only needs a space from which it can attack, not to stand next to the rival
                score -= APPROACH_PULL * min(
                    (board.distance(pos[medusa.fid], s) for e in foes for s in self.strike_spots(board, pos[e.fid], True, medusa.reach)),
                    default=0)
            else:
                score -= APPROACH_PULL * min(board.distance(pos[medusa.fid], pos[e.fid]) for e in foes)
        for h in mine:
            if not h.hero and foes:
                score -= 0.05 * min(board.distance(pos[h.fid], pos[e.fid]) for e in foes)
                if is_striker(game, h) and any(board.can_reach_target(pos[h.fid], pos[e.fid], h.ranged, h.reach) for e in foes):
                    score += self.strike_reward(game, h)
        return score

    def zone_hazard_cost(self, game: Game, model: Model, pos: dict, mine) -> float:
        """What the rival hero's start-of-turn damage to a fighter in its zone (Medusa's gaze, read from the effects data) costs
        the end-of-turn position `pos`: the rival picks the dearest of my fighters that shares its zone. When the damage costs
        the rival a card of its hand (She-Hulk's throw) that card comes off the bill, and a throw not worth its card is not made.
        The hit points (never the lethal part) cost less the better the fighter's defenses in hand cover the rival hero's blow
        (`zone_cover_factor`): the zone is also where that rival strikes. A sidekick the damage kills for sure is lost whole,
        like the hero's lethal part: no card stops the gaze."""
        dmg, paid = model.zone_hazard(game)
        rival = game.hero(1 - self.me)
        if not dmg or rival.fid not in pos:
            return 0.0
        board = game.board
        hand = game.players[self.me].hand
        blows = [(p, v) for p, v in model.attack_dist(rival) if v is not None]
        blow = sum(p * v for p, v in blows) / sum(p for p, _ in blows) if blows else 0.0      # the rival hero's expected attack
        costs = []
        for t in mine:
            if not board.share_zone(pos[t.fid], pos[rival.fid]):
                continue
            hit = min(dmg, t.hp) * zone_cover_factor([c.value for c in hand if c.can_defend and c.usable_by(t.name)], blow)
            if t.hero:
                cost = W_MEDUSA_HP * hit + (LETHAL if dmg >= t.hp else 0.0)
            else:
                cost = HARPY_VALUE * t.max_hp * (1.0 if dmg >= t.hp else hit / t.hp)
            costs.append(cost)
        total = sum(costs) if game.players[self.me].hero.team else max(costs, default=0.0)      # a team (the Raptors): every fighter in the zone is a target, priced on its own
        return max(0.0, total - paid * CARD_VALUE)

    def death_risk(self, game: Game, model: Model, t: Fighter, hp: float) -> float:
        """Chance that my fighter `t`, with `hp` hit points, dies in the rival's next turn: the worst of the rival fighters
        that can get in reach (they move, one extra space for a boost, then strike), hitting twice, against my best
        defenses in hand. Counts every rival, not only those already in reach, so a hit point spent now is priced."""
        if t.pos is None or not t.alive:
            return 0.0
        hand = game.players[self.me].hand
        real, t.hp = t.hp, hp
        try:
            risk = 0.0
            for e in game.foes(self.me):
                if e.pos is None:
                    continue
                strikes = game.legal_moves(e, e.move + 1) | {e.pos}
                if any(game.board.can_reach_target(s, t.pos, e.ranged, e.reach) for s in strikes):
                    risk = max(risk, self.two_hit_threat(model, e, t, hand)[1])
            return risk
        finally:
            t.hp = real

    def double_blow_risk(self, game: Game, model: Model, override: dict) -> float:
        """Chance that my hero dies to the two blows of a rival already in reach of it, with `override` positions."""
        pos = {f.fid: f.pos for f in game.fighters.values() if f.alive}
        pos.update(override)
        me = game.hero(self.me)
        hand = game.players[self.me].hand
        risk = 0.0
        for e in game.foes(self.me):
            if e.fid not in pos or not any(s == pos[e.fid] for s in self.strike_spots(game.board, pos[me.fid], e.ranged, e.reach)):
                continue
            risk = max(risk, self.two_hit_threat(model, e, me, hand)[1])
        return risk

    @staticmethod
    def survival_weight(p_dead: float) -> float:
        """0..1: how much of the fear of dying desperation can no longer ease (continuous up to SURVIVAL_P)."""
        return min(1.0, p_dead / SURVIVAL_P)

    def two_hit_threat(self, model: Model, e: Fighter, t: Fighter, hand) -> tuple[float, float]:
        """(expected damage, probability of dying) of `t` (a hero of mine) when rival `e`, already in reach, hits twice
        in its turn. The best defense in my hand covers the first blow, the second best the second; every blow
        that lands counts EFFECT_MARGIN more for the effects the printed value does not show."""
        defs = sorted((c.value for c in hand if c.can_defend and c.usable_by(t.name)), reverse=True) + [0, 0]
        exp = p_dead = 0.0
        for p, first, second in model.two_hit_dist(e):
            dmg = 0
            for v, d in ((first, defs[0]), (second, defs[1])):
                net = model.game.combat_damage_taken(t, max(0, v - d))
                dmg += net + (EFFECT_MARGIN if net > 0 else 0)
            exp += p * min(dmg, t.hp)
            p_dead += p * (dmg >= t.hp)
        return exp, p_dead

    def strike_reward(self, game: Game, f: Fighter) -> float:
        """Position value of an own striker ending in strike range of a rival: STRIKE_PER_POINT for each point of the
        best attack in its owner's hand that it can play (at least STRIKE_MIN: it will draw one)."""
        if not f.ranged:
            return STRIKE_MIN
        hand = game.players[f.owner].hand
        best = max((c.value for c in hand if c.can_attack and c.usable_by(f.name)), default=0)
        return max(STRIKE_MIN, STRIKE_PER_POINT * (best + game.attack_bonus(f)))

    def beside_hero_stake(self, game: Game) -> float:
        return beside_stake(game, self.me)

    def can_hit_now(self, game: Game) -> bool:
        """One of my fighters holds an attack card it can play on a rival in reach from where it stands."""
        hand = game.players[self.me].hand
        return any(c.can_attack and c.usable_by(f.name) and game.board.can_reach_target(f.pos, e.pos, f.ranged, f.reach)
                   for f in game.own(self.me) if f.pos is not None for e in game.foes(self.me) if e.pos is not None for c in hand)

    def sidekick_dest(self, game: Game, f: Fighter, options, score) -> int:
        """The destination of a sidekick: the best by `score`, or one beside the hero that gives up at most `beside_hero_stake` of it
        and loses no strike on a rival the best one has (a hit always beats standing next to the hero)."""
        best = max(options, key=lambda d: (score(d), -d))
        stake = self.beside_hero_stake(game)
        hero_pos = game.hero(self.me).pos
        if not stake or f.hero or hero_pos is None:
            return best
        board, foes = game.board, game.foes(self.me)
        strikes = lambda d: any(board.can_reach_target(d, e.pos, f.ranged, f.reach) for e in foes)
        keeps = strikes(best)
        near = [d for d in options if d in board.adj[hero_pos] and score(d) >= score(best) - stake and (strikes(d) or not keeps)]
        return max(near, key=lambda d: (score(d), -d)) if near else best

    def harpy_score(self, game: Game, h: Fighter, dest: int) -> float:
        foes = game.foes(self.me)
        if not foes:
            return 0.0
        b = game.board
        near = min(b.distance(dest, e.pos) for e in foes)
        if is_striker(game, h):
            reach = any(b.can_reach_target(dest, e.pos, h.ranged, h.reach) for e in foes)
            return -0.25 * near + (self.strike_reward(game, h) if reach else 0.0)
        return -0.25 * near + (0.6 if near == 1 else 0.0)

    def reach_dests(self, game: Game, f: Fighter, options: set[int]) -> set[int]:
        """The destinations from which a non-Medusa hero holding an attack card can hit a rival, when an action is left
        to do it (Fight Or Flight's move, Wildfire's): the move is for getting into position, not for staying clear of
        the rival's hits. Empty when the rule does not apply or no destination reaches."""
        if (not f.hero or f.name == "Medusa" or game.actions_left < 1
                or not any(c.can_attack and c.usable_by(f.name) for c in game.players[self.me].hand)):
            return set()
        foes = game.foes(self.me)
        return {d for d in options if any(game.board.can_reach_target(d, e.pos, f.ranged, f.reach) for e in foes)}

    @staticmethod
    def hazard_cost(game: Game, f: Fighter, dest: int, steps: int, through: bool) -> float:
        """What the hazard edges on the way to `dest` cost `f` (the hit points they take, and the piece if it falls)."""
        return MedusaAI.damage_cost(f, game.hazard_damage(f, dest, steps, through) + game.fx.departure_damage(f, dest))   # a rival's ATTACK OF OPPORTUNITY too

    @staticmethod
    def exit_cost(game: Game, f: Fighter, dest: int) -> float:
        """What the rival hero's ability costs `f` for leaving the zone it stands in by going to `dest` (Tomoe Gozen's ATTACK OF OPPORTUNITY)."""
        return MedusaAI.damage_cost(f, game.fx.departure_damage(f, dest))

    @staticmethod
    def damage_cost(f: Fighter, dmg: float) -> float:
        if not dmg:
            return 0.0
        cost = (W_MEDUSA_HP if f.hero else HARPY_VALUE) * dmg
        return cost + (LETHAL if f.hero else KILL_SIDEKICK) * (dmg >= f.hp)

    def best_dest(self, game: Game, model: Model, f: Fighter, steps: int, through: bool) -> int:
        options = game.legal_moves(f, steps, through) | {f.pos}
        if f.hero:
            rank = lambda d: (self.position_value(game, model, {f.fid: d}) - self.hazard_cost(game, f, d, steps, through), -d)
            reaching = self.reach_dests(game, f, options)
            if not reaching:
                return max(options, key=rank)
            strike = max(reaching, key=rank)
            # getting into position for the attack is not worth a likely death: the survival fear decides then
            if self.double_blow_risk(game, model, {f.fid: strike}) >= SURVIVAL_P:
                return max(options, key=rank)
            return strike
        return self.sidekick_dest(game, f, options, lambda d: self.harpy_score(game, f, d) - self.hazard_cost(game, f, d, steps, through))

    # ---------- execution ----------
    def execute(self, game: Game, a: Act) -> None:
        me = self.me
        if a.kind == "attack":
            game.attack(game.fighters[a.fid], game.fighters[a.target], a.card)
        elif a.kind == "maneuver":
            a.boost = game.maneuver(me, a.moves, a.boost)
        elif a.kind == "glance":
            game.play_scheme(me, game.hero(me), a.card, target=game.fighters[a.target])
        elif a.kind == "frenzy":
            self._plan_moves, self._plan_spot = a.moves, a.spot
            try:
                game.play_scheme(me, game.hero(me), a.card)
            finally:
                self._plan_moves, self._plan_spot = {}, None
        elif a.kind == "scheme":
            fighter = game.fighters.get(a.fid) or game.hero(me)            # an act without a fighter is the hero's
            kites = ai_pandora_cards.forged_is_kiting(game, me, a.card)      # Pandora's R4: the slack Forged leaves her is the floor of the rest of the turn
            done = game.play_scheme(me, fighter, a.card, choosers=self.scheme_choosers(game, a.variant))
            if kites:
                game.kite_floor = ai_pandora_cards.kite_slack(game, me, game.hero(me).pos)
            return done

    def scheme_choosers(self, game: Game, variant: str | None) -> dict | None:
        """Who decides inside a scheme the bot plays: with a search `variant`, the SyntheticChooser of that policy
        (what the search evaluated); without one, the usual choosers (this controller's EffectAI). The rival's
        decisions always go to the rival's usual chooser (its controller, or the panel in a session)."""
        if variant is None:
            return None
        from .effects.choose import SyntheticChooser
        from .effects.events import default_choosers
        choosers = dict(default_choosers(game))
        choosers[self.me] = SyntheticChooser(policy=variant)
        return choosers

    # ---------- decisions the engine delegates ----------
    def choose_move(self, game: Game, fighter: Fighter, steps: int, through_enemies: bool = False) -> int | None:
        if fighter.fid in self._plan_moves:
            return self._plan_moves[fighter.fid]
        return self.best_dest(game, Model(game, self.me), fighter, steps, through_enemies)

    def choose_placement(self, game: Game, fighter: Fighter, options: list[int]) -> int | None:
        if self._plan_spot is not None:
            return self._plan_spot
        return max(options, key=lambda s: (self.harpy_score(game, fighter, s), -s)) if options else None

    def choose_discard(self, game: Game, player: int, n: int, reason: str):
        hand = game.players[player].hand
        rel = effect_reliance(game, player)
        return discard_cut(game, player, hand, lambda c: self.keep(game, c, hand, rel), n)

    def effect_ai(self):
        """The EffectAI (sparring/ai_effects.py) built on this class's evaluation: it answers the DSL decisions and
        simulates whole schemes for `scheme_act`."""
        if self._effect_ai is None:
            from .ai_effects import EffectAI
            self._effect_ai = EffectAI(self.me, self)
        return self._effect_ai

    def choose_effect(self, game: Game, req):
        """DSL decisions (sparring/effects/choose.py): sparring/ai_effects.py, built on this class's evaluation."""
        return self.effect_ai().choose_effect(game, req)

    def choose_combat_boost(self, game: Game, ctx):
        """The card to BOOST with, or None. Attacking: the damage the boost adds, by the target's weight. Defending
        (Out Of Time, D1): the damage it spares the bot's own fighter, and its life when the hit would kill it. Pandora's Hera's Curiosity
        only when it alone saves her life (R1, `ai_pandora_cards.hera_may_boost`: a hard gate). This is also the free BOOST
        of a `may_boost` card (Offering to the Gods): `combat_flow._free_boost` asks it through `legacy_chooser`."""
        hand = game.players[self.me].hand
        t = ctx.target
        now = game.combat_damage_taken(t, max(0, ctx.atk_value - ctx.def_value))
        rel = effect_reliance(game, self.me)
        defending = t.owner == self.me
        best, best_gain = None, 0.0
        for c in filter(bot_may_spend, hand):
            if ai_pandora_cards.holds_hera(game, self.me, c) and not ai_pandora_cards.hera_may_boost(game, self.me, ctx, hand, bot_may_spend):
                continue
            if defending:
                net = game.combat_damage_taken(t, max(0, ctx.atk_value - ctx.def_value - c.boost))
                gain = (W_MEDUSA_HP if t.hero else HARPY_VALUE) * (min(now, t.hp) - min(net, t.hp))
                gain += LETHAL if t.hero and now >= t.hp > net else 0.0
                if not t.hero:
                    gain *= protect_factor(game, t)
            else:
                net = game.combat_damage_taken(t, max(0, ctx.atk_value + c.boost - ctx.def_value))
                gain = weight(t) * (min(net, t.hp) - min(now, t.hp))
            gain += boost_effect_value(game, self.me, c) - self.keep(game, c, hand, rel, not defending and boost_limit(ctx.atk_card) >= FINISHER_BOOSTS)
            if not defending:
                gain -= CARD_VALUE * declined_draws(ctx.atk_card)      # I Never Miss: not boosting draws a card
            if gain > best_gain:
                best, best_gain = c, gain
        return best

    def second_defense_choice(self, game: Game, attacker: Fighter, target: Fighter, value: int, card: Card):
        """DOUBLE ATTACK: the card (or None) that defends the second part of `card`, worth exactly `value` (the attacker's passives on top)."""
        self._defense_scores = []
        return self._choose_defense(game, attacker, target, card, second=value)

    def choose_second_defense(self, game: Game, attacker: Fighter, target: Fighter, value: int, card: Card):
        chosen = self.second_defense_choice(game, attacker, target, value, card)
        decision_log.emit(self, game, "defense", lambda: self.defense_journal(attacker, target, card, chosen, second=value))
        return chosen

    def choose_defense(self, game: Game, attacker: Fighter, target: Fighter, attack_card: Card | None = None):
        self._defense_scores = []
        card = self._choose_defense(game, attacker, target, attack_card)
        decision_log.emit(self, game, "defense", lambda: self.defense_journal(attacker, target, attack_card, card))
        return card

    def defense_journal(self, attacker: Fighter, target: Fighter, attack_card: Card | None, card: Card | None,
                        second: int | None = None) -> dict:
        title = None if card is None else card.title
        scores = [{**s, **({"chosen": True} if s["move"][1] == title else {})} for s in sorted(self._defense_scores, key=lambda s: -s["score"])]
        chosen = {"card": title, "attacker": attacker.fid, "target": target.fid, "attack_known": None if attack_card is None else attack_card.title,
                  **({"second_attack": second} if second is not None else {})}
        return {"chosen": chosen, "alternatives": scores, "expected": next((s["score"] for s in scores if s.get("chosen")), None)}

    def _choose_defense(self, game: Game, attacker: Fighter, target: Fighter, attack_card: Card | None = None, second: int | None = None):
        """`attack_card`: the attack played face up (UNCANNY INTUITION, Perfect Shot): the one card the defense may
        know; otherwise the value is the distribution of what the rival may have committed."""
        model = Model(game, self.me)
        hand = game.players[self.me].hand
        self._attacker, self._defender = attacker, target
        try:
            if second is not None:            # the second part of a double attack: its value is known and the card has no effects left
                dist = [(1.0, second + ai_double.second_bonus(game, attacker, target))]
                self._attack_harm = self._attack_harm_fixed = {}
                self._attack_cards = self._attack_printed = {}
            elif attack_card is not None:
                during = during_bonus(game, attacker.owner, attack_card)
                dist = [(1.0, (attack_card.value or 0) + game.attack_bonus(attacker, target) + during)]
                kept = is_uncancelable(attack_card, game, attacker)      # an uncancelable card keeps its DURING bonus and its heal
                heal = after_heal(game, attacker.owner, attack_card)
                harm = tuple(attack_harm(attack_card)[:2]) + (attack_harm(attack_card)[2] + heal,)
                self._attack_printed = {dist[0][1]: [dist[0][1] if kept else dist[0][1] - during]}
                self._attack_cards = {dist[0][1]: [attack_card]}
                self._attack_harm = {dist[0][1]: harm}
                self._attack_harm_fixed = {dist[0][1]: harm if kept else (0.0, 0.0, 0.0)}
            else:
                dist = model.committed_attack_dist(attacker, target)
                self._attack_cards = model.committed_cards_by_value(attacker, target)
                self._attack_printed = model.committed_printed_values(attacker, target)
                self._attack_harm = model.committed_harm_by_value(attacker, target)
                self._attack_harm_fixed = model.committed_harm_by_value(attacker, target, uncancelable=True)
            best, best_v = None, None
            options = [None] + [c for c in hand if (c.can_defend or game.fx.may_defend_with(target.owner, c)) and c.usable_by(target.name)]
            seen = set()
            self._defense_scores = scores = []
            self._second_loss = 0.0
            for c in options:
                if c is not None:
                    if c.title in seen:
                        continue
                    seen.add(c.title)
                v = self.eval_defense(game, model, dist, target, c)
                scores.append({"move": ["defend", None if c is None else c.title], "score": round(v, 4),
                               **({"second_part_loss": round(self._second_loss, 4)} if self._second_loss else {})})
                if best_v is None or v > best_v + 1e-9:
                    best, best_v = c, v
        finally:
            self._attacker = self._defender = None
            self._attack_harm = self._attack_harm_fixed = {}
            self._attack_cards = self._attack_printed = {}
        return best

    def mists_dist(self, game: Game, model: Model, attacker: Fighter, target: Fighter | None = None) -> list[tuple[float, int]]:
        """What the attack becomes when The Mists of Munnopor replace it: the first playable card of the rival's deck, one nobody
        chose, so its value is that of a card drawn at random among the attack and versatile cards the attacker may still have
        (public: the pool is its whole deck minus its discard pile)."""
        bonus = game.attack_bonus(attacker, target)
        values = [c.value + bonus for c in model.pool if c.can_attack and c.usable_by(attacker.name)]
        if not values:
            return [(1.0, 0)]
        return [(1 / len(values), v) for v in values]

    def mists_harm(self, game: Game, model: Model, attacker: Fighter, target: Fighter | None = None) -> dict:
        """value -> (discards, damage, direct) of the card The Mists of Munnopor put in place of the committed one, whose effects
        are the ones that run: the same cards and values as `mists_dist`."""
        bonus = game.attack_bonus(attacker, target)
        by_value: dict = {}
        for card in model.pool:
            if card.can_attack and card.usable_by(attacker.name):
                by_value.setdefault(card.value + bonus, []).append(attack_harm(card))
        return {v: tuple(sum(h[i] for h in hs) / len(hs) for i in range(3)) for v, hs in by_value.items()}

    def second_part_loss(self, game: Game, target: Fighter, dist, c, dv, price) -> float:
        """DOUBLE ATTACK (Ivan D8): what the second part of a double-attack card costs the defender once `c` (None: no card) answers the
        first. The card played face down is not known: each attack value the rival may hold stands for the cards of that value it may still
        have, the ones with a second part count by what that part is worth against the printed value of `c` (Ruyi Jingo Bang only when a
        card is played, Bloody Requiem the printed value of `c`). A defense that cancels the card's effects stops it. The damage left in
        the target after the first part is the room the second one has; no second defense is assumed (an upper bound)."""
        attacker = getattr(self, "_attacker", None)
        by_value = getattr(self, "_attack_cards", None)
        if attacker is None or not by_value:
            return 0.0
        cancels = c is not None and cancels_effects(c)
        printed = None if c is None else (c.value or 0)
        bonus = ai_double.second_bonus(game, attacker, target)
        exp = p_dead = p_hit = 0.0
        for p, av in dist:
            cards = by_value.get(av)
            if av is None or not cards:
                continue
            left = target.hp - min(game.combat_damage_taken(target, max(0, av - dv)), target.hp)
            for card in cards:
                if left <= 0 or not ai_double.has_second(game, attacker.owner, card) or (cancels and not is_uncancelable(card, game, attacker)):
                    continue
                n = ai_double.second_value(game, attacker.owner, card, printed)
                if n <= 0:
                    continue
                net = min(game.combat_damage_taken(target, n + bonus), left)
                w = p / len(cards)
                exp += w * net
                p_dead += w * (net >= left)
                p_hit += w * (net >= 1)
        return -price(target, exp, p_dead, p_hit) if exp else 0.0

    def attack_effect_harm(self, game: Game, dist, target: Fighter, c, harm_of: dict | None = None) -> float:
        """What the effects of the attack card that ends up played cost the defender if they run: forced discards (of what is
        left in the hand after paying for `c`: a spent card is a discard less), damage to my fighters, statuses and pushes,
        weighted by the chance of each card. `dist` and `harm_of` (default: the committed card's) describe that card. A defense
        card that cancels all effects (read from the data) leaves only those that cannot be canceled (`uncancelable_harm`)."""
        if c is not None and cancels_effects(c):
            harm_of = getattr(self, "_attack_harm_fixed", None)
        elif harm_of is None:
            harm_of = getattr(self, "_attack_harm", None)
        if not harm_of:
            return 0.0
        hand_after = len(game.players[self.me].hand) - (c is not None)
        total = 0.0
        for p, av in dist:
            discards, damage, direct = harm_of.get(av, (0.0, 0.0, 0.0))
            hurt = (W_MEDUSA_HP * min(damage, target.hp) if target.hero      # same pricing as price() in eval_defense
                    else HARPY_VALUE * target.max_hp * min(1.0, damage / target.hp) * protect_factor(game, target))
            total += p * (min(discards, hand_after) * CARD_VALUE + hurt + direct)
        return total

    def eval_defense(self, game: Game, model: Model, dist, target: Fighter, c) -> float:
        # whose effects run: the committed card's (Cloak only zeroes its value), except that the Mists discard it without effects
        # and the revealed replacement's run instead
        effects_dist, effects_harm = dist, None
        if c is not None and c.title == MISTS and getattr(self, "_attacker", None) is not None:
            dist = effects_dist = self.mists_dist(game, model, self._attacker, getattr(self, "_defender", None))
            effects_harm = self.mists_harm(game, model, self._attacker, getattr(self, "_defender", None))
        elif c is not None and c.title == CLOAK and getattr(self, "_attacker", None) is not None:
            hero = game.hero(target.owner)
            if hero.pos is not None and self._attacker.pos in game.board.adj[hero.pos]:
                dist = [(1.0, 0)]                      # Doctor Strange is next to the attacker: its value counts for nothing
        attacker = getattr(self, "_attacker", None)
        dv = (6 if c.title == BETTER and game.fx.won[target.owner] else c.value) if c else 0
        if c is not None and c.title == LADY:
            dv = 2 * self.rival_average_boost(game)    # She-Hulk: twice the BOOST of the card it mills (the average of what is left)
        if c is not None and c.title == WORTHY and attacker is not None and attacker.hero:
            dv = 5                                 # Tomoe Gozen: 5 against a hero
        if c is not None and c.title == ai_wyatt.JUSTICE:
            dv = ai_wyatt.justice_value(self.rival_average_boost(game))      # Wyatt Earp: twice the BOOST of the rival's top card
        if c is not None and own_value(game, target, c) is not None:
            dv = own_value(game, target, c)        # Sinbad's Momentous Shift defending
        if c is not None and (chupa_dv := chupa_ai.defense_value(game, target.owner, c)) is not None:
            dv = chupa_dv                          # Chupacabra's Wounded Beast defending
        if c is not None and (loki_dv := ai_loki.defense_value(game, target.owner, c)) is not None:
            dv = loki_dv                           # Loki's Sindri's Bet: a 3 that also takes 3 from the card it meets
        if c is not None and ai_washington.own_value(game, target, c) is not None:
            dv = ai_washington.own_value(game, target, c)       # Washington's Make A Stand standing still
        if c is not None and c.title == DAUGHTER and attacker is not None and target.pos is not None and attacker.pos in game.board.adj[target.pos]:
            dv = 6                                 # Misty Knight (she defends with it) is next to the attacker
        boosts = free_boosts(game, self.me, c, game.players[self.me].hand) if c is not None else []
        unboosted = dv
        dv += BOOST_RELIANCE * sum(x.boost for x in boosts)
        # Pandora's Hera's Curiosity is the free BOOST against a blow she survives only with it (R1): per attack value, and whole, because
        # `choose_combat_boost` then spends it for certain (a hard gate, not a guess about her hand: BOOST_RELIANCE would count her dead anyway)
        rescue = (c is not None and boost_limit(c) > 0 and target.hero and target.owner == self.me
                  and any(ai_pandora_cards.holds_hera(game, self.me, x) for x in game.players[self.me].hand))
        rescued: dict = {}

        def rescue_dv(av: int) -> float:
            if av not in rescued:
                spent = free_boosts(game, self.me, c, game.players[self.me].hand, SimpleNamespace(target=target, atk_value=av, def_value=unboosted))
                rescued[av] = (unboosted + sum(x.boost for x in spent)
                               if any(ai_pandora_cards.holds_hera(game, self.me, x) for x in spent) else dv)
            return rescued[av]
        # Bloody Mary's Mirror Image copies the PRINTED value of the attack it meets: only what the attacker adds to it (a bonus) gets through
        mirror_bonus = (game.attack_bonus(attacker, target) if attacker is not None else 0) if c is not None and ai_mary.is_mirror(game, target.owner, c) else None

        blows = dist
        if c is not None and cancels_effects(c) and getattr(self, "_attack_printed", None):
            # a cancel-effects defense meets the printed value: the DURING bonus (Hera's Curiosity +1 per revealed MISERY) is canceled with the rest
            blows = [(p / len(printed), v) for p, av in dist for printed in [self._attack_printed.get(av) or [av]] for v in printed]

        def tally(victim: Fighter):
            exp = p_dead = p_hit = p_block = 0.0
            for p, av in blows:
                value = dv if mirror_bonus is None else (av or 0) - mirror_bonus
                if rescue and mirror_bonus is None and victim is target and av is not None:
                    value = rescue_dv(av)
                net = game.combat_damage_taken(victim, max(0, (av or 0) - value)) if av is not None else 0
                if c is not None and c.title == DEEDS and victim is target:
                    net = min(net, DEEDS_CAP)          # Tomoe Gozen takes at most 2 combat damage this combat
                exp += p * min(net, victim.hp)
                p_dead += p * (net >= victim.hp)
                p_hit += p * (net >= 1)
                p_block += p * (net == 0)
            return exp, p_dead, p_hit, p_block

        def price(victim: Fighter, exp: float, p_dead: float, p_hit: float) -> float:
            if not victim.hero:
                return -HARPY_VALUE * victim.max_hp * p_hit * protect_factor(game, victim)   # a dead card engine is worth a defense card
            return -W_MEDUSA_HP * exp - LETHAL * p_dead

        exp, p_dead, p_hit, p_block = tally(target)
        v = price(target, exp, p_dead, p_hit)
        if c is not None and c.title == GOT_MY_BACK and not target.hero and game.hero(target.owner).alive:
            luke = game.hero(target.owner)         # Misty may swap with Luke Cage: he takes the blow if that costs less
            swapped = tally(luke)
            if price(luke, *swapped[:3]) > v:
                (exp, p_dead, p_hit, p_block), v = swapped, price(luke, *swapped[:3])
        if c is not None and c.title == ai_elektra.SNAKEROOT and target.hero and (hand := ai_elektra.snakeroot_hand(game, target.owner)) is not None:
            swapped = tally(hand)         # she may swap with a Hand and the Hand is the defender (Ivan 26/11/2026): the cheaper blow of the two
            if ai_elektra.hand_price(game, hand, swapped[2], HARPY_VALUE) > v and p_hit > 0:
                (exp, p_dead, p_hit, p_block), v = swapped, ai_elektra.hand_price(game, hand, swapped[2], HARPY_VALUE)
        v -= self.attack_effect_harm(game, effects_dist, target, c, effects_harm)
        self._second_loss = self.second_part_loss(game, target, dist, c, dv, price)
        v -= self._second_loss
        if c is None:
            return v
        v -= CARD_VALUE + 0.05 * c.boost
        if "invention" in c.tags:
            v += INVENTION_PLAY
        if defers_defeat(c):
            if not (target.hero and p_dead >= RESCUE_LETHAL_P):
                return v - RESCUE_GATE           # hard gate: the rescue card defends only the hero, and only against a blow that is likely lethal
            v += RESCUE_SHARE * LETHAL * p_dead      # the hero that would fall comes back with 4 health: the game goes on
        v += BOOST_RELIANCE * sum(boost_effect_value(game, self.me, x) for x in boosts)
        always, on_win = AFTER_BONUS.get(c.title, (0.0, 0.0))
        v += always + on_win * p_block
        if attacker is not None:
            v += ai_sinbad.after_value(game, self.me, c, p_block, weight(attacker), CARD_VALUE, W_MEDUSA_HP, None, attacker.hp)
            v += chupa_ai.after_value(game, self.me, c, p_block, weight(attacker), CARD_VALUE, W_MEDUSA_HP, ACTION_VALUE)
            v += ai_loki.after_value(game, self.me, c, p_block, weight(attacker), CARD_VALUE, W_MEDUSA_HP)
            v += ai_robin.after_value(game, self.me, c, p_block, weight(attacker), CARD_VALUE, target)
            v += ai_tesla.after_value(game, self.me, c, p_block, weight(attacker), CARD_VALUE)
            v += ai_mary.after_value(game, self.me, c, CARD_VALUE, W_MEDUSA_HP)
            v += ai_rosie.after_value(game, self.me, c, p_block, weight(attacker), CARD_VALUE, W_MEDUSA_HP, attacker.hp)
            v += ai_washington.after_value(game, self.me, c, p_block, weight(attacker), CARD_VALUE, W_MEDUSA_HP, attacker.hp, ACTION_VALUE, HARPY_VALUE)
            v += ai_philippa.after_value(game, self.me, c, p_block, weight(attacker), CARD_VALUE)
            v += ai_wyatt.after_value(game, self.me, c, p_block, weight(attacker), CARD_VALUE, None, defending=True)
        if c.title == SKIN and attacker is not None:
            v += SKIN_RETURN * weight(attacker) * exp         # the damage it took goes back to the attacker
        if c.title == MISTS:
            v += MISTS_EDGE
        if c.title in DISCARD_EFFECTS:
            decisive = p_block >= 0.85 and exp < 0.5
            if not decisive:
                v -= self.transform_penalty(game, model)
        return v
