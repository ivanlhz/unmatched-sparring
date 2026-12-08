"""Bot AI with ISMCTS search: a substitute for `MedusaAI` with the same interface that `Session` and `sim` use
(`plan`, `execute`, `choose_defense`, `pick_ability_target`, `should_mulligan`, `choose_setup`, `take_turn`).

The search decides the turn's actions and the defense. The rest (start-of-turn ability, mulligan,
initial placement, and the decisions the engine delegates in mid-resolution: boost, Dash, Hounds, forced
discard, repositioning a Harpy) is still decided by the `MedusaAI` heuristic through composition.

Hook: `make_bot_ai(cfg)` reads `cfg["ai"]`; without the key (or "heuristic") it returns `MedusaAI`, with "ismcts"
it returns this class. `play.py` uses it with `--ai` / `--ai-time`. If the search fails, the decision falls back to `MedusaAI`
with a WARNING in the log instead of bringing the turn down.
"""
from __future__ import annotations

import logging
import random
import time
from dataclasses import replace

from .. import ai_double, ai_elektra, decision_log, enraged, tracks
from ..ai_medusa import GAZE, Act, MedusaAI, boost_effect_value, scheme_fighter
from ..cards import Card
from ..combat import is_medusa_card
from ..controller import Controller
from ..state import Fighter, Game
from .adapter import EngineState, EvalWeights, hero_weights, Knowledge, by_title, plan_frenzy, reach, sidekick_plan
from .defense import settle
from .adapter import search_attack_titles
from .plans import compare_plans
from .ismcts import ISMCTS, SearchConfig, SearchReport

DEFAULT_TIME_BUDGET = 1.5
log = logging.getLogger(__name__)


class IsmctsMedusa(Controller):
    revive_allies_only = True

    def __init__(self, me: int = 0, config: SearchConfig | None = None, weights: EvalWeights | None = None,
                 explicit: frozenset[str] = frozenset()):
        self.me = me
        self.config = config or SearchConfig(time_budget=DEFAULT_TIME_BUDGET)
        self.weights = weights or EvalWeights()
        self.explicit = explicit                                 # EvalWeights fields the configuration set: no hero profile overrides them
        self.heuristic = MedusaAI(me)
        self.last_report: SearchReport | None = None
        self.fallbacks = 0                                       # decisions that fell to the heuristic because of a failure
        self.journal = None                                      # decision_log.DecisionJournal, if the decisions are being written

    def reset(self) -> None:
        """New game (Restart): the last report is forgotten. What was seen of the rival's hand lives in the engine
        (`Game.players[me].known`) and the new game brings it empty."""
        self.last_report = None

    # ---------- what the search does not decide ----------
    def should_mulligan(self, game: Game, hand) -> bool:
        return self.heuristic.should_mulligan(game, hand)

    def choose_setup(self, game: Game, hand) -> dict[str, int]:
        return self.heuristic.choose_setup(game, hand)

    def pick_ability_target(self, game: Game) -> Fighter | None:
        return self.heuristic.pick_ability_target(game)

    def choose_move(self, game: Game, fighter: Fighter, steps: int, through_enemies: bool = False):
        return self.heuristic.choose_move(game, fighter, steps, through_enemies)

    def choose_placement(self, game: Game, fighter: Fighter, options: list[int]):
        return self.heuristic.choose_placement(game, fighter, options)

    def choose_discard(self, game: Game, player: int, n: int, reason: str):
        return self.heuristic.choose_discard(game, player, n, reason)

    def choose_combat_boost(self, game: Game, ctx):
        return self.heuristic.choose_combat_boost(game, ctx)

    def choose_effect(self, game: Game, req):
        return self.heuristic.choose_effect(game, req)

    # ---------- search ----------
    def _decide(self, root: EngineState, config: SearchConfig | None = None) -> list:
        """Root move and, if the action is decomposed into sub-moves, the following ones along the principal
        variation of the bot's tree; if the tree does not reach, it searches again from the intermediate state."""
        config = config or self.config
        search = ISMCTS(config)
        move, report = search.search(root, self.me)
        self.last_report = report
        chosen = [move]
        state = root.clone()
        # the walk also determinizes: the rival's real hand is never consulted, not even to see whether it defends
        state.determinize(self.me, random.Random(self.config.seed))
        state.apply(move)
        pv = search.principal_variation(self.me, start=move)[1:]
        while state.decision_pending() and state.player_to_move() == self.me:
            legal = state.legal_moves()
            if pv and pv[0] in legal:
                nxt = pv.pop(0)
            else:                       # rare: the tree did not reach; a short search from the intermediate state
                nxt, _ = ISMCTS(self._fallback_config(config)).search(state, self.me)
                pv = []
            chosen.append(nxt)
            state.apply(nxt)
        return chosen

    def _fallback_config(self, cfg: SearchConfig) -> SearchConfig:
        return replace(cfg, time_budget=cfg.time_budget / 4,
                       iterations=max(50, cfg.iterations // 4) if cfg.iterations is not None else None)

    def plan(self, game: Game) -> Act:
        before = self.last_report
        try:
            act = self._plan(game)
        except AssertionError:                 # the anti-cheating tripwires are not disguised as a search failure
            raise
        except Exception as exc:
            self._fell_back("plan")
            act = self.heuristic.plan(game)
            decision_log.emit(self, game, "plan", lambda: {**self.heuristic.plan_journal(act), "fallback": True, "error": repr(exc)})
            return act
        decision_log.emit(self, game, "plan", lambda: self._search_journal(
            {**decision_log.describe_act(act), **ai_double.journal_note(game, self.me, act)}, before))
        return act

    def _search_journal(self, chosen, before: SearchReport | None) -> dict:
        """The decision the search took, with every root alternative it weighed (visits and mean value), the chosen one flagged."""
        report = self.last_report if self.last_report is not before else None
        if report is None:
            return {"chosen": chosen, "alternatives": []}
        ranked = sorted(report.visits, key=lambda m: -report.visits[m])
        alternatives = [{"move": list(m), "visits": report.visits[m], "value": None if m not in report.values else round(report.values[m], 4),
                         **({"chosen": True} if m == report.move else {})} for m in ranked]
        return {"chosen": chosen, "alternatives": alternatives, "iterations": report.iterations, "elapsed": report.elapsed,
                "expected": report.plans[report.plans["selected"]] if report.plans else report.values.get(report.move),
                **({"plans": report.plans} if report.plans else {})}

    def _fell_back(self, what: str) -> None:
        self.fallbacks += 1
        log.warning("The ISMCTS search failed in %s; the MedusaAI heuristic decides.", what, exc_info=True)

    def knowledge(self, game: Game) -> Knowledge:
        """What look-at-the-hand effects showed, as the engine's KnownHand keeps it (already discounted)."""
        return Knowledge.from_game(game, self.me)

    def _plan(self, game: Game) -> Act:
        root = EngineState(game, observer=self.me, knowledge=self.knowledge(game), weights=hero_weights(self.weights, game.players[self.me].hero.slug, self.explicit))
        if not root.weights.turn_plans:
            return self.to_act(game, self._decide(root))
        started = time.perf_counter()
        timed = self.config.iterations is None
        deadline = started + self.config.time_budget if timed else None
        # An escape has to be judged at the end of both actions. Keep the waypoints and
        # concentrate visits within this turn when a counterattack could finish the game.
        hero = game.hero(self.me)
        danger = hero.hp <= 3 and bool(game.players[self.me].deck) and root.threat(self.me, urgent=True)[1] >= 0.25
        if danger:
            root.weights = replace(root.weights, lookahead=1.0, lethal_mix=1.0)
        cfg = replace(self.config, time_budget=self.config.time_budget * 0.85,
                      turn_horizon=danger, c_uct=0.2 if danger else self.config.c_uct)
        line = self._decide(root, cfg)
        report = self.last_report
        line, plans = compare_plans(root, line, cfg, deadline, tree_values=report.values if report else None)
        report.plans = plans
        if plans and plans["selected"] != "tree":
            report.move = line[0]
        report.elapsed = time.perf_counter() - started
        return self.to_act(game, line)

    def choose_second_defense(self, game: Game, attacker: Fighter, target: Fighter, value: int, card: Card) -> Card | None:
        """DOUBLE ATTACK: the second part's value is public, so there is nothing to sample: the heuristic's own choice against that exact
        value (the search would only re-play the first part). The journal says so."""
        chosen = self.heuristic.second_defense_choice(game, attacker, target, value, card)
        decision_log.emit(self, game, "defense", lambda: {**self.heuristic.defense_journal(attacker, target, card, chosen, second=value),
                                                          "via": "heuristic (exact second-attack value)"})
        return chosen

    def choose_defense_with_prediction(self, game: Game, attacker: Fighter, target: Fighter,
                                       attack_card: Card, number: int) -> Card | None:
        return self.choose_defense(game, attacker, target, attack_card, public_prediction=number)

    def choose_defense(self, game: Game, attacker: Fighter, target: Fighter,
                       attack_card: Card | None = None, *, public_prediction: int | None = None) -> Card | None:
        before = self.last_report
        self._overridden = False
        try:
            if public_prediction is None:
                card = self._choose_defense(game, attacker, target, attack_card)
            else:
                card = self._choose_defense(game, attacker, target, attack_card, public_prediction=public_prediction)
        except AssertionError:
            raise
        except Exception as exc:
            self._fell_back("defense")
            card = self.heuristic.choose_defense(game, attacker, target, attack_card)
            decision_log.emit(self, game, "defense", lambda: {**self.heuristic.defense_journal(attacker, target, attack_card, card),
                                                              "fallback": True, "error": repr(exc)})
            return card
        decision_log.emit(self, game, "defense", lambda: self._defense_search_journal(game, attacker, target, attack_card, card, before))
        return card

    def _defense_search_journal(self, game: Game, attacker: Fighter, target: Fighter, attack_card: Card | None, card: Card | None,
                                before: SearchReport | None) -> dict:
        chosen = {"card": None if card is None else card.title, "attacker": attacker.fid, "target": target.fid,
                  "attack_known": None if attack_card is None else attack_card.title,
                  **({"double_attack_cards_possible": titles} if (titles := ai_double.possible_double_titles(game, attacker.owner)) else {}),
                  **({"combat_ledger": self.last_report.ledger} if self.last_report is not before and self.last_report.ledger else {}),
                  **({"via": "snakeroot override (heuristic)"} if getattr(self, "_overridden", False) else {})}
        return self._search_journal(chosen, before)

    def _choose_defense(self, game: Game, attacker: Fighter, target: Fighter, attack_card: Card | None,
                        *, public_prediction: int | None = None) -> Card | None:
        root = EngineState(game, observer=self.me, knowledge=self.knowledge(game),
                           pending=(attacker.fid, target.fid, attack_card), public_prediction=public_prediction,
                           weights=hero_weights(self.weights, game.players[self.me].hero.slug, self.explicit))
        forced = ("defend", None)
        if root.legal_moves() == [forced]:
            # Record the only legal choice without walking any part of the
            # pending live combat (and without inventing search statistics).
            self.last_report = SearchReport(forced, 0, 0.0, {forced: 0})
            return None
        move = self._decide(root)[0]
        move = settle(root, self.last_report, move, self.config.seed)
        card = by_title(game.players[self.me].hand, move[1]) if move[1] is not None else None
        if ai_elektra.snakeroot_hand(game, self.me) is not None and any(c.title == ai_elektra.SNAKEROOT for c in game.players[self.me].hand):
            self.heuristic._choose_defense(game, attacker, target, attack_card)
            if ai_elektra.prefer_snakeroot(self.heuristic._defense_scores, None if card is None else card.title,
                                          ai_elektra.hand_is_free(game, self.me)):
                self._overridden = True
                return by_title(game.players[self.me].hand, ai_elektra.SNAKEROOT)
        return card

    def to_act(self, game: Game, chosen: list) -> Act:
        """From the chain of sub-moves to the `Act` that `execute` and the session understand."""
        hand = game.players[self.me].hand
        hero = game.hero(self.me)
        first = chosen[0]
        kind = first[0]
        # a sub-phase with a single option resolved itself and is not in the chain: it is rebuilt the same way as there
        sub = {m[0]: m for m in chosen[1:]}
        if kind == "attack":
            fighter = game.fighters[first[1]]
            titles = list(dict.fromkeys(c.title for c in hand if enraged.may_attack_with(game, self.me, c) and c.usable_by(fighter.name)
                                        and game.attack_card_reaches(fighter, game.fighters[first[2]], c)))
            if "attack_card" in sub:
                card=sub["attack_card"][2]
            else:
                # The adapter omits automatically resolved singleton steps. A
                # merely playable card can be reserved by the search (e.g.
                # Speak Three Times); reconstruct the same eligible singleton.
                allowed=search_attack_titles(game,self.me,fighter,game.fighters[first[2]],self.me)
                card=allowed[0] if len(allowed)==1 else titles[0]
            return Act("attack", fid=first[1], target=first[2], card=by_title(hand, card))
        if kind == "maneuver":
            boost = by_title(hand, first[1]) if first[1] is not None else None
            _, dest, policy = sub.get("place", ("place", hero.pos, "stay"))
            extra = game.planned_maneuver_extra(self.me, boost, public=True)
            plan = sidekick_plan(game, self.me, extra, policy, hero_dest=dest)
            if boost is not None and self._boost_is_idle(game, boost, dest, policy, plan):
                boost = None        # the same squares without the card: spending it is a pure loss (Elektra's 2nd maneuver, 12:08)
            return Act("maneuver", fid=hero.fid, moves=dict(((hero.fid, dest),) + plan), boost=boost)
        if kind == "scheme" and first[2] is not None:
            return Act("glance", fid=hero.fid, target=first[2], card=by_title(hand, first[1]))
        if kind == "scheme" and is_medusa_card(by_title(hand, first[1])):
            moves, spot = plan_frenzy(game, self.me, first[3])
            return Act("frenzy", fid=hero.fid, card=by_title(hand, first[1]), moves=moves, spot=spot)
        if kind == "scheme":        # D2: executed with the SyntheticChooser the search evaluated it with
            card = by_title(hand, first[1])
            return Act("scheme", fid=scheme_fighter(game, self.me, card).fid, card=card, variant=first[3])
        raise ValueError(f"move without an equivalent action: {chosen!r}")

    def _boost_is_idle(self, game: Game, boost: Card, dest: int, policy: str, plan) -> bool:
        """The maneuver ends on the very same squares without the boost (hero in reach of its plain move, every sidekick where the plan
        without the card puts it) and the card's BOOSTED WITH is worth nothing: the card stays in the hand."""
        hero = game.hero(self.me)
        if game.fx.hero_rule(self.me, "maneuver_boost_places_hero") or boost_effect_value(game, self.me, boost) > 0:
            return False
        bare = game.maneuver_bonus(self.me, public=True)
        if dest != hero.pos and dest not in reach(game, hero, hero.move + bare):
            return False
        return sidekick_plan(game, self.me, bare, policy, hero_dest=dest) == plan

    def execute(self, game: Game, act: Act) -> None:
        self.heuristic.execute(game, act)

    def take_turn(self, game: Game) -> None:
        target = self.pick_ability_target(game)
        if target:
            game.use_ability(self.me, GAZE, target)
        while tracks.turn_goes_on(game) and game.winner is None and game.hero(self.me).alive:
            self.execute(game, self.plan(game))


def make_bot_ai(cfg: dict, bot: int = 0):
    """Configuration flag, off by default: `"ai": "ismcts"` enables the search; `ai_time_budget` (s),
    `ai_iterations` (cap per decision, for tests) and `ai_seed` adjust it; `ai_eval` (an object with fields of
    `EvalWeights`) changes the evaluation weights."""
    kind = cfg.get("ai", "heuristic")
    if kind == "heuristic":
        return MedusaAI(bot)
    if kind == "ismcts":
        iters = cfg.get("ai_iterations")
        return IsmctsMedusa(bot, SearchConfig(time_budget=float(cfg.get("ai_time_budget", DEFAULT_TIME_BUDGET)),
                                              iterations=None if iters is None else int(iters),
                                              seed=int(cfg.get("ai_seed", 0))),
                            EvalWeights(**cfg.get("ai_eval", {})), frozenset(cfg.get("ai_eval_set", cfg.get("ai_eval", {}))))
    raise ValueError(f"unknown ai in the configuration: {kind!r} (heuristic | ismcts)")
