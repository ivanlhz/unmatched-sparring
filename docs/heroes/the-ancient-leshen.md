# The Ancient Leshen (The Witcher: Steel & Silver)

Playable by the bot and by the human, either side, against every other hero. Data read from the real card images (sheet 176 of the tournament savegame, the hero card 342 on sheet 3, index 42) on 2026-12-03. There are no Ivan rulings for this hero yet: the earlier ones that apply to every hero (`RULINGS-batch3`, `RULINGS-batch4`, in particular BB2 for "summon") are followed, and every other reading is the most literal one and is listed under "Pending Ivan".

Sources used: the hero card and the 30 card images of the savegame, the savegame's own objects (bag `16d9b6`, two Wolf tokens), unmatched-memory (`ancient-leshen.json`) and the project's own rulings. The box's rulebook and the Restoration Games FAQ could not be consulted from the work environment (no network access to them), so nothing here is quoted from them.

## Summary
- Ranged hero, 13 life, move 1, **two Wolves** (melee, 1 life, move 3, "Your Wolves have a move value of 3") that are on the board from the start. Hero fid `leshen` (name "Ancient Leshen", the band of his cards reads LESHEN), sidekick group `wolf` (`wolf1`, `wolf2`), slug `the-ancient-leshen` (the catalog's), memory slug `ancient-leshen`.
- Ability (HEART OF THE FOREST): "Add +3 to the value of the Leshen's attacks if it already attacked this turn. Your Wolves have a move value of 3."
- Deck: 30 cards, `CardID = 17600 + idx` (sheet 176, the one Medusa's, Sun Wukong's and the Witcher decks share: only the deck image tells them apart). Order on the sheet: Flock of Birds 0-1, Primeval Slam 2-4, Nature Abounds 5-7, Command the Forest 8-9, Disturbing Howls 10-12, Planted Feet 13-15, Wily Fighting 16-18, Harrying Strike 19-21, Primeval Guardian 22-24, Strength of the Pack 25-27, Vanish into Murder 28-29. Bands read from the card backs: LESHEN (Flock of Birds, Primeval Slam, Primeval Guardian, Strength of the Pack, Vanish into Murder), WOLF (Disturbing Howls, Harrying Strike), ANY (the other four).
- Table: bag `16d9b6` (inner `755a85`), miniature `0ce772`, life dial `3014f8` (max 13), deck `6f6441` (31 cards: the 30 and the character card 342), the two Wolf tokens `0121c2` and `950fed` (both nicknamed "Wolf", no life dial: 1 life each, `wolf1` and `wolf2` in GUID order of the save's bag).

## The Wolves: how many and how they enter
- **Two**: the hero card prints "x2" next to START HEALTH, the save has two Wolf tokens, unmatched-memory lists two.
- **They start on the board.** The hero card does not say "do not start with any" (Sun Wukong's and Pandora's cards do; theirs start in the bag), so they are placed with the hero like any sidekick. A Wolf is a fighter like a Sea Dog.
- **"Summon a Wolf in the Leshen's zone"** (Primeval Slam, Strength of the Pack) is Blackbeard's "summon a Sea Dog" (Ivan 2026-11-22, BB2), written with the same DSL: a DEFEATED Wolf returns (`revive`, 1 health) on an empty space of the Leshen's zone; if none is defeated, the owner MAY reposition a Wolf of the board into that zone (`optional` + `place`). With no empty space in the zone, or with the Leshen away, nothing happens and the card's line says so (`narr.notice.wolf_no_space`). So the Wolves are never more than two: the summon is how a fallen one comes back.
- Cards of the WOLF band (Disturbing Howls, Harrying Strike) can only be played by a Wolf. With both Wolves down they are dead cards.

## HEART OF THE FOREST ("already attacked this turn")
Two halves, one definition (`sparring/heart.py`):
- DSL (`data/heroes/effects/the-ancient-leshen.json`): the ability counter `attacked` (0/1). The trigger `heart_of_the_forest` (event `after_attack`, `fighter: {side: own}`) sets it after each attack of ANY fighter of the owner (Ivan LS3, 2026-12-03); `heart_rests` (`end_of_turn`, owner) clears it. So "already" is exact: the attack being declared or resolved has not set it, and a second attack finds it up.
- Engine: the HeroDef passive `{"effect": "repeat_attack_bonus", "counter": "attacked", "n": 3}` adds the 3 to every attack of the hero himself (never of a Wolf, never a defense) while the counter is up: `Game.attack_bonus_parts` (the combat; the chat line reads "HEART OF THE FOREST (+3)") and `Game.attack_bonus` (the heuristic AI's estimate of his next attack). Every simulation of the search plays the same combat, so the second attack is priced at +3 by both AIs.
- The bonus is +3, never cumulative (the counter is 0 or 1). A Wolf's attack arms him too (Ivan LS3: "it" is any fighter of the owner); the +3 itself goes only to the Leshen's own attacks, so his attack does not give the Wolves a bonus. A defense never gets it. There is no card that makes a second attack by itself, so "an attack made by a card effect" does not arise.

## Cards (as implemented)
1. **Flock of Birds** (attack 5 / 1, LESHEN): AFTER, MAY place the Leshen on any space.
2. **Primeval Slam** (attack 4 / 3, LESHEN): AFTER, summon a Wolf in the Leshen's zone, then move each Wolf up to 3 spaces, each from the space THAT Wolf is on (the new one too; Ivan LS7).
3. **Nature Abounds** (attack 2 / 2, ANY): AFTER, draw 1 card per fighter of yours adjacent to the opposing fighter (the playing fighter counts when it is next to it; an opposing fighter the combat just defeated has no space, so 0).
4. **Command the Forest** (attack 4 / 2, ANY): AFTER, if you won the combat, the opponent discards 1 card of their choice.
5. **Disturbing Howls** (attack 1 / 1, WOLF): AFTER, move the opposing fighter up to 2 spaces (the owner chooses where) and gain 1 action.
6. **Planted Feet** (versatile 4 / 3, ANY): AFTER, if your fighter has not left its space this turn (`left_space_this_turn`: it stood on another space at ANY moment of the turn, even if it came back, Ivan LS6), draw 1 card.
7. **Wily Fighting** (versatile 3 / 1, ANY): AFTER, 1 damage to each opposing fighter adjacent to your fighter. It carries the tag `leshen`: it is word for word Sun Wukong's card and shares his CardID 17618, and two equal `Card` values in two decks would break the rule of `docs/card-identity.md`.
8. **Harrying Strike** (versatile 2 / 2, WOLF): DURING, +2 to this card's value per fighter of yours adjacent to the opposing fighter (the Wolf that plays it included).
9. **Primeval Guardian** (defense 5 / 2, LESHEN): DURING, the opponent discards the top card of their deck and its BOOST is added to THEIR card; AFTER, move each Wolf up to 3 spaces. The discard is She-Hulk's Lady Justice machinery (`leshen:mill` = `shehulk:mill`): the bot's deck is the engine's, the human's is on the table and the bot moves its real top card after one button.
10. **Strength of the Pack** (scheme, boost 1, LESHEN): summon a Wolf in the Leshen's zone. ONGOING: at the start of your turn the Leshen recovers 1 health; discard this card at the end of your turn if there are no Wolves in the Leshen's zone (`until` end_of_turn + `until_condition`, Philippa's shape). The ONGOING is on the card but missing from unmatched-memory (the card wins, `text` in the overlay).
11. **Vanish into Murder** (scheme, boost 3, LESHEN): 1 damage to each opposing fighter in the Leshen's zone, then he leaves the board. At the start of your next turn place him on any space, then draw 1 card.

## Vanish into Murder: off the board, not defeated
He is taken off the board with the state Elektra's first life uses (`Fighter.off_board`: not alive, no space, no `fighter_defeated`, no winner; `sparring/off_board.py`), through the plugin `leshen:vanish` (it sets the counter `vanished`). Unlike Elektra he keeps his health: the trigger `reappear` (start of his owner's turn, condition `vanished` 1) runs `leshen:return` (releases him), `revive` (any empty space, owner chooses, health = the one he left with) and `draw 1`. While he is away: nothing can target him, his LESHEN cards cannot be played (no fighter of that name stands), the Wolves play ANY and WOLF cards as usual, Strength of the Pack lapses at the end of his owner's turn (no Wolf is in a zone he does not have), and the search values him as a hero a turn behind, not a dead one (`search.adapter._hero_life`).

## Table (what the bot does, what the chat asks, what the bot reads back)
- **Pieces** come out of the bag like any hero's; the Wolves start on the table. Nothing is special on the board: no new token, dial or zone.
- **Human as the Leshen**: the second attack's +3 is in the chat line; a Wolf a card summons is asked for like any hand move (`await_destination`): the chat says "put Wolf 2 on the board in the Leshen's zone and press Done", the bot WAITS for Done, reads the table and checks the space, and only then asks for the move of each Wolf in turn ("move Wolf 1 up to 3 spaces", Done; "move Wolf 2 ...", Done), each measured from the space that Wolf is on (the summoned one from where the human put it). A Wolf moved too far is refused ("el maximo es 3") and the panel keeps waiting; a Wolf already moved for the same card stays where it was put while the next one is asked (`Session.answered_moves`). Vanish into Murder: the chat says the Leshen leaves the board (not defeated), the bot sets his miniature aside and the game goes on. At the start of his next turn the trigger `reappear` is run by the engine (`table.ENGINE_RUN_TRIGGERS`): the chat says "REAPPEAR: leshen vuelve al tablero ...; robas 1; en la mesa: pon a Ancient Leshen en el tablero (cualquier casilla) con N PV" and End action reads where the human put him. Strength of the Pack's heal (`pack_heals`) is run by the engine too (the dial is written by the bot).
- **Bot as the Leshen**: a Wolf it summons is taken out of the bag / moved and placed by the bot ("Wolf 2 vuelve al juego: la he colocado yo"); Vanish sets its own miniature aside (the bot's dead spot, said as "sale del tablero (no esta derrotada)") and the next turn it puts him back.
- **Human as the opponent**: Primeval Guardian asks one button, then the bot moves the real top card of the human's deck to their pile and reads it; Command the Forest asks which card to discard (the human's choice, the bot never reads the hand).
- Not seen on a real table yet: `docs/live-checklist.md`.

## AI (`sparring/ai_leshen.py`)
- **The second attack is priced by the engine's own rules**, not by a number: the passive is in `Game.attack_bonus` (the heuristic's estimate of his next attack) and in the combat every simulation of the search plays. `tests/test_leshen_ai.py`: with 7 health left and no card in the rival's hand, a Primeval Slam (4) kills only with the +3, and both AIs play it once he has attacked and do not before.
- **Vanish into Murder is played only as the LAST action of the turn** (`ai_leshen.holds_back`, read by `ai_medusa.scheme_fighter`, which the search and the heuristic use to know who plays a scheme): neither AI plans a maneuver for a hero without a space (the search's maneuver phases and the heuristic's two-action lookahead assume he stands on one; the first version of this hero crashed both). It is the useful place for the card anyway (he is away for the opponent's whole turn); what it gives up is Vanish then a Wolves maneuver in the same turn.
- Guard policy (`sparring/guard.py`): the Wolves are ordinary sidekicks for it.
- Strength (information only): `tools/measure_*` has no Leshen mode; the ISMCTS bot (40 iterations) won 5 of 6 games against Medusa and Hellboy in `sim.play`, using HEART on about a third of its attacks (6 of 19) and Vanish twice in 6 games.

## Discrepancies with unmatched-memory
- Strength of the Pack lacks its ONGOING (read from the card).
- Restrictions: unmatched-memory has none; the card backs say LESHEN / WOLF / ANY (above). Disturbing Howls and Harrying Strike are Wolf-only.
- Planted Feet and Wily Fighting are versatile on the card (sword-and-shield icon), as in unmatched-memory; titles are spelled as printed ("Wily Fighting" in memory too).
- Everything else (values, boosts, copies, 30 cards, 13 health, move 1, Wolf x2 / 1 health / move 3) agrees with the images.

## Tests
`tests/test_leshen_effects.py` (bot side: the hero, the deck, HEART in every position, the Wolves and the summon, Strength of the Pack's ONGOING, Vanish and the return, every card), `tests/test_leshen_human.py` (the table: both seats), `tests/test_leshen_ai.py` (the second attack priced by both AIs, the Vanish policy, whole games with the search), `tests/test_leshen_matrix.py` (full games against every other hero in both seats, FakeTTS and simulator), `tests/test_hero_the_ancient_leshen_data.py` (data, deck identity, table data).

## Settled (Ivan 2026-12-03, RULINGS-batch5 LS1-LS7)
1. **The Wolves start on the board** (LS1).
2. **"Summon a Wolf"** follows BB2: a defeated Wolf returns; with none defeated the owner may reposition one into the zone (LS2).
3. **HEART OF THE FOREST** counts an attack of ANY fighter of the owner: a Wolf's attack arms the Leshen's +3 (LS3, a change: the first version counted only the Leshen's own). Both AIs price it: the search plays the real combat, the heuristic arms the counter in its expected state after an attack (`ai_leshen.arms`), and `tests/test_leshen_ai.py` has a turn that kills only if the Wolf strikes first.
4. **Harrying Strike and Nature Abounds count the playing fighter** (LS4).
5. **Vanish into Murder**: any EMPTY space, health kept, untargetable while away, his LESHEN cards unplayable; the bot plays it only as the last action of its turn (an AI limitation, not a rule) (LS5).
6. **Planted Feet**: a fighter that left its space at ANY moment of the turn has left it, even if it came back (LS6, a change: it used to be "ended where it started"). `fx.left_space` is filled by `Game.departed` (walks, placements, swaps, a move read from the table) and emptied at every turn start; the table's reads count because the session's move of a piece goes through the same call.
7. **Primeval Slam and Primeval Guardian**: after the summon each Wolf moves up to 3 spaces from the space THAT Wolf is on; for the human the bot waits for Done before it reads the table (LS7, a change: the old limit measured from the spot the chat named is gone).

## Pending Ivan
1. **The dial of the Leshen while he is away** shows his health (he is not defeated); see `docs/live-checklist.md`.
