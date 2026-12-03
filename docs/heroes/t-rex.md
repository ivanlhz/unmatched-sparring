# T. Rex (Jurassic Park: Dr. Sattler vs. T. Rex)

27 hp, melee, move 1, no sidekick. Fighter id `trex`, catalog slug `t-rex`. Deck of 30 playing cards.
Sources: the card text of unmatched-memory (`t-rex.json`) and the Unmatched Official Tournament Table of October 2026
(one miniature `T. Rex Hero` 66036b plus the health dial `T. Rex Hero Health` 14f5f9; the base is one model that covers two spaces).
The printed rule is the hero's `specialAbility` text, quoted here because the engine support is built from it:

> T-Rex is a large fighter. (She can attack up to 2 spaces away.) At the end of your turn, draw a card.
> Large fighters have an extended base that can occupy up to two spaces. Large fighters may start moving from any space they are
> in. When they do, rotate them so that the head is moving into the new space. Their tail always follows behind their head, entering
> the space the left. Large fighters also ignore one-way arrows on maps and cannot use secret passages.
> Large fighters can attack up to 2 spaces away, even over fighters that occupy one of those spaces.

## Engine design: the large fighter (generic, behind a hero flag)

The flag is `"large": true` in the hero overlay (`HeroDef.large`, `FighterSpec.large`, `Fighter.large`). Every other hero is untouched.

**State.** A fighter keeps `pos` (the HEAD: everything that reads one space keeps working) and gains `tail: int | None`, the second
space. `Game.cells(f)` is `(head, tail)`. `tail` is `None` for every non-large fighter and while a large one is off the board
(defeated: `pos` and `tail` become `None`). `Game.clone` copies it (`dataclasses.replace`).

**Occupancy.** `Game.occupied(player)` includes both spaces, so nobody ends a move, is placed, or is summoned on either of them, and
rivals cannot walk through either. Own fighters may cross her (T. Rex has no sidekick, so this only matters in general).

**Movement** (`Board.large_moves`, `Game.large_moves`). She starts from either of her two spaces. Each step the head enters an adjacent
space and the tail takes the space the head just left, so after a walk of k steps the tail is on the next to last space of the
walk (for k = 1: the space she set off from). Rules applied:
- Only the printed adjacency is walked: one-way arrows and secret passages do not apply to her.
- She cannot cross a rival (unless an effect says so); she may cross her own tail; a walk never repeats a space.
- Both end spaces must be free of every other fighter.
- Starting from the tail and stepping into the old head's space leaves her where she is (not a move). Starting from the head and
  stepping into the old tail's space turns her round (head and tail swap): it is a legal 1-step move.
- A move gives a set of (head, tail) end states. The engine API stays "dest = head space": `legal_moves` returns the heads; when a head
  can be reached with several tails `move_fighter(..., tail=)` picks one (the human's move read from the table names both), otherwise the
  first in order: set off from the head first, then the lowest tail. The search therefore moves her by head only (listed under
  Limits).
- Hazard edges: the walk is charged from the space she set off from (once per turn, like every fighter).

**Placement.** `place_fighter(f, dest, tail=None)`: the head goes to `dest` and the tail to an adjacent free space (given, or the
nearest, preferring one in the head's zone). At the start both spaces are taken: the head on the nearest free space of the start zone
and the tail adjacent to it (`Board.nearest_free(adjacent_to=)`).

**Reach, zones and adjacency** (`Game.reaches`, `Game.shares_zone`, `Game.next_to`, `Game.zone_mates`): a large fighter is in a zone, is
adjacent to, or is hit from any space it covers. T. Rex's "up to 2 spaces away, even over fighters" is the existing `reach_spaces` (2) =
distance along the printed adjacency, measured from every pair of spaces. Attacking her (a melee hero next to her tail) works the same.
`can_attack`, `attack_card_reaches` and `check_attack_target` use `reaches` / `next_to`.

## Limits of the first engine step (kept honest)
- The DSL selectors (`sparring/effects/select.py`), the heuristic AIs and the search still read `pos` (the head) for "adjacent",
  "in the zone" and distances; the hero's own cards fix this where they need it (see the card steps below).
- Pandemonium's T-Rex edges (16-13, 5-4, 27-2, 13-14): the map file only has them as hazard edges; no rule text in the data says how a
  large fighter straddles them, so they are charged like any hazard from the space she set off from. Pending Ivan.

## Cards, table story, AI
Written as each step lands (see the sections below as they appear).
