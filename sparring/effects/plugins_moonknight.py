"""Moon Knight's plugins (docs/heroes/moon-knight.md): `moonknight:next_identity`, `moonknight:past_and_present`,
`moonknight:insanity` and `moonknight:part_i_like`.

The identity is the position in the cycle Moon Knight -> Khonshu -> Mr. Knight, an ability counter (`IDENTITY`, `fx.counters`) that
`Game.form` turns into the name (`FormDef.cycle`). It is changed here and nowhere else: at the end of his turn (the ability's
`end_of_turn` trigger) and by I'm Not Real's optional AFTER effect. The change leaves the intent `identity` for the table: the
bot's own miniature is turned by the form translator (`session_translators`), the human's is announced and read back.

`insanity` is Daredevil's Take A Knee (discard the top card of the owner's deck face up, bind it); `part_i_like` is Jill Trent's Insightful
Deduction with a discard instead of a bury: the top 3 cards of the opponent's deck, one of them is discarded and the other two go
back on top in the order the owner says. Every decision is asked before the first mutation (a run may be repeated after a pause)."""
from __future__ import annotations

from ..i18n import t
from . import modifiers, table
from .ops_core import plugin
from .plugins_daredevil import _take_a_knee
from .plugins_jill import TOP, show, top_cards

IDENTITY = "identity"


def identity_of(game, player: int) -> int:
    """Position of `player`'s identity in the cycle of its hero's form (0 = the first one)."""
    return game.fx.counter_value(player, IDENTITY, 0)


def advance(game, player: int) -> str:
    """Changes `player` to the next identity and tells the table; returns the new identity's name."""
    cycle = game.hero_def(player).forms.cycle
    game.fx.set_counter(player, IDENTITY, (identity_of(game, player) + 1) % len(cycle))
    now = game.form(player)
    game.log.append(f"{game.hero(player).fid} becomes {now}")
    table.intent(game, op="identity", player=player, form=now, position=identity_of(game, player))
    return now


@plugin("moonknight:next_identity")
def _next_identity(run, game, spec):
    advance(game, run.ctx.owner)


@plugin("moonknight:past_and_present")
def _past_and_present(run, game, spec):
    """Add the BOOST value of the top card of the owner's discard pile to this card's value (nothing in an empty pile)."""
    flow = getattr(run, "flow", None)
    pile = game.players[run.ctx.owner].discard
    if flow is None or not pile:
        return
    side = "atk" if run.ctx.played_as == "attack" else "def"
    modifiers.add_value(flow, side, pile[-1].boost, t("fx.moonknight.past", title=pile[-1].title, boost=pile[-1].boost))


plugin("moonknight:insanity")(_take_a_knee)


@plugin("moonknight:part_i_like")
def _part_i_like(run, game, spec):
    """Look at the top 3 cards of the opponent's deck and discard one; the others go back on top in any order."""
    owner, rival = run.ctx.owner, 1 - run.ctx.owner
    seen = top_cards(game, rival, TOP)
    if not seen:
        return
    ids = [c.card_id for c in seen]
    if not run.flags.get("revealed_top"):
        run.flags["revealed_top"] = True
        show(game, owner, rival, seen)
    gone = run.ask(game, "cards", owner, ids, 1, 1, "discard one of them", zone="deck", purpose="discard_top", of=rival)[0]
    rest = [i for i in ids if i != gone]
    top = rest if len(rest) < 2 else run.ask(game, "order", owner, rest, len(rest), len(rest), "order the rest",
                                              ordered=True, zone="deck", purpose="order", of=rival, position="top")
    by_id = {c.card_id: c for c in seen}
    st = game.players[rival]
    if table.physical(game, rival):
        table.take_from_deck(game, rival, by_id[gone])          # it leaves their real deck: the session lays it on their pile after the reorder
        game.fx.deck_discarded.add(gone)
    else:
        for c in seen:
            st.deck.remove(c)
        st.deck[:0] = [by_id[i] for i in top]
    st.discard.append(by_id[gone])
    run.flags.setdefault("deck_discards", []).append(gone)
    game.fx.emit("card_discarded", rival, by_id[gone], "deck")
    game.players[owner].known.set_top(list(top))
    if table.physical(game, rival):          # the bot reorders their real deck blind with the discarded card on top and lays it on their pile
        table.intent(game, op="deck_order", player=rival, seen=list(ids), top=[gone, *top], bottom=None, owner=owner, discarded=gone)
