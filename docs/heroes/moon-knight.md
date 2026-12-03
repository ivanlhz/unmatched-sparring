# Moon Knight (Marvel: Moon Knight, Khonshu, Mr. Knight)

Playable by the bot and by the human, either side, against every other hero. Data read from the real card images (sheet 550 of the tournament savegame) on 2026-12-03. Verified on FakeTTS and in the simulator only: nothing of Moon Knight has been seen on a real table (see `docs/live-checklist.md`).

## Summary
- Melee hero, 16 life, move 3, no sidekick. Hero fid `moonknight`, project slug `moon-knight`. Deck: 30 cards, `CardID = 55000 + idx` (sheet 550), every card restriction band "any". Sheet 550 is not shared with any other hero.
- Ability **three identities**, in this order: Moon Knight, Khonshu, Mr. Knight, repeating. At the end of his turn he changes to the next one.
  - **Moon Knight**: at the start of your turn, move up to 2 spaces.
  - **Khonshu**: +2 to the value of his attack cards; he takes no damage from effects other than combat damage.
  - **Mr. Knight**: +1 to all his defense values.
- Table: one miniature with three GUIDs (one per state of the same Custom_Assetbundle: `9b9a07` Moon Knight, `d8b363` Khonshu, `ad857b` Mr. Knight), dial `5b9ad1` (max 16). No token, no counter dial.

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

## Table story (the identity is the state of the miniature)
- **Bot's Moon Knight**: at the end of its turn the bot turns its own miniature to the next state (`setState`, the same `form` translator Hellboy uses, generalised: state number = position in the cycle + 1), says so and pings it. The miniature is found under its new GUID afterwards.
- **Human's Moon Knight**: the chat says "Moon Knight pasa a ser Khonshu: gira tu miniatura a esa identidad (pulsa 2 sobre ella)" (the key is the state number). At the start of their next turn the bot reads which GUID is on the table (`session_moonknight.check_miniature`) and, if it is not the engine's identity, turns the miniature itself and says "Tu miniatura mostraba X pero eres Y: la he girado". The engine is always the truth.
- **I'm Not Real**: asks Yes / No for the human; for the bot `ai_moonknight.change_pays` prices the change in hit points (what each identity is worth for the rest of this turn and for the rival's turn and the next one).
- **That's The Part I Like** against the human's real deck: the bot reads the real top 3, chooses, puts the discarded card on top (blind reorder) and then lays the top card on the human's discard pile face up (`session_jill._reorder_human_deck`, `discarded` key of the `deck_order` intent). The order of the other two is the bot's secret.

## The AI
The search plays the cycle through simulated end/begin of turn. `search.adapter._blows_on` adds the victim's defense bonus passive (Mr. Knight's +1 lowers the threat on him) and `guard.free_steps` adds the start-of-turn move to the reach (as Moon Knight only). Games with the search and the heuristic AI run to the end with 0 fallbacks (`tests/test_moon_knight_ai.py`, `tests/test_moon_knight_matrix.py`).

## Pending Ivan
1. **First identity**: he starts as Moon Knight (state 1 of the miniature and of the ID card). No source states it explicitly.
2. **Khonshu's immunity** blocks effect damage only, not map hazard damage. "Good Enough For Us" self-damage is effect damage, so Khonshu takes none of it.
3. **I'm Not Real** changes the identity mid-turn and the end of the turn changes it again, so that turn skips a step of the cycle (read literally).
4. **Khonshu's +2** applies to every attack card played as an attack, versatile cards included, not to a boost.
5. **Mr. Knight's +1** applies to defense cards and versatile cards played as defense, not to a BOOST.
6. **"Started your turn in a different space"** (Madness Will Keep You Alive) counts the free move at the start of his turn.
7. The ID character card is not turned by the bot, only the miniature.
8. At the end of the bot's turn the chat shows "Tu turno ..." before the bot's identity line (cosmetic).
9. Not verified live: the human's end-of-turn key press, the read-back, and the blind discard + reorder of That's The Part I Like.
