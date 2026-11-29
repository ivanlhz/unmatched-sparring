"""What the AI knows about Pandora's cards that grow with the revealed MISERIES (docs/heroes/pandora.md, "AI"; Ivan's decision 29/11/2026).

Hera's Curiosity (attack 3 / boost 4: +1 to its value for each revealed Misery, AFTER COMBAT a look at the opponent's hand) is her strongest
attack; Zeus's Mischief draws 1 card per revealed Misery; Aphrodite's Beauty heals Pandora 1 per revealed Misery. The live game
20261129-102437-7a53 spent Hera as a boost twice (a Maneuver, the free BOOST of Offering to the Gods) and played Zeus with one Misery out
and a full hand. Three rules for the bot's own Pandora, hard gates like `ai_medusa.held_for_plan` and `maneuver_may_spend` (the search's
noise beat the soft weights every time):
  R1 Hera is never spent as a BOOST (a Maneuver, a combat boost, the free BOOST of a `may_boost` card), except to save Pandora's life: the
     blow defeats her without a boost, Hera's leaves her alive and no other card does (`hera_may_boost`). In the hand she is priced at 3 plus
     the Miseries she will count (`hera_miseries`) plus the look, and the discards go by that price (Ivan 29/11/2026: never before a weaker
     card, but no "Hera always last").
  R2 Zeus is played as a scheme only with at least `ZEUS_MIN_REVEALED` Miseries revealed this turn and room for what it draws: the hand
     after it (one card less, `revealed` more) within the limit the turn closes with (`zeus_waits`).
  R3 The Box counts what each further Misery adds to these cards (`ai_pandora.reveal_bonus`, which uses `zeus_draws`).
Only the bot's own Pandora: the search applies the gates to its observer, never to a Pandora it models as the rival (like
`maneuver_may_spend` in `_boost_variants`). This module never imports the AI (like `ai_mary`): the callers bring their weights."""
from __future__ import annotations

HERA, ZEUS, APHRODITE = "Hera's Curiosity", "Zeus's Mischief", "Aphrodite's Beauty"
ZEUS_MIN_REVEALED = 2          # R2: Zeus's Mischief is played with at least this many Miseries revealed (one card drawn does not pay its action and card)
EXPECTED_MISERIES = 1.8        # the Miseries revealed on a turn of hers still to come: measured with this module's Box rule, 1.8 a turn (heuristic bot against
                               # the chasing Hellboy of `sim.play`, 10 games, 113 turns: one in 41 %, two in 41 %, three in 16 %, four in 3 %)


def is_hers(game, owner: int) -> bool:
    return game.players[owner].hero.fid == "pandora"


def revealed_now(game, owner: int) -> int:
    """The Miseries revealed this turn: what the cards read (the ability counter `revealed`, 0 on the rival's turn)."""
    return game.fx.counter_value(owner, "revealed")


def holds_hera(game, owner: int, card) -> bool:
    """R1: `card` is Hera's Curiosity in Pandora's hand, which the bot does not spend as a BOOST (a Maneuver never; a combat boost only when
    `hera_may_boost`)."""
    return card.title == HERA and is_hers(game, owner)


def hera_may_boost(game, owner: int, ctx, hand, may_spend) -> bool:
    """R1's one exception (Ivan: "only if it saves her life"), for the combat whose context is `ctx` (`target`, `atk_value`, `def_value`):
    Pandora defends, the blow defeats her without a boost, Hera's BOOST leaves her alive and no other card of `hand` the bot may spend
    (`may_spend`) does. A Kakodaemon's life is not hers (it is never saved with Hera) and an attack never spends her."""
    hera = next((c for c in hand if c.title == HERA), None)
    t = ctx.target
    if hera is None or not t.hero or t.owner != owner:       # her only hero is Pandora
        return False
    survives = lambda boost: game.combat_damage_taken(t, max(0, ctx.atk_value - boost - ctx.def_value)) < t.hp
    if survives(0) or not survives(hera.boost):
        return False
    return not any(survives(c.boost) for c in hand if c.title != HERA and may_spend(c))


def hera_miseries(game, owner: int) -> float:
    """The Miseries Hera's Curiosity will add to her value: on Pandora's turn with an action left, the ones revealed now or the ones a later
    turn brings, whichever is more (she may play it now or keep it); otherwise the ones a later turn brings (`EXPECTED_MISERIES`)."""
    if game.turn == owner and game.actions_left > 0:
        return max(float(revealed_now(game, owner)), EXPECTED_MISERIES)
    return EXPECTED_MISERIES


def hand_limit(game, owner: int) -> int:
    """The cards the hand may keep when this turn closes (`ai_medusa.hand_room`'s limit)."""
    return game.fx.hand_limit(owner, game.hand_cap(owner))


def zeus_waits(game, owner: int, card) -> bool:
    """R2: Pandora's bot does not play Zeus's Mischief as a scheme now: fewer than `ZEUS_MIN_REVEALED` Miseries revealed this turn, or the
    cards it draws would not fit (the hand after it, one card less and `revealed` more, over the limit the turn closes with: the cards past it
    are discarded unplayed). Its BOOST is not touched."""
    if card.title != ZEUS or not is_hers(game, owner):
        return False
    revealed = revealed_now(game, owner)
    return revealed < ZEUS_MIN_REVEALED or len(game.players[owner].hand) - 1 + revealed > hand_limit(game, owner)


def zeus_draws(game, owner: int, revealed: int) -> int:
    """For the Box (R3): the cards Zeus's Mischief would draw for the bot this turn with `revealed` Miseries out, at most the room the hand
    has for them now (`hand_limit` less the hand once Zeus leaves it), and 0 below `ZEUS_MIN_REVEALED` (it is not played: R2). A Misery
    past the room adds nothing (it does not take away: another card played first makes room again)."""
    room = hand_limit(game, owner) - (len(game.players[owner].hand) - 1)
    n = min(revealed, room)
    return n if n >= ZEUS_MIN_REVEALED else 0
