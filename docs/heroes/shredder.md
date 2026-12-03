# Shredder (TMNT: Shredder vs Krang)

Playable by the bot and by the human, either side, against every other hero. Cards read from the real images (sheet 176 of the tournament savegame) on 2026-12-03.

## Summary
- Melee hero, 15 life, move 3. Sidekick **Bebop & Rocksteady**: ONE fighter (one token, one life dial of 7), 7 life, melee, move 3. Hero fid `shredder`, sidekick fid `bebop`. Slug `shredder`.
- Ability **MASTER OF THE CLAN**: "At the start of your turn, deploy a Foot soldier to a path adjacent to a friendly fighter. You may attack opposing fighters adjacent to Foot soldiers. If an opponent boosts their maneuver, they may remove any Foot soldier their hero moves through."
- Deck: 30 cards, `CardID = 17600 + idx` (sheet 176, shared with Medusa, the turtles, Sun Wukong and the rest: told apart by deck image and owner, docs/card-identity.md), character card 367 (sheet 3, index 66).
- Table (tournament savegame): bag `2968ae` (inner `cfddb8`), deck `22b2a1`, Shredder's miniature `0775b2` and dial `facfe3` (max 15), Bebop & Rocksteady a `Custom_Token` `819162` with its own dial `45adc0` (max 7) and a **stack of 24 Foot soldier tokens** `ac5973`.

## What a Foot soldier is (settled before coding)
Sources: the card texts above, the savegame, and Iván's ruling of 2026-11-20 on John Henry (`docs/heroes/john-henry.md`: "a path is a connection between two spaces, an edge of the board, not a track space"). The rulebook of the box and the Restoration Games FAQ were NOT reachable from the farm (fandom and BGG answer 403, no PDF found): everything below is the literal reading of the cards and the save, and the open points are under "Pending Ivan".

| Question | Decision | Source |
|---|---|---|
| Space or path? | A **path**: the connection (edge) between two adjacent spaces. The token lies on the line between them. | the ability says "deploy a Foot soldier to a **path** adjacent to a friendly fighter"; Iván 2026-11-20 (a path is an edge) |
| Is it a fighter? | **No.** It has no life, never moves, cannot be attacked, is not a friendly fighter for "adjacent to a friendly fighter", and does not count for Shredder's "each of your fighters". | the texts always say "Foot soldier" against "fighter" ("adjacent to a friendly fighter", "opposing fighters adjacent to Foot soldiers") |
| "Adjacent to a Foot soldier" | A fighter is adjacent to a Foot soldier when its space is one of the two ends of the soldier's path. A path adjacent to a fighter is a path with the fighter's space at one end. | geometry of the above; the same word as adjacent spaces |
| Does it block movement or attacks? | **No.** A fighter walks over a path with a Foot soldier freely. | nothing says it blocks; the ability gives the rival the option to REMOVE the soldiers its hero "moves through" only when boosting the maneuver (Pending Ivan 1) |
| How many exist? | **24**: the stack in his bag (`Custom_Token_Stack`, `Number 24`, `Stackable`). "10 or more Foot soldiers are deployed" (Perplexing Tactics) fits. | savegame |
| When all 24 are on the board | Nothing more is deployed (the soldiers leave the board only when a rival removes them). | literal (Pending Ivan 2) |
| Two on one path? | **One per path**: a path with a Foot soldier is not a valid destination. | physical (one token per line), like John Henry's one track token per space (Pending Ivan 3) |
| "Deployed" | On the board. A removed soldier returns to the supply and may be deployed again. | literal |
| "Anywhere" (Gruff Escort) | Any path of the board without a soldier, whoever stands next to it. | literal |

The bot encodes the soldiers as `fx.foot[player]`: the list of edges `(low, high)` of that player's Foot soldiers (`sparring/foot.py`), cloned with the game and saved with it.

## Rules read from the cards
1. **Start of turn**: the deployment is mandatory ("deploy", not "may"). With no free path next to a friendly fighter, or with all 24 deployed, nothing happens.
2. **"You may attack opposing fighters adjacent to Foot soldiers"**: any fighter of the owner may attack a rival fighter adjacent to one of the owner's Foot soldiers whatever the distance (melee or not): the permission adds targets to the usual reach, it replaces nothing. This is why Long Shot ("if the opposing fighter is not adjacent to your fighter, this card's value is 5") exists. Cards that need the target adjacent (`adjacent_only`) keep that requirement.
3. **Maneuver**: if the opponent BOOSTs its maneuver, it may remove any Foot soldier its HERO moves through (the hero only, not a sidekick; the crossed paths, not the spaces). The engine only knows where a walk started and where it ended: the soldiers offered are those on the paths of some walk from start to end within the steps the hero had (the bot, which chooses its walk, removes the ones on the walk it chose). Each removal is optional.
4. **Cards**: see the table. "Adjacent Foot soldier" without a name is adjacent to the fighter that plays the card; "adjacent to the opposing fighter" is the fighter across the combat, measured when the effect resolves.

## Cards (as implemented)

| Title (restriction) | Type | Value | Boost | Copies | Effect |
|---|---|---|---|---|---|
| Swarming Strike (Shredder) | attack | 5 | 3 | 3 | DURING: +1 for each Foot soldier adjacent to the attacker |
| Savagery (any) | attack | 4 | 2 | 3 | AFTER: if you won the combat, 1 damage to each fighter adjacent to your fighter (friend or foe) |
| Gruff Escort (Bebop & Rocksteady) | attack | 4 | 2 | 2 | AFTER: deploy 2 Foot soldiers anywhere; move Shredder up to 2 spaces |
| Gang Up (Bebop & Rocksteady) | attack | 3 | 2 | 2 | DURING: if the opposing fighter is adjacent to 2 or more Foot soldiers, the value is 6 instead |
| Perplexing Tactics (Shredder) | versatile | 2 | 3 | 3 | IMMEDIATELY: cancel all effects on the rival's card; with 10 or more Foot soldiers deployed also ignore its value |
| Master of the Foot (Shredder) | versatile | 2 | 2 | 2 | AFTER: 1 damage to each opposing fighter adjacent to a Foot soldier |
| Disrupting Strike (Shredder) | versatile | 3 | 1 | 2 | IMMEDIATELY: the rival card's value is its printed value and cannot be changed |
| Long Shot (any) | versatile | 3 | 1 | 3 | DURING: if the opposing fighter is not adjacent to your fighter, the value is 5 instead |
| Think Hard (Bebop & Rocksteady) | versatile | 3 | 2 | 2 | AFTER: draw 1 card for each Foot soldier adjacent to the opposing fighter |
| Masterful Defense (Shredder) | defense | 2 | 3 | 2 | AFTER: Shredder recovers 1 health for each adjacent Foot soldier |
| All According to Plan (Shredder) | defense | 3 | 2 | 2 | AFTER: the opponent gains 1 action; at the end of this turn, if they did not play a scheme, they discard 2 cards |
| Obedient Subjects (Shredder) | scheme | - | 3 | 2 | gain 1 action for each Foot soldier adjacent to Shredder |
| Back to Work! (Shredder) | scheme | - | 2 | 2 | Bebop & Rocksteady recover 3 health, even if defeated; place them in the space as close as possible to Shredder |

Restrictions are read from the card banners; unmatched-memory carries none. Two slips of unmatched-memory: Long Shot's text starts with a space, and it lists the sidekick as ONE (correct) with the Foot soldiers absent.

## Rule decisions taken without an official ruling
- **All According to Plan**: "if they didn't play a scheme" looks at the whole turn of the opponent (a scheme played earlier in the same turn counts). The check happens at the end of that turn; the opponent chooses which 2 cards to discard (all of them with fewer). Implemented with two ability counters and three triggers, no plugin.
- **Savagery** hits every fighter adjacent to the fighter that played the card, friendly ones too ("each fighter", not "opposing").
- **Back to Work!**: the fighters recovering "even if defeated" is a revive with 3 life; a living Bebop & Rocksteady recovers 3 (up to 7) and is placed all the same ("Place them", not "may"), on the empty space nearest to Shredder.
- **Gruff Escort** is Bebop & Rocksteady's card but moves SHREDDER (the text names him): up to 2 spaces, chosen by the owner.

## Table
- **Bot's Shredder**: the engine picks the path (`ai_shredder`) and the session takes a token from the stack and lays it at the middle of the path (`lua_foot.place_foot`, intent `foot`). The chat says between which spaces.
- **Human's Shredder**: the deployment is physical: the human lays the token on the path and presses End action (like John Henry's tracks). The session reads every token with the Foot picture (`lua_foot.read_foot`: nearest path middle) and adopts those paths before it reads the positions.
- **Human removes soldiers while boosting a maneuver (bot's Shredder)**: the chat says it; the human takes the tokens off the table and the session forgets those paths at the next read (the table wins on a removal; a token laid by the human on the bot's side is ignored with one warning).
- **Bot removes soldiers (human's Shredder)**: the bot chooses its walk; the session takes the token off the table.
- Never seen live: how TTS reports a token taken out of the stack, and the middle of a path as the place to lay it (`verify_live` in `data/tts/shredder.json`).

## Pending Ivan
1. **Do Foot soldiers block movement?** Implemented: no, a fighter crosses them freely; only a BOOSTed maneuver may remove the ones its hero crossed. The alternative (a path with a soldier cannot be crossed unless the boost removes it) is a small change in `foot.passable` (see Engine).
2. **All 24 deployed**: implemented as "nothing more is deployed". Alternative: the owner may move one.
3. **One Foot soldier per path** (a second one cannot share a path).
4. **"Moves through" for a human who walks by hand**: only the two ends of the walk are known, so the soldiers offered are those on any walk within the steps (the human decides, the table is read).
5. **"Opponent boosts their maneuver"** is read as the opponent's own Maneuver action boosted with a card; moves granted by cards (Gruff Escort's) are not maneuvers.
6. **Savagery** and "each fighter adjacent to your fighter": friendly fighters take the damage too.
7. **All According to Plan**: a scheme played earlier in the opponent's turn counts as "played a scheme".
