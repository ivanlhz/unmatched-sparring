# Nikola Tesla (Adventures: Tales to Amaze, no sidekick)

Playable by the bot and by the human, either side, against every other hero. Data read from the real card images (sheet 176 of the tournament savegame, character card 347 on sheet 3) on 2026-12-03. No ruling of Ivan exists for this hero yet: everything below that is not printed on a card is the most literal reading, and the doubtful ones are listed under "Pending Ivan".

Sources used: the card images of the save (the face image of the deck object `14d3c9`, read card by card), the hero text of unmatched-memory (`nikola-tesla.json`) and the two tokens of the bag. The Restoration Games FAQ page (restorationgames.com/pages/unmatched-faq) was fetched and has no entry about Tesla or the coils; no rulebook of the box was reachable from the farm, so no official source decides the Pending questions.

## Summary
- Ranged hero, 14 life, move 2, **no sidekick** (the empty sidekick entry of unmatched-memory is ignored). Hero fid `tesla`, slug `nikola-tesla`.
- Ability, ELECTRICAL OVERFLOW: "Start the game with 1 coil charged. At the end of your turn, charge 1 coil. At the start of your turn, if both coils are charged, deal 1 damage to each opposing fighter adjacent to Tesla and move them up to 1 space."
- Deck: 30 cards, `CardID = 17600 + idx` (the save's deck holds 31 cards: the 30 plus the character card 347). Every card carries the TESLA band, so every card is restricted to `Nikola Tesla`.
- Table: infinite bag `3ac954` (inner `a0844d`), deck `14d3c9`, miniature `22a14b`, life dial `1fc8df` (max 14), two coil tokens `7b524a` and `9925c7`.

## Card identity: the shared CardID range
His deck is sheet 176 like Medusa's and every other hero's: CardIDs 17600-17629, a different image (`data/tts/nikola-tesla.json`, `deck.identity`). Everything in docs/card-identity.md applies; the proof is `tests/test_hero_nikola_tesla_data.py`. His life dial GUID `1fc8df` is also Robin Hood's and Yennenga's (the save reuses a Custom_Model named after its hero): told apart by name (docs/card-identity.md, Piece identity).

## The coils (engine)
- The two coils are **one ability counter `coils`** (0 to 2, `start` 1) of the effects file. Which physical coil is charged never matters, only how many. The start value is read by `effects.select.counter_value` (the raw `fx.counter_value` defaults to 0 for a counter nobody has written yet).
- "You may discharge coils: 1 Coil: ... 2 Coils: ..." is one `choose_effect` with `tag: "discharge"` per card: option 0 "Do not discharge", option 1 and option 2 with `condition: counter >= 1 / >= 2` and a `counter` op of -1 / -2 first. A tier the coils cannot pay is not offered; with nothing but "Do not discharge" open nothing is asked.
- "Instead" (Death Ray, Lightning Storm, Intense Experimentation) replaces the 1-coil effect by the 2-coil one. "Also" (7 Hertz, Repulsion Blast, X-Ray Radiation, Polyphase Coils) is read as cumulative: 2 coils do the 1-coil effect AND the extra one (settled, Ivan 2026-12-03).
- Two plugins (`sparring/effects/plugins_tesla.py`): `tesla:reveal_top` (X-Ray Radiation's reveal, Jill Trent's `top_cards` / `show`) and `tesla:mill` (the discard of that card: She-Hulk's `shehulk:mill` under Tesla's fid, which the validator wants).
- Engine additions outside the data: `plugins_tesla` imported in `effects/ops_core.py`; `electrical_overflow` in `table.ENGINE_RUN_TRIGGERS` (see Table); the tag `discharge` in the panel prompt (`session_choices.py`).

## Cards (as implemented)

| Title | Type | Value | Boost | Copies | Effect |
|---|---|---|---|---|---|
| The Alternating Current | attack | 5 | 3 | 2 | AFTER: choose one: charge both coils / discharge both (needs both charged) to recover 2 |
| Death Ray | attack | 3 | 4 | 3 | DURING: 1 coil: value 5; 2 coils: instead value 7 |
| 7 Hertz | attack | 4 | 3 | 3 | AFTER: 1 coil: gain 1 action; 2 coils: also draw 1 card |
| Repulsion Blast | versatile | 2 | 2 | 3 | AFTER: move the opposing fighter up to 2; 1 coil: also move Tesla up to 2; 2 coils: also the opponent discards 1 random card |
| X-Ray Radiation | versatile | 4 | 1 | 3 | DURING: reveal the top card of the opponent's deck; 1 coil: discard it; 2 coils: also add its BOOST to this card's value |
| Polyphase Coils | versatile | 3 | 1 | 3 | IMMEDIATELY: 1 coil: cancel all effects on the opponent's card; 2 coils: also ignore that card's value |
| Lightning Storm | versatile | 3 | 1 | 3 | AFTER: 1 coil: 1 damage to each opposing fighter in your zone; 2 coils: instead 2 damage |
| Kinetic Induction | versatile | 2 | 1 | 3 | AFTER: charge one coil; if you won the combat, charge both |
| Intense Experimentation | defense | 3 | 2 | 3 | AFTER: draw 1; 1 coil: instead draw 2; 2 coils: instead draw 3 and Tesla recovers 1 |
| Fully Charged | scheme | - | 1 | 2 | Charge both coils. Gain 1 action |
| Remote Control | scheme | - | 3 | 2 | Move all opposing fighters up to 2 spaces. Gain 1 action |

## Discrepancies with unmatched-memory
None in titles, copies, types, values, BOOSTs or texts of the 11 titles (30 cards). Memory writes "boost value" where the card says "BOOST value" (X-Ray Radiation): the card wins. The empty sidekick entry is skipped by `import_hero`.

## Rule decisions (the most literal reading, confirmed by Ivan 2026-12-03)
1. **The start-of-turn discharge does not empty the coils.** The text says "deal 1 damage ... and move them", nothing about discharging. With both coils charged it therefore fires every turn until a card spends one.
2. **Adjacent to Tesla** is the printed adjacency of the board (a space next to his), not the zone. **Move them up to 1 space**: Tesla's owner chooses each destination (the bot by its evaluation, the human on the panel), a fighter may stay, a fighter the damage defeated does not move. The fighters are done in the order the owner says (`for_each`).
3. **Charge** never exceeds 2; charging full coils does nothing. **The Alternating Current**'s second line needs both coils charged ("discharge both coils"): with fewer the only open line is "charge both", and nothing is asked.
4. **Kinetic Induction**: "if you won the combat" is the engine's `combat_result won` (who took the combat damage), not a tie or a draw.
5. **Repulsion Blast** moves the opposing fighter first (mandatory "up to 2": it may stay), then the tiers. "Tesla" is the hero fighter. **Lightning Storm** "in your zone" is every zone of Tesla's space.
6. **X-Ray Radiation** always reveals (the bot reads the human's top card from the table at that moment; the human sees the bot's top card in the chat). The reveal shows the top card, the 1-coil discard removes exactly that card.
7. **Polyphase Coils** cancels with the engine's `cancel_effects` (respects an uncancelable card) and ignores the value with `set_value ignore` (Ivan's engine convention).
8. **Remote Control** moves every opposing fighter, sidekicks included, up to 2; the owner chooses each destination.

## Table (what the bot does, what the chat asks, what the bot reads back)
- **The coil tokens** are two-faced Custom_Tokens (one face is the dark coil, the other the coil full of lightning with the bolt icon, the glued child 370270, the same construction as Rosie's upgrade tokens): `token_faces` of `data/tts/nikola-tesla.json` says charged (lightning face up) = Z rotation 0, discharged (dark coil up) = 180. Settled live (Ivan 2026-12-03, NT3): 7b524a (coil1) at Z 0 was charged, 9925c7 (coil2) at Z 180 was discharged. The first n coils are the charged ones, so at the start of a game coil1 is the charged one.
- **The engine is the authority** (`sparring/session_tesla.py`, called where Rosie's row is): at the start of a game, a resume and after every step, when the count of either seat changes the bot says it in the chat ("Nikola Tesla: 1 de 2 bobinas cargadas", "carga una bobina", "descarga") and turns the tokens that are not on the right face yet (`lua.set_token_face`), for the bot's Tesla AND the human's. Nothing about a coil is hidden and every discharge of the human is an answer on the panel, so the table follows the engine like the life dials do.
- **Not read back**: a coil token the human turns by hand is ignored (the next change writes the whole pair again). The count in the chat is the right one. A missing token is said once ("No encuentro todas las fichas de bobina...") and the game goes on.
- **The human's discharges** are buttons on the panel (prompt "Descargar bobinas?"), one per tier the coils can pay ("Do not discharge", "Discharge 1 coil: ...", "Discharge 2 coils: ..."). With no coil charged nothing is asked.
- **ELECTRICAL OVERFLOW for the human's Tesla** is run by the engine (`electrical_overflow` in `table.ENGINE_RUN_TRIGGERS`: it hurts the bot's fighters and asks nothing hidden): the bot's fighters take the damage on their dials and the panel tells the human which of the bot's miniatures to move up to 1 space (they press Done or "do not move"). For the bot's Tesla the engine does it all and the bot moves its own pieces.
- **X-Ray Radiation and Repulsion Blast against a human hand or deck** use machinery that already existed: the human's top card is read through `Game.deck_reader` (Jill Trent), a discard of the human's top card is a one-button question and the bot moves the real card (She-Hulk's Lady Justice), a random discard from the human's hand is the human laying the card at the position the bot names (Robin Hood's Ambush).
- **Visual caveat**: a token with the lightning side up and the dark side up differ clearly, but a token flipped by hand is not checked. The Z rotations were read live by Ivan (2026-12-03, NT3).

## AI (`sparring/ai_tesla.py`)
The engine does not price a coil and the effect simulation of `EffectAI._effect` cannot run a DURING outside a combat, so left alone the bot would never discharge. `ai_tesla.pick_discharge` prices every tier by the card's own text (gain, in the evaluation's units) minus `COIL` (0.5, a card is 0.4) per coil spent, and picks the best (the cheapest on a tie): Death Ray pays every coil it can (+1 point is worth 0.5), Lightning Storm pays per rival in his zone, a card drawn for a coil is not worth the coil but two cards and a heal are, The Alternating Current heals when hurt and charges otherwise, Polyphase Coils ignores a big value for two coils. The same pick answers the live request (`EffectAI._effect`) and the search's rollouts (`SyntheticChooser._effect`), so the tree and the table agree. `attack_value` (Death Ray at the tier his coils pay for, X-Ray Radiation's expected BOOST) and `after_value` (the AFTERs, Kinetic Induction's charge) are read by `MedusaAI.card_value`, `attack_outcome` and `eval_defense`. Measured (heuristic Tesla vs Hellboy, 6 seeds): 6 wins, discharging Death Ray, Lightning Storm and X-Ray Radiation in most plays and drawing for a coil only when hurt; with `make_bot_ai({"ai": "ismcts"})` (30 iterations) 4 wins of 6 and every request answered.

## Tests
`tests/test_hero_nikola_tesla_data.py` (data, card identity, detection), `tests/test_nikola_tesla_effects.py` (ability and every card tier by tier on the engine), `tests/test_nikola_tesla_ai.py` (the pick, the values, whole games with both AIs), `tests/test_nikola_tesla_human.py` (panel, tokens, chat, both seats), `tests/test_nikola_tesla_matrix.py` (full session games against every other hero in both seats). The matrices of the other heroes meet Tesla too: the shared fake table answers `set_token_face` and `tests/test_tmnt_matrix.py` lays the cards of a mill (`lay_the_milled_cards`).

## Settled (Ivan 2026-12-03, RULINGS-batch5.md NT1-NT4)
1. NT1: ELECTRICAL OVERFLOW's start-of-turn effect does not discharge the coils.
2. NT2: "Also" at 2 coils is cumulative (7 Hertz, Repulsion Blast, X-Ray Radiation, Polyphase Coils): the 2-coil tier includes the 1-coil effect.
3. NT3: the coil faces, read live: lightning face up (Z rotation 0) is charged, the dark coil (Z rotation 180) is discharged, and the first coil (7b524a) is charged first.
4. NT4: a player may discharge only one coil when two are charged for a "1 Coil" tier (the tiers are alternatives).
5. The minor readings stand: "adjacent to Tesla" is board adjacency, and The Alternating Current's discharge needs both coils charged.

## Pending Ivan
Only live calibration remains: the coil token writes at the first look of a real game (docs/live-checklist.md, Nikola Tesla).
