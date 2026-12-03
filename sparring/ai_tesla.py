"""What the AI knows about Nikola Tesla's coils (docs/heroes/nikola-tesla.md): what each tier of a "you may discharge coils" card is worth, and
what the cards are worth because of the coils behind them.

The engine does not look at the coils: the effect simulation of `EffectAI._effect` cannot run a DURING outside a combat (Death Ray's value
would never change) and the evaluation has no price for a coil, so left alone the bot would never discharge. Every discharge is therefore priced
here, in the evaluation's units (a card is `CARD_VALUE`): each tier brings a gain by the card's own text and costs `COIL` per coil spent. The
same pick answers the live request (`EffectAI._effect`) and the search's rollouts (`SyntheticChooser._effect`), so the tree and the table agree.

A coil costs `COIL` because it is a real resource but it comes back: one is charged at the end of every turn and Fully Charged / Kinetic
Induction / The Alternating Current refill them, so spending is the normal use and only tiers that bring less than they cost are refused. A
point of combat value is worth `POINT` of a hit point: the attack is not always decisive, so a point is less than a hit point. The tiers of every card are
the printed order of its options (data/heroes/effects/nikola-tesla.json)."""
from __future__ import annotations

TESLA = "nikola-tesla"
COILS = "coils"
DEATH_RAY, SEVEN_HERTZ, REPULSION, XRAY = "Death Ray", "7 Hertz", "Repulsion Blast", "X-Ray Radiation"
POLYPHASE, STORM, KINETIC, INTENSE, ALTERNATING = "Polyphase Coils", "Lightning Storm", "Kinetic Induction", "Intense Experimentation", "The Alternating Current"
COIL = 0.5                 # one coil spent, in the AI's units
POINT = 0.5                # one point of combat value, in hit points of the target
STEP = 0.2                 # Tesla moves up to 2 spaces: a little positional gain
CANCEL = 0.35              # cancelling the rival's card effects when nothing says it has any (every deck has a few)
POINTLESS_DRAW = 0.05      # a card drawn into a full hand is discarded by the limit
BOOST_GUESS = 1.8          # the BOOST of a card nobody has seen yet: the mean of the decks (about 2)


def is_his(game, player: int) -> bool:
    return game.players[player].hero.slug == TESLA


def coils(game, player: int) -> int:
    from .effects.select import counter_value
    return int(counter_value(game, player, COILS))


def _card_gain(game, me: int, n: int = 1) -> float:
    """`n` cards drawn: worth a card each unless the hand is at its limit and no action is left to play them."""
    from .ai_medusa import CARD_VALUE, hand_room
    room = hand_room(game, me)
    pointless = not game.players[me].deck or (game.actions_left <= 0 and room is not None and len(game.players[me].hand) >= room)
    return n * (POINTLESS_DRAW if pointless else CARD_VALUE)


def _foes_in_zone(game, me: int) -> list:
    hero = game.hero(me)
    if hero.pos is None:
        return []
    zones = game.board.zones(hero.pos)
    return [f for f in game.foes(me) if f.pos is not None and game.board.zones(f.pos) & zones]


def _unseen_boost(game, me: int) -> float:
    rival = game.players[1 - me]
    left = [c for c in rival.full_set if c not in rival.gone]
    return sum(c.boost for c in left) / len(left) if left else BOOST_GUESS


def _top_boost(game, me: int) -> float:
    """The BOOST of the rival's top card when it was just revealed (X-Ray Radiation reveals it before the tiers are asked), else the mean."""
    from .effects import plugins_jill
    try:
        seen = plugins_jill.top_cards(game, 1 - me, 1)
    except Exception:           # a table that cannot be read: the mean of what is left
        seen = []
    return float(seen[0].boost) if seen else _unseen_boost(game, me)


def tiers(game, me: int, title: str, extra: dict | None = None) -> list[tuple[float, int]] | None:
    """[(gain, coils spent)] per option of the card, in the printed order, or None for a card that has no coil tiers."""
    from .ai_medusa import ACTION_VALUE, CARD_VALUE, W_MEDUSA_HP, weight
    extra = extra or {}
    if title == DEATH_RAY:
        return [(0.0, 0), (2 * POINT, 1), (4 * POINT, 2)]
    if title == SEVEN_HERTZ:
        action = ACTION_VALUE if game.players[me].hand else CARD_VALUE
        return [(0.0, 0), (action, 1), (action + _card_gain(game, me), 2)]
    if title == REPULSION:
        discard = CARD_VALUE if game.players[1 - me].hand else 0.0
        return [(0.0, 0), (STEP, 1), (STEP + discard, 2)]
    if title == STORM:
        hit = sum(weight(f) * W_MEDUSA_HP for f in _foes_in_zone(game, me))
        return [(0.0, 0), (hit, 1), (2 * hit, 2)]
    if title == XRAY:
        deny = CARD_VALUE
        return [(0.0, 0), (deny, 1), (deny + POINT * _top_boost(game, me), 2)]
    if title == POLYPHASE:
        values = extra.get("values") or (0, 0)
        return [(0.0, 0), (CANCEL, 1), (CANCEL + POINT * float(values[1]), 2)]
    if title == INTENSE:
        hurt = min(1, game.hero(me).max_hp - game.hero(me).hp) * W_MEDUSA_HP
        return [(0.0, 0), (_card_gain(game, me), 1), (_card_gain(game, me, 2) + hurt, 2)]
    if title == ALTERNATING:
        hero = game.hero(me)
        heal = min(2, hero.max_hp - hero.hp) * W_MEDUSA_HP
        return [(COIL * (2 - coils(game, me)), 0), (heal, 2)]
    return None


def pick_discharge(game, req) -> int | None:
    """The option (an index of the printed order) with the best gain minus coils spent; the cheapest on a tie. None when the request is not
    a coil card's (the caller falls back to its generic answer)."""
    card = None if req.card_id is None or req.card_owner is None else game.card_of(req.card_id, req.card_owner)
    if card is None or not is_his(game, req.card_owner):
        return None
    table = tiers(game, req.card_owner, card.title, req.extra)
    if table is None:
        return None
    net = lambda k: table[k][0] - COIL * table[k][1]
    return max((k for k in req.options if k < len(table)), key=lambda k: (net(k), -table[k][1]), default=None)


# ---------------------------------------------------------------- what the cards are worth

def attack_value(game, owner: int, card) -> float | None:
    """The value `card` will have as an attack of Tesla's player (Death Ray's tier the coils pay for, X-Ray Radiation's BOOST), or None when it is
    the printed one."""
    if not is_his(game, owner) or card.title not in (DEATH_RAY, XRAY):
        return None
    n = coils(game, owner)
    if card.title == DEATH_RAY:
        return float(card.value if n == 0 else 5 if n == 1 else 7)
    return card.value + (_unseen_boost(game, owner) if n >= 2 else 0.0)


def after_value(game, owner: int, card, p_win: float, foe_hp_weight: float, card_value: float) -> float:
    """What the AFTER of a Tesla card is worth: the best tier the coils pay for (its gain less the coils it spends), the charge of Kinetic
    Induction. 0 for the cards of any other hero and for those whose worth is in the value (Death Ray, X-Ray Radiation, Polyphase Coils)."""
    if not is_his(game, owner):
        return 0.0
    n = coils(game, owner)
    if card.title == KINETIC:
        return COIL * min(2 - n, 1 + p_win)
    if card.title in (DEATH_RAY, XRAY, POLYPHASE):
        return 0.0
    table = tiers(game, owner, card.title)
    if table is None:
        return 0.0
    return max([table[0][0]] + [g - COIL * c for g, c in table[1:] if c <= n]) if card.title != ALTERNATING else 0.0
