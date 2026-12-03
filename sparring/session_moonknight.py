"""The identity of the human's Moon Knight at the table (docs/heroes/moon-knight.md).

The identity is the state of the miniature: one Custom_Assetbundle with three GUIDs, one per state (1 Moon Knight, 2 Khonshu, 3 Mr. Knight;
`HeroTable.fighters["moonknight"].pieces` lists them in that order), and the key that turns it is the number of the state. The engine is the
truth: it changes the identity at the end of the human's turn and with I'm Not Real, and the `identity` translator tells the human which one
they became and which key to press (`session_translators`). What the bot adds is the read-back: at the start of the human's turn it reads
which GUID is on the table and, when it is not the engine's identity, turns the miniature itself (`setState` is the same thing as pressing
the key) and says so, so a forgotten key never leaves the table showing the wrong identity for a whole turn."""
from __future__ import annotations

from .i18n import t
from .session_translators import DOMAIN, ERRORS, result_of
from .tts import lua
from .tts.lua import ChatKind


def check_miniature(session) -> None:
    """Turns the human's Moon Knight miniature to the identity the engine says, when the table shows another one."""
    g, human = session.game, session.human
    forms = g.hero_def(human).forms
    if forms is None or not forms.cycle:
        return
    hero = g.hero(human)
    guids = list(session._guids(hero.fid))
    try:
        info = session._table_pieces().get(hero.fid) or {}
    except ERRORS:
        return
    if not info.get("found") or info.get("guid") not in guids or len(guids) != len(forms.cycle):
        return
    shown, want = guids.index(info["guid"]), forms.cycle.index(g.form(human))
    if shown == want:
        return
    try:
        op = session._w(lua.set_state(info["guid"], want + 1), DOMAIN)
    except ERRORS:
        session.say(t("tr.identity_check_fail", form=g.form(human), key=want + 1), ChatKind.WARNING)
        return
    session.say(t("tr.identity_fixed", shown=forms.cycle[shown], form=g.form(human)), ChatKind.ABILITY)
    session._post.append(lambda: None if result_of(op).get("guid") else
                         session.say(t("tr.identity_check_fail", form=g.form(human), key=want + 1), ChatKind.WARNING))
