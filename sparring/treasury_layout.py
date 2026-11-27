"""Where Blackbeard's chest and his doubloons lie on the table (docs/heroes/blackbeard.md, Table).

Iván (27/11/2026) laid the table by hand and said "this is how everything must be initially for Blackbeard": the chest, the stack of doubloons and
the two Sea Dogs have MEASURED places, `token_slots` of data/tts/blackbeard.json (the human's are his; the bot's are their reflection from the bot's own
deck spot: x offsets flip, z offsets stay, yaw + 180). The chest no longer shares Pandora's Box slot. The Treasury is a Scripting zone made under
the chest (`lua_blackbeard.treasury_zone`), with the footprint of a card lying as the chest does; the doubloons inside it are the Treasury's and every
other doubloon is Blackbeard's. The ones he holds rest in a row of three places along z, centred on the stack's own place (the stack lies on the middle
one), outside the zone."""
from __future__ import annotations

from dataclasses import dataclass

from . import box_layout, table_layout
from .tts import lua
from .tts.hero_table import HeroTable

COIN_HALF = 0.45         # half the side a doubloon takes on the table (a Custom_Token at scale 0.35), with some air
COIN_STEP = 0.95         # between two doubloons of a row: side by side, never touching (stackable tokens laid on each other merge into a stack)
OBJECT_HALF = 1.3        # half the side of anything else the layout lays (a dial is the largest)


@dataclass(frozen=True)
class TreasurySpec:
    side: str                                              # "bot" or "human": who plays Blackbeard
    spot: tuple[float, float]                              # (x, z) of the chest and of the centre of the Treasury zone
    yaw: float                                             # the yaw the chest lies at
    size: tuple[float, float]                              # (x, z) sides of the zone
    y: float                                               # the height things rest at on that half
    coin_spots: tuple[tuple[float, float, float], ...]     # the three places of the doubloons Blackbeard holds
    crowded: bool = False                                  # the row of doubloons overlaps something laid on the table or lies off it

    chest_slot: table_layout.Slot | None = None            # where Prepare lays the chest
    stack_slot: table_layout.Slot | None = None            # and the whole stack of doubloons (the middle place of the row)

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
    """Where `side`'s chest, its zone and the row of loose doubloons go, from the measured `token_slots` of the hero's data; None for a hero with no
    Treasury or with no measured place for it on that side."""
    if table.treasury is None:
        return None
    chest = table_layout.own_token_slots(side, table, table.treasury.tile)
    stack = table_layout.own_token_slots(side, table, table.treasury.coins)
    if not chest or not stack:
        return None
    (x, y, z), (_, yaw, _) = chest[0].pos, chest[0].rot
    hx, hz = (v + lua.BOX_ZONE_MARGIN / 2 for v in box_layout.card_half(yaw))
    (sx, sy, sz) = stack[0].pos
    coin_spots = tuple((sx, sy, sz + COIN_STEP * k) for k in (-1, 0, 1))
    row = (sx, sz, COIN_HALF, COIN_HALF + COIN_STEP)
    obstacles = [*box_layout.hand_and_discard_rects(raw), (x, z, hx, hz), *_laid(raw, side, table)]
    crowded = box_layout.crowd(row, obstacles, box_layout.table_limits(raw)) > 0
    return TreasurySpec(side, (x, z), yaw, (2 * hx, 2 * hz), y, coin_spots, crowded, chest[0], stack[0])
