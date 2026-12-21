from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .cards import Card
    from .state import Fighter, Game


class Controller:
    """Decisions the engine delegates to whoever drives each player (AI, script or bridge to the human)."""

    revive_allies_only = False  # gameplay policy, not a limitation of the card itself
    human = False      # True: decides at the table, so the engine must never decide for it (effects choosers)

    def take_turn(self, game: "Game") -> None:
        raise NotImplementedError

    def choose_defense(self, game: "Game", attacker: "Fighter", target: "Fighter",
                       attack_card: "Card | None" = None) -> "Card | None":
        """`attack_card`: the attack when it is played face up (UNCANNY INTUITION, Perfect Shot), else None."""
        return None

    def choose_second_defense(self, game: "Game", attacker: "Fighter", target: "Fighter", value: int,
                              card: "Card") -> "Card | None":
        """DOUBLE ATTACK: the defense against the second part of `card` (worth `value`, a public number: the card was just
        revealed). Defaults to the choice against a face-up attack."""
        return self.choose_defense(game, attacker, target, attack_card=card)

    def choose_combat_boost(self, game: "Game", ctx) -> "Card | None":
        return None

    def choose_discard(self, game: "Game", player: int, n: int, reason: str) -> list["Card"]:
        hand = game.players[player].hand
        return hand[-n:] if n else []

    def choose_move(self, game: "Game", fighter: "Fighter", steps: int, through_enemies: bool = False) -> int | None:
        return None

    def choose_placement(self, game: "Game", fighter: "Fighter", options: list[int]) -> int | None:
        return options[0] if options else None

    def choose_effect(self, game: "Game", req) -> list | None:
        """Answer a DSL ChoiceRequest (sparring/effects/choose.py). None = use the generic per-kind fallback, which
        goes through choose_move / choose_discard / choose_placement."""
        return None
