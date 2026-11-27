"""Lua builders for Blackbeard's Treasury (docs/heroes/blackbeard.md, Table): the zone under the chest, the bot's moves and the count read back.

The Treasury is a Scripting zone the bot makes under the chest (`treasury_zone`). A doubloon whose CENTRE lies inside the zone's rectangle is the
Treasury's; every other doubloon on the table is Blackbeard's. The count is taken from the zone's own position and scale, not from
`zone.getObjects()`: TTS fills that list from physics triggers some frames after an object is moved (and it lists whatever merely touches the
zone), while the rectangle answers at once and the same way every time.

The three doubloons start as ONE object, a Custom_Token_Stack (`getQuantity()` 3). TTS has no way to change a stack's quantity, so a doubloon
leaves a stack with `takeObject`, which gives a new object with a NEW GUID that is still spawning when the script ends: it is laid at its final
place by `takeObject` itself and never touched again in that script, and the count is read back by a later message (`read_treasury`). Doubloons a
player drops on each other merge into a stack with another GUID. So a doubloon is whatever carries the nickname or the image of the stack
(`Coins`), never a list of GUIDs, and a stack counts by its quantity. One held by a player (`held_by_color`) is not on the table: it is not counted.

A separate module (like `lua_rosie`) that uses the same guards and registry (`lua._registered`)."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .lua import (BOX_ZONE_HEIGHT, BOX_ZONE_MARGIN, BOX_ZONE_Y, PANEL_NAME, PING_LEAD, TREASURY_ZONE_NAME, ZONE_LUA, _PINGER_LUA, _f, _guid, _guid_list, _i,
                  _registered, _seats_lua, lua_str)

ZONE_NAME = TREASURY_ZONE_NAME      # the zone carries this name: an earlier run's is found by it and Clean table removes it by it
COINS = 3                            # the doubloons of the game
COIN_STEP = 0.95                     # between two doubloons the bot lays inside the zone: side by side, never on each other (they would merge)
SLOT_NEAR = 0.6                      # a place with a doubloon this close (x, z) is taken
RISE = 0.5                           # a doubloon is let go this much above the table: it drops onto the chest
_IMAGE_KEY = re.compile(r"[0-9A-F]{40}|")
_SKIP_LUA = "{Deck = true, Card = true, Bag = true, Infinite = true, Block = true, Board = true, Hand = true, Scripting = true}"


@dataclass(frozen=True)
class Coins:
    """How the table tells the doubloons and where the Treasury is: the nickname, the GUID the stack has while it is whole, the 40-hex key of
    their image ("" for none), the Treasury zone (None when the bot made none) and the rectangle it was planned at, (centre x, centre z, half x,
    half z), which is what counts when the zone is not on the table."""
    name: str
    stack_guid: str
    image: str
    zone: str | None
    rect: tuple[float, float, float, float]


def _image(key: str) -> str:
    if not isinstance(key, str) or not _IMAGE_KEY.fullmatch(key):
        raise ValueError(f"image key: 40 upper-case hex digits expected, got {key!r}")
    return f'"{key}"'


def _finder_lua(name: str, guid: str, image: str) -> str:
    """`matches(o)`: `o` is the object with that GUID, nickname or image, and no deck, card, bag, board, zone or the bot's panel."""
    return f"""local skip = {_SKIP_LUA}
local function imageOf(o)
  local ok, custom = pcall(function() return o.getCustomObject() end)
  if ok and type(custom) == "table" and custom.image ~= nil then return string.upper(tostring(custom.image)) end
  return ""
end
local function matches(o, guid, name, image)
  local ok, hit = pcall(function()
    if skip[o.type] or o.getName() == {lua_str(PANEL_NAME)} then return false end
    if o.getGUID() == guid or o.getName() == name then return true end
    return image ~= "" and string.find(imageOf(o), image, 1, true) ~= nil
  end)
  return ok and hit
end
local NAME, SRC, IMAGE = {lua_str(name)}, {_guid(guid)}, {_image(image)}
"""


def _coins_lua(coins: Coins) -> str:
    """The Treasury's rectangle `R` (the zone's, else the planned one; `zone` is nil then) and the doubloons on the table: `inside` and
    `outside` are lists of `{o, qty}`, `nIn` and `nOut` their doubloons, `inHand` the ones a player holds (not counted)."""
    if not isinstance(coins, Coins):
        raise TypeError("Coins expected")
    cx, cz, hx, hz = coins.rect
    zone = "nil" if coins.zone is None else f"getObjectFromGUID({_guid(coins.zone)})"
    return _finder_lua(coins.name, coins.stack_guid, coins.image) + ZONE_LUA + f"""local zone = {zone}
if not isZone(zone) then zone = nil end
local R = {{x = {_f(cx)}, z = {_f(cz)}, hx = {_f(hx)}, hz = {_f(hz)}}}
if zone ~= nil then
  local p, s = zone.getPosition(), zone.getScale()
  R = {{x = p.x, z = p.z, hx = math.abs(s.x) / 2, hz = math.abs(s.z) / 2}}
end
local function inRect(p) return math.abs(p.x - R.x) <= R.hx and math.abs(p.z - R.z) <= R.hz end
local inside, outside, nIn, nOut, inHand = {{}}, {{}}, 0, 0, 0
for _, o in ipairs(getObjects()) do
  if matches(o, SRC, NAME, IMAGE) then
    local qty = 1
    pcall(function() local q = o.getQuantity() if type(q) == "number" and q > 1 then qty = q end end)
    if o.held_by_color ~= nil then
      inHand = inHand + qty
    elseif inRect(o.getPosition()) then
      inside[#inside + 1] = {{o = o, qty = qty}}
      nIn = nIn + qty
    else
      outside[#outside + 1] = {{o = o, qty = qty}}
      nOut = nOut + qty
    end
  end
end
"""


@_registered
def treasury_zone(candidates: list[str], tile_guid: str, *, tile_name: str, tile_image: str = "", spot: tuple[float, float],
                  size: tuple[float, float], recenter: bool = False, avoid: list[str] | tuple = ()) -> str:
    """Blackbeard's Treasury gets its Scripting zone under the chest, where the chest lies NOW (the Treasury tile: by GUID, else by nickname or
    image); if it is not on the table yet (still in the bag) the zone goes where Prepare lays it, `spot`. It is `size` (x, z), grown to the
    chest's own bounds plus `BOX_ZONE_MARGIN` if the chest is larger, and as high as the Box's and the discard zones'. The first of
    `candidates` that is a Scripting zone is used; else one named `ZONE_NAME` (an earlier run's whose GUID was never saved) is adopted, except
    the zones of `avoid`; else it is created and named. With `recenter` a zone the chest is not in is moved under it and sized again (a new
    game). Returns `{guid, status, tile, x, z}`: `status` is `found`, `moved`, `adopted`, `created` or `no_guid`; `tile` says whether the chest
    lies in the zone."""
    if not isinstance(candidates, (list, tuple)) or not isinstance(avoid, (list, tuple)):
        raise TypeError("GUID lists expected")
    return f"""-- sparring:treasury_zone
{_finder_lua(tile_name, tile_guid, tile_image)}{ZONE_LUA}local AVOID = {{}}
for _, g in ipairs({_guid_list(avoid)}) do AVOID[g] = true end
local tile = getObjectFromGUID(SRC)
if tile ~= nil and not matches(tile, SRC, NAME, IMAGE) then tile = nil end
if tile == nil then
  for _, o in ipairs(getObjects()) do
    if tile == nil and matches(o, SRC, NAME, IMAGE) and o.held_by_color == nil then tile = o end
  end
end
local at = {{x = {_f(spot[0])}, z = {_f(spot[1])}}}
local fx, fz = {_f(size[0])}, {_f(size[1])}
if tile ~= nil then
  local p = tile.getPosition()
  at = {{x = p.x, z = p.z}}
  pcall(function()
    local b = tile.getBounds().size
    fx, fz = math.max(fx, b.x + {_f(BOX_ZONE_MARGIN)}), math.max(fz, b.z + {_f(BOX_ZONE_MARGIN)})
  end)
end
local zone, status = nil, "found"
for _, g in ipairs({_guid_list(candidates)}) do
  local c = getObjectFromGUID(g)
  if isZone(c) then zone = c break end
end
if zone == nil then
  for _, c in ipairs(getObjects()) do
    if zone == nil and isZone(c) and not AVOID[c.getGUID()] and c.getName() == {lua_str(ZONE_NAME)} then zone, status = c, "adopted" end
  end
end
if zone == nil then
  zone = spawnObject({{type = "ScriptingTrigger", position = Vector(at.x, {_f(BOX_ZONE_Y)}, at.z), rotation = Vector(0, 0, 0),
                      scale = Vector(fx, {_f(BOX_ZONE_HEIGHT)}, fz)}})
  if zone ~= nil then zone.setScale(Vector(fx, {_f(BOX_ZONE_HEIGHT)}, fz)) end
  status = "created"
end
local guid = zone ~= nil and zone.getGUID() or nil
if guid == nil or guid == "" then return JSON.encode({{guid = "", status = "no_guid"}}) end
pcall(function() zone.setName({lua_str(ZONE_NAME)}) end)
local function holds()
  local p, s = zone.getPosition(), zone.getScale()
  return math.abs(at.x - p.x) <= math.abs(s.x) / 2 and math.abs(at.z - p.z) <= math.abs(s.z) / 2
end
local inside = holds()
if {"true" if recenter else "false"} and status ~= "created" and (not inside or math.abs(zone.getPosition().x - at.x) > 0.05 or math.abs(zone.getPosition().z - at.z) > 0.05) then
  zone.setPosition(Vector(at.x, {_f(BOX_ZONE_Y)}, at.z))
  zone.setRotation(Vector(0, 0, 0))
  zone.setScale(Vector(fx, {_f(BOX_ZONE_HEIGHT)}, fz))
  status, inside = "moved", true
end
return JSON.encode({{guid = guid, status = status, tile = tile ~= nil and inside, x = zone.getPosition().x, z = zone.getPosition().z}})
"""


@_registered
def set_doubloons(coins: Coins, treasury: int, held_spots: list[tuple[float, float, float]], seat_colors: list[str]) -> str:
    """Leaves exactly `treasury` doubloons inside the Treasury's rectangle and the rest outside, moving the fewest it can: nothing when the table
    already shows it. A doubloon that comes in is laid on a free place of a row of three across the chest (`COIN_STEP` apart, never on another);
    one that goes out, on a free place of `held_spots` (the row Blackbeard's rest in). Loose doubloons move first; a stack moves whole when all
    of it has to go, and gives up its doubloons one by one with `takeObject` when only some do (the new object is laid at its final place by
    `takeObject` and not touched again here: it is still spawning). With anything but three doubloons on the table (one missing, held by a
    player, or a fourth) NOTHING is moved (`refused`). The chest is pinged once when something moved. Returns `{zone, total, treasury, held,
    moved, in_hand, refused}`: `treasury` is what the rectangle holds once the moves land (`read_treasury` reads it back in a later message)."""
    if not isinstance(treasury, int) or isinstance(treasury, bool) or not 0 <= treasury <= COINS:
        raise ValueError(f"treasury 0-{COINS} expected")
    if not isinstance(held_spots, (list, tuple)) or len(held_spots) != COINS or not all(isinstance(p, (list, tuple)) and len(p) == 3 for p in held_spots):
        raise ValueError(f"{COINS} resting places (x, y, z) expected")
    spots = "{" + ", ".join(f"Vector({_f(p[0])}, {_f(p[1] + RISE)}, {_f(p[2])})" for p in held_spots) + "}"
    y = held_spots[0][1] + RISE
    return f"""-- sparring:set_doubloons
local seats = {_seats_lua(seat_colors)}
{_PINGER_LUA}{_coins_lua(coins)}local WANT = {_i(treasury)}
local total = nIn + nOut
if total ~= {COINS} then
  return JSON.encode({{zone = zone ~= nil, total = total, treasury = nIn, held = nOut, moved = 0, in_hand = inHand, refused = true}})
end
local OUT = {spots}
local IN = {{}}
for k = -1, 1 do
  if R.hx >= R.hz then IN[#IN + 1] = Vector(R.x + k * {_f(COIN_STEP)}, {_f(y)}, R.z)
  else IN[#IN + 1] = Vector(R.x, {_f(y)}, R.z + k * {_f(COIN_STEP)}) end
end
local taken = {{}}
for _, e in ipairs(inside) do taken[#taken + 1] = e.o.getPosition() end
for _, e in ipairs(outside) do taken[#taken + 1] = e.o.getPosition() end
local function place(slots)
  local pick = nil
  for _, s in ipairs(slots) do
    local free = true
    for _, p in ipairs(taken) do
      if math.abs(p.x - s.x) < {_f(SLOT_NEAR)} and math.abs(p.z - s.z) < {_f(SLOT_NEAR)} then free = false end
    end
    if free and pick == nil then pick = s end
  end
  pick = pick or slots[2]
  taken[#taken + 1] = pick
  return Vector(pick.x, pick.y, pick.z)
end
local moved = 0
local function shift(from, slots, n)
  table.sort(from, function(a, b) return a.qty < b.qty end)
  for _, e in ipairs(from) do
    if n <= 0 then break end
    if e.qty <= n then
      e.o.setPosition(place(slots))
      n, moved = n - e.qty, moved + e.qty
    else
      while n > 0 do
        local new = e.o.takeObject({{position = place(slots), smooth = false}})
        if new == nil then return n end
        n, moved = n - 1, moved + 1
      end
    end
  end
  return n
end
local short = 0
if WANT > nIn then short = shift(outside, IN, WANT - nIn)
elseif WANT < nIn then short = -shift(inside, OUT, nIn - WANT) end
if moved > 0 then
  local at = Vector(R.x, {_f(y)}, R.z)
  Wait.time(function() pcall(function() pinger().pingTable(at) end) end, {_f(PING_LEAD)})
end
return JSON.encode({{zone = zone ~= nil, total = total, treasury = WANT - short, held = total - WANT + short, moved = moved, in_hand = inHand}})
"""


@_registered
def read_treasury(coins: Coins) -> str:
    """Read only: how many doubloons lie inside the Treasury's rectangle (`treasury`), how many elsewhere on the table (`held`), their sum
    (`total`: three in a sound table), how many a player is holding (`in_hand`, in neither count), whether the zone is on the table (`zone`; the
    planned rectangle counts otherwise) and where the chest is, to ping it (`at`)."""
    return f"""-- sparring:read_treasury
{_coins_lua(coins)}return JSON.encode({{zone = zone ~= nil, total = nIn + nOut, treasury = nIn, held = nOut, in_hand = inHand, at = {{x = R.x, z = R.z}}}})
"""
