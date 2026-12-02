# Changelog

## 0.11.0 · 2026-12-02

Changes since 0.10.0.

### New heroes
Seven heroes, playable by the bot and by the human:
- **Blackbeard**: doubloons read from and moved in the Treasury zone, ransoms named in doubloons (the bot picks the dearest lines first), the Sea Dog, his chest and coins at measured places on the table.
- **Pandora**: Pandora's Box beside her deck (the first Misery dealt by the bot for both seats, revealed Miseries in a pile), her AI cards (Hera's Curiosity boosts only to save her life, Zeus's Mischief waits for two Miseries, Forged by Hephaestus kites a rival that is ahead).
- **Loki**: the TRICKs lent to the rival's hand and tracked on both sides, Looking For Trouble at the table.
- **Elektra**: off the board without being defeated, the Resurrect with the flipped health dial, Snakeroot Clan swaps a Hand in for a blow that hurts her.
- **Sherlock Holmes** with Watson: Elementary, Deduce Strategy and Confirm Suspicion at the table.
- **Robin Hood** with his Outlaws: the move after the attack, Defenders of Sherwood, Ambush.
- **Little Red Riding Hood** with the Huntsman: the Basket as a slot next to her deck that reads the top of her discard pile, Stones in the Belly, Never Leave the Path. First seen on a real table with the bot as Little Red; the human side of the Basket is still to be seen live.

### Maps
- The start-up lays 18 maps at the position, rotation and scale saved for each (BPRD HQ, Pandemonium, Azuchi Castle, The Alamo, The White House, Technodrome, New York City, Thrilla in Manila, Streets of Novigrad, Naglfar, Venice, Santa's Workshop, Tsing Shan Monastery, McMinnville OR, Globe Theatre, Kaer Morhen, Fayrlund Forest, Hanging Gardens).

### Fixes
- **Decoy** (live 1/12): when the human defends with a card that places or moves a piece, the combat waits for End action and reads where the piece went before the damage.
- A miniature the bot sets down is stood upright; Prepare removes a hero bag that still holds an ignored object.
- The hand limit with Wildfire counts a burning card left on the pile as in the hand.
- A Maneuver that ends on the same squares without its boost is played unboosted.

### Tools
- The decision journal stores the position of each plan, for the review of reference games.

## 0.10.0 · 2026-11-21

Changes since 0.9.3.

### New heroes
The four heroes of Battle of Legends, Volume Two, playable by the bot and by the human:
- **Achilles** with Patroclus: VENGEANCE (+2 to his attacks once Patroclus falls, and a won combat draws), Test For Weakness as a double attack, Under Achilles' Helm swaps the two miniatures by itself, The Day of Your Doom priced by the bot.
- **Bloody Mary**: three actions when her turn starts with exactly 3 cards, Bloody Requiem as a double attack worth the rival's card, Stolen Memories names the card with the highest BOOST, Broken Glass, Out Of The Mirror and Speak Three Times (the bot holds it for the third action).
- **Sun Wukong** with up to three Clones: CLONES at the start of the turn (yes/no, the Clone placed by hand for the human), Ruyi Jingo Bang as a double attack, Sly Monkey, the Forms, Golden Chain Mail, Fiery Eyes That See and Taunting Laughter. Sly Monkey does nothing (and says so) when his zone has no empty space or he cannot leave his space.
- **Yennenga** with her Archers: the damage she takes is shared with the Archers, Rain of Arrows as a double attack, Surprise Volley, Shield Formation; the Archer tokens are flipped to their life on both sides (faces verified live).

### Double attack
- New engine support for cards with a second attack (`second_attack`): the second part is its own combat against the same defender, it can be defended with another card, and the AIs value and defend it.
- The attacker's double-attack card stays at its combat spot until both attacks are resolved, and its discard is said once.
- The chat says to press End action first and defend the second attack after.

### AI
- The search answers a known lethal reply, compares several pressure approaches (with and without a boost) and weighs the quality of the hand (Ivan).
- An undecided search tree gives way to the combat ledger when defending.

### Fixes
- The bot swaps the human's miniatures itself on every swap card; a failed table swap leaves the pieces for the human to place.
- Damage an immunity stopped is narrated (Planned Recklessness against Wily Fighting).
- The start-up panel gives life rows to pieces still in the bag (Wukong's Clones), and hides their buttons before the game.
- A piece the human puts back in a zone is told that zone's colours.
- Ciri's UNCONTAINABLE POWER covers only the cards Ciri plays.
- The combat winner follows who took the combat damage (Golden Chain Mail makes the defender win).

## 0.9.3 · 2026-11-20

Changes since 0.9.2.

### Fixes
- **Daredevil's Devil of Hell's Kitchen with a BLIND BOOST** (live 20/11): the card the blind boost laid on the discard pile is shuffled back into the deck with the rest, on the table too. Also when that card is drawn again in the same play, and it is never taken for a card from the human's hand.

## 0.9.2 · 2026-11-20

Changes since 0.9.1.

### Fixes
- **The human's Medusa may BOOST Second Shot** (live 20/11): her Second Shot never offered its DURING COMBAT boost, because her cards were treated as the bot's. The combat resolved at once and the bot's AFTER effect ran with no DURING first. Now it waits for the boost like any other Second Shot or Out Of Time.

### Tests
- **Combat timing order** (Ivan, 20/11): IMMEDIATELY first, then DURING COMBAT, then AFTER COMBAT; on equal timing the defender's effect goes first. A DURING free boost (and its BOOSTED WITH) is settled before any AFTER effect and before the damage. 24 cases: every pair of timings on the engine, cancels at IMMEDIATELY, real cards, and the table session with the human attacking and defending.

## 0.9.1 · 2026-11-20

Changes since 0.9.0.

### John Henry
- **"Paths" are the connections between spaces** (Ivan, 20/11): the Hammers' "at least 4 different paths this turn" counts the distinct edges John Henry crossed while moving, in either direction and with or without track tokens on them. Before, it counted the track spaces he entered.
- The table (and the bot's move) only shows where he began and ended, so the engine credits the walk within his steps that crosses the most paths. A space may be entered again, so going round a loop of track spaces (a triangle of tokens) counts even when he ends on the space he began on.
- The human's Maneuver is settled at End action: every space a read of the table saw him on is a waypoint of one walk, with all the steps of the Maneuver (a boost card in the pile counts even if it is read later).
- A John Henry who cannot move (Burning Barrier) uses no paths, and a hazard edge is only part of the credited walk once he has paid a hazard this turn.

### Fixes
- The attacker's AFTER effect waits for the human defender's move by hand (live 20/11, Right Hand Of Doom against Power Through): when the bot's next AFTER reads the board, End action reads the table first and the bot's effect runs on where the fighters really stand.

## 0.9.0 · 2026-11-19

Changes since 0.8.0.

### AI
- **Turn plans** (Hard difficulty, ISMCTS with the new evaluation): before acting, the search compares its own line with a pressure plan (the best blow now) and, with two actions left, hitting and then withdrawing. Each plan is played on 16 shared deals through the rival's reply (two turns, four when the bot trails with the shorter deck) and replaces the tree's action only when its gain is clear: above its own noise and above how much the tree preferred its action. The decision journal records the three scores, the gains and the plan chosen.
- With no blow left in the turn, the comparison spends the remaining action on the same unboosted withdrawal for every plan instead of a random move.
- Fixed: a plan could skip the scheme that draws the only defence card (Sinbad's Regroup), and a hit-and-withdraw plan overrode a scheme the tree clearly preferred (Ciri against Doctor Strange, turn 15 of the 18/11 game: Cloak of Levitation cancelled the attack).
- Regression position from the 18/11 Ciri vs Doctor Strange game.

## 0.8.0 · 2026-11-18

Changes since 0.7.2.

### New heroes (bot and human)
- **John Henry**: STEEL-DRIVING MAN track tokens on the board, free walks and paths, 12 cards. Power Through gives the free walk to John Henry only.
- **Rosie the Riveter**: the bot flips, re-orders and pings the four physical upgrade tokens. Merlin Engine is part of her move value and counts in the rival-reach estimate. D-Day and Rapid Development give an attack-only free action.
- **Wyatt Earp**: engine free attacks, SHOWDOWN, the exhaustion draw and a message when a bound action is refused.
- **George Washington** (Stars and Stripes): attack-only free action; Make A Stand compares against the space he started the turn on.
- **Philippa**: Spymaster ruse in both directions (against a human, the bot lays the 4 revealed cards in the row and the human puts 2 in the bot's pile), Blinding Dust, resume mid-ruse.
- **Raptors**: team hero that loses only when all three fall, pack bonus, swarm AI that values zone damage per fighter, Ambush through the shared random-discard flow; Coordinated Attack Pattern asks one question.
- **Chupacabra**: Ambush against a human: the bot names a position, the human lays that card on their pile and presses Done, and the bot reads it.
- Sheet 187 is marked as shared between the heroes that use it (data, docs, tests).

### AI
- Decision journal (F-AI-DECISION-LOG): every bot plan and defence writes a JSON line with its alternatives and a linked outcome.
- New tools: `review_decisions` (surprises and coin flips of a game) and `ai_duel` (bot A vs bot B on shared seeds with swapped seats, Wilson interval, sequential test).
- Regression positions from the live games of 15-16 November.
- Doctor Strange attacks more under ISMCTS (F-STRANGE-AGGRO): his own evaluation profile, caution 0.3.
- The Raptors bot keeps a reserve of cards instead of attacking with its last one.
- The Liz bot: Wildfire and Flame Lash discard the bottom card of the real deck.
- Desktop launcher: a Difficulty choice replaces the AI select (Easy = heuristic bot, Normal = ISMCTS with the 0.7 evaluation, Hard = ISMCTS with the new evaluation, the default).
- Hellboy plays at most one card on a pure movement turn.
- Echo's kill chance comes from the known cards and the unseen pool; the bot skips the attack above 25 %.
- **New ISMCTS evaluation by default** (F-AI-EVAL-RESOLUTION, with `--ai ismcts`): sides and cards measured in hit points, an exhaustion race that no longer rewards ending the game, the deck priced near its cards, threat per fighter, the face-down attack drawn from the dealt hand. `--ai-eval old` (and `eval=old` in `ai_duel`) keeps the evaluation of 0.7. Weights set under `ai_eval` in the config JSON now apply on top of the new evaluation.
- **The bot keeps its last defence card** (F-AI-DISCARD-DEFENSE): the hand-limit discard, the discards a card effect asks for and the discards inside the search give up an ordinary card instead of the only card able to defend; a defence card is the dearest maneuver boost when it is the last one. Unbridled rage spends it only for the blow that wins the game, and prices the damage the rival really takes (Luke Cage).
- Cards of a defeated sidekick are given up first only when no card left in the deck or hand can bring it back (Winged Frenzy, Deathless, Pact Of Mortality, Secure The Scene, Unyielding Hordes, Recruit To The Ring).
- The search is faster again on hands full of schemes: the verdict "this scheme only spends cards" is memoized (Baba Yaga: about a third more iterations on the first decision of a game, 308 to 409-416 in the measured position).
- Fixed: the search could model the same rival card twice in a hand and crash on the hand-limit discard (it fell back to the heuristic); No, Really, I'm a Doctor left the revealed card counted in Strange's hand instead of on top of his deck.
- Regression positions from the live games of 17 November (Sinbad keeps Regroup; Liz maneuvers in near ties, informational).
- The rival-reach estimate counts the extra space a VOYAGE card adds when Sinbad spends it as his maneuver boost (Voyage Home moves him 2).
- `ai_duel`: the two configurations of a duel no longer share the search's cached maneuver lists, which had mixed their results. Measured again with this fix (200 iterations, swapped seats), the new evaluation beats the 0.7 one: Ciri vs Sinbad 66 % (128 games), Sinbad vs Liz 75 % (40), Medusa vs Daredevil 81 % (32).

### Rules and flow
- The End action warns once about attack-only actions and gives them up only on a repeat press with no action in between.
- A discard no longer closes a pending move: the AFTER COMBAT walk stays open and a second End action asks for it (F-DISCARD-THEN-MOVE).
- A random discard says how many cards it was drawn from and shows the notice once; a hand of one card has its own wording (F-RANDOM-DISCARD-TEXT).
- Counter dials follow the discard pile for any hero. This generalizes Ciri's Source dial and fixes Sinbad's Voyage dial, which was never written.
- A vetoed discard binds nothing (Ambush under ISMCTS).

### Fixes
- Prepare no longer fails with "reset left the table dirty" when Sinbad is in play (the table snapshot reads the counter dials).
- The bot's scheme narration follows what the card says (shuffle), not where the engine's shuffle left the card.
- Raptors: Echo's dial continues the sidekick column; the audit takes up to 200 presence rows.
- The bot's ruse chat line no longer names the card; Bullseye's dial collision is allowed.
- Daredevil (human): a BLIND BOOST card goes from the top of the deck to the discard pile and is no longer asked for "from your hand"; the game could get stuck waiting for it after Devil of Hell's Kitchen shuffled it back. His ability ("2 or fewer cards in your hand") reads the real hand on the table; Man Without Fear still gives its own blind boost. A card the bot was waiting for that a later effect moved into the deck no longer blocks End action (the chat says so).

### Docs and tests
- Hero docs with the owner's rulings, DSL sections 40-43, card identity, live checklist, README and `features.json` updated.
- Matrix tests pair the new heroes against the rest of the roster.
- Stale tests fixed (decision journal in the fake session, heroes missing from unmatched-memory listed as pending); the search time tests check the budget is kept and hold iteration floors measured on 18 November.
