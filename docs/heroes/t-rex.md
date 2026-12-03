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
- The DSL selectors (`sparring/effects/select.py`: `zone_of`, `no_zone_of`, `adjacent_to`, `space_of`, `where`, `within`,
  `is_or_adjacent_to`, `adjacent_to_any`, and the free-space rule for a placement) count both spaces. `nearest_to`,
  `next_to_nearest_foe` and the "nearest" distances, the heuristic AIs and the guard still read `pos` (the head).
- `swap` with a large fighter is not supported (no card needs it).
- Pandemonium's T-Rex edges (16-13, 5-4, 27-2, 13-14): the map file only has them as hazard edges; no rule text in the data says how a
  large fighter straddles them, so they are charged like any hazard from the space she set off from. Pending Ivan.

## Cards, table story, AI (below)

## The cards (data/heroes/effects/t-rex.json, tests/test_t_rex_effects.py)

All 30 read from the image of sheet 176 (idx 0-29: When Dinosaurs Ruled the Earth x4, Reckless Lunge x3, Commanding Impact x3, 15,000 Pounds of Muscle x2, Momentous Shift x3, Terrifying Roar x2, Thrash x3, You're Just Making Her Angry x2, Closer Than She Appears x3, 65 Million Years of Gut Instinct x2, Ripples in the Water x3). Titles, types, values, boosts and copies agree with unmatched-memory; six texts differ in wording only and the printed card wins (Reckless Lunge: "Take 3 damage."; "Move T. Rex"; "add it to your hand"; "their space"; "T. Rex's zone").
No new DSL op and no plugin. The reading of each card:
- **Reckless Lunge**: 3 effect damage to the opposing fighter, then 3 effect damage to herself, in that order (both are dealt even if the first defeats the opponent).
- **15,000 Pounds of Muscle**: `set_value ignore` on the opponent's card; 2 damage to herself after the combat.
- **When Dinosaurs Ruled the Earth** (may BOOST): if she won, draw 1, gain 1 action, take 2 damage. **Thrash** (may BOOST): if she won, 1 damage to each opposing fighter in her zone (a zone either of her two spaces is in). **You're Just Making Her Angry** (may BOOST): if she won the combat (took no combat damage), it returns to her hand.
- **Momentous Shift**: 5 if she started the turn on another head space (the turn-start bookkeeping keeps one space per fighter, the head). **Terrifying Roar**: every living fighter, she included, gets `cannot_leave_space` until the end of the turn.
- **Closer Than She Appears**: move up to 1 space (a large move: either space to start from), draw 1, gain 1 action. **65 Million Years of Gut Instinct**: put any other card of her discard pile into her hand. **Ripples in the Water**: place her (head on any free space of her zone, the tail on a free neighbour), then if any opposing fighter is adjacent to either of her spaces the opponent discards 1 random card.
- **Ability**: a trigger at the end of her turn draws 1 card (mandatory; before the hand limit, like Bigfoot's draw).

## Table story (both seats)

One miniature, one health dial. Reading: `lua.piece_spaces_by_guid(..., large=)` and the snapshot give a large piece the two anchors nearest to its centre; the head is the one it faces (rotation Y, `LARGE_HEAD_YAW` to calibrate live), `dist` is measured to the middle of the two. `Session._table_pieces` returns `space` (head) and `tail`; a tail that is not next to the head is not trusted. `sync_positions` applies a head move with the table's tail (`Game.walk(..., tail=)`, the hazard charged from the space she set off from), a tail alone as a placement. The bot's own T. Rex (setup, Maneuver, a place or move effect) is laid by `lua.move_large_piece`: the centre on the middle of the two anchors, turned to face the head. The human's move by an effect is read by hand like any other (`session_moves.hand_move_legal` uses the two-space walk). At setup `Session._seat_tail` gives her the nearest free neighbour (head's zone first).

## AI

The search (ISMCTS) moves her by head: a Maneuver names the head space and the engine picks the tail (`Game.large_end`: set off from the head first, then the lowest tail), so it cannot choose which tail it leaves; every attack is checked by the engine over both spaces, and the cache `search.adapter.reach` uses `Game.legal_moves` for her. The heuristic strike-spot helpers and the guard read the head only (an opponent next to her tail alone is not seen as "in reach" by those helpers, only by the engine's attack check). Measured with `tools/ai_duel.py` (ismcts 30 iterations against the heuristic, 6-8 games each, 0 search fallbacks): bprd-hq vs Sinbad, t-rex-paddock and pandemonium vs She-Hulk and Sinbad all finish (17-20 turns).

## Pending Ivan
1. **Pandemonium's T-Rex edges** (16-13, 5-4, 27-2, 13-14): the data only has them as hazard edges and the brief says a large fighter cannot straddle them. No rule text is in the data. Today: charged like any hazard from the space she set off from, and nothing stops her straddling them. How should they work?
2. **Turning round**: head into the old tail space (a 1-step move that swaps head and tail) is allowed. Right?
3. **"Started this turn in a different space"** (Momentous Shift): the head's space. If she only turned round (head and tail swapped), the head changed, so it counts.
4. **Which tail** the bot leaves when two are possible: canonical (set off from the head first, lowest tail id). The search cannot pick it.
5. **Rotating her in place by hand** is read as a placement of the tail (nothing is charged), not a move.
6. **Moving through own fighters / swaps** with a large fighter are not defined by the rules text (she has no sidekick); `swap` with a large fighter is not supported.
7. **Head direction of the model** (`LARGE_HEAD_YAW`): to calibrate live (docs/live-checklist.md).
