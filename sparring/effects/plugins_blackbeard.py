"""Blackbeard's doubloons, ransoms and the two cards that need more than the DSL (docs/heroes/blackbeard.md).

The three doubloons are two counters of Blackbeard's player (`ability.counters`): `doubloons` (the ones he holds) and `treasury`; they always
add up to 3. A RANSOM ("unless N") is an `optional` of the OPPONENT whose cost moves N doubloons from the Treasury to Blackbeard and whose `else`
is the effect line, so paying ignores that one line (Ivan 2026-11-22, BB1). `ops_core._counters_payable` is what makes the option not exist when the
Treasury holds fewer than N. `ransom_context` is what the panel and the bot see about the question.

  * `blackbeard:random_discard` (Avast Ye!, IMMEDIATELY): "Your opponent discards 1 random card unless 1 doubloon". The random card is drawn FIRST, so the
    opponent decides knowing which card it is: a bot's or a simulation's hand is drawn here; the table player's is placeholders, so the engine names a
    POSITION of their hand (the Ambush flow, `random_discard`) and they lay that card on their discard pile if they do not pay.
  * `blackbeard:queens_revenge` (Queen Anne's Revenge, DURING): the opponent pays any number of doubloons from 0 to the Treasury's stock, each going to
    Blackbeard and taking 2 off the card's value (never below 0). It works on an uncancelable card because it is a payment, not a cancellation.
"""
from __future__ import annotations

from ..i18n import plural, t
from . import table
from .model import EffectError
from .ops_core import OPS, _card_title, _random_positions_text, plugin
from .select import amount, counter_value, hand_size

HELD, TREASURY = "doubloons", "treasury"
QUEENS_STEP = 2                  # Queen Anne's Revenge: the value falls by this much for each doubloon the opponent pays


def stock(game, player: int, name: str) -> int:
    return counter_value(game, player, name)


def treasury_cost(cost: list[dict]) -> int:
    """How many doubloons an optional's cost takes from the Treasury (0 when it takes none: not a ransom)."""
    return sum(-int(c["delta"]) for c in cost if c["op"] == "counter" and c["name"] == TREASURY and int(c.get("delta", 0)) < 0)


def hand_cost(cost: list[dict]) -> int:
    """How many doubloons Blackbeard pays out of his own hand (the action at the start of his turn)."""
    return sum(-int(c["delta"]) for c in cost if c["op"] == "counter" and c["name"] == HELD and int(c.get("delta", 0)) < 0)


def pay_ransom(run, game, n: int) -> None:
    """`n` doubloons from the Treasury to Blackbeard."""
    OPS["counter"](run, game, {"op": "counter", "name": TREASURY, "delta": -n})
    OPS["counter"](run, game, {"op": "counter", "name": HELD, "delta": n})


def describe_effect(game, run, ops: list[dict]) -> dict:
    """What the ransom line would do, for the panel and for a bot to price: {"what": "damage", "amount": 3, "fighters": [fid, ...]}, "discard"
    (`cards`: the ids of the chosen card), "cancel", "heal", "action", "summon"."""
    for o in ops:
        kind = o["op"]
        if kind == "damage":
            from .select import fighter_candidates
            return {"what": "damage", "amount": amount(game, run, o["amount"]),
                    "fighters": [f.fid for f in fighter_candidates(game, run, o["target"])[0]]}
        if kind == "discard":
            cards = o["cards"]
            if isinstance(cards, str):
                from .select import card_ref
                return {"what": "discard", "cards": [c.card_id for c in card_ref(game, run, cards)]}
            return {"what": "random_discard"}
        if kind == "cancel_effects":
            from .ops_core import _cancellable_moments
            return {"what": "cancel", "moments": _cancellable_moments(game, run)}
        if kind == "heal":
            hero = game.hero(run.ctx.owner)
            return {"what": "heal", "amount": min(amount(game, run, o["amount"]), max(0, hero.max_hp - hero.hp))}      # what it would really heal
        if kind == "gain_action":
            return {"what": "action"}
        if kind == "if":
            return {"what": "summon", "defeated": any(f.name == "Sea Dog" and not f.alive for f in game.own(run.ctx.owner, alive_only=False))}
    return {"what": "other"}


def later_ransoms(game, run) -> list[dict]:
    """The ransom lines of the same list that are still to resolve after the `optional` being run (Scourge of the Seven Seas: three lines, one
    Treasury): [{"ransom": n, "effect": ...}, ...], so the opponent chooses among them with the Treasury in mind (`ai_blackbeard.ransom_pays`).
    Only the list the running `optional` is in (the top frame) is read: no card nests ransoms. A line is described before its turn, so one that
    needs something an earlier line binds (`$chosen`) cannot be and is named "other" (priced 0) instead of stopping the card."""
    frames = getattr(run, "frames", None)
    if not frames:
        return []
    top = frames[-1]
    out = []
    for o in run._ops_at(top.path)[top.idx + 1:]:
        n = treasury_cost(o.get("cost") or []) if o.get("op") == "optional" else 0
        if n:
            try:
                effect = describe_effect(game, run, o.get("else") or [])
            except (EffectError, KeyError, IndexError):
                effect = {"what": "other"}
            out.append({"ransom": n, "effect": effect})
    return out


def ransom_context(game, run, spec: dict) -> dict:
    """The extra of a RANSOM question (an `optional` whose cost takes doubloons from the Treasury): `ransom` is its price, `later` the ransom
    lines of the same card still to come."""
    n = treasury_cost(spec.get("cost") or [])
    if not n:
        return {}
    return {"ransom": n, "effect": describe_effect(game, run, spec.get("else") or []), "treasury": stock(game, run.ctx.owner, TREASURY),
            "later": later_ransoms(game, run)}


def note_ransom(game, run, payer: int, n: int, effect: dict | None) -> None:
    """A ransom is about to be paid by `payer` (call it BEFORE `pay_ransom`): the narration says which line the coin cancels (`effect`; None for
    Queen Anne's Revenge, which cancels nothing) and where the doubloons stand afterwards."""
    owner = run.ctx.owner
    run.flags.setdefault("ransoms", []).append({"payer": payer, "n": n, "effect": effect, "held": stock(game, owner, HELD) + n,
                                                "treasury": stock(game, owner, TREASURY) - n})


def ransom_lines(game, run) -> list[str]:
    """What each ransom paid in this run cancelled, said plainly: 'Pandora paga 1 doblon del Tesoro para que no se aplique: la curacion de Blackbeard
    (Blackbeard tiene 3, el Tesoro 0)'."""
    out = []
    for r in run.flags.get("ransoms", ()):
        key = "narr.ransom.queens" if r["effect"] is None else "narr.ransom.paid"
        out.append(t(key, who=game.hero(r["payer"]).name, n=plural(r["n"], "noun.doubloon"), line=_line_name(game, r["effect"], r["payer"]),
                     boss=game.hero(run.ctx.owner).name, held=r["held"], treasury=r["treasury"]))
    return out


def _line_name(game, effect: dict | None, payer: int) -> str:
    """The ransom line a coin cancels, as a noun phrase."""
    if effect is None:
        return ""
    what = effect["what"]
    if what == "random_discard" and payer == game.bot_player:      # the card the bot keeps is hidden from the human
        return t("narr.ransom.line.random_discard")
    if what == "damage":
        names = {fid: f.name for fid, f in game.fighters.items()}
        return t("narr.ransom.line.damage", amount=effect["amount"], who=", ".join(names.get(f, f) for f in effect["fighters"]))
    if what in ("discard", "random_discard") and effect.get("cards"):
        cards = game.cards_by_id(payer)
        return t("narr.ransom.line.discard", titles=", ".join(cards[i].title if i in cards else str(i) for i in effect["cards"]))
    if what == "summon":
        return t("narr.ransom.line.summon" if effect.get("defeated") else "narr.ransom.line.reposition")
    if what == "heal":
        return t("narr.ransom.line.heal", amount=effect["amount"])
    return t(f"narr.ransom.line.{what}" if what in ("action", "cancel", "random_discard", "discard") else "narr.ransom.line.else")


def choice_context(game, run, spec: dict) -> dict:
    """The extra of any question of Blackbeard's (`ops_core._choice_context` asks): a ransom, his action, or a Sea Dog repositioned."""
    return ransom_context(game, run, spec) or action_context(game, run, spec) or reposition_context(spec)


def reposition_context(spec: dict) -> dict:
    """"Summon a Sea Dog" with none defeated: the owner may move one of the living (Ivan 2026-11-22, BB2): `reposition` is where."""
    ops = spec.get("ops") or []
    if len(ops) != 1 or ops[0]["op"] != "place":
        return {}
    target, where = ops[0].get("target"), ops[0].get("where")
    if isinstance(target, dict) and target.get("name") == "Sea Dog" and isinstance(where, dict):
        return {"reposition": "zone" if "zone_of" in where else "any"}
    return {}


def action_context(game, run, spec: dict) -> dict:
    """The extra of the start-of-turn question: pay 1 doubloon to the Treasury for an action."""
    n = hand_cost(spec.get("cost") or [])
    if not n or treasury_cost(spec.get("cost") or []):
        return {}
    return {"doubloon_action": n, "held": stock(game, run.ctx.owner, HELD), "treasury": stock(game, run.ctx.owner, TREASURY)}


def coins_snapshot(game) -> dict:
    """{player: [doubloons held, doubloons in the Treasury]} of the players whose hero keeps doubloons, for the chat's before and after."""
    out = {}
    for player in (0, 1):
        if game.players[player].hero.slug == "blackbeard":
            out[str(player)] = [stock(game, player, HELD), stock(game, player, TREASURY)]
    return out


def coin_lines(game, before: dict, said: int = 0) -> list[str]:
    """What the doubloons did since `before` (a `coins_snapshot`): who holds how many now. Said by the chat, so the table player knows who holds how
    many (the bot moves the tokens itself and the live table is read back, where it wins: `session_blackbeard`). `said`: the doubloons that came
    to Blackbeard in ransoms the line already names (`ransom_lines`)."""
    parts = []
    for key, (held0, _) in (before or {}).items():
        held, treasury = coins_snapshot(game).get(key, (held0, 0))
        moved = held - said - held0
        if moved > 0:
            parts.append(t("narr.coins.in", n=plural(moved, "noun.doubloon"), held=held, treasury=treasury))
        elif moved < 0:
            parts.append(t("narr.coins.out", n=plural(-moved, "noun.doubloon"), held=held, treasury=treasury))
    return parts


# ---------------------------------------------------------------- Avast Ye!

@plugin("blackbeard:random_discard")
def _random_discard(run, game, spec):
    owner = run.ctx.owner
    victim = 1 - owner
    st = game.players[victim]
    n = int((spec.get("args") or {}).get("amount", 1))
    if hand_size(game, victim) <= 0 or not game.fx.can_force_discard(victim, owner):
        return
    physical = table.physical(game, victim)
    card = None if physical else run.random_sample(list(st.hand), 1)[0]
    which = _random_positions_text(game, run, victim, 1, _card_title(game, run)) if physical else None
    can_pay_it = stock(game, owner, TREASURY) >= n
    extra = {"ransom": n, "effect": {"what": "random_discard", **({"cards": [card.card_id]} if card is not None else {"which": which})},
             "treasury": stock(game, owner, TREASURY)}
    pays = can_pay_it and run.ask(game, "optional", victim, [True, False], 1, 1, "pay the ransom?", **extra)[0]
    if pays:
        game.fx.random_notice = None
        note_ransom(game, run, victim, n, extra["effect"])
        pay_ransom(run, game, n)
        return
    if not physical:
        game.discard_card(victim, card)
        return
    game.fx.whole_hand = False
    try:
        game.force_discard(victim, 1, which, owner)
    finally:
        game.fx.random_notice = None
    run.flags["physical_discard"] = True


# ---------------------------------------------------------------- Queen Anne's Revenge

@plugin("blackbeard:queens_revenge")
def _queens_revenge(run, game, spec):
    owner = run.ctx.owner
    victim = 1 - owner
    held = stock(game, owner, TREASURY)
    flow = getattr(run, "flow", None)
    combat = {} if flow is None or flow.ctx is None else {"atk": flow.ctx.atk_value, "dfn": flow.ctx.def_value, "target": flow.tgt.fid,
                                                         "queen_attacks": run.ctx.played_as == "attack"}
    paid = run.ask(game, "amount", victim, list(range(held + 1)), 1, 1, "doubloons to pay", queens=QUEENS_STEP, treasury=held,
                   **combat)[0] if held else 0
    if not paid:
        return
    note_ransom(game, run, victim, paid, None)
    pay_ransom(run, game, paid)
    OPS["modify_value"](run, game, {"op": "modify_value", "card": "this", "amount": -QUEENS_STEP * paid})
