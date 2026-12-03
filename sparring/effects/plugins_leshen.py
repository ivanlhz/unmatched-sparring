"""The Ancient Leshen's plugins (docs/heroes/the-ancient-leshen.md): `leshen:mill`, `leshen:vanish` and `leshen:return`.

Mill: Primeval Guardian discards the top card of the OPPONENT's deck, which is She-Hulk's Lady Justice (`plugins_shehulk._mill`: the bot's
deck is the engine's, the human's is on the table and the bot moves its real top card after one button).

Vanish and return: Vanish into Murder takes the Leshen off the board WITHOUT defeating him, the state Elektra's first life uses
(`Fighter.off_board`, `sparring/off_board.py`: alive False, no space, no defeat, no winner). The counter `vanished` says he is away. At the start
of his owner's next turn `leshen:return` makes him returnable (`off_board` False, `died_at` kept as the space he left) and the trigger's
`revive` places him with the health he left with (the counter `away_hp`)."""
from __future__ import annotations

from . import table
from .ops_core import plugin
from .plugins_shehulk import _mill

VANISHED, AWAY_HP = "vanished", "away_hp"

plugin("leshen:mill")(_mill)         # Lady Justice's discard from the rival's deck, under the id a Leshen file may declare


@plugin("leshen:vanish")
def _vanish(run, game, spec):
    owner = run.ctx.owner
    hero = game.hero(owner)
    if not hero.alive or hero.pos is None:
        return
    hero.died_at = hero.pos
    hero.alive, hero.pos, hero.off_board = False, None, True
    game.fx.set_counter(owner, VANISHED, 1)
    game.fx.set_counter(owner, AWAY_HP, hero.hp)         # the revive that brings him back reads it
    game.log.append(f"{hero.fid} removed from the board (not defeated)")
    table.intent(game, op="off_board", owner=owner, fids=[hero.fid])


@plugin("leshen:return")
def _return(run, game, spec):
    owner = run.ctx.owner
    hero = game.hero(owner)
    hero.off_board = False
    game.fx.set_counter(owner, VANISHED, 0)
