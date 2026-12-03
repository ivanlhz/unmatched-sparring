"""The identity of Moon Knight at the table (docs/heroes/moon-knight.md, Ivan's ruling MK7).

The identity is the STATE of his ID card ("ID - Moon Knight", "ID - Khonshu", "ID - Mr. Knight": one card with three states, one GUID per state,
`HeroTable.identity_card` in the order of the cycle) and, in step with it, of his miniature (the same three states: `fighters["moonknight"].pieces`).
The key that turns either is the number of the state. Going to the next identity is advancing the state 1 -> 2 -> 3 -> 1: the card on top of the
stack goes under the others. The engine is the truth: it changes the identity at the end of the turn and with I'm Not Real; the bot turns its own
card (`turn_card` here) and miniature (`session_translators._form_bot`), and tells the human which one they became (the `identity` translator) and
which key to press. What this module adds is the read-back (`check_miniature`, the name `Session._announce_human_start` calls): at the start of the
human's turn it reads which state the ID card shows (the miniature alone when the card is not on the table) and, when it is not the engine's
identity, turns it itself (`setState` is the same thing as pressing the key) and says so, so a forgotten key never leaves the table showing the
wrong identity for a whole turn. The miniature is kept in step too, as a cosmetic extra."""
from __future__ import annotations

from .i18n import t
from .session_translators import DOMAIN, ERRORS, result_of
from .tts import lua
from .tts.hero_table import HeroTableError, load_hero_table
from .tts.lua import ChatKind


def card_guids(session, player: int) -> tuple[str, ...]:
    try:
        return load_hero_table(session.game.hero_def(player).slug).identity_card
    except HeroTableError:
        return ()


def read_card(session, guids: tuple[str, ...]) -> tuple[int, str] | None:
    """(index in the cycle, GUID) of the ID card that is on the table, None when none of its GUIDs answers or the table cannot be read."""
    if not guids:
        return None
    try:
        info = session.client.call_lua(lua.inspect_objects(list(guids)))
    except ERRORS:
        return None
    info = info if isinstance(info, dict) else {}
    return next(((i, g) for i, g in enumerate(guids) if (info.get(g) or {}).get("found")), None)


def turn_card(session, player: int, now: str):
    """The bot's change: turns its ID card to the state of `now`. The op (its result says the new GUID) or None when the card is not on the table."""
    guids, forms = card_guids(session, player), session.game.hero_def(player).forms
    found = read_card(session, guids)
    if found is None or not forms.cycle or len(guids) != len(forms.cycle):
        return None
    return session._w(lua.set_state(found[1], forms.cycle.index(now) + 1), DOMAIN)


def check_miniature(session) -> None:
    """Turns the human's ID card (and miniature) to the identity the engine says, when the table shows another one."""
    g, human = session.game, session.human
    forms = g.hero_def(human).forms
    if forms is None or not forms.cycle:
        return
    hero, want, size = g.hero(human), forms.cycle.index(g.form(human)), len(forms.cycle)
    seen: list[tuple[str, int, str]] = []                       # (what, state on the table, GUID) of what could be read
    guids_card = card_guids(session, human)
    card = read_card(session, guids_card)
    if card is not None and len(guids_card) == size:
        seen.append(("card", card[0], card[1]))
    guids = list(session._guids(hero.fid))
    try:
        info = session._table_pieces().get(hero.fid) or {}
    except ERRORS:
        info = {}
    if info.get("found") and info.get("guid") in guids and len(guids) == size:
        seen.append(("miniature", guids.index(info["guid"]), info["guid"]))
    for what, shown, guid in seen:
        if shown == want:
            continue
        name = t(f"tr.identity_{what}")
        try:
            op = session._w(lua.set_state(guid, want + 1), DOMAIN)
        except ERRORS:
            session.say(t("tr.identity_check_fail", what=name, form=g.form(human), key=want + 1), ChatKind.WARNING)
            continue
        session.say(t("tr.identity_fixed", what=name, shown=forms.cycle[shown], form=g.form(human)), ChatKind.ABILITY)
        session._post.append(lambda op=op, name=name: None if result_of(op).get("guid") else
                             session.say(t("tr.identity_check_fail", what=name, form=g.form(human), key=want + 1), ChatKind.WARNING))
