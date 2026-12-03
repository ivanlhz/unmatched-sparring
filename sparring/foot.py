"""Shredder's Foot soldiers (docs/heroes/shredder.md, "What a Foot soldier is").

MASTER OF THE CLAN gives its owner 24 Foot soldier tokens that lie on PATHS: the connection (edge) between two adjacent spaces, as Iván
ruled for John Henry's paths (2026-11-20). A Foot soldier is not a fighter and blocks nothing. A fighter is ADJACENT to it when one of the
spaces it covers is an end of the path (a large fighter covers two spaces). The soldiers are board state, not a counter: `fx.foot[player]` lists
the edges `(low, high)` of that player's soldiers (at most `SUPPLY`, one per path); only Shredder's side ever has any.

The engine reaches this module from `Game.reaches` (the attack permission), `Game.maneuver` (the rival's boosted Maneuver removes the soldiers
its hero crosses), the plugins of `effects/plugins_shredder.py` and the session (`session_foot`, which keeps the table's tokens and the
engine's in agreement)."""
from __future__ import annotations

from .board import edge_key

SUPPLY = 24
SLUG = "shredder"
PLAN_ARMED = "plan"            # ability counters of All According to Plan: the card armed this turn / the opponent already played a scheme
PLAN_SCHEME = "plan_scheme"


def is_shredder(game, player: int) -> bool:
    return game.players[player].hero.slug == SLUG


def edges(game, player: int | None = None) -> list[tuple[int, int]]:
    """The paths with a Foot soldier: the player's, or all of them."""
    sides = game.fx.foot
    if player is not None:
        return list(sides[player])
    return [e for side in sides for e in side]


def deployed(game, player: int | None = None) -> int:
    return len(edges(game, player))


def left(game, player: int) -> int:
    """Foot soldiers `player` still holds in the supply."""
    return SUPPLY - len(game.fx.foot[player])


def paths(game) -> list[tuple[int, int]]:
    """Every path of the board, `(low, high)`, in a stable order."""
    return sorted({edge_key(a, b) for a, near in game.board.adj.items() for b in near})


def free_paths(game) -> list[tuple[int, int]]:
    """The paths a new Foot soldier may go to ("anywhere"): those with none."""
    taken = set(edges(game))
    return [e for e in paths(game) if e not in taken]


def next_to_friend(game, player: int) -> list[tuple[int, int]]:
    """The paths with no soldier that touch the space of a living fighter of `player` ("a path adjacent to a friendly fighter")."""
    spaces = {c for f in game.own(player) for c in game.cells(f)}
    return [e for e in free_paths(game) if e[0] in spaces or e[1] in spaces]


def add(game, player: int, edge: tuple[int, int]) -> bool:
    """Lays a Foot soldier on `edge`; False when the supply is empty, the path does not exist or already has one."""
    edge = edge_key(*edge)
    if left(game, player) <= 0 or edge[1] not in game.board.adj.get(edge[0], ()) or edge in edges(game):
        return False
    game.fx.foot[player].append(edge)
    return True


def remove(game, edge: tuple[int, int]) -> bool:
    """Takes the soldier off `edge` (whoever owns it); False when there is none."""
    edge = edge_key(*edge)
    for side in game.fx.foot:
        if edge in side:
            side.remove(edge)
            return True
    return False


def adjacent(game, fighter, owner: int | None = None) -> list[tuple[int, int]]:
    """The Foot soldiers adjacent to `fighter`: the paths (of `owner`'s soldiers, all by default) with one end on a space it covers."""
    if fighter is None or fighter.pos is None:
        return []
    cells = set(game.cells(fighter))
    return [e for e in edges(game, owner) if e[0] in cells or e[1] in cells]


def count_adjacent(game, fighter, owner: int | None = None) -> int:
    if not any(game.fx.foot):
        return 0
    return len(adjacent(game, fighter, owner))


def exposed(game, owner: int, target) -> bool:
    """`target` is adjacent to a Foot soldier of `owner` (a Shredder that holds soldiers may attack it from anywhere)."""
    return bool(game.fx.foot[owner]) and target.owner != owner and bool(adjacent(game, target, owner))


def hurt_by_soldiers(game, owner: int) -> list:
    """The living opposing fighters adjacent to a Foot soldier of `owner` (Master of the Foot)."""
    return [f for f in game.fighters.values() if f.alive and f.pos is not None and f.owner != owner and adjacent(game, f, owner)]


def walks(board, origin: int, dest: int, steps: int) -> set[tuple[int, int]]:
    """The paths that lie on some walk of at most `steps` steps from `origin` to `dest` (a walk may turn back): what a mover may have crossed
    when only its ends are known. Fighters in the way are ignored (a rival the walk could not cross is the mover's business)."""
    if origin == dest:
        return set()
    from_origin = board._bfs_over(origin, board.moves)
    to_dest = board._bfs_over(dest, board.adj)
    return {edge_key(u, v) for u, near in board.adj.items() for v in near
            if v in board.moves[u] and from_origin.get(u, 99) + 1 + to_dest.get(v, 99) <= steps}


def crossed_options(game, mover_owner: int, origin: int, dest: int, steps: int) -> list[tuple[int, int]]:
    """The Foot soldiers a hero of `mover_owner` may have crossed walking `origin` -> `dest` with `steps` steps."""
    possible = walks(game.board, origin, dest, steps)
    return [e for e in edges(game) if e in possible]


def best_walk_removals(game, mover_owner: int, origin: int, dest: int, steps: int) -> list[tuple[int, int]]:
    """The soldiers on the single walk from `origin` to `dest` (at most `steps` steps, may not cross a rival fighter's space) that crosses the
    most Foot soldiers: what the bot, which chooses its walk, removes. Ties: the shorter walk. A depth-first search over the paths: small
    boards, small steps."""
    soldiers = set(edges(game))
    if not soldiers or origin == dest:
        return []
    blocked = set(game.occupied(1 - mover_owner)) - {dest}
    best: tuple[int, int, list] = (-1, 0, [])

    def go(at: int, left_steps: int, seen_edges: frozenset, path_len: int) -> None:
        nonlocal best
        if at == dest:
            hit = [e for e in seen_edges if e in soldiers]
            score = (len(hit), -path_len)
            if score > (best[0], -best[1]):
                best = (len(hit), path_len, sorted(hit))
        if left_steps == 0:
            return
        for n in sorted(game.board.adj[at]):
            if n in blocked:
                continue
            e = edge_key(at, n)
            go(n, left_steps - 1, seen_edges | {e}, path_len + 1)

    go(origin, steps, frozenset(), 0)
    return best[2]


def maneuver_removed(game, fighter, origin: int | None, dest: int, steps: int, boosted: bool) -> list[tuple[int, int]]:
    """A hero of `fighter`'s side finished a Maneuver the engine runs (the bot's): when it BOOSTED, it removes the Foot soldiers its walk crossed.
    Returns the removed paths. Only the HERO (a sidekick's walk removes nothing)."""
    if not boosted or not fighter.hero or origin is None or not any(game.fx.foot):
        return []
    if not is_shredder(game, 1 - fighter.owner):
        return []
    gone = best_walk_removals(game, fighter.owner, origin, dest, steps)
    for e in gone:
        remove(game, e)
    return gone
