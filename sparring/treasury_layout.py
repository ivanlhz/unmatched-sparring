"""Where Blackbeard's chest and his doubloons lie on the table (docs/heroes/blackbeard.md, Table).

Iván (27/11/2026): the Treasury tile (the chest) goes "at the same position we had Pandora's Box deck", so its place IS `box_layout.box_place`
of its side: the left of the deck seen from the seat for the human, the Box's fall-back beside the deck for the bot. The Treasury is a Scripting
zone made under the chest (`lua_blackbeard.treasury_zone`), with the footprint the Box's zone has in that slot; the doubloons inside it are the
Treasury's and every other doubloon is Blackbeard's. The ones he holds rest in a row of three places of their own, `COIN_GAP` outside the zone, on
the first side of the chest that is free of what is laid on the table (`spec`). Nothing here is measured: it all follows config/table.json."""
from __future__ import annotations

from dataclasses import dataclass

from . import box_layout, table_layout
from .tts import lua
from .tts.hero_table import HeroTable

COIN_HALF = 0.45         # half the side a doubloon takes on the table (a Custom_Token at scale 0.35), with some air
COIN_STEP = 0.95         # between two doubloons of a row: side by side, never touching (stackable tokens laid on each other merge into a stack)
COIN_GAP = 0.4           # between the Treasury zone and the row of the doubloons Blackbeard holds
TABLE_Y = 1.7            # the height things rest at when the layout has no dial slot to read it from
OBJECT_HALF = 1.3        # half the side of anything else the layout lays (a dial is the largest)


@dataclass(frozen=True)
class TreasurySpec:
    side: str                                              # "bot" or "human": who plays Blackbeard
    spot: tuple[float, float]                              # (x, z) of the chest and of the centre of the Treasury zone
    yaw: float                                             # the yaw cards lie at upright for that seat (the chest lies turned half a turn from it, like the hero's other tokens)
    size: tuple[float, float]                              # (x, z) sides of the zone
    y: float                                               # the height things rest at on that half
    coin_spots: tuple[tuple[float, float, float], ...]     # the three places of the doubloons Blackbeard holds
    crowded: bool = False                                  # no side of the chest was free for that row: it lies where it overlaps least

    @property
    def rotation(self) -> tuple[float, float, float]:
        return 0.0, (self.yaw + 180.0) % 360, 0.0

    @property
    def rect(self) -> tuple[float, float, float, float]:
        """(centre x, centre z, half x, half z) of the Treasury zone as planned."""
        return self.spot[0], self.spot[1], self.size[0] / 2, self.size[1] / 2

    @property
    def coins_rect(self) -> tuple[float, float, float, float]:
        """(x min, x max, z min, z max) of the row of the doubloons Blackbeard holds."""
        xs, zs = [p[0] for p in self.coin_spots], [p[2] for p in self.coin_spots]
        return min(xs) - COIN_HALF, max(xs) + COIN_HALF, min(zs) - COIN_HALF, max(zs) + COIN_HALF


def _rect_of(slot: table_layout.Slot, role: str) -> box_layout.Rect:
    if role in ("deck", "character_card"):
        return slot.pos[0], slot.pos[2], *box_layout.card_half(slot.rot[1])
    return slot.pos[0], slot.pos[2], OBJECT_HALF, OBJECT_HALF


def _laid(raw: dict, side: str, table: HeroTable) -> list[box_layout.Rect]:
    """What lies on the table besides the chest and the doubloons: everything of Blackbeard's own half as the gate lays it, every slot the other
    half declares (whoever sits there), his character card, and the combat and ONGOING boxes."""
    out = [_rect_of(p.slot, p.role) for p in table_layout.base_plan(raw, side, table).placements]
    other = table_layout.SIDES[1 - table_layout.SIDES.index(side)]
    for role, slots in table_layout.slots(raw, other).items():
        out += [_rect_of(s, role) for s in (slots if isinstance(slots, list) else [slots])]
    card = table_layout.character_slot(raw, side)
    if card is not None:
        out.append(_rect_of(card, "character_card"))
    w, d = lua.CARD_SIZE
    for key in ("bot_card_spot", "human_card_spot", "bot_ongoing_spot", "human_ongoing_spot"):
        spot = raw.get(key)
        if spot:
            out.append((float(spot[0]), float(spot[-1]), w / 2, d / 2))
    return out


def spec(raw: dict, side: str, table: HeroTable) -> TreasurySpec | None:
    """Where `side`'s chest, its zone and the row of loose doubloons go; None for a hero with no Treasury or a table whose deck spot is not known."""
    if table.treasury is None:
        return None
    geo = box_layout.seat_geo(raw, side, len(table.fighters))
    place = box_layout.box_place(raw, side, geo)
    if place is None:
        return None
    x, z, yaw = place
    hx, hz = (v + lua.BOX_ZONE_MARGIN / 2 for v in box_layout.card_half(yaw))
    dial = table_layout.slots(raw, side).get("dial")
    y = dial.pos[1] if isinstance(dial, table_layout.Slot) else TABLE_Y
    obstacles = [*box_layout.hand_and_discard_rects(raw), (x, z, hx, hz), *_laid(raw, side, table)]
    limits = box_layout.table_limits(raw)
    left = geo.left
    best = None
    for ux, uz in (left, (-left[0], -left[1]), (-geo.down[0], -geo.down[1]), geo.down):
        reach = abs(ux) * hx + abs(uz) * hz + COIN_GAP + COIN_HALF
        cx, cz = x + ux * reach, z + uz * reach
        px, pz = abs(uz), abs(ux)                                 # the row runs across the way out of the chest
        row = (cx, cz, COIN_HALF + px * COIN_STEP, COIN_HALF + pz * COIN_STEP)
        area = box_layout.crowd(row, obstacles, limits)
        if best is None or area < best[0]:
            best = (area, tuple((cx + px * COIN_STEP * k, y, cz + pz * COIN_STEP * k) for k in (-1, 0, 1)))
        if area == 0:
            break
    return TreasurySpec(side, (x, z), yaw, (2 * hx, 2 * hz), y, best[1], best[0] > 0)
