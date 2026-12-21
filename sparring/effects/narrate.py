"""What a card run changed, said in the chat's language (D1): the bot announces what its interpreted cards did,
the way the legacy `applied` lines did for Hellboy and Liz.

The narration is a diff of the game around the run, not a trace of the ops: `snapshot` keeps the public state a
run may touch (hit points, positions, zone sizes, the discard piles, actions, statuses, cancellations) as JSON-safe
data in `run.flags`, so a run paused at a decision of the human and resumed from a save still describes everything
it did; `describe` reads it back when the run ends. The bot's hidden cards stay hidden: draws, cards taken from
its deck and cards put back face down are counted, never named; only what is public (the discard piles, a card
that returns from them) is named."""
from __future__ import annotations

import re

from . import plugins_blackbeard, table
from ..i18n import has, t, tn
from .. import off_board
from ..spaces import describe as describe_space

# the chat speaks to the human: the bot in the third person, the human in the second (tags `narr.v.*.<side>`)
STATUS_NAMES = ("cannot_gain_actions", "cannot_draw", "immune_to_effect_damage", "next_attack_bonus")
FIGHTER_STATUS_NAMES = ("cannot_leave_space", "immune_to_effect_damage", "attack_bonus")


def __getattr__(name: str):
    """`NOTHING`: the line of a card that changed nothing, in the current language."""
    if name == "NOTHING":
        return t("narr.nothing")
    raise AttributeError(name)


def _verbs(side: str) -> tuple[str, str, str, str]:
    """(draw, discard, return, possessive) for the bot (third person) or the human (second)."""
    return tuple(t(f"narr.v.{word}.{side}") for word in ("draw", "discard", "return", "poss"))


def applies(game, owner: int) -> bool:
    """Every interpreted card of the bot is narrated, Medusa's included (Ivan, 29/10)."""
    return owner == game.bot_player and game.players[owner].hero.slug in game.fx.dsl_heroes


def record(applied: list[str], line: str) -> None:
    """Adds a card's line once per card: a second moment that did nothing never repeats "no effect", and a moment
    that did something replaces an earlier "no effect" of the same card (D1 review)."""
    title = line.split(": ", 1)[0]
    idle = f"{title}: {t('narr.nothing')}"
    if line == idle:
        if not any(a.startswith(title + ": ") for a in applied):
            applied.append(line)
        return
    if idle in applied:
        applied.remove(idle)
    applied.append(line)


def snapshot(game, flow=None) -> dict:
    return {"fighters": {fid: [f.hp, f.pos, f.alive] for fid, f in game.fighters.items()},
            "players": [{"hand": len(p.hand), "deck": len(p.deck), "discard": [c.card_id for c in p.discard]}
                        for p in game.players],
            "hand_ids": [[c.card_id for c in game.players[p].hand] if p == game.bot_player else []
                         for p in (0, 1)],
            "drawn": list(game.drawn), "actions": game.actions_left, "free": list(game.free_attacks), "turn": game.turn, "said": len(game.fx.said),
            "statuses": len(game.fx.statuses),
            "coins": plugins_blackbeard.coins_snapshot(game),
            "seen": [_seen(p) for p in game.players],
            "in_play": [game.fx.ongoing_card_id(p) for p in (0, 1)],
            "cancelled": [] if flow is None or flow.ctx is None else sorted(flow.ctx.cancelled | flow.late_cancelled),
            "cancelled_after": [] if flow is None or flow.ctx is None else sorted(flow.ctx.cancelled_after),
            "redirects": 0 if flow is None else len(flow.redirects),
            "caps": {} if flow is None else dict(flow.damage_caps),
            "mods": {} if flow is None else {side: len(mods) for side, mods in flow.mods.items()},
            "printed": {} if flow is None else dict(flow.printed_set),
            "won_by": None if flow is None else flow.considered_won,
            "second": None if flow is None or not flow.second_attack else flow.second_attack["value"]}


def describe(game, before: dict, run, flow=None, title: str | None = None) -> str:
    """One line: `<card>: <what changed>; ...` or `<card>: no effect`. A run of the human's card (E2, table mode)
    ends with what they do on the table themselves (`on the table: ...`). `title`: for a run without a card (an
    ability trigger)."""
    parts = _fighters(game, before) + _prevented(game, run) + _cards(game, before, run) + _turn(game, before, run)
    parts += _statuses(game, before) + _combat(before, flow)
    ransoms = run.flags.get("ransoms", ())
    parts += plugins_blackbeard.ransom_lines(game, run)
    parts += plugins_blackbeard.coin_lines(game, before.get("coins"), sum(r["n"] for r in ransoms))
    if (swapped := run.flags.get("swapped")) is not None:         # Sleight Of Hand: the card went back to the hand
        side = "bot" if run.ctx.owner == game.bot_player else "human"
        parts.append(t(f"narr.swapped.{side}", title=_title(game, swapped["new"], run.ctx.owner)))
    side = "bot" if run.ctx.owner == game.bot_player else "human"
    if (named := run.flags.get("named")) is not None:               # Sherlock's Confirm Suspicion: the value that was named
        parts.insert(0, t(f"narr.named.{side}", n=named))
    if run.flags.get("elementary") and run.flags.get("prediction") is not None:      # Sherlock's Elementary: the number said before the reveal
        parts.append(t(f"narr.elementary.{side}", n=run.flags["prediction"]))
    if run.flags.get("look_cancelled"):
        parts.append(t("narr.look_cancelled"))
    elif run.flags.get("looked_hand") and before["seen"][run.ctx.owner] != _seen(game.players[run.ctx.owner]):
        parts.append(t("narr.looks.bot" if run.ctx.owner == game.bot_player else "narr.looks.human"))
    parts += [t(f"narr.notice.{key}") for key in run.flags.get("notices", ())]      # why a branch did nothing (Sly Monkey with no free space)
    if run.flags.get("attack_face_up"):
        parts.append(t("narr.attack_face_up"))
    parts = _fold_triggers(game, before, parts)
    priced = run.flags.get("bot_priced")
    if priced:
        parts = _say_bot_price(game, run, parts, priced)
    by_hand = table.lines(run)
    if by_hand:
        parts.append(t("narr.on_table", lines=", ".join(by_hand)))
    title = title or _title(game, run.ctx.card_id, getattr(run.ctx, "owner", None))
    return f"{title}: " + ("; ".join(parts) if parts else t("narr.nothing"))


def _say_bot_price(game, run, parts: list[str], priced: dict) -> list[str]:
    """The bot's answer to a price the human's card offered it, said plainly and never as "no effect". A price that ignores the
    card's value (Incinerate) says what it avoids; any other (Shield Formation: the discard stops an Archer's return) says only
    that the card's effect is stopped or happens."""
    title = _title(game, run.ctx.card_id, getattr(run.ctx, "owner", None))
    stake, cards = priced["stake"], priced["cards"]
    lethal = priced["hp"] is not None and 0 < priced["hp"] <= stake
    ignores = priced.get("ignores", True)                 # a record saved before the flag existed is Incinerate's
    if not priced["can_pay"]:
        if not ignores:
            return parts + [t("narr.price.cannot_pay_effect", cards=cards, title=title)]
        return parts + [t("narr.price.cannot_pay", cards=cards, stake=f"{stake:g}")]
    if not priced["paid"]:
        if not ignores:
            return parts + [t("narr.price.declines", cards=cards, why=t("narr.price.effect_happens", title=title))]
        why = t("narr.price.prefers", stake=f"{stake:g}", cards=cards) if stake else t("narr.price.no_change")
        return parts + [t("narr.price.declines", cards=cards, why=why)]
    why = t("narr.price.lethal") if lethal else t("narr.price.avoids", stake=f"{stake:g}")
    bot_prefix = t("narr.bot_subject", verb="")
    discard = _verbs("bot")[1] + " "
    discarded = next((p.removeprefix(bot_prefix) for p in parts if p.startswith((discard, bot_prefix + discard))), None)
    becomes = t("narr.value_becomes", title=title, n="")
    rest = [p for p in parts if p.removeprefix(bot_prefix) != discarded and not p.startswith(becomes)]
    paid = discarded or t("narr.price.pays", cards=cards)    # `_cards` words the discard; without it the price still shows
    if not ignores:
        return [t("narr.price.stops", paid=paid, title=title)] + rest
    return [t("narr.price.ignores", paid=paid, title=title, why=why)] + rest


def _return_pattern() -> re.Pattern:
    """The line a human trigger says when a card returns to the hand: `<label>: <title> returns to your hand`."""
    body = re.escape(t("narr.returns_hand", title="@@T@@")).replace("@@T@@", "(?P<title>.+)")
    return re.compile(rf"^(?P<label>[^:]+): {body}$")


def _fold_triggers(game, before: dict, parts: list[str]) -> list[str]:
    """The lines of the human's triggers that fired inside this run (`fx.said`, E2) become part of the card's own
    line (Ivan, 29/10): "you discard Fireball (Wildfire returns it to your hand)"; anything else in parentheses."""
    at = before.get("said", 0)
    folded = game.fx.said[at:]
    del game.fx.said[at:]
    returns = _return_pattern()
    for _, line in folded:
        m = returns.match(line)
        if m is None:
            parts.append(f"({line})")
            continue
        title, word = m.group("title"), m.group("label").split()[0].capitalize()
        parts = [p for p in parts if p != t("narr.returns_hand", title=title)]
        discard = _verbs("human")[1] + " "
        mention = next((i for i, p in enumerate(parts) if p.startswith(discard) and title in p), None)
        if mention is None:
            parts.append(t("narr.returns_hand_by", title=title, word=word))
        else:
            parts[mention] = parts[mention].replace(title, t("narr.returned_by", title=title, word=word), 1)
    return parts


def _seen(player_state) -> list:
    return list(player_state.known.seen) + [player_state.known.turn_no]


def _title(game, card_id, owner=None) -> str:
    from .select import find_card
    card = None if card_id is None else find_card(game, card_id, owner)
    return card.title if card else t("fx.cause_default")


def _who(game, f) -> str:
    """How a fighter is named in the line: its id, except for a hero with a reserve (Sun Wukong's Clones come out of the bag): the name of the piece."""
    reserve = any(s.start_on_board == 0 for s in game.players[f.owner].hero.sidekicks) or off_board.is_elektra(game, f.owner)      # (Elektra's four Hand are told apart by their names too)
    return (getattr(game, "nicknames", None) or {}).get(f.fid) or f.name if reserve else f.fid


def _fighters(game, before: dict) -> list[str]:
    out = []
    for fid, (hp0, pos0, alive0) in before["fighters"].items():
        f = game.fighters[fid]
        who = _who(game, f)
        if alive0 and not f.alive:
            out.append(t("narr.fighter.removed" if f.off_board else "narr.fighter.down", fid=who))
        elif not alive0 and f.alive:
            if fid in game.placing and f.died_at is not None and off_board.is_elektra(game, f.owner):      # Elektra's Resurrect: the human puts it down by hand, the engine's spot is only a placeholder
                out.append(t("narr.fighter.back_by_hand", fid=who, hp=f"{f.hp:g}"))
            elif f.died_at is None and not f.hero:        # first time out of the reserve: summoned, not returned
                out.append(t("narr.fighter.summoned_by_hand" if fid in game.placing else "narr.fighter.summoned",
                             fid=who, spot=describe_space(game, f.pos, (fid,)), hp=f"{f.hp:g}"))
            else:
                out.append(t("narr.fighter.back", fid=who, spot=describe_space(game, f.pos, (fid,)), hp=f"{f.hp:g}"))
        elif f.alive:
            if f.hp < hp0:
                out.append(t("narr.fighter.loses", fid=who, n=f"{hp0 - f.hp:g}", hp=f"{f.hp:g}"))
            elif f.hp > hp0:
                out.append(t("narr.fighter.heals", fid=who, n=f"{f.hp - hp0:g}", hp=f"{f.hp:g}"))
            if f.pos != pos0:
                out.append(t("narr.fighter.moves", fid=who, spot=describe_space(game, f.pos, (fid,))))
    return out


def _prevented(game, run) -> list[str]:
    """Effect damage the card dealt that an immunity stopped, one clause per source card (Planned Recklessness): the card was applied."""
    by_source: dict[str, list[str]] = {}
    for fid, source in run.flags.get("prevented") or ():
        by_source.setdefault(source, []).append(_who(game, game.fighters[fid]))
    out = []
    for source, who in by_source.items():
        why = t("narr.prevented.by", title=source) if source else t("narr.prevented.generic")
        out.append(t("narr.prevented.several" if len(who) > 1 else "narr.prevented.single", fids=t("common.and").join(who), why=why))
    return out


def _cards(game, before: dict, run) -> list[str]:
    out, owner = [], run.ctx.owner
    from_deck = set(run.flags.get("deck_discards") or ())      # what the run discarded from a deck, not a hand
    for p in (owner, 1 - owner):
        st, was = game.players[p], before["players"][p]
        draw_verb, discard_verb, return_verb, own = _verbs("bot" if p == game.bot_player else "human")
        if p == game.bot_player and owner != p:     # the human's card made the bot act: name it as the subject
            draw_verb, discard_verb, return_verb = (t("narr.bot_subject", verb=v) for v in (draw_verb, discard_verb, return_verb))
        # the owed-draws counter also falls when the table settles it (a look row put the hand back): not a draw
        draws = max(0, game.drawn[p] - before["drawn"][p])
        if draws:
            out.append(f"{draw_verb} {draws}")
        discard_now = [c.card_id for c in st.discard]
        by_id = {c.card_id: c for c in st.full_set}
        for c in game.players[1 - p].full_set:                  # a TRICK of Loki's that lay on this pile a moment ago (a scheme played from it)
            if c.card_id not in by_id and "trick" in c.tags:
                by_id[c.card_id] = c
        ids = {c.card_id for c in st.hand}
        added = [i for i in discard_now if i not in was["discard"]]
        if p != game.bot_player:                    # the human's deck discard a trigger took straight back (Wildfire)
            added += [i for i in from_deck if i not in discard_now and i not in added and i in ids]
        # an ONGOING that entered play came out of the hand without touching the discard pile; the one it replaced
        # left play (it was never in the hand: not a discard from it)
        entered = game.fx.ongoing_card_id(p)
        if entered == before["in_play"][p] or entered in was["discard"]:
            entered = None
        left = before["in_play"][p] if p != game.bot_player and before["in_play"][p] in added else None
        added = [i for i in added if i != left]
        if added:
            out.append(f"{discard_verb} " + _join(by_id[i].title for i in added))
        if left is not None:
            out.append(t("narr.leaves_play", title=by_id[left].title))
        out += [t("narr.back_to_deck", title=by_id[i].title)
                for i in was["discard"] if i not in discard_now and by_id[i] in st.deck]
        # a card that entered the hand in plain sight: from the discard pile (Wildfire's return, a scheme recovered
        # by Ward And Prepare) or, for the bot, anything the rival now knows is there; the rest came hidden
        public = [i for i in was["discard"] if i not in discard_now and i in ids]
        if p != game.bot_player:
            public += [i for i in from_deck if i in ids and i not in public]
        public += [i for i in run.flags.get("combat_returns") or () if i in ids and i not in public and by_id.get(i) in st.hand]
        if p == game.bot_player:
            was_ids = set(before["hand_ids"][p])
            public += [i for i in _seen(game.players[1 - p])[:-1]
                       if i not in before["seen"][1 - p] and i in ids - was_ids and i not in public]
            from_hand = len([i for i in added if i in was_ids])
            from_hand += int(entered is not None and entered in was_ids)
        else:                                       # the human's hand is never read: a discard the run did not
            from_hand = len([i for i in added if i not in from_deck])                   # take from a deck is theirs
            from_hand += int(entered is not None)
        swapped = run.flags.get("swapped")
        if swapped is not None and p == owner:      # Sleight Of Hand: the card back in the hand is told by the swap line itself
            public = [i for i in public if i != swapped["old"]]
        out += [t("narr.returns_poss_hand", title=by_id[i].title, poss=own) for i in public]
        # what the size of the hand does not explain by draws, public returns and discards went to the deck face
        # down (or, if the hand grew, came from the deck hidden: Read The Bones); no card does both
        net = len(st.hand) - was["hand"] + from_hand - draws - len(public)
        taken, to_deck = max(net, 0), max(-net, 0)
        if p == owner:
            to_deck = max(0, to_deck - len(run.flags.get("stacked_top") or ()))   # the bot put it on top of the deck itself
        if p != game.bot_player and run.label == table.WILDFIRE_START and game.fx.wildfire_card is not None:
            to_deck = 0       # the bot already took their Wildfire card and it was back in the hand before this run began: nothing went to the deck
        if taken > 0:
            out.append(tn("narr.from_deck", taken, poss=own))
        # the human's own return to the deck is done on the table: `on the table` already says it
        if to_deck > 0 and not (p != game.bot_player and any(n.get("op") == "return_to_deck" for n in table.notes(run))):
            where = (t("narr.hand_to_deck_poss", poss=own) if p == game.bot_player and owner != p
                     else t("narr.hand_to_deck"))
            out.append(tn("narr.return_n", to_deck, verb=return_verb, where=where))
    return out


def _turn(game, before: dict, run) -> list[str]:
    out = []
    gained = game.actions_left - before["actions"]
    free = game.free_attacks[len(before.get("free", ())):] if game.turn == before["turn"] else []     # the free actions to attack (Wyatt Earp)
    if game.turn == before["turn"] and gained > 0:          # the actions belong to whoever's turn it is
        verb = t("narr.v.gain." + ("bot" if game.turn == game.bot_player else "human"))
        if gained > len(free):
            out.append(tn("narr.gain_actions", gained - len(free), verb=verb))
        for target in free:
            out.append(t("narr.gain_free_on", verb=verb, fid=target) if target else tn("narr.gain_free", 1, verb=verb))
    spent = before["actions"] - game.actions_left
    if game.turn == before["turn"] and spent > 0 and run.flags.get("end_turn") is None:      # "spend an additional action"
        out.append(tn("narr.spend_actions", spent, verb=t("narr.v.spend." + ("bot" if game.turn == game.bot_player else "human"))))
    if run.flags.get("end_turn") is not None:
        out.append(t("narr.end_turn"))
    return out


def _statuses(game, before: dict) -> list[str]:
    out = []
    for st in game.fx.statuses[before["statuses"]:]:
        if "fid" in st:
            tag = f"narr.fstatus.{st['name']}"
            out.append(t(tag, fid=st["fid"], n=st.get("amount", 0)) if st["name"] in FIGHTER_STATUS_NAMES else st["name"])
            continue
        side = "bot" if st["player"] == game.bot_player else "human"
        tag = f"narr.status.{st['name']}.{side}"
        out.append(t(tag, n=st.get("amount", 0)) if has(tag) else st["name"])
    return out


def _combat(before: dict, flow) -> list[str]:
    if flow is None or flow.ctx is None:
        return []
    out = []
    for side in sorted(flow.ctx.cancelled | flow.late_cancelled):
        if side not in before["cancelled"]:
            card = flow.atk_card if side == "atk" else flow.def_card
            out.append(t("narr.cancels", title=card.title) if card is not None else t("narr.cancels_rival"))
    for side in sorted(flow.ctx.cancelled_after - flow.ctx.cancelled):
        if side not in before["cancelled_after"] and side not in before["cancelled"]:
            card = flow.atk_card if side == "atk" else flow.def_card
            out.append(t("narr.cancels_after", title=card.title) if card is not None else t("narr.cancels_after_rival"))
    for side in ("def", "atk"):
        card = flow.atk_card if side == "atk" else flow.def_card
        if card is None:
            continue
        if flow.printed_set.get(side) != before["printed"].get(side):     # "the value becomes N" / "ignore its value"
            out.append(t("narr.value_becomes", title=card.title, n=flow.printed_set[side]))
        else:
            out += [t("narr.value_delta", title=card.title, delta=f"{delta:+d}")
                    for delta, _ in flow.mods[side][before["mods"].get(side, 0):]]
    if flow.second_attack and flow.second_attack["value"] != before.get("second"):     # DOUBLE ATTACK: the second part was queued
        out.append(t("narr.second_attack", n=flow.second_attack["value"]))
    if flow.considered_won and flow.considered_won != before.get("won_by"):        # "you are considered to have won this combat"
        owner = flow.att.owner if flow.considered_won == "atk" else flow.tgt.owner
        out.append(t("narr.considered_won.bot" if owner == flow.game.bot_player else "narr.considered_won.human"))
    for fid, n in flow.damage_caps.items():
        if before.get("caps", {}).get(fid) != n:
            out.append(t("narr.damage_cap", n=n))
    for r in flow.redirects[before["redirects"]:]:
        to = r["to"].get("name") if isinstance(r["to"], dict) else None
        out.append(t("narr.redirects_to", to=to) if to else t("narr.redirects"))
    return out


def _join(titles) -> str:
    titles = list(titles)
    return titles[0] if len(titles) == 1 else ", ".join(titles[:-1]) + t("common.and") + titles[-1]
