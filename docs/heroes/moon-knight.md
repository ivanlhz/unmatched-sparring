# Moon Knight (Marvel: Moon Knight, Khonshu, Mr. Knight)

Playable by the bot and by the human, either side, against every other hero. Data read from the real card images (sheet 550 of the tournament savegame) on 2026-12-03. Verified on FakeTTS and in the simulator only: nothing of Moon Knight has been seen on a real table (see `docs/live-checklist.md`).

## Summary
- Melee hero, 16 life, move 3, no sidekick. Hero fid `moonknight`, project slug `moon-knight`. Deck: 30 cards, `CardID = 55000 + idx` (sheet 550), every card restriction band "any". Sheet 550 is not shared with any other hero.
- Ability **three identities**, in this order: Moon Knight, Khonshu, Mr. Knight, repeating. At the end of his turn he changes to the next one.
  - **Moon Knight**: at the start of your turn, move up to 2 spaces.
  - **Khonshu**: +2 to the value of his attack cards; he takes no damage from effects other than combat damage.
  - **Mr. Knight**: +1 to all his defense values.
- Table: the ID card with three states (`d85f35`, `0923ca`, `a8fbae`) and one miniature with three GUIDs (one per state of the same Custom_Assetbundle: `9b9a07` Moon Knight, `d8b363` Khonshu, `ad857b` Mr. Knight), dial `5b9ad1` (max 16). No token, no counter dial.

## Cards (as implemented)

| Title | Type | Value | Boost | Copies | Effect |
|---|---|---|---|---|---|
| I'm Not Real | attack | 4 | 2 | 3 | AFTER: you may change to your next identity (the end of the turn changes it once more) |
| That's Why I Always Win | attack | 3 | 2 | 3 | DURING: you may BOOST this attack (`may_boost`) |
| That's The Part I Like | versatile | 3 | 2 | 2 | AFTER, if you won: look at the top 3 of the opponent's deck, discard one, put the other 2 back in any order |
| Let Your Insanity Guide You | versatile | 1 | 2 | 2 | AFTER: discard the top card of your deck, draw cards equal to its BOOST (the Take A Knee mechanism of Daredevil) |
| A Totally Sane Thing To Do | versatile | 2 | 1 | 3 | AFTER: you may deal 2 damage to both fighters in the combat |
| Feint | versatile | 2 | 1 | 3 | IMMEDIATELY: cancel all effects on the opponent's card |
| Fist of Khonshu | versatile | 3 | 2 | 2 | AFTER, if you won: move the opposing fighter up to 4 spaces |
| Good Enough For Us | versatile | 4 | 1 | 2 | AFTER: you may draw 2 cards; if you do, take 2 damage |
| Past and Present Intermingle | versatile | 2 | 2 | 3 | DURING: add the BOOST of the top card of your discard pile to this card's value |
| We're All In This Together | defense | 3 | 2 | 3 | AFTER, if you won: draw 1 card |
| Madness Will Keep You Alive | scheme | - | 3 | 2 | recover 2; if you started your turn in a different space, gain 1 action |
| Travelers of The Night | scheme | - | 3 | 2 | move your fighter up to 4 spaces through opposing fighters; gain 1 action |

## How the identity is built
- **Engine state**: the ability counter `identity` (0, 1, 2) in `game.fx.counters[player]`; `FormDef.cycle` names the three identities and `Game.form(player)` is `cycle[counter % 3]`. Because it is a plain counter it is cloned, saved and part of the search's cache keys: the search sees the cycle with no extra plumbing.
- **The change**: a DSL trigger `next_identity` (end of the owner's turn) runs the plugin `moonknight:next_identity` (`sparring/effects/plugins_moonknight.py`); I'm Not Real's optional AFTER runs the same plugin. It always runs at the end of his own turn, even after I'm Not Real.
- **Passives** are read by the engine from the overlay: `attack_bonus` (Khonshu +2, already used by Hellboy's ANUNG), the new `defense_bonus` (`HeroDef.defense_bonuses`, added in `Game.defense_bonus_parts`), the new `effect_damage_immunity` (`HeroDef.effect_immune`, checked in `Game.damage` for source "effect" only, so combat, exhaustion and hazard damage still land) and the new `start_move` (Moon Knight's 2 spaces: the DSL trigger `moon_knight_move` does the move, `HeroDef.start_steps` is what `guard.free_steps` reads for the AI's reach). The `rule` list of the effects schema did not need new entries.
- **Plugins**: `moonknight:next_identity`, `moonknight:past_and_present`, `moonknight:insanity`, `moonknight:part_i_like` (Jill's `top_cards`/`show`).

## Table story (the identity is the state of the ID card, Ivan MK7)
- The identity is the state of his **ID card**: one card with three states ("ID - Moon Knight" `d85f35` = state 1, "ID - Khonshu" `0923ca` = 2, "ID - Mr. Knight" `a8fbae` = 3; `identity_card` of `data/tts/moon-knight.json`). Changing identity is advancing the state 1 -> 2 -> 3 -> 1 (the top card goes under the others). The card is NOT split into a deck and has no zone of its own. The miniature has the same three states (`9b9a07`, `d8b363`, `ad857b`) and is kept in step as a cosmetic extra (it costs one `setState`).
- Nothing is rotated or flipped: the bot only ever calls `setState` on the card and on the miniature.
- **Bot's Moon Knight**: at the end of its turn (and with I'm Not Real) the bot changes the state of its own ID card (`session_moonknight.set_card_state`, found by the GUID that answers, which changes with the state) and of its miniature (the generalised `form` translator), pings the miniature and says so ("cambio el estado de su carta ID y de su miniatura"). If the card is not on the table the chat says so and the miniature is still changed.
- **Human's Moon Knight (Ivan 2026-12-03, MK8)**: the change on the table is AUTOMATIC, like the bot's. At the end of their turn, and with I'm Not Real after they say Yes, the `identity` translator (`session_moonknight.set_identity_state`) changes the state of their ID card and of their miniature and the chat only informs: "Moon Knight pasa a ser Khonshu: he cambiado el estado de tu carta ID y de tu miniatura". What is not on the table is reported ("Tu carta ID no está en Khonshu: cámbiale el estado tú (pulsa 2 sobre ella)"); with neither on the table the human is asked to change both by hand. As a safety net, at the start of their next turn `session_moonknight.check_miniature` reads the state of the ID card (the source of truth) and, if it is not the engine's identity (the human changed it by hand), says "Tu carta ID estaba en X pero eres Y: he cambiado su estado" and changes it back. The miniature is read the same way; if the card is not on the table, the miniature alone is read.
- **I'm Not Real**: asks Yes / No for the human; for the bot `ai_moonknight.change_pays` prices the change in hit points (what each identity is worth for the rest of this turn and for the rival's turn and the next one).
- **That's The Part I Like** against the human's real deck: the bot reads the real top 3, chooses, puts the discarded card on top (blind reorder) and then lays the top card on the human's discard pile face up (`session_jill._reorder_human_deck`, `discarded` key of the `deck_order` intent). The order of the other two is the bot's secret.

## The AI
The search plays the cycle through simulated end/begin of turn. `search.adapter._blows_on` adds the victim's defense bonus passive (Mr. Knight's +1 lowers the threat on him) and `guard.free_steps` adds the start-of-turn move to the reach (as Moon Knight only). Games with the search and the heuristic AI run to the end with 0 fallbacks (`tests/test_moon_knight_ai.py`, `tests/test_moon_knight_matrix.py`).

## Settled (Ivan 2026-12-03, RULINGS-batch5 MK0-MK8)
- The cycle is as printed: change at the END of his turn, Moon Knight -> Khonshu -> Mr. Knight. He starts as Moon Knight.
- Khonshu's immunity blocks effect damage only (map hazard damage lands); Good Enough For Us self-damage is effect damage, so Khonshu takes none.
- I'm Not Real changes mid-turn and the end of the turn changes again: that turn skips a step of the cycle.
- Khonshu's +2 applies to every card played as an attack, versatile cards included, not to BOOST. Mr. Knight's +1 applies to defense and versatile-as-defense values, not to BOOST.
- "Started your turn in a different space" (Madness Will Keep You Alive) counts the free start-of-turn move.
- MK7: the identity lives in the ID card's state stack (above).
- MK8: the bot changes the human's card and miniature state for them (no key press); it is `setState` only, nothing is rotated or flipped.

## Pending live calibration
1. The GUIDs of the ID card after Prepare / unpack: the three state GUIDs come from the save and from Ivan's live read (`d85f35` is the card on the table); if the card comes out of the hero deck under another GUID the read-back says nothing and falls back to the miniature, and the bot's chat says it could not change the card's state.
2. The bot's `setState` on a Card (instead of the miniature's Figurine) has not been run on a real table.
3. At the end of the bot's turn the chat shows "Tu turno ..." before the bot's identity line (cosmetic).
4. Not verified live: the human's key press on card and miniature, the read-back, and the blind discard + reorder of That's The Part I Like.
