"""The Ancient Leshen's HEART OF THE FOREST (docs/heroes/the-ancient-leshen.md): "Add +3 to the value of the Leshen's attacks if it already attacked this turn".

A hero whose HeroDef carries a passive `{"effect": "repeat_attack_bonus", "counter": "attacked", "n": 3}` adds `n` to every attack of the hero
himself (never of a sidekick) while the ability counter is up. The counter is the DSL's half of the same definition: the trigger
`heart_of_the_forest` of the effects file sets it after an attack of ANY fighter of the owner (Ivan LS3, 2026-12-03: a Wolf's attack arms the
Leshen) and `heart_rests` clears it at the end of his owner's turn, so "already" is exact: the attack being declared or resolved has not set it yet,
and a later attack of the same turn finds it up. Only attacks:
`Game.attack_bonus_parts` (the combat) and `Game.attack_bonus` (the AI's estimates of the next attack) ask for it; a defense never gets it."""
from __future__ import annotations


def passive(game, player: int) -> dict | None:
    """The `repeat_attack_bonus` passive of `player`'s hero, None for any other hero."""
    for p in game.players[player].hero.passives:
        if p.get("effect") == "repeat_attack_bonus":
            return p
    return None


def bonus_parts(game, fighter) -> list[tuple[int, str]]:
    """(bonus, label) the passive adds to an attack of `fighter` right now."""
    p = passive(game, fighter.owner)
    if p is None or not fighter.hero or not game.fx.counter_value(fighter.owner, p["counter"]):
        return []
    return [(int(p["n"]), p["id"].replace("_", " ").upper())]
