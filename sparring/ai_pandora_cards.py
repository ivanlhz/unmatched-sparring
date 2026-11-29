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
  R4 Forged by Hephaestus is PLAYED, never spent as a boost, to get away when she has few cards, the rival many more and nothing to defend
     with (`kiting`, `kite_pays`; Ivan 29/11/2026): placed where the rival needs most steps to attack her (`kite_space`), so it spends cards
     boosting its Maneuvers or discards over the hand limit. The action it gives back is the normal AI's.
Only the bot's own Pandora: the search applies the gates to its observer, never to a Pandora it models as the rival (like
`maneuver_may_spend` in `_boost_variants`). This module never imports the AI (like `ai_mary`): the callers bring their weights."""
from __future__ import annotations

HERA, ZEUS, APHRODITE, FORGED = "Hera's Curiosity", "Zeus's Mischief", "Aphrodite's Beauty", "Forged by Hephaestus"
ZEUS_MIN_REVEALED = 2          # R2: Zeus's Mischief is played with at least this many Miseries revealed (one card drawn does not pay its action and card)
EXPECTED_MISERIES = 1.8        # the Miseries revealed on a turn of hers still to come: measured with this module's Box rule, 1.8 a turn (heuristic bot against
                               # the chasing Hellboy of `sim.play`, 10 games, 113 turns: one in 41 %, two in 41 %, three in 16 %, four in 3 %)

KITE_HAND_MAX = 2              # R4: her hand, without the Forged she would play, holds at most this many cards ("few cards"; to confirm with Ivan)
KITE_RIVAL_LEAD = 3            # R4: and the rival holds at least this many more than that hand ("many more"; to confirm with Ivan)
OUTLOOK_MAX = 20_000           # the size of the two memos below (`kite_slack`, `kite_outlook`)
KITE_MIN_SLACK = 1             # R4: Forged is forced only for a space where the rival must spend a boost card to attack her (slack 1 or more); at 0 or less it cannot make it pay
KITE_SAFE_SLACK = 3            # R4: a space the rival needs this many steps more than its move to attack from is out of reach of its biggest boost (3)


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


def defends_for_her(game, owner: int, card) -> bool:
    """The card defends and Pandora herself may play it (Malice and Spite are a Kakodaemon's: no defense of hers)."""
    return (card.can_defend or game.fx.may_defend_with(owner, card)) and card.usable_by(game.hero(owner).name)


def kiting(game, owner: int, rest) -> bool:
    """R4: the situation Ivan described (29/11/2026): Pandora holds `rest` (her hand without the Forged she plays) of at most `KITE_HAND_MAX`
    cards, none of which defends for her, and the rival holds at least `KITE_RIVAL_LEAD` more. Pandora alive and a rival fighter standing."""
    if not is_hers(game, owner) or not game.hero(owner).alive or not game.foes(owner):
        return False
    return (len(rest) <= KITE_HAND_MAX and len(game.players[1 - owner].hand) >= len(rest) + KITE_RIVAL_LEAD
            and not any(defends_for_her(game, owner, c) for c in rest))


def free_spaces(game, owner: int) -> list[int]:
    """The spaces Forged may place her in: any with no living fighter on it, and the one she stands on (she may stay)."""
    here = game.hero(owner).pos
    return [s for s in game.board.spaces if s == here or all(f.pos != s for f in game.fighters.values() if f.alive)]


_slack: dict[tuple, int] = {}


def kite_slack(game, owner: int, space: int) -> int:
    """How far `space` is from every rival fighter: the least, over the rival's living fighters, of the steps it needs to stand where it can
    attack `space` (adjacent; the zone for a ranged fighter; `reach`) less its move. 0 or less: a plain Maneuver then an attack; up to
    `KITE_SAFE_SLACK`: only with a boost (a card spent); more: not even with it."""
    board = game.board
    foes = tuple(sorted((f.pos, f.move, f.ranged, f.reach) for f in game.foes(owner) if f.pos is not None))
    key = (board.key, space, foes)       # the search asks it at every node: remembered by what it reads
    slack = _slack.get(key)
    if slack is None:
        slack = 99
        for pos, move, ranged, reach in foes:
            need = min((board.distance(pos, s) for s in board.spaces if board.can_reach_target(s, space, ranged, reach)), default=99)
            slack = min(slack, need - move)
        if len(_slack) >= OUTLOOK_MAX:
            _slack.clear()
        _slack[key] = slack
    return slack


def kite_key(game, owner: int, space: int) -> tuple:
    """What `kite_space` maximises: the slack, then the walk between `space` and the rival hero, then the lowest space."""
    rival = game.hero(1 - owner)
    apart = game.board.span(space, rival.pos) if rival.alive and rival.pos is not None else 0
    return kite_slack(game, owner, space), apart, -space


def kite_space(game, owner: int, options) -> int | None:
    """R4: of `options` the space that keeps her farthest from the threat (`kite_key`)."""
    return max(options, key=lambda s: kite_key(game, owner, s), default=None)


def kite_pays(game, owner: int, rest) -> bool:
    """R4: Forged is played as a scheme now (a hard gate: it is not a Maneuver's boost and no Maneuver is chosen over it): `kiting`, an action
    to play it with, and a space that puts her farther than where she stands, which the rival's biggest boost does not already fail to reach
    (a second Forged is not played once the first took her as far as she can get)."""
    if game.turn != owner or game.actions_left < 1 or not kiting(game, owner, rest):
        return False
    here, best = kite_outlook(game, owner)
    return here <= KITE_SAFE_SLACK and best > here and best >= KITE_MIN_SLACK


_outlook: dict[tuple, tuple[int, int]] = {}


def kite_outlook(game, owner: int) -> tuple[int, int]:
    """(the slack where she stands, the best slack of any space she may be placed in): what `kite_pays` asks. The search asks it at every node, so it
    is remembered by what it reads: the map, her place, every rival fighter's place and way of attacking, and the spaces taken."""
    foes = tuple(sorted((f.fid, f.pos, f.move, f.ranged, f.reach) for f in game.foes(owner)))
    key = (game.board.key, game.hero(owner).pos, foes, tuple(sorted(f.pos for f in game.fighters.values() if f.alive)))
    out = _outlook.get(key)
    if out is None:
        if len(_outlook) >= OUTLOOK_MAX:
            _outlook.clear()
        out = _outlook[key] = (kite_slack(game, owner, game.hero(owner).pos),
                               kite_slack(game, owner, kite_space(game, owner, free_spaces(game, owner))))
    return out


def forged_rest(game, owner: int, card) -> list:
    """Her hand without `card` (the Forged being weighed or resolved: it is in the hand before it is played and out of it after)."""
    return [c for c in game.players[owner].hand if c is not card]


def forged_is_kiting(game, owner: int, card) -> bool:
    """`card` is a Forged by Hephaestus of the bot's own Pandora that R4 plays now."""
    return card.title == FORGED and is_hers(game, owner) and kite_pays(game, owner, forged_rest(game, owner, card))


def kite_floor(game, owner: int) -> int | None:
    """R4: the slack she had right after the Forged she played this turn (`Game.kite_floor`), None when she has not played one in the situation."""
    return game.kite_floor if game.turn == owner and is_hers(game, owner) else None


def keeps_the_floor(game, owner: int, space: int) -> bool:
    """R4, the action Forged gives back: a Maneuver may end on `space` only if it stays (a 0-move Maneuver) or its slack is not under the floor."""
    floor = kite_floor(game, owner)
    return floor is None or space == game.hero(owner).pos or kite_slack(game, owner, space) >= floor
