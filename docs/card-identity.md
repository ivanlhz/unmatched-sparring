# Card identity: the shared CardID range

In the tournament savegame Medusa, the four TMNT turtles (Leonardo, Donatello, Michelangelo, Raphael), Doctor Strange, Bigfoot, Daredevil, Luke Cage, Bullseye, Tomoe Gozen and Eredin
are all DeckID 176, so all twelve decks have CardIDs 17600-17629 (Daredevil's has 22 cards: 17600-17621). Only the deck image (FaceURL, BackURL of the CustomDeck,
`deck.identity` in `data/tts/<slug>.json`) tells them apart. Any pairing of the twenty heroes works at the table, in both seats,
including Medusa against a turtle and a turtle against a turtle (`tests/test_tmnt_matrix.py`), and Doctor Strange against each of
them (`tests/test_doctor_strange_matrix.py`; only the
30 deck cards overlap, his character card is 337). The rule is one sentence:

> **A CardID means a card only together with its owner (the player's seat) or with the deck image. Never look a card up by a bare CardID.**

## In the engine and the session

- A `Card` is a frozen value (id, title, fighter, type, numbers, text, tags). No two cards of different decks are equal
  (the fighter name differs), so comparing by value (`==`, `in`) is safe; comparing `card_id` alone is not.
- `Game.card_of(card_id, owner)` is the lookup: the owner's deck first, the rival's as a fallback for a card that changed hands.
  `Game.cards_by_id(owner)` is the same as a dict, for a request about `owner`'s cards. `effects.select.find_card(game, id, owner)`
  delegates to it. `PlayerState.full_set` stays the per-player list; build `{card_id: card}` from one player's `full_set`, never
  from `for p in game.players for c in p.full_set`.
- An effect request carries its owner: `ChoiceRequest.card_owner` (set by `EffectRun.ask` from `ctx.owner`; saved with the request).
  The card options of a request belong to `extra["of"]` (set by `select_cards`). Panels, prompts and the bot's choosers use
  these two, never a scan of both decks (`session_choices.request_card`, `card_titles(game, ids, owner)`,
  `EffectAI._locate`, `ControllerChooser._cards`).
- `combat.is_medusa_card(card)` is "the card is one of Medusa's" by value against her deck, not by range or title.
  `modifiers.side_of` also compares by value.
- Saves store CardIDs per player (`players[i].deck/hand/discard/tucked/removed`) and resolve them against that player's
  `full_set` on load; combat flows also save `boost_owner`. Nothing in a save is a bare CardID without a place.

## At the table (Lua and the session)

- Every table read comes from a place that belongs to a side: a seat's hand, a side's discard zone, a side's combat spot,
  ongoing spot, deck spot, tuck / removed spot. The session resolves the ids it gets against the deck of that side
  (`st = game.players[side]`, `by_id = {c.card_id: c for c in st.full_set}`).
- Every Lua builder that searches or moves cards takes the side's `id_range` AND its `identity` (`lua._ours_lua`): a card is
  "ours" only if its CardID is in the range and the image of its deck is one of the identities. `Session._identity(side)`
  gives the pairs for `"bot"` or `"human"`; always pass the side that matches the range (`bot_card_ids` with
  `_identity()`, `human_card_ids` with `_identity("human")`). A builder with a range and no identity is a defect.
- `hero_table.table_defaults` accepts equal CardID ranges when the two decks have different images and refuses them when the
  images overlap too. Hero detection (`hero_detect`, `lua.table_heroes`) uses range plus image.

## What a new hero in sheet 176 must follow (Daredevil was the last one)

1. `data/tts/<slug>.json` with its own `deck.identity` (the images of its deck object), not Medusa's or another turtle's.
2. Never `card.card_id in range(...)`, `card_id == X` or a dict keyed by CardID built from both players. Use `game.card_of`,
   `game.cards_by_id(owner)` or `players[side].full_set`.
3. A new Lua builder takes `id_range` and `identity` together and filters with `_ours_lua`.
4. A new ChoiceRequest is created through `EffectRun.ask` (it adds `card_owner`); one created by hand passes the owner.
5. Add the slug to the matrix (`HEROES` in `tests/test_tmnt_matrix.py`); the matrix is the proof.

Daredevil (`tests/test_hero_daredevil_data.py`, `tests/test_daredevil_matrix.py`) also shares the sheet but has 22 playing cards: his CardIDs are 17600-17621 (`HeroDef.deck_size`), his deck object holds 23 cards with the character card 338, and his images are his own (`deck.identity` in `data/tts/daredevil.json`).
Bigfoot (`tests/test_hero_bigfoot_data.py`, `tests/test_bigfoot_matrix.py`) follows these rules like Doctor Strange: his own `deck.identity` in
`data/tts/bigfoot.json`, and a matrix against the other ten heroes of the project in both seats.

Bullseye (Hell's Kitchen, character card 339) is the tenth deck of sheet 176 (`tests/test_hero_bullseye_data.py`, `tests/test_bullseye_matrix.py`): his own `deck.identity` in `data/tts/bullseye.json`, a matrix against the other fourteen heroes in both seats, and `SHARING` in `tests/test_card_identity.py`.

Golden Bat (Adventures: Tales to Amaze, character card 345) is the eleventh deck of sheet 176 (`tests/test_hero_golden_bat_data.py`, `tests/test_golden_bat_matrix.py`): his own `deck.identity` in `data/tts/golden-bat.json`, a matrix against the other eighteen heroes in both seats, and `SHARING` in `tests/test_card_identity.py`.


Dr. Jill Trent (Tales to Amaze, character card 348, slug `jill-trent`) is another deck of sheet 176 (`tests/test_hero_jill_trent_data.py`, `tests/test_jill_trent_matrix.py`): her own `deck.identity` in `data/tts/jill-trent.json`, a matrix against the other eighteen heroes in both seats, and `SHARING` in `tests/test_card_identity.py`. The catalog files her under `dr-jill-trent-science-sleuth`; the project slug is the shorter one.

She-Hulk (Brains and Brawn, character card 336) is another deck of sheet 176 (`tests/test_hero_she_hulk_data.py`, `tests/test_she_hulk_matrix.py`): her own `deck.identity` in `data/tts/she-hulk.json`, a matrix against the other eighteen heroes in both seats, and `SHARING` in `tests/test_card_identity.py`.

Tomoe Gozen (Sun's Origin, character card 354) is another deck of sheet 176 (`tests/test_hero_tomoe_gozen_data.py`, `tests/test_tomoe_gozen_matrix.py`): her own `deck.identity` in `data/tts/tomoe-gozen.json`, a matrix against the other eighteen heroes in both seats, and `SHARING` in `tests/test_card_identity.py`. Her life dial also shares a GUID with Donatello's (`ca8e35`): see "Piece identity" below.

Ciri (The Witcher: Steel & Silver, character card 344, slug `ciri`) is another deck of sheet 176 (`tests/test_hero_ciri_data.py`, `tests/test_ciri_matrix.py`): her own `deck.identity` in `data/tts/ciri.json`, a matrix against every other hero of `data/heroes` in both seats, and `SHARING` in `tests/test_card_identity.py`. Her bag also holds a Source dial (`counter_dials.source`, `46aa92`) and a token for Ihuarraquax; none of her GUIDs is shared with another hero.
Eredin (The Witcher: Realms Fall, character card 350) is another deck of sheet 176 (`tests/test_hero_eredin_data.py`, `tests/test_eredin_matrix.py`): his own `deck.identity` in `data/tts/eredin.json`, a matrix against the other nineteen heroes in both seats, and `SHARING` in `tests/test_card_identity.py`. His four Red Rider tokens (Maxwell, Aleksei, Adrian, Norman) are Custom_Token in the save, which real TTS reports as "Tile"; he shares no GUID with any other hero.
Sinbad (Battle of Legends, Volume One, character card 303, slug `sinbad`) is another deck of sheet 176 (`tests/test_hero_sinbad_data.py`, `tests/test_sinbad_matrix.py`): his own `deck.identity` in `data/tts/sinbad.json`, a matrix against the other nineteen heroes in both seats, and `SHARING` in `tests/test_card_identity.py`. His bag also holds a counter dial (`Voyages`, 10bbcb) and The Porter is a Custom_Token (like Daisy); none of his GUIDs is shared with another hero.
Yennefer & Triss (The Witcher: Realms Fall) is the fifteenth deck of sheet 176, with a twist: the deck object holds TWO character cards (351 Yennefer as the hero, 352 Triss as the hero) and the bag serves two HeroDefs, `yennefer-triss` and `triss-yennefer`, that share the deck GUID, the CardID range and the images. The deck therefore cannot tell the two apart (`hero_detect._by_hero_piece` breaks the tie with the hero miniature out of the bag) and the two variants can never be the two sides of one game (`Game.new` refuses overlapping fighter ids). Only `yennefer-triss` is in `SHARING` in `tests/test_card_identity.py` (the other has the same images); see `tests/test_hero_yennefer_triss_data.py` and `tests/test_yennefer_triss_matrix.py`.
Philippa (The Witcher: Realms Fall, character card 349, slug `philippa`) is another deck of sheet 176 (`tests/test_hero_philippa_data.py`, `tests/test_philippa_matrix.py`): her own `deck.identity` in `data/tts/philippa.json`, a matrix against the other twenty-four heroes in both seats, and `SHARING` in `tests/test_card_identity.py`. Her sidekick Dijkstra is a Custom_Token (like Daisy and The Porter); none of her GUIDs is shared with another hero.

John Henry (Stars and Stripes, character card 403 on sheet 4, slug `john-henry`) is a deck of **sheet 187**, which is shared: Wyatt Earp (`0e4426`) and George Washington (`15548c`) have decks with the same CustomDeck key (Wyatt the same CardIDs 18700-18729) and about sixty loose Hellboy / Baba Yaga cards use it too, so a bare CardID never names his card: only the deck image does. `tests/test_hero_john_henry_data.py` pins that every overlapping deck has other images, detection in both seats and that the only GUID he shares is his life dial (`887823`, Raphael's: told apart by the dial's name); `tests/test_card_identity.py` lists him in `SHARING` and `SHEET_187`, and `tests/test_john_henry_matrix.py` plays the pairs.

Chupacabra (Battle of Legends, Volume Three, character card 360) is another deck of sheet 176 (`tests/test_hero_chupacabra_data.py`, `tests/test_chupacabra_matrix.py`): his own `deck.identity` in `data/tts/chupacabra.json`, a matrix against the other heroes in both seats, and `SHARING` in `tests/test_card_identity.py`. His life dial is the fourth user of the Custom_Model GUID `ca8e35` (Donatello's, Tomoe Gozen's and Little Red's): told apart by the dial's name, see "Piece identity"; the matrix plays him against Donatello and Tomoe Gozen in both seats.

Wyatt Earp (Stars and Stripes, character card 401 on sheet 4, slug `wyatt-earp`) is one of the decks of **sheet 187** (CustomDeck key 187: CardIDs 18700-18729, shared with John Henry and George Washington), so a bare CardID does not name his card. He is told apart by image and owner like every hero (`tests/test_hero_wyatt_earp_data.py`: the sheet-187 decks share the range but have distinct images and deck GUIDs, images distinct from the 22 other heroes' in both seats, `tests/test_wyatt_earp_matrix.py`); he is in `SHARING` and `SHEET_187` of `tests/test_card_identity.py`.

George Washington (Stars and Stripes, character card 404 on sheet 4, slug `george-washington`) is not a sheet-176 deck but his sheet 187 (CardIDs 18700-18729, 8x4) is shared too (Wyatt Earp, John Henry): told apart by deck image and owner, never by a bare CardID (`tests/test_hero_george_washington_data.py`, `tests/test_card_identity.py` `SHEET_187`, `tests/test_george_washington_matrix.py`). His life dial `166320` is Bullseye's GUID as well: the fourth dial collision, resolved by name like Tomoe Gozen's (see "Piece identity" below; `tests/test_piece_identity.py`). The three Culper Spies are Custom_Token ("Tile" in real TTS) and the Ruse stack `1c7d18` is a Custom_Token_Stack.
Rosie The Riveter (Stars and Stripes, hero card 402 on sheet 4, slug `rosie-the-riveter`) is another deck of sheet 176 (`tests/test_hero_rosie_the_riveter_data.py`, `tests/test_rosie_the_riveter_matrix.py`): her own `deck.identity` in `data/tts/rosie-the-riveter.json`, a matrix against the other twenty-eight heroes in both seats, and `SHARING` in `tests/test_card_identity.py`. Her bag also holds a loose rules card whose CardID is 17700, the number of Houdini's hero card (another image, a sheet of its own, nothing reads it: detection tells the two heroes apart by image, pinned by the data test), and four upgrade tokens that are Custom_Tokens with no nickname (named by their upgrade in `tokens`); her life dial `facfe3` is also Wyatt Earp's (the save reuses it; told apart by the dial's name, `tests/test_piece_identity.py`), no other GUID of hers is shared.

The Raptors (Jurassic Park: InGen vs. Raptors, character card 313) are another deck of sheet 176 (`tests/test_hero_raptors_data.py`, `tests/test_raptors_matrix.py`): their own `deck.identity` in `data/tts/raptors.json`, a matrix against every other hero in both seats, and `SHARING` in `tests/test_card_identity.py`. Their Feint (band ANY) is word for word Doctor Strange's idx 16 card, so every Raptors card carries the tag `raptors` to keep cards of different decks unequal. Three miniatures and three dials, none shared with another hero.

Bloody Mary (Battle of Legends, Volume Two, character card 321, slug `bloody-mary`) is another deck of sheet 176 (`tests/test_hero_bloody_mary_data.py`, `tests/test_bloody_mary_matrix.py`): her own `deck.identity` in `data/tts/bloody-mary.json`, a matrix against the other heroes in both seats, and `SHARING` in `tests/test_card_identity.py`. She has no sidekick and no token (unmatched-memory's "Patroclus" is Achilles'). One consequence of the shared range found with her: a card an effect takes from the RIVAL's hand and binds with `as` (Stolen Memories' `$memory`) must carry its owner, or `card_ref` finds the caster's own card with the same CardID (`EffectRun.bind(..., owners=)`).

## Houdini needs none of this

Houdini's deck is sheet 178 (CardIDs 17800-17829) with the character card on a sheet of its own (177, CardID 17700); no other hero of
`data/tts` has a CardID in 177xx-178xx, and `deck.identity` holds only the playing cards' image. The catalog lists both images for the
bag (`card_ids` 17700..17829), `tests/test_hero_houdini_data.py` pins that his range, images and GUIDs are nobody else's, and
`tests/test_houdini_matrix.py` plays him against the nine other heroes in both seats. The per-owner lookups above still apply to him like
to everyone else.

## Piece identity (miniatures and tokens)

Cards are told apart by value (above); pieces by GUID **and name**. The tournament save gives Abe Sapien's and Donatello's
miniatures the same GUID (`4fdf31`, each inside its own bag; the only cross-hero collision in `data/tts/*.json`, pinned by
`tests/test_piece_identity.py`). TTS keeps GUIDs unique, so when both are on the table the second one out of its bag gets a
new random GUID and the configured one would make the session follow the other hero's piece.

A third collision is a miniature: Daisy's token in Jill Trent's bag and Abe Sapien's agent Carla are both `0bf463` (`tests/test_piece_identity.py` pins it; the Abe vs Jill matrix plays it in both seats). The same machinery tells them apart by name ("Daisy" / "Carla").

The save has a second collision, of a dial: The Jackalope's and Lobster Johnson's life dials are both `18c384`. `session_pieces.resolve_dials` tells
them apart by the dial's name (`lua.find_dials_by_name`) before the first dial write, saves the result (`resolved_dials`) and, when it cannot, says so
and neither writes nor checks that dial; see docs/heroes/bigfoot.md and `tests/test_dial_identity.py`.

The third collision is a dial too: Tomoe Gozen's life dial has Donatello's GUID `ca8e35` (the save reuses it for Chupacabra's and Little Red's as well; every one of them is a Custom_Model named after its hero). The same `resolve_dials` handles it by name (pinned by `tests/test_piece_identity.py`; `tests/test_tomoe_gozen_matrix.py` plays the pair in both seats).

`sparring/session_pieces.py` handles it for any piece (miniature or token, any hero):

- The object at a configured GUID is read with its name; TTS colour tags are stripped (`[6f2176]Donatello` -> `donatello`)
  and it is compared with the nicknames of the fighters in play. A piece whose name is ANOTHER fighter's, or a GUID with
  nothing at it, is "not mine". An object with no name, or a name nobody in play has, is trusted: the GUID wins.
- Then the loose objects (not decks, cards or bags) are searched for the fighter's own name
  (`lua.find_pieces_by_name`, read only). Exactly one candidate, not claimed by another fighter, replaces the GUID in
  `session.cfg.pieces` for the rest of the game; the player reads one `piece.resolved` line. None or several: the GUID
  stays, one `piece.unresolved` line, no second search for that fighter until the next start / resume / adopt.
- When: at start, at `--resume` (after the saved resolutions are restored), on adopt (the table wins), and on any table read
  that finds a foreign name at a GUID (a piece that came out of its bag later). `play.py` also runs it before building the
  panel, whose snapshot carries the GUID list.
- Persistence: `resolved_pieces` (fid -> GUIDs) in the session file. The save's fingerprint keeps using the GUIDs of the data
  (`Session.configured_pieces`), so a resolution never makes a save look like another table.
- At start-up `shared_guids` warns (`piece.shared`) when two pieces or dials in play have the same GUID in the data.
- Fake table: `tests/test_d3_table_effects.build` models TTS (`reassigned_guid`): a GUID given twice by the data is given
  once; the next object gets a new one. The restored human-attacks and passive matrices run Abe vs Donatello in both seats
  on it with no per-test workaround.

Limits: dials are not resolved by name (a life dial carries no hero name); a shared dial GUID would only be warned about. A
piece with several states (Hellboy) replaces the state GUID that was found, keeping the others.

## Renumbered DeckIDs and character cards

TTS renumbers the DeckID of a deck that spawns beside another with the same one (Medusa and Michelangelo both ship 176; Michelangelo's lands at 177xx). The bot finds each hero's deck by image identity and card index (`CardID % 100`), reads the DeckID it really has and keeps the shift per side (`bot_card_shift` / `human_card_shift`, saved in the session as `card_shifts`); every CardID range of the session and every CardID of the engine's decks carries it.

Character cards (Medusa 302, Bigfoot 309, the turtles 363/364/366/368) live under CustomDeck key "3" and are matched by their exact CardID. If TTS ever renumbered that sheet, `take_character_cards` would miss them. The same goes for Houdini's character card 17700, which sits in the 177 namespace.

Achilles (Battle of Legends, Volume Two, character card 318, slug `achilles`) is another deck of sheet 176 (`tests/test_hero_achilles_data.py`, `tests/test_achilles_matrix.py`): his own `deck.identity` in `data/tts/achilles.json`, a matrix against every other playable hero in both seats (`available_heroes()`), and `SHARING` in `tests/test_card_identity.py`. Patroclus is a Custom_Token (like Daisy, The Porter and Dijkstra); none of his GUIDs is shared with another hero.

Yennenga (Battle of Legends, Volume Two, character card 319, slug `yennenga`) is another deck of sheet 176 (`tests/test_hero_yennenga_data.py`, `tests/test_yennenga_matrix.py`): her own `deck.identity` in `data/tts/yennenga.json`, a matrix against the other heroes in both seats, and `SHARING` in `tests/test_card_identity.py`. Her miniature `3ec3d1` is also Houdini's (a collision resolved by name like Tomoe Gozen's and Bullseye's dials; `tests/test_piece_identity.py`). Her two Archers have 2 life and no life dial in the save (`no_dial` in her table data); unmatched-memory's `hasTokens: true` means nothing, her bag holds no token.

Sun Wukong (Battle of Legends, Volume Two, character card 320, slug `sun-wukong`) is another deck of sheet 176 (`tests/test_hero_sun_wukong_data.py`, `tests/test_sun_wukong_matrix.py`): his own `deck.identity` in `data/tts/sun-wukong.json`, a matrix against every other hero in both seats, and `SHARING` in `tests/test_card_identity.py`. His three Clones are Custom_Tokens that start in the bag (no table position until they are summoned); none of his GUIDs is shared with another hero.

Pandora (Battle of Legends, Volume Three, character card 359, slug `pandora`) is another deck of sheet 176 (`tests/test_hero_pandora_data.py`, `tests/test_pandora_matrix.py`): her own `deck.identity` in `data/tts/pandora.json`, a matrix against every other hero in both seats, and `SHARING` in `tests/test_card_identity.py`. Her two Kakodaemons are Custom_Tokens that start in the bag; her seven MISERIES are a deck of sheet 177 (CardIDs 17700-17706) the bot never reads. Her Feint is word for word Medusa's and Medusa's idx 15 has the same CardID, so her three Feints carry the tag `pandora` (two equal `Card` values in two decks would break the rule above).

Robin Hood (Battle of Legends, Volume Three, character card 308, slug `robin-hood`) is another deck of sheet 176 (`tests/test_hero_robin_hood_data.py`, `tests/test_robin_hood_matrix.py`): his own `deck.identity` in `data/tts/robin-hood.json`, a matrix against every other hero in both seats, and `SHARING` in `tests/test_card_identity.py`. His Feint is word for word Bigfoot's (and Pandora's, which carries a tag), so his three Feints carry the tag `robin-hood`. His four Outlaws are Custom_Tokens (like Daisy, Dijkstra and the Kakodaemons). **His life dial `1fc8df` is also Yennenga's** (and a miniature of Nikola Tesla's, who is not in the project; the save reuses it for models named after their hero): told apart by the dial's name, `tests/test_robin_hood_dials.py` plays the pair in both seats and both ways round and `tests/test_piece_identity.py` pins the collision.

Loki (Battle of Legends, Volume Three, character card 361, slug `loki`) is another deck of sheet 176 (`tests/test_hero_loki_data.py`, `tests/test_loki_matrix.py`): his own `deck.identity` in `data/tts/loki.json`, a matrix against every other hero in both seats, and `SHARING` in `tests/test_card_identity.py`. His life dial `bcd809` is also Medusa's (a Custom_Model named after its hero; `tests/test_piece_identity.py`). **His four TRICKs are the one place where a card of one deck lies in the other player's hand**, so a CardID can name two cards in ONE hand: the owner of a card is looked up by value (`card in players[p].full_set`, `sparring/tricks.py`), an option list that may hold a TRICK writes it `id + tricks.QUALIFIED`, the snapshots and saved combats do the same, and at the table the session keeps a ledger of the TRICKs that are away from their deck by the GUID of the card object (`sparring/session_tricks.py`, `Session.trick_guids`). See docs/heroes/loki.md.

Sherlock Holmes (Cobble & Fog, character card 304, slug `sherlock-holmes`) is another deck of sheet 176 (`tests/test_hero_sherlock_holmes_data.py`, `tests/test_sherlock_matrix.py`): his own `deck.identity` in `data/tts/sherlock-holmes.json`, a matrix against every other hero in both seats, and `SHARING` in `tests/test_card_identity.py`. His Feint (band ANY) is word for word Medusa's, Doctor Strange's and Pandora's, so his three Feints carry the tag `sherlock`. His life dials `feaa22` (Holmes) and `ec605e` (Dr. Watson) are Achilles' and Patroclus' too (Custom_Models named after their fighter, told apart by name; `tests/test_piece_identity.py`); Watson's miniature `c0fd6e` is a Custom_Token.

Little Red Riding Hood (Little Red vs. Beowulf, character card 310, slug `little-red-riding-hood`) is a deck of **sheet 177** (CardIDs 17700-17729), a sheet of its own for a playing deck but shared with loose cards of other bags: Houdini's character card is 17700, Rosie's loose rules card is 17700 and Pandora's seven Miseries are 17700-17706, all with other images; only `deck.identity` tells them apart (`tests/test_hero_little_red_data.py`: her images are nobody else's against every other hero, the deck range can repeat, detection in both seats). Her bag holds a loose card, the Basket (`51f3b8`, CardID 17600 of a one-image sheet), which has the number of the first card of every sheet-176 deck but is nobody's card: every read of a discard pile is cut down to the side's own CardIDs, so it never reaches the engine (`tests/test_little_red_matrix.py` lays it on its slot next to her deck in every game; Ivan 2026-11-27: it is outside the zone, the card lying on it is read from the slot and the Basket itself is told by its GUID). Her life dial `ca8e35` is Donatello's, Chupacabra's and Tomoe Gozen's too: told apart by name (see "Piece identity", `tests/test_piece_identity.py`); her miniature, the Huntsman, his dial, her deck and the Basket are her own.

Elektra (Marvel: Hell's Kitchen, character cards 340 and 341, slug `elektra`) is another deck of sheet 176 with **20 playing cards** (CardIDs 17600-17619, like Daredevil's 22 a shorter deck: `HeroDef.deck_size`; the deck object holds 22 cards with her two character cards, `tts.character_cards` in the overlay) (`tests/test_hero_elektra_data.py`, `tests/test_elektra_matrix.py`): her own `deck.identity` in `data/tts/elektra.json` and `SHARING` / `SHORT` in `tests/test_card_identity.py`. Her health dial is two objects (`dial` and `dial_flipped`), her four Hand are tokens that share a nickname (the importer drops it and the bot numbers them); none of her GUIDs is shared with another hero.

The Ancient Leshen (The Witcher: Steel & Silver, character card 342 on sheet 3, slug `the-ancient-leshen`) is another deck of sheet 176 (`tests/test_hero_the_ancient_leshen_data.py`, `tests/test_leshen_matrix.py`): his own `deck.identity` in `data/tts/the-ancient-leshen.json`, a matrix against every other hero in both seats, and `SHARING` in `tests/test_card_identity.py`. His Wily Fighting (band ANY) is word for word Sun Wukong's and idx 18 has the same CardID, so his three Wily Fighting carry the tag `leshen` (two equal `Card` values in two decks would break the rule above). His two Wolves are Custom_Tokens (`0121c2`, `950fed`) and his miniature `0ce772` and dial `3014f8` are his own: no GUID is shared with another hero.
Shredder (TMNT: Shredder vs Krang, character card 367, slug `shredder`) is another deck of sheet 176 (`tests/test_hero_shredder_data.py`, `tests/test_shredder_matrix.py`): his own `deck.identity` in `data/tts/shredder.json`, a matrix against every other hero in both seats, and `SHARING` in `tests/test_card_identity.py`. Bebop & Rocksteady is one Custom_Token and the Foot soldiers a stack of tokens. **His life dial `facfe3` is also Rosie the Riveter's and Wyatt Earp's, and Bebop & Rocksteady's dial `45adc0` is also Rosie's** (the save reuses them for models named after their fighter): told apart by the dial's name; `tests/test_piece_identity.py` pins the collisions.
