"""How the bot plays Shredder's Foot soldiers (docs/heroes/shredder.md).

A Foot soldier is worth what it adds to the owner's side: every rival fighter next to it becomes a legal target from anywhere, takes the damage of
Master of the Foot and feeds Gang Up and Think Hard; every soldier next to Shredder adds +1 to Swarming Strike, 1 action to Obedient Subjects
and 1 life to Masterful Defense. So a path is priced by the rival fighters at its ends (the hero twice a sidekick, and more when that fighter
already has a soldier: two make Gang Up a 6) and by Shredder's own space at an end. Ties go to the lowest path, so the choice is repeatable."""
from __future__ import annotations

from . import foot

RIVAL_HERO, RIVAL_SIDEKICK = 2.0, 1.0
OWN_HERO, OWN_SIDEKICK = 1.5, 0.5
SECOND_SOLDIER = 1.0          # a rival that already has one soldier next to it: the second makes Gang Up worth 6


def edge_worth(game, owner: int, edge: tuple[int, int], soldiers: list | None = None) -> float:
    soldiers = foot.edges(game, owner) if soldiers is None else soldiers
    worth = 0.0
    for f in game.fighters.values():
        if not f.alive or f.pos is None or not any(c in edge for c in game.cells(f)):
            continue
        if f.owner == owner:
            worth += OWN_HERO if f.hero else OWN_SIDEKICK
        else:
            worth += RIVAL_HERO if f.hero else RIVAL_SIDEKICK
            if any(e[0] in game.cells(f) or e[1] in game.cells(f) for e in soldiers):
                worth += SECOND_SOLDIER
    return worth


def pick_foot_edges(game, owner: int, options: list[tuple[int, int]], n: int = 1) -> list[tuple[int, int]]:
    """The `n` paths of `options` the next Foot soldiers go to, best first; each pick counts the ones already chosen."""
    chosen: list[tuple[int, int]] = []
    soldiers = list(foot.edges(game, owner))
    pool = list(options)
    for _ in range(min(n, len(pool))):
        best = max(pool, key=lambda e: (edge_worth(game, owner, e, soldiers), -pool.index(e)))
        chosen.append(best)
        soldiers.append(best)
        pool.remove(best)
    return chosen
