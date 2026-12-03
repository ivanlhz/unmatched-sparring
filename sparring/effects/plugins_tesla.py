"""Nikola Tesla's plugins (docs/heroes/nikola-tesla.md): the top card of the rival's deck under X-Ray Radiation.

  * `tesla:reveal_top`: "Reveal the top card of your opponent's deck". Whose deck is real is Jill Trent's rule (`plugins_jill.top_cards`):
    the engine's player's top card is read from the engine, the table player's from the table, and a table that cannot be read shows
    nothing, so the effect does nothing rather than guess.
  * `tesla:mill`: "Discard that card": She-Hulk's Lady Justice machinery (`plugins_shehulk._mill`) under Tesla's fid, because the validator
    wants every plugin id to start with the hero's fid. It binds (`args.as`) the card discarded, whose BOOST the 2-coil line adds."""
from __future__ import annotations

from . import plugins_jill, plugins_shehulk
from .ops_core import plugin


@plugin("tesla:reveal_top")
def _reveal_top(run, game, spec):
    rival = 1 - run.ctx.owner
    seen = plugins_jill.top_cards(game, rival, 1)
    if seen:
        plugins_jill.show(game, run.ctx.owner, rival, seen)


@plugin("tesla:mill")
def _mill(run, game, spec):
    plugins_shehulk._mill(run, game, spec)
