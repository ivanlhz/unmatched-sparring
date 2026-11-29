"""What the AI knows about Pandora's Box (docs/heroes/pandora.md): when to keep revealing and when to stop.

The interpreter asks "keep revealing?" after every Misery (trigger id `pandora_box`) and the generic answer to an optional is yes, which would
walk into three feathers every turn. `keep_revealing` prices it as an optimal stopping problem over the Miseries still in the Box, which
are the only thing the bot may know: it never sees the order (the Box is shuffled and hidden; the next Misery is drawn when it is revealed),
except the top card after HOPE, which it has looked at.

Each Misery is worth something to the turn (a Kakodaemon, +1 to the attacks in hand, 1 damage next to her, a card, a little move) and a Misery that
brings the feathers to three costs one hit point per revealed Misery. `ahead(mask)` is the expected value of revealing once more and then playing on
the best way, against stopping (0); the answer is yes when it is above `MARGIN`. A hit point is `W_MEDUSA_HP`, dearer the lower she is, and a hit
point that raises the chance of dying in the rival's next turn is charged for it (the same price as Sun Wukong's CLONES, `ai_wukong.summon_pays`).

Every reveal also feeds the cards in her hand that count the revealed Miseries (Ivan 29/11/2026, R3, `reveal_bonus`): Hera's Curiosity
(+1 to an attack of this turn), Zeus's Mischief (one more card, once two are out and while the hand has room) and Aphrodite's Beauty (one more
point healed while she is hurt). That bonus goes with every reveal, the one that brings three feathers too; the stop still costs what it costs."""
from __future__ import annotations

from functools import lru_cache

from . import ai_pandora_cards as cards
from .ai_medusa import CARD_VALUE, HARPY_VALUE, LETHAL, W_MEDUSA_HP, Model
from .effects import plugins_pandora as box

BOX_KEY = "pandora_box"        # the key prefix of the request: the id of the ability's trigger
COMFORT = 9                    # below this many hit points left, each one costs more (URGENCY per missing point)
URGENCY = 0.12
SIM_RISK_HP = 5                # the search's simulations price the chance of dying next turn only for a stop that leaves her at this many hit points or fewer (`stop_cost`)
DEATH = 120.0                  # the damage would defeat her
MARGIN = 0.0                   # revealing again must be worth more than stopping by this much
BODY = 0.9                     # what a Kakodaemon is worth beyond its hit point: a body that takes a blow, holds a space, strikes with Spite and Malice
TOIL_PER_ATTACK = 0.4          # +1 to an attack she can make this turn (at most two of them are played)
DRAW = 2 * CARD_VALUE          # a card drawn
HOPE = 0.25                    # a look at the top card: the next decision is better informed
MOVE = 0.1                     # one space
HAND_FULL = 7                  # a drawn card past the hand limit is discarded at the end of the turn
HERA_PER_MISERY = TOIL_PER_ATTACK   # each Misery is +1 to a Hera's Curiosity she can play this turn, like Toil's +1 to an attack (one per action left)
APHRODITE_PLAYED = 0.35        # the chance an Aphrodite's Beauty in the hand is played this turn (an attack of value 0: she plays it to heal, not every turn)


def kakodaemon_available(game, me: int) -> bool:
    """One is out of the board (never placed or defeated): Woe can bring it in."""
    return any(f.name == "Kakodaemon" and not f.alive for f in game.own(me, alive_only=False))


def misery_worth(game, me: int, idx: int) -> float:
    """What the effect of the Misery `idx` is worth to `me` now, in the AI's hit-point units."""
    hero = game.hero(me)
    name = box.NAMES[idx]
    if name == "Woe":
        return HARPY_VALUE + BODY if kakodaemon_available(game, me) else 0.0
    if name == "Toil":
        attacks = sum(1 for c in game.players[me].hand if c.can_attack and c.usable_by(hero.name))
        return TOIL_PER_ATTACK * min(attacks, 2)
    if name == "Pain":
        return sum(1.0 for f in game.foes(me) if f.alive and f.pos is not None and hero.pos is not None
                   and game.board.adjacent(hero.pos, f.pos))
    if name == "Hope":
        return HOPE
    if name == "Greed":
        return DRAW if len(game.players[me].hand) < HAND_FULL else DRAW / 4
    if name == "Confusion":
        return MOVE
    return 0.0          # Misfortune: two feathers and nothing else


def reveal_bonus(game, me: int, revealed: int) -> float:
    """What the reveal that takes the Miseries out from `revealed` to `revealed + 1` adds to the cards in her hand that count them, played this
    turn (nothing on another turn or with no action left): +1 to each Hera's Curiosity she can play (at most one per action), one more card for
    Zeus's Mischief (`cards.zeus_draws`: none below two, none past the hand's room) and one more point healed by Aphrodite's Beauty while a
    point is missing, discounted by the chance it is played (`APHRODITE_PLAYED`)."""
    hero, hand = game.hero(me), game.players[me].hand
    if game.turn != me or game.actions_left <= 0 or not hero.alive:
        return 0.0
    heras = sum(1 for c in hand if c.title == cards.HERA and c.usable_by(hero.name))
    total = HERA_PER_MISERY * min(heras, game.actions_left)
    if any(c.title == cards.ZEUS for c in hand):
        total += DRAW * (cards.zeus_draws(game, me, revealed + 1) - cards.zeus_draws(game, me, revealed))
    if revealed < hero.max_hp - hero.hp and any(c.title == cards.APHRODITE and any(c.usable_by(f.name) for f in game.own(me)) for c in hand):
        total += W_MEDUSA_HP * APHRODITE_PLAYED
    return total


def stop_cost(ai, game, me: int, n: int, risks: dict, cheap: bool = False) -> float:
    """What taking `n` damage at three feathers costs: the hit points, dearer the lower she is, and the chance of dying next turn. `cheap` (the
    search's simulations, `SearchController.choose_effect`): the chance of dying only for a stop that leaves her at `SIM_RISK_HP` hit points or
    fewer, where it decides; above, the hit points alone (a `death_risk` per hit point cost the search a fifth of its iterations, 29/11/2026)."""
    hero = game.hero(me)
    left = hero.hp - n
    if left <= 0:
        return DEATH
    points = n * W_MEDUSA_HP * (1 + URGENCY * max(0, COMFORT - left))
    if cheap and left > SIM_RISK_HP:
        return points
    if ("cost", n) in risks:            # one decision asks the same `n` many times (every branch of `ahead` that stops): the model is built once
        return risks[("cost", n)]
    if "model" not in risks:
        risks["model"] = Model(game, me)
    medusa, model = ai.medusa(me), risks["model"]
    for hp in (left, hero.hp):
        if hp not in risks:
            risks[hp] = medusa.death_risk(game, model, hero, hp)
    now = risks[hero.hp]
    cost = risks[("cost", n)] = points + LETHAL * max(0.0, risks[left] - now)
    return cost


def keep_revealing(ai, game, req) -> bool:
    """The answer to "keep revealing?" of the bot's own decision (`EffectAI._optional`)."""
    return reveal_again(ai, game, req, cheap=False)


def keep_revealing_simulated(ai, game, req) -> bool:
    """The same answer inside the search's simulations (`SearchController.choose_effect`), for whichever seat plays her: the chance of dying
    is priced only where it decides (`stop_cost`'s `cheap`). Over 626 simulated decisions (both seats, 2 to 14 hit points, 24 seeds) it
    answered as `keep_revealing` but twice, both at 9 hit points with one feather out (it kept revealing, the live rule stopped). With it the
    search keeps about 92 % of its iterations (Pandora as the bot 547-619 against 599-650 before; against a Pandora 336-379 against 357-403);
    with the chance of dying priced at every stop about 82 %."""
    return reveal_again(ai, game, req, cheap=True)


def reveal_again(ai, game, req, cheap: bool) -> bool:
    """The answer to "keep revealing?": the Miseries still in the Box are all she knows (`req.extra['unrevealed']`), and the top one when HOPE showed it."""
    me = req.player
    left = tuple(req.extra["unrevealed"])
    mask = sum(1 << i for i in range(len(box.NAMES)) if i not in left)
    top = req.extra.get("top")
    worth = {i: misery_worth(game, me, i) for i in left}
    bonus = [reveal_bonus(game, me, r) for r in range(len(box.NAMES))]       # by the Miseries out before the reveal
    risks: dict = {}

    @lru_cache(maxsize=None)
    def ahead(state: int, known: int | None) -> float:
        """Expected value of one more reveal from `state`, playing on optimally; stopping is worth 0."""
        out = [i for i in range(len(box.NAMES)) if not state >> i & 1]
        cands = [known] if known is not None else out
        if not cands:
            return 0.0
        total = 0.0
        out_now = len(box.revealed(state))
        for i in cands:
            nxt = state | 1 << i
            total += worth[i] + bonus[out_now]
            if box.feathers(nxt) >= box.STOP_AT:
                total -= stop_cost(ai, game, me, len(box.revealed(nxt)), risks, cheap)
            else:
                total += max(0.0, ahead(nxt, None))
        return total / len(cands)

    return ahead(mask, top) > MARGIN
