"""Fighters the human's effects move, moved by the human's own hand (Ivan, 30/10).

The spaces of the board are not numbered, so "Space 17" on a panel button told the human nothing. When a card or
hero effect of the human relocates a fighter (his own or the bot's: move, place, revive, summon), the request is
not answered with a button per space: the chat says what to move and the limits, the panel shows Done (and "Don't
move" when the move is optional), and the human moves the miniature on the table. At Done the bot reads the
snapshot and validates it against the engine's own options for that request (the right fighter, within the limit
along a legal path, onto a free space, nothing else moved). A valid move is applied to the engine as the answer; a
wrong one changes nothing, the chat says what is wrong and the panel keeps waiting. The bot never moves a piece for
the human in this flow: the table already shows the piece, so `Session.hand_moved` tells the projection not to
move it again.

The distance of a dropped piece to its nearest space is the only snap information the snapshot has (`dist`): a piece
farther than `off_board_dist` is rejected; two equidistant spaces cannot be told apart from it."""
from __future__ import annotations

from . import tracks
from .effects.choose import ChoiceRequest
from .i18n import t, tn
from .session_choices import panel_text, request_card
from .spaces import describe
from .tts.lua import ChatKind


def manual_request(session) -> ChoiceRequest | None:
    """The pending decision of the human when it asks where a fighter goes."""
    run = session.effect_run
    req = None if run is None else run.awaiting
    if req is None or req.kind != "space" or req.player != session.human:
        return None
    return req if req.extra.get("fighter") in session.game.fighters else None


def _plural(n: int) -> str:
    return tn("moves.squares", n)


def _spot(session, space, exclude=()) -> str:
    return describe(session.game, space, exclude, session._name)


def where_text(session, req: ChoiceRequest) -> str:
    """The spaces a placement allows, in words the human can find on the table."""
    g, where = session.game, req.extra.get("where") or {}

    def who(key):
        return session._name(g.fighters[where[key]]) if where.get(key) in g.fighters else t("moves.his_hero")
    if where.get("any"):
        text = t("moves.where.any")
        if req.extra.get("near_opposing") in g.fighters:        # Unyielding Hordes counts it for its DURING only next to the opposing fighter
            text += t("moves.where.any_near", who=session._name(g.fighters[req.extra["near_opposing"]]))
    elif where.get("track"):
        text = t("moves.where.track")
    elif "zone_of" in where:
        text = t("moves.where.zone", who=who("zone_of"))
    elif "next_to_nearest_foe" in where:
        text = t("moves.where.next_to_foe")
    elif "no_zone_of" in where:
        text = t("moves.where.no_zone", who=who("no_zone_of"))
    elif "adjacent_to" in where:
        text = t("moves.where.adjacent", who=who("adjacent_to"))
    elif "nearest_to" in where:
        text = t("moves.where.nearest", who=who("nearest_to"))
    else:
        text = t("moves.where.default")
    if len(req.options) == 1:
        text += " (" + t("common.or").join(_spot(session, o, (req.extra["fighter"],)) for o in req.options) + ")"
    return text


def _title(session, req: ChoiceRequest) -> str:
    card = request_card(session.game, req)
    return f"{card.title}: " if card is not None else ""


def instruction(session, req: ChoiceRequest) -> str:
    g, fid = session.game, req.extra["fighter"]
    f = g.fighters[fid]
    name = session._name(f)
    head = _title(session, req)
    optional = t("moves.optional") if req.min == 0 else ""
    if req.extra.get("op") == "move":
        steps = req.extra["steps"]
        how = t("moves.how.up_to" if req.extra.get("up_to", True) else "moves.how.exactly")
        through = t("moves.through_sidekicks" if req.extra.get("through") == "sidekicks" else "moves.through") if req.extra.get("through") else ""
        if tracks.free_spaces(g, f, bool(req.extra.get("over_tracks"))):         # John Henry's ability, or Power Through: the track spaces are free
            through += t("moves.over_tracks")
        now = t("moves.now", spot=_spot(session, f.pos, (fid,))) if f.pos is not None else ""
        return t("moves.move", head=head, name=name, how=how, squares=_plural(steps), through=through,
                 optional=optional, now=now)
    tag = "moves.put" if req.extra.get("op") in ("revive", "summon") else "moves.place"
    return t(tag, head=head, name=name, where=where_text(session, req))


def start(session, req: ChoiceRequest) -> None:
    session.say(instruction(session, req), ChatKind.YOUR_TURN)


def reprompt(session, req: ChoiceRequest) -> str:
    return t("common.still_pending", text=instruction(session, req))


def status(session, req: ChoiceRequest) -> str:
    name = session._name(session.game.fighters[req.extra["fighter"]])
    return panel_text(t("moves.status.move" if req.extra.get("op") == "move" else "moves.status.place", name=name))


def view(session, req: ChoiceRequest) -> tuple[dict, dict]:
    """The choice slots while the human moves by hand: Done, and Don't move when the move may be skipped."""
    from .session_choices import CHOICE_IDS
    states = {ident: (False, False) for ident in CHOICE_IDS}
    labels = {CHOICE_IDS[0]: panel_text(t("btn.done"), 40)}
    states[CHOICE_IDS[0]] = (True, True)
    if req.min == 0:
        states[CHOICE_IDS[1]], labels[CHOICE_IDS[1]] = (True, True), panel_text(t("btn.skip"), 40)
    return states, labels


def _why_not_legal(session, req: ChoiceRequest, f, dest: int) -> str:
    holder = next((o for o in session.game.fighters.values() if o.alive and o is not f and o.pos == dest), None)
    if holder is not None:
        return t("moves.occupied", holder=session._name(holder), spot=_spot(session, dest, (holder.fid, f.fid)), name=session._name(f))
    if req.extra.get("op") != "move":
        return t("moves.must_end", name=session._name(f), where=where_text(session, req), spot=_spot(session, dest, (f.fid,)))
    return why_move_illegal(session, f, dest, req.extra)


def why_move_illegal(session, f, dest: int, move: dict, table_pos: dict | None = None) -> str:
    """Why a walk of `f` to `dest` breaks the rules of a move {"steps", "up_to", "through"}: the space is taken, too far, too
    short, or no path that crosses no rival the card does not let it cross. `table_pos`: where the table shows every piece."""
    g, name, steps, through = session.game, session._name(f), move["steps"], move.get("through")
    holder = next((o for o in g.fighters.values() if o.alive and o is not f
                   and (table_pos or {}).get(o.fid, o.pos) == dest), None)
    if holder is not None:
        return t("moves.occupied", holder=session._name(holder), spot=_spot(session, dest, (holder.fid, f.fid)), name=name)
    free = tracks.free_spaces(g, f, bool(move.get("tracks")))
    d = g.board.walk_cost(f.pos, dest, free)
    d = g.board.distance(f.pos, dest) if d is None else d
    if d > steps:
        return t("moves.too_far", name=name, squares=_plural(d), steps=steps)
    if not move.get("up_to", True) and d < steps:
        return t("moves.too_short", name=name, squares=_plural(d), steps=steps)
    if through == "sidekicks":
        return t("moves.no_path_sidekicks", name=name, squares=_plural(steps))
    if not through:
        return t("moves.no_path", name=name, squares=_plural(steps))
    return t("moves.cannot_end", name=name)


def hand_move_legal(game, f, dest: int, move: dict, table_pos: dict | None = None) -> bool:
    """Whether the miniature the human walked by hand ended where the effect's move allows (a path of at most `steps`
    spaces that crosses a rival only if the card says so, exactly `steps` away when it is not "up to"). The other pieces
    count where the TABLE shows them (`table_pos`): several pieces moved by the same effect may swap or follow each
    other, and only two ending on one space is wrong."""
    where = table_pos or {}
    spot = lambda o: where.get(o.fid, o.pos)                 # noqa: E731
    if f.large and f.tail is not None:       # a large fighter: the head's end is one of the ends its two-space walk (from either space) allows
        rivals = {c for o in game.own(1 - f.owner) for c in ((spot(o),) if o.tail is None else (spot(o), o.tail))}
        others = rivals | {spot(o) for o in game.own(f.owner) if o is not f}
        blocked = set() if move.get("through") is True else rivals
        for cells in ((f.pos, f.tail), (f.tail, f.pos)):
            for (head, _), origin in game.board.large_moves(cells, move["steps"], blocked, others).items():
                if head == dest and (move.get("up_to", True) or game.board.spaces_apart(origin, dest) == move["steps"]):
                    return True
        return False
    mine = {spot(o) for o in game.own(f.owner) if o is not f}
    rivals = {spot(o) for o in game.own(1 - f.owner)}
    through = move.get("through")
    passable = frozenset(spot(o) for o in game.foes(f.owner) if not o.hero) if through == "sidekicks" else frozenset()
    free = tracks.free_spaces(game, f, bool(move.get("tracks")))
    reach = game.board.reachable(f.pos, move["steps"], mine, rivals, through is True, passable, free)
    if dest not in reach:
        return False
    return move.get("up_to", True) or game.board.walk_cost(f.pos, dest, free) == move["steps"]


def verdict(session, req: ChoiceRequest) -> tuple[int | None, str | None]:
    """(destination, None) when the table shows exactly the one allowed move, else (None, what is wrong). Reads the
    snapshot only; the engine's positions are the baseline (nothing has been applied yet)."""
    g = session.game
    f = g.fighters[req.extra["fighter"]]
    name = session._name(f)
    pieces = session._table_pieces()
    for fid, other in g.fighters.items():
        if other is f or not other.alive or other.pos is None:
            continue
        info = pieces.get(fid) or {}
        where = session.answered_moves.get(fid, other.pos)    # a piece this same effect already had them move (Leshen's "move each Wolf") stays where they put it
        if session._on_board(info) and info.get("space") != where:
            return None, t("moves.also_moved", other=session._name(other), spot=_spot(session, where, (fid,)))
    info = pieces.get(f.fid) or {}
    if not info.get("found"):
        return None, t("moves.not_found", name=name)
    if not session._on_board(info):
        return None, t("moves.off_board", name=name, dist=f"{info['dist']:.1f}")
    dest = info["space"]
    if f.alive and dest == f.pos:
        if dest in req.options:
            return dest, None
        skip = t("moves.skip_or") if req.min == 0 else ""
        return None, t("moves.not_moved", name=name, skip=skip)
    if dest not in req.options:
        return None, _why_not_legal(session, req, f, dest) + t("moves.fix_suffix")
    return dest, None


def press(session, paused, index) -> None:
    """A click on the choice buttons while the human moves by hand: 1 is Done, 2 is Don't move."""
    req = manual_request(session)
    if isinstance(index, float) and index.is_integer():
        index = int(index)
    if index == 1:
        done(session, paused, req)
    elif index == 2 and req.min == 0:
        name = session._name(session.game.fighters[req.extra["fighter"]])
        session._answer_choice(paused, [])
        session.say(t("moves.stays", name=name), ChatKind.MOVE)
    else:
        session.say(t("choice.no_such_button"), ChatKind.WARNING)


def done(session, paused, req: ChoiceRequest) -> None:
    """Done: validate; only a valid table reaches the engine. A wrong one changes nothing and says why."""
    dest, why = verdict(session, req)
    if dest is None:
        session.say(why, ChatKind.WARNING)
        return
    fid = req.extra["fighter"]
    if session.answered_card != req.card_id:      # another card's request: whatever an abandoned effect left is stale
        session.answered_moves.clear()
    session.answered_card = req.card_id
    session.answered_moves[fid] = dest          # kept until the effect has no more moves to ask (it may ask for several pieces one after another)
    session.hand_moved.update(session.answered_moves)      # the table already shows them: the projection must not move them again
    mark = len(session.messages)
    session._answer_choice(paused, [dest])
    again = manual_request(session)
    if again is not None and again.key == req.key:     # refused (rolled back): still waiting, nothing moved
        session.hand_moved.pop(fid, None)
        session.answered_moves.pop(fid, None)
        return
    if again is None:
        session.answered_moves.clear()
    f = session.game.fighters[fid]
    session.say(t("moves.lands", name=session._name(f), spot=_spot(session, dest, (fid,))), ChatKind.MOVE)
    session.messages.insert(mark, session.messages.pop())
