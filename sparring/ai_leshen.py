"""The Ancient Leshen's AI notes (docs/heroes/the-ancient-leshen.md, "AI").

What the engine does by itself is not repeated here: HEART OF THE FOREST is the passive `repeat_attack_bonus` (`heart.py`), read by `Game.attack_bonus`
(the heuristic's estimate of the next attack) and by the combat itself, which every simulation of the search plays, so a second Leshen attack is
priced at its +3 everywhere. What is here is what the search cannot do yet.

Vanish into Murder takes the hero off the board in the middle of his owner's turn. Neither AI plans a maneuver for a hero without a space (the
search's maneuver phases and the heuristic's two-action lookahead assume he stands on one), so the bot plays the card only as the LAST action of
its turn (`holds_back`): the Leshen is then away for the opponent's whole turn, which is the point of the card, and the Wolves' maneuver is the only
thing it gives up."""
from __future__ import annotations

from . import heart
from .effects.model import walk_ops
from .effects.modifiers import card_effects

VANISH = "leshen:vanish"


def leaves_the_board(card) -> bool:
    """The scheme takes its own hero off the board (it runs the plugin `leshen:vanish`)."""
    fx = card_effects(card)
    ops = fx.moments.get("scheme") if fx is not None else None
    return bool(ops) and any(o.get("op") == "plugin" and o.get("id") == VANISH for o in walk_ops(ops))


def arms(game, player: int) -> None:
    """The expected state after one of `player`'s attacks (`MedusaAI.apply_expected` does not play the combat, so no trigger runs): HEART OF THE
    FOREST is armed by an attack of ANY of their fighters (Ivan LS3), so the plan sees the second blow at its +3 whoever struck first."""
    p = heart.passive(game, player)
    if p is not None:
        game.fx.set_counter(player, p["counter"], 1)


def holds_back(game, card) -> bool:
    """The bot does not play `card` now: it would take its hero away with actions left to plan."""
    return game.actions_left > 1 and leaves_the_board(card)
