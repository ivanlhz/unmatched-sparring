"""Lua builders for Little Red's Basket (docs/heroes/little-red-riding-hood.md, Table).

The Basket is a loose card of her bag that lies on its own SLOT next to her deck (Ivan 2026-11-27); the newest card of her discard pile lies ON it and
every other card of the pile lies in the pile. A card that comes to rest on another card may be merged by TTS into a Deck (and then it no longer answers to
its GUID, only its entry in the Deck's data does), and nothing here depends on whether it is: every reader and writer takes the cards that lie on the Basket
either as loose cards or as the entries of a Deck that contains the Basket.

  * `basket_read`: what lies on the Basket (the same Lua as the snapshot's `basketRows`).
  * `basket_settle`: the cards on the Basket that are not the top go to the pile; the top, when it lies elsewhere, comes onto the Basket.
  * `basket_aside`: before a restart, the Basket free of every Deck and back on its slot.

Same guards and registry as `lua_rosie`."""
from __future__ import annotations

from .lua import (BASKET_NEAR, BASKET_ROWS_LUA, _f, _guid, _i, _LOOSE_LUA, _ours_lua, _registered, lua_str)

LIFT = 0.5          # a card is laid this far above the Basket and falls onto it
DUMP_LIFT = 1.0     # and this far above the zone's centre when a card has to go "to the pile" and nobody said where


def _vec(v: tuple[float, float, float]) -> str:
    return f"Vector({_f(v[0])}, {_f(v[1])}, {_f(v[2])})"


@_registered
def basket_read(guid: str, spot: tuple[float, float, float]) -> str:
    """Read only: `{found, rows}`. `found` is true when the Basket (`guid`) lies within `BASKET_NEAR` of `spot`, loose or inside a Deck; `rows` are the
    other cards there, as `{id, guid}`, each loose card by its own GUID and each card of a Deck by its entry's."""
    return f"""-- sparring:basket_read
{BASKET_ROWS_LUA}return JSON.encode(basketRows({_guid(guid)}, {_f(spot[0])}, {_f(spot[2])}, {_f(BASKET_NEAR)}))
"""


@_registered
def basket_settle(guid: str, spot: tuple[float, float, float], rot: tuple[float, float, float], top: int | None,
                  evict: dict[int, tuple[float, float, float]], *, identity, id_range: tuple[int, int],
                  evict_rot_y: float, lift: tuple[str, int] | None = None, dump_zone: str | None = None,
                  dump_ids: tuple[int, ...] = ()) -> str:
    """Puts the Basket in order: the cards of the side that lie on it (`id_range` and the image of `identity`) and are not `top` go to the pile, each to
    the spot `evict` gives for its CardID (or, when `dump_zone` is given and the CardID is in `dump_ids`, to the centre of that zone: the human's pile has no grid), and `lift` =
    (GUID, CardID) is the top card when it lies elsewhere: it is taken from where it is (loose, or an entry of any Deck) and laid on the Basket,
    raised by `LIFT` so that it falls onto it. A card of the Basket that nobody said where to put (not in `evict`, not in `dump_ids`: for instance one the engine has not landed yet) is left. Instant (`setPosition`/`takeObject`). Returns
    `{found, moved, left, lifted}`: `found` is false when the Basket is not on its slot (nothing moves then)."""
    rows = ", ".join(f"[{_i(c)}]={{{_f(p[0])}, {_f(p[1])}, {_f(p[2])}}}" for c, p in sorted(evict.items()))
    keep = _i(top) if top is not None else "nil"
    lift_guid, lift_id = (lua_str(lift[0]), _i(lift[1])) if lift is not None else ("nil", "nil")
    dump = _guid(dump_zone) if dump_zone else "nil"
    allow = ", ".join(f"[{_i(c)}]=true" for c in sorted(dump_ids))
    return f"""-- sparring:basket_settle
{_ours_lua(identity, id_range)}{_LOOSE_LUA}{BASKET_ROWS_LUA}local G = {_guid(guid)}
local SPOT, ROT = {_vec(spot)}, {_vec(rot)}
local KEEP, EVICT, DUMP = {keep}, {{{rows}}}, {dump}
local ALLOW = {{{allow}}}
local found, moved, left, lifted = false, {{}}, {{}}, false
local items = {{}}
for _, o in ipairs(getObjects()) do
  if (o.type == "Card" or o.type == "Deck") and not o.held_by_color then
    local p = o.getPosition()
    if (p.x - SPOT.x) ^ 2 + (p.z - SPOT.z) ^ 2 <= {_f(BASKET_NEAR)} ^ 2 then
      if o.type == "Card" then
        if o.getGUID() == G then found = true
        elseif ours(o) then table.insert(items, {{id = o.getData().CardID, card = o}}) end
      else
        local data = o.getData()
        for _, c in ipairs(data.ContainedObjects or {{}}) do
          if c.GUID == G then found = true
          elseif cardOurs(c, data.CustomDeck) then table.insert(items, {{id = c.CardID, deck = o, guid = c.GUID}}) end
        end
      end
    end
  end
end
if not found then return JSON.encode({{found = false, moved = moved, left = left, lifted = false}}) end
local function pileSpot(id)
  local at = EVICT[id]
  if at ~= nil then return Vector(at[1], at[2], at[3]) end
  if DUMP ~= nil and ALLOW[id] then
    local z = getObjectFromGUID(DUMP)
    if z ~= nil then
      local c = z.getPosition()
      return Vector(c.x, {_f(2.0)} + {_f(DUMP_LIFT)}, c.z)
    end
  end
  return nil
end
local PILE_ROT = Vector(0, {_f(evict_rot_y)}, 0)
local topThere = false
for _, it in ipairs(items) do
  if it.id == KEEP then topThere = true end
  if it.id ~= KEEP then
    local at = pileSpot(it.id)
    if at == nil then
      table.insert(left, it.id)
    elseif it.card ~= nil then
      it.card.setRotation(PILE_ROT)
      it.card.setPosition(at)
      table.insert(moved, it.id)
    else
      local ok = pcall(function() it.deck.takeObject({{guid = it.guid, position = at, rotation = PILE_ROT, smooth = false}}) end)
      if ok then table.insert(moved, it.id) else table.insert(left, it.id) end
    end
  end
end
local LIFT_GUID, LIFT_ID = {lift_guid}, {lift_id}
if LIFT_GUID ~= nil and not topThere then
  local function fetch()
    local c = getObjectFromGUID(LIFT_GUID)
    if c ~= nil then
      if looseOurs(c) and c.getData().CardID == LIFT_ID then return c end
      return nil
    end
    for _, pile in ipairs(getObjects()) do
      if pile.type == "Deck" and not pile.held_by_color and not inHand(pile) then
        local data = pile.getData()
        for _, entry in ipairs(data.ContainedObjects or {{}}) do
          if entry.GUID == LIFT_GUID and entry.CardID == LIFT_ID and cardOurs(entry, data.CustomDeck) then
            local at = pile.getPosition()
            local ok, taken = pcall(function()
              return pile.takeObject({{guid = entry.GUID, position = Vector(at.x, at.y + 2, at.z), smooth = false}})
            end)
            if ok then return taken end
            return nil
          end
        end
      end
    end
  end
  local ok, card = pcall(fetch)
  if ok and card ~= nil then
    card.setRotation(ROT)
    card.setPosition(Vector(SPOT.x, SPOT.y + {_f(LIFT)}, SPOT.z))
    lifted = true
  end
end
return JSON.encode({{found = true, moved = moved, left = left, lifted = lifted}})
"""


@_registered
def basket_aside(guid: str, spot: tuple[float, float, float], rot: tuple[float, float, float], dump_zone: str | None = None,
                 near: float = BASKET_NEAR) -> str:
    """Leaves the Basket (`guid`) loose on `spot`, face up and turned `rot`, for a restart.

    A loose Basket within `near` of the spot is left alone (the cards lying on it stay: the restart gathers them from where they are). One that lies
    elsewhere is moved. One found inside a Deck is freed: when that Deck lies on the slot, the OTHER cards of the Deck are taken out onto the centre of the zone `dump_zone` (they
    are the top of her pile, and a Deck that holds a card that is nobody's is neither counted nor gathered by the restart), so the Basket stays where it
    is; when it lies elsewhere, the Basket itself is taken out onto the spot. Returns `{found, taken, moved}`: `found` is false when the Basket is nowhere
    (it was lost: the caller says so)."""
    zone = _guid(dump_zone) if dump_zone else "nil"
    return f"""-- sparring:basket_aside
local G = {_guid(guid)}
local SPOT = {_vec(spot)}
local ROT = {_vec(rot)}
local DUMP_ZONE = {zone}
local NEAR2 = {_f(near)} ^ 2
local function lay(card)
  card.setPosition(SPOT)
  card.setRotation(ROT)
end
local card = getObjectFromGUID(G)
if card ~= nil then
  local p = card.getPosition()
  if (p.x - SPOT.x) ^ 2 + (p.z - SPOT.z) ^ 2 <= NEAR2 then return JSON.encode({{found = true, taken = false, moved = false}}) end
  lay(card)
  return JSON.encode({{found = true, taken = false, moved = true}})
end
for _, o in ipairs(getObjects()) do
  local ok, inside = pcall(function()
    if o.type ~= "Deck" then return false end
    for _, c in ipairs(o.getData().ContainedObjects or {{}}) do
      if c.GUID == G then return true end
    end
    return false
  end)
  if ok and inside then
    local p = o.getPosition()
    if (p.x - SPOT.x) ^ 2 + (p.z - SPOT.z) ^ 2 <= NEAR2 then
      local others = {{}}
      for _, c in ipairs(o.getData().ContainedObjects or {{}}) do
        if c.GUID ~= G then table.insert(others, c.GUID) end
      end
      local dump = Vector(SPOT.x + 3, SPOT.y, SPOT.z)
      local z = DUMP_ZONE ~= nil and getObjectFromGUID(DUMP_ZONE) or nil
      if z ~= nil then
        local c = z.getPosition()
        dump = Vector(c.x, SPOT.y + {_f(DUMP_LIFT)}, c.z)
      end
      local taken = 0
      for _, g in ipairs(others) do
        local okt = pcall(function() o.takeObject({{guid = g, position = dump, rotation = ROT, smooth = false}}) end)
        if okt then taken = taken + 1 end
      end
      return JSON.encode({{found = true, taken = taken == #others, moved = taken > 0}})
    end
    local taken = o.takeObject({{guid = G, position = SPOT, rotation = ROT, smooth = false}})
    return JSON.encode({{found = true, taken = taken ~= nil, moved = true}})
  end
end
return JSON.encode({{found = false, taken = false, moved = false}})
"""
