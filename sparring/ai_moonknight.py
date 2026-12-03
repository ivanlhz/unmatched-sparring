"""What the AI knows about Moon Knight's identities (docs/heroes/moon-knight.md).

The identity cycle (Moon Knight -> Khonshu -> Mr. Knight, changed at the END of his turn) is plain engine state, so the search sees it
by itself: every simulated end of turn changes it and every leaf reads `Game.attack_bonus` (Khonshu), the defense bonus of the hero's
passive (Mr. Knight: `search.adapter` adds it to the defenses of the threat on him) and the free steps of Moon Knight's start of turn
(`guard.free_steps`). What the search cannot try is the one real choice the cycle leaves, I'm Not Real's "you may change to your next
identity" (the interpreter answers an optional with the bot's policy, not with a branch). That choice is priced here in hit points.

The identity he HAS at the end of the turn is the one the rival faces and the one he starts his next turn with, so changing now does not
only skip ahead: it also moves the whole rest of the cycle one step. `worth_now` is what the identity is worth for the rest of this turn
(Khonshu's +2 on each attack still to be played), `worth_next` what it is worth for the rival's turn and his next one."""
from __future__ import annotations

KHONSHU, MR_KNIGHT, MOON_KNIGHT = "Khonshu", "Mr. Knight", "Moon Knight"
PER_ATTACK = 2.0              # Khonshu's +2 to the value of an attack card: about two points of damage per attack
NEXT_TURN_ATTACKS = 1.5       # attacks he lands in a turn when he starts it in reach or walks to it (two actions, one often goes to the walk)
IMMUNITY = 0.3                # no effect damage during the rival's turn (a few cards deal it)
BLOWS_ON_HIM = 1.2            # blows the rival lands on him in its turn, each one meeting a defense card worth +1 as Mr. Knight
START_MOVE = 0.6              # Moon Knight's free 2 spaces at the start of the turn: tempo, not damage
MARGIN = 0.25                 # a change must be worth this much more than keeping the identity (a tie keeps it: no table work for the human)


def is_change(op: dict) -> bool:
    """The optional of I'm Not Real: its only op is the plugin that advances the identity."""
    return any(o.get("op") == "plugin" and o.get("id") == "moonknight:next_identity" for o in op.get("ops") or ())


def cycle(game, player: int) -> tuple[str, ...]:
    return game.hero_def(player).forms.cycle


def following(game, player: int, form: str, steps: int = 1) -> str:
    names = cycle(game, player)
    return names[(names.index(form) + steps) % len(names)]


def attacks_left(game, player: int) -> float:
    """Attacks he can still play this turn: the actions left, bounded by the attack cards of his hand, and none without a target in reach."""
    hero = game.hero(player)
    if game.turn != player or not hero.alive:
        return 0.0
    cards = sum(1 for c in game.players[player].hand if c.can_attack)
    reachable = any(game.can_attack(hero, foe) for foe in game.foes(player) if foe.alive)
    return float(min(max(game.actions_left, 0), cards)) if reachable else 0.0


def worth_now(game, player: int, form: str) -> float:
    """What being `form` is worth for the rest of the turn that is running."""
    return PER_ATTACK * attacks_left(game, player) if form == KHONSHU else 0.0


def worth_next(game, player: int, form: str) -> float:
    """What being `form` is worth through the rival's next turn and his own."""
    if form == KHONSHU:
        return PER_ATTACK * NEXT_TURN_ATTACKS + IMMUNITY
    if form == MR_KNIGHT:
        return game.hero_def(player).defense_bonuses(MR_KNIGHT)[0][0] * BLOWS_ON_HIM
    return START_MOVE


def change_pays(game, player: int) -> bool:
    """I'm Not Real: change now, or keep the identity of this turn? The end of the turn changes him once more either way, so the choice
    is between (this identity for the rest of the turn, then the next one for the rival and the following turn) and (the next one now, then
    the one after it)."""
    now = game.form(player)
    nxt = following(game, player, now)
    keep = worth_now(game, player, now) + worth_next(game, player, nxt)
    change = worth_now(game, player, nxt) + worth_next(game, player, following(game, player, nxt))
    return change > keep + MARGIN
