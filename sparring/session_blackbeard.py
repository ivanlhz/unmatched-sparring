"""Blackbeard's doubloons at the live table (docs/heroes/blackbeard.md, Table): the bot moves them and the table is read back.

Iván (27/11/2026): the chest (the Treasury tile) lies where Iván laid it by hand (`token_slots`, treasury_layout.py) on the side of whoever plays Blackbeard and the
bot makes a Scripting zone under it (`prepare_zone`, like the Box's: made where the chest lies at start-up, its GUID saved with the session and found again on a resume).
The doubloons inside that zone are the Treasury's; Blackbeard holds three minus those.

  * The bot moves the doubloons whoever plays him (`track` -> `put_coins`): every time the engine's two counters change (his payment for an
    action or for a blow, a ransom, Queen Anne's Revenge, Plunder) and once at the start of a game and after a resume. The chest is pinged.
  * After each move the zone is read back (a later message: a doubloon taken out of a stack is still spawning in the one that moved it). A count
    that is not the engine's is said with both numbers and pinged.
  * At the start of every button the zone is read (`sync`) and THE TABLE WINS: a doubloon the human moved by hand sets the engine's counters (the
    three always add up), the chat says both counts and the chest is pinged. So whatever the engine does next with the Treasury (a ransom it
    offers, Queen Anne's amounts, his action, Plunder) starts from what lies on the table.
  * While the panel waits for an answer about doubloons (a ransom, Queen Anne's amount, his action) the ANSWER decides, not the table: a human
    who lays the doubloon and then presses Yes would pay twice otherwise. The bot lays the doubloons as the answer leaves them.
  * A reading that is not three doubloons (one missing or in a player's hand, a fourth) never touches the counters: it is said once.

With no zone (a table the start-up could not reach) the bot still moves the doubloons over the planned place and nothing is read back."""
from __future__ import annotations

from .effects.plugins_blackbeard import HELD, TREASURY, stock
from .i18n import t
from .session_translators import DOMAIN, ERRORS
from .tts import lua, lua_blackbeard
from .tts.hero_table import HeroTableError, load_hero_table
from .tts.lua import ChatKind

SLUG = "blackbeard"
ZONE_KEY = "treasury_zone"
ZONE_NOTES = {"created": "blackbeard.zone_created", "moved": "blackbeard.zone_moved"}
QUESTION_KEY = "treasury"        # what every question about doubloons carries in its extra (`plugins_blackbeard`: a ransom, his action, Queen Anne's Revenge)


def _player(session) -> int | None:
    """The player whose hero is Blackbeard, if any."""
    for player in (session.bot, session.human):
        if session.game.hero_def(player).slug == SLUG:
            return player
    return None


def _spec(session, player: int | None):
    spec = session.cfg.treasury
    if player is None or spec is None or spec.side != ("bot" if player == session.bot else "human"):
        return None
    return spec


def _coins(session, player: int | None) -> lua_blackbeard.Coins | None:
    """How the table tells the doubloons and where the Treasury is; None when nobody plays Blackbeard or the table has no place for the chest."""
    spec = _spec(session, player)
    if spec is None:
        return None
    try:
        table = load_hero_table(SLUG)
        return lua_blackbeard.Coins(table.treasury.coin_name, table.tokens[table.treasury.coins], table.treasury.coin_image,
                                    session.cfg.treasury_zone, spec.rect)
    except (HeroTableError, KeyError, AttributeError):
        return None


def _other_zones(session) -> list[str]:
    c = session.cfg
    zones = (c.bot_discard_zone, c.human_discard_zone, c.bot_deck_zone, c.human_deck_zone, c.box_zone, c.human_box_zone, c.human_reveal_zone)
    return list(dict.fromkeys(g for g in zones if g and g != c.treasury_zone))


def prepare_zone(session, resume: bool) -> None:
    """Start-up: the Treasury gets its Scripting zone under the chest (`lua_blackbeard.treasury_zone`), where the chest lies now or, if it is
    still in the bag, where Prepare lays it. Its GUID is adopted and saved with the session (`zones_live`), so a resume finds it; a new game
    moves it under the chest if the chest lies elsewhere. What it did and a zone that overlaps a hand, discard, deck or Box zone are said in the
    chat. Never fails: with no zone the bot moves the doubloons over the planned place and reads nothing back."""
    player = _player(session)
    spec = _spec(session, player)
    if spec is None:
        return
    c = session.cfg
    saved = session._saved_zones.get(ZONE_KEY)
    candidates = list(dict.fromkeys(g for g in ((saved, c.treasury_zone) if resume else (c.treasury_zone, saved)) if g))
    before = session._live_zones()
    try:
        table = load_hero_table(SLUG)
        res = session.client.call_lua(lua_blackbeard.treasury_zone(
            candidates, table.tokens[table.treasury.tile], tile_name=table.treasury.tile_name, tile_image=table.treasury.tile_image,
            spot=spec.spot, size=spec.size, recenter=not resume, avoid=_other_zones(session)))
        guid = res.get("guid") if isinstance(res, dict) else None
        if not (isinstance(guid, str) and lua._GUID.fullmatch(guid)):
            return
        session._adopt_zone(ZONE_KEY, guid)
        if res.get("status") in ZONE_NOTES:
            where = t("blackbeard.zone_at_tile" if res.get("tile") else "blackbeard.zone_at_spot")
            session._startup_notes.append((t(ZONE_NOTES[res["status"]], guid=guid, where=where), ChatKind.WARNING))
        over = session.client.call_lua(lua.zone_overlaps([guid], _other_zones(session), lua.BOX_OVERLAP_TOLERANCE))
        near = over.get(guid) if isinstance(over, dict) else None
        near = near if isinstance(near, dict) else {}
        crowd = [*(near.get("hands") or []), *(near.get("zones") or [])]
        if crowd:
            session._startup_notes.append((t("blackbeard.zone_overlaps", guid=guid, others=", ".join(crowd)), ChatKind.WARNING))
    except ERRORS + (HeroTableError, KeyError, AttributeError, ValueError, TypeError):
        return                                  # the table is not reachable now: the next step says so
    if resume and session._live_zones() != before:
        session._persist()


def _question_open(session) -> bool:
    """The panel waits for an answer about doubloons: a ransom, Queen Anne's amount or his action at the start of the turn."""
    paused = session._paused()
    req = getattr(paused[2], "awaiting", None) if paused else None
    return req is not None and QUESTION_KEY in (getattr(req, "extra", None) or {})


def _counts(session, player: int) -> dict:
    return {"name": session.game.hero(player).name, "held": stock(session.game, player, HELD), "treasury": stock(session.game, player, TREASURY)}


def _once(session, mark, key: str, **kw) -> None:
    """Says `key` unless `mark` was already said: the next read would only repeat it."""
    said = session.__dict__.setdefault("_coins_warned", set())
    if mark not in said:
        said.add(mark)
        session.say(t(key, **kw), ChatKind.WARNING)


def _read(session, coins: lua_blackbeard.Coins) -> dict | None:
    try:
        res = session.client.call_lua(lua_blackbeard.read_treasury(coins))
    except ERRORS + (ValueError, TypeError):
        return None
    return res if isinstance(res, dict) else None


def _treasury_on_table(session, player: int, res: dict) -> int | None:
    """How many doubloons the table shows in the Treasury, or None when the reading cannot be trusted (anything but three doubloons on the
    table): that is said once and the counters stay."""
    try:
        total, inside = int(res.get("total")), int(res.get("treasury"))
    except (TypeError, ValueError):
        return None
    if res.get("zone") is False and session.cfg.treasury_zone:
        _once(session, "zone", "blackbeard.zone_gone", name=session.game.hero(player).name)
    if total != lua_blackbeard.COINS or not 0 <= inside <= lua_blackbeard.COINS:
        key = "blackbeard.coins_missing" if total < lua_blackbeard.COINS else "blackbeard.coins_extra"
        _once(session, ("count", total), key, found=total, **_counts(session, player))
        return None
    session.__dict__["_coins_warned"] = {m for m in session.__dict__.get("_coins_warned", ()) if m == "zone"}     # sound again: a later fault is news
    return inside


def _ping(session, res: dict) -> None:
    spec, at = session.cfg.treasury, res.get("at") if isinstance(res.get("at"), dict) else {}
    try:
        point = (float(at.get("x", spec.spot[0])), spec.y, float(at.get("z", spec.spot[1])))
        session._w(lua.ping_points([session.cfg.human_seat, session.cfg.bot_seat], [point]), "misc")
    except (ValueError, TypeError):
        pass


def sync(session) -> None:
    """Start of a button: the Treasury is read off the table. The BASELINE is the last reading that matched the engine. A count that differs from
    the engine's AND from the baseline means someone moved a doubloon by hand: THE TABLE WINS, both counters are set (keeping the three) and it is
    said with both numbers and pinged. A count that is still the baseline while the engine's moved on means the bot's own move did not stick (a
    coin rolled off, a stack in a hand): the engine wins and the next `track` lays the doubloons again, no doubloon is given back.
    Nothing is read before the bot laid the doubloons for this game (and the table answered), nor while a question about doubloons is open: the
    panel's answer decides (a ransom, Queen Anne's amount, his action) and the doubloons are laid again after it; reading then would charge twice.
    This is the one explicit exception to "the table wins"."""
    player = _player(session)
    coins = _coins(session, player)
    state = session.__dict__
    if coins is None or coins.zone is None or not state.get("_coins_laid") or state.get("_coins_pending") or session.game.winner is not None:
        return                                  # a move of the bot's still in the queue: the table does not show it yet
    if _question_open(session):
        state["_coins_force"] = True
        return
    res = _read(session, coins)
    if res is None:
        return
    on_table = _treasury_on_table(session, player, res)
    engine = stock(session.game, player, TREASURY)
    if on_table is None:
        return
    if on_table == engine:
        state["_coins_base"] = on_table
        return
    base = state.get("_coins_base")
    if base is None or on_table == base:
        state["_coins_force"] = True            # the bot's last move did not stick: the engine wins, the doubloons are laid again
        return
    state["_coins_base"] = on_table
    session.game.fx.set_counter(player, TREASURY, on_table)
    session.game.fx.set_counter(player, HELD, lua_blackbeard.COINS - on_table)
    state["_coins_written"] = (lua_blackbeard.COINS - on_table, on_table)          # the table already shows it: nothing to move
    session.say(t("blackbeard.table_wins", table=on_table, engine=engine, **_counts(session, player)), ChatKind.WARNING)
    _ping(session, res)


def put_coins(session, player: int) -> None:
    """Lays the doubloons as the engine has them and, at the closing of the button, reads the zone back: a count that is not the engine's is
    kept quiet the first time (the next button's `sync` lays again) and said with both numbers and pinged if that retry differs too."""
    game, c = session.game, session.cfg
    coins, spec = _coins(session, player), _spec(session, player)
    if coins is None:
        return
    try:
        script = lua_blackbeard.set_doubloons(coins, stock(game, player, TREASURY), spec.coin_spots, [c.human_seat, c.bot_seat])
    except (KeyError, TypeError, ValueError):
        return
    op = session._w(script, DOMAIN)
    state = session.__dict__
    state["_coins_pending"] = True
    wanted = stock(game, player, TREASURY)

    def check() -> None:
        state["_coins_pending"] = False
        try:
            res = op.result
        except ERRORS:
            res = None
        if not isinstance(res, dict):
            if state.get("_coins_retry"):
                _once(session, "failed", "blackbeard.coins_failed", name=game.hero(player).name)
            state["_coins_retry"] = True        # the first failure is silent: the next button lays again, and says so only if that fails too
            state["_coins_force"] = True        # nothing was laid: the next button tries again, whatever the engine's count does
            return
        if _treasury_on_table(session, player, res) is None:
            if not state.get("_coins_laid"):
                state["_coins_force"] = True    # the first lay was refused (a stack in a hand, a doubloon missing): the next button tries again
            return
        state["_coins_laid"] = True             # from now on the table is read at the start of every button
        if coins.zone is None:
            return
        back = _read(session, coins)
        on_table = None if back is None else _treasury_on_table(session, player, back)
        if on_table is None or stock(game, player, TREASURY) != wanted:
            return
        if on_table == wanted:
            state["_coins_base"] = on_table
            state.pop("_coins_retry", None)
            return
        if not state.get("_coins_retry"):
            state["_coins_retry"] = True        # the first mismatch is silent: the next button lays again (`sync`) and says so only if that fails too
            return
        _once(session, ("readback", wanted, on_table), "blackbeard.readback_differs", table=on_table, engine=wanted, **_counts(session, player))
        _ping(session, back)
    session._post.append(check)


def track(session, announce: bool = False) -> None:
    """Moves the doubloons when the engine's count changed since the last time they were laid (`announce`: also the first time, the start of a
    game or a resume) or when a question about doubloons was open at the start of this button (the human may have laid them by hand for an
    answer they then did not give). Nothing happens when nobody plays Blackbeard."""
    player = _player(session)
    if player is None:
        return
    state = session.__dict__
    now = (stock(session.game, player, HELD), stock(session.game, player, TREASURY))
    written = state.get("_coins_written")
    state["_coins_written"] = now
    forced = bool(state.pop("_coins_force", False))
    if not forced and (written == now or (written is None and not announce)):       # the first look only notes the count: the start of a game lays it (`announce`)
        return
    put_coins(session, player)


def forget(session) -> None:
    """A restart or a table adoption: the next look lays the doubloons again, and nothing is read off the table until it has."""
    for key in ("_coins_written", "_coins_warned", "_coins_laid", "_coins_force", "_coins_pending", "_coins_base", "_coins_retry"):
        session.__dict__.pop(key, None)
