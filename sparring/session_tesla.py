"""Nikola Tesla's two coils at the live table (docs/heroes/nikola-tesla.md).

The engine's counter `coils` (0..2, ability counter of data/heroes/effects/nikola-tesla.json) is the authority. The coils of his bag are two
two-faced tokens (data/tts/nikola-tesla.json, `token_faces`: discharged 180, charged 0, the first n coils are the charged ones). Every time
the count changes, for either seat, the bot says it in the chat and turns the tokens to match, only those that are not on their face already
(the human's too: nothing about a coil is hidden and every discharge the human makes is an answer on the panel, so the table follows the
engine, as the life dials do). A token the human turns by hand is not read: the next change writes the whole pair again."""
from __future__ import annotations

from .effects.select import counter_value
from .i18n import t
from .session_translators import DOMAIN, ERRORS
from .tts import lua
from .tts.hero_table import HeroTableError, load_hero_table
from .tts.lua import ChatKind

COILS = "coils"
TOKENS = ("coil1", "coil2")


def _count(game, player: int) -> int | None:
    """The coils charged for `player`, or None when their hero has none."""
    if game.hero_def(player).slug != "nikola-tesla":
        return None
    return int(counter_value(game, player, COILS))


def _faces(player_slug: str, charged: int) -> dict[str, float]:
    """GUID -> Z rotation of each coil token for `charged` coils charged."""
    table = load_hero_table(player_slug)
    out = {}
    for i, name in enumerate(TOKENS):
        faces = table.token_faces[name]["faces"]
        out[table.tokens[name]] = float(faces["charged" if i < charged else "discharged"])
    return out


def track(session, announce: bool = False) -> None:
    """Says the coil changes since the last look and turns the tokens of Tesla's player to the engine's count. `announce`: the start of a game
    or a resume (the state is said and written even if nothing changed). Nothing happens when nobody plays Tesla."""
    game = session.game
    said = session.__dict__.setdefault("_coils_said", {})
    if announce:
        said.clear()
    for player in (session.bot, session.human):
        now = _count(game, player)
        if now is None or said.get(player) == now:
            continue
        before = said.get(player)
        said[player] = now
        name = game.hero(player).name
        if before is None:
            session.say(t("tesla.coils_state", name=name, n=now), ChatKind.ABILITY)
        else:
            session.say(t("tesla.coils_charge" if now > before else "tesla.coils_discharge", name=name, n=now), ChatKind.ABILITY)
        _put_tokens(session, player, now)


def _put_tokens(session, player: int, charged: int) -> None:
    game = session.game
    try:
        faces = _faces(game.hero_def(player).slug, charged)
    except (HeroTableError, KeyError, TypeError, ValueError):
        return
    name = game.hero(player).name
    ops = [session._w(lua.set_token_face(guid, rot), DOMAIN) for guid, rot in faces.items()]

    def check() -> None:
        try:
            results = [op.result or {} for op in ops]
        except ERRORS:
            session.say(t("tesla.token_failed", name=name), ChatKind.WARNING)
            return
        if any(r.get("found") is False for r in results):
            session.say(t("tesla.token_missing", name=name, n=charged), ChatKind.WARNING)
    session._post.append(check)


def forget(session) -> None:
    """A restart or a table adoption: the next look says the count again."""
    session.__dict__.pop("_coils_said", None)
