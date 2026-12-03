"""Lua builders for Shredder's Foot soldiers (docs/heroes/shredder.md, Table).

A Foot soldier lies on a PATH: the line between two adjacent spaces, so the token rests at the middle of the two spaces' anchor points. The three
builders share the guards of `lua` (`_registered`, `_board_prelude`) and are used by `session_foot` / `session_translators`:

  place_foot    takes one more token from the stack in the owner's bag and lays it at the middle of a path (`takeObject` for a bag, an infinite bag
                or a stack of several, `clone` for a single token).
  read_foot     read only: every token on the table whose picture ends in the soldier's key, with the path whose middle is nearest in XZ and the
                distance to it. A stack of several is the supply, not a token on the board: it is only counted.
  remove_foot   takes the token nearest to the middle of a path off the table (back into the stack when it is there, destroyed otherwise);
                `{removed = false}` when none lies within `near` of it."""
from __future__ import annotations

from ..board import Board
from .lua import LIFT, _IMAGE_KEY, _board_prelude, _f, _guid, _i, _registered, lua_str

NEAR = 1.2           # a token this close (x, z) to the middle of a path is on that path


def _edge(board: Board, edge) -> tuple[int, int]:
    a, b = edge
    if a not in board.spaces or b not in board.spaces or b not in board.adj.get(a, ()):
        raise ValueError(f"not a path of the board: {edge!r}")
    return int(a), int(b)


def _mid_lua(a: int, b: int) -> str:
    return (f"local wa, wb = spaceWorld({_i(a)}), spaceWorld({_i(b)})\n"
            "local mid = Vector((wa.x + wb.x) / 2, (wa.y + wb.y) / 2, (wa.z + wb.z) / 2)\n")


def _key(image_key: str) -> str:
    if not isinstance(image_key, str) or not _IMAGE_KEY.fullmatch(image_key):
        raise ValueError(f"invalid image key {image_key!r}")
    return lua_str(image_key.upper())


@_registered
def place_foot(board: Board, source_guid: str, edge, board_guid: str | None = None) -> str:
    """Another Foot soldier from `source_guid` to the middle of the path `edge`. Returns `{taken: guid, moved: guid, via}`; `taken = false` when
    the source is not on the table or gives nothing."""
    a, b = _edge(board, edge)
    return "-- sparring:place_foot\n" + _board_prelude(board, board_guid) + f"""local src = getObjectFromGUID({_guid(source_guid)})
if src == nil or board == nil then return JSON.encode({{taken = false}}) end
{_mid_lua(a, b)}local pos = Vector(mid.x, mid.y + {_f(LIFT)}, mid.z)
local qty = 0
pcall(function() qty = src.getQuantity() or 0 end)
local new, via
if src.type == "Bag" or src.type == "Infinite" or src.type == "Deck" or qty > 1 then
  new = src.takeObject({{position = pos, smooth = false}})
  via = "takeObject"
else
  new = src.clone({{position = pos}})
  via = "clone"
end
if new == nil then return JSON.encode({{taken = false, via = via}}) end
return JSON.encode({{taken = new.getGUID(), moved = new.getGUID(), via = via}})
"""


@_registered
def read_foot(board: Board, image_key: str, board_guid: str | None = None) -> str:
    """Every Foot soldier token on the table: `{tokens = [{guid, a, b, dist}], stacks}` with `a`, `b` the ends of the nearest path and `dist` the
    distance from the token to its middle. `{no_board = true}` with no board."""
    paths = sorted({(min(a, c), max(a, c)) for a, near in board.adj.items() for c in near})
    rows = ", ".join(f"{{{_i(a)},{_i(b)}}}" for a, b in paths)
    return "-- sparring:read_foot\n" + _board_prelude(board, board_guid) + f"""if board == nil then return JSON.encode({{no_board = true}}) end
local KEY = {_key(image_key)}
local skip = {{Deck = true, Card = true, Bag = true, Infinite = true, Board = true, Hand = true, Scripting = true, Block = true}}
local mids = {{}}
for _, e in ipairs({{{rows}}}) do
  local wa, wb = spaceWorld(e[1]), spaceWorld(e[2])
  table.insert(mids, {{a = e[1], b = e[2], x = (wa.x + wb.x) / 2, z = (wa.z + wb.z) / 2}})
end
local out, stacks = {{}}, 0
for _, o in ipairs(getObjects()) do
  if not skip[o.type] then
    local ok, custom = pcall(function() return o.getCustomObject() end)
    local image = (ok and type(custom) == "table" and custom.image ~= nil) and string.upper(tostring(custom.image)) or ""
    if image ~= "" and string.find(image, KEY, 1, true) then
      local qty = 1
      pcall(function() qty = o.getQuantity() or 1 end)
      if qty > 1 then
        stacks = stacks + 1
      else
        local p = o.getPosition()
        local best, bd = nil, 1e18
        for _, m in ipairs(mids) do
          local d = (m.x - p.x) ^ 2 + (m.z - p.z) ^ 2
          if d < bd then best, bd = m, d end
        end
        if best ~= nil then
          table.insert(out, {{guid = o.getGUID(), a = best.a, b = best.b, dist = math.sqrt(bd)}})
        end
      end
    end
  end
end
return JSON.encode({{tokens = out, stacks = stacks}})
"""


@_registered
def remove_foot(board: Board, image_key: str, edge, stack_guid: str | None = None, near: float = NEAR,
                board_guid: str | None = None) -> str:
    """Takes the Foot soldier lying on the path `edge` off the table: into the stack `stack_guid` when it is on the table, destroyed otherwise.
    Returns `{removed = guid | false}`."""
    a, b = _edge(board, edge)
    stack = "nil" if stack_guid is None else f"getObjectFromGUID({_guid(stack_guid)})"
    return "-- sparring:remove_foot\n" + _board_prelude(board, board_guid) + f"""if board == nil then return JSON.encode({{removed = false}}) end
local KEY = {_key(image_key)}
local stack = {stack}
{_mid_lua(a, b)}local skip = {{Deck = true, Card = true, Bag = true, Infinite = true, Board = true, Hand = true, Scripting = true, Block = true}}
local best, bd = nil, {_f(near)} ^ 2
for _, o in ipairs(getObjects()) do
  if not skip[o.type] then
    local ok, custom = pcall(function() return o.getCustomObject() end)
    local image = (ok and type(custom) == "table" and custom.image ~= nil) and string.upper(tostring(custom.image)) or ""
    local qty = 1
    pcall(function() qty = o.getQuantity() or 1 end)
    if image ~= "" and qty <= 1 and string.find(image, KEY, 1, true) then
      local p = o.getPosition()
      local d = (mid.x - p.x) ^ 2 + (mid.z - p.z) ^ 2
      if d <= bd then best, bd = o, d end
    end
  end
end
if best == nil then return JSON.encode({{removed = false}}) end
local guid = best.getGUID()
if stack ~= nil and stack ~= best then
  stack.putObject(best)
else
  best.destruct()
end
return JSON.encode({{removed = guid}})
"""
