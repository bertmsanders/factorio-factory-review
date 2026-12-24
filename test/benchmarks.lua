-- Builds one small factory on an empty map, for scripts/test-simulate.py --game.
-- It runs as a mod while "factorio --create" makes the map, so the factory is in the new save. The mod
-- isn't there any more when the save is simulated.
--
-- Each factory is invented, and so small that you can work out by hand what will happen to it.

local s, force
local left, top = 0, 0 -- where the factory goes

local function put(name, x, y, more)
  local e = more or {}
  e.name, e.position, e.force = name, {left + x, top + y}, e.force or "player"
  return assert(s.create_entity(e), "can't build " .. name)
end
local function ore(name, x, y, amount) put(name, x, y, {amount = amount, force = "neutral"}) end

-- A drill that drops its ore straight into a chest. With nothing researched it mines 30 iron ore a minute.
local function drill(x, y)
  put("electric-mining-drill", x, y, {direction = defines.direction.north})
  return put("steel-chest", x, y - 2)
end
local function field(x, y, amount)
  for dx = -1, 1 do for dy = -1, 1 do ore("iron-ore", x + dx, y + dy, amount) end end
end
-- Makes power out of nothing, and more than enough.
local function power(x, y)
  local e = put("electric-energy-interface", x, y)
  e.power_production, e.electric_buffer_size = 1e6, 1e8
  return e
end

local BUILD = {}

-- Two drills with ore for years. Nothing happens.
BUILD["steady"] = function()
  power(0, 5) put("substation", 4, 3)
  for x = 0, 8, 8 do field(x + 0.5, 0.5, 100000) drill(x + 0.5, 0.5) end
end

-- 300 ore at 30 a minute: gone after 10 minutes.
BUILD["ore"] = function()
  power(0, 5) put("substation", 4, 3)
  ore("iron-ore", 0.5, 0.5, 300) drill(0.5, 0.5)
end

-- 1,000 iron plates become 500 gears, and then it stops.
BUILD["stock"] = function()
  power(0, 5) put("substation", 4, 3)
  put("steel-chest", -3.5, 0.5).insert{name = "iron-plate", count = 1000}
  put("fast-inserter", -2.5, 0.5, {direction = defines.direction.west})
  put("assembling-machine-2", -0.5, 0.5).set_recipe("iron-gear-wheel")
  put("fast-inserter", 1.5, 0.5, {direction = defines.direction.west})
  put("steel-chest", 2.5, 0.5)
end

-- 12 full accumulators (60 MJ) and one drill (90 kW): the power lasts 11 minutes.
BUILD["power"] = function()
  put("substation", 4, 3)
  for i = 0, 11 do put("accumulator", 6 + 2 * (i % 4), 5 + 2 * math.floor(i / 4)).energy = 5e6 end
  field(0.5, 0.5, 100000) drill(0.5, 0.5)
end

-- Ten red science packs and one lab: automation is researched, and then nothing is left in the queue.
BUILD["research"] = function()
  power(0, 5) put("substation", 4, 3)
  local t = force.technologies["automation"]
  for _, earlier in pairs(t.prerequisites) do earlier.researched = true end
  put("lab", 0.5, 0.5).insert{name = "automation-science-pack", count = 20}
  force.add_research("automation")
end

-- Biters on their way to four chests that nobody defends.
BUILD["attack"] = function()
  local chests = {}
  for i = 1, 4 do chests[i] = put("wooden-chest", 2 * i, 0.5) end
  for i = 1, 8 do
    local biter = put("small-biter", 20 + 2 * i, 0.5, {force = "enemy"})
    biter.commandable.set_command{type = defines.command.attack, target = chests[(i - 1) % 4 + 1], distraction = defines.distraction.none}
  end
end

-- A ship without turrets on its way to Vulcanus. Asteroids break it. Needs Space Age.
BUILD["ship"] = function()
  force.unlock_space_location("vulcanus")
  local p = force.create_space_platform{name = "Test ship", planet = "nauvis", starter_pack = "space-platform-starter-pack"}
  p.apply_starter_pack()
  s = p.surface
  local tiles = {}
  for x = -10, 9 do for y = -10, 13 do tiles[#tiles + 1] = {name = "space-platform-foundation", position = {x, y}} end end
  s.set_tiles(tiles)
  power(6, 6) put("substation", 4, 4)
  for _, x in pairs{-5, 5} do
    local thruster = put("thruster", x, 16.5, {direction = defines.direction.north})
    for _, box in pairs{1, 2} do
      for _, c in pairs(thruster.get_fluid_box_pipe_connections(box)) do
        s.set_tiles{{name = "space-platform-foundation", position = c.target_position}}
        if s.can_place_entity{name = "infinity-pipe", position = c.target_position, force = "player"} then
          put("infinity-pipe", c.target_position.x, c.target_position.y).set_infinity_pipe_filter{name = box == 1 and "thruster-fuel" or "thruster-oxidizer", percentage = 1}
        end
      end
    end
  end
  p.schedule = {current = 2, records = {
    {station = "nauvis", wait_conditions = {{type = "time", ticks = 60, compare_type = "and"}}},
    {station = "vulcanus", wait_conditions = {{type = "time", ticks = 36000, compare_type = "and"}}}}}
  p.paused = false
end

-- All of them on one map, for the sample in example/. Too far apart for their power to connect.
BUILD["example"] = function()
  local home = s
  for name, at in pairs{steady = {0, 0}, ore = {-30, 0}, stock = {-30, 30}, power = {30, 0}, research = {0, 30}, attack = {-5, -42}, ship = {0, 0}} do
    s, left, top = home, at[1], at[2]
    BUILD[name]()
  end
end

script.on_init(function()
  s, force = game.surfaces[1], game.forces.player
  s.request_to_generate_chunks({0, 0}, 3)
  s.force_generate_chunk_requests()
  for _, e in pairs(s.find_entities_filtered{}) do if e.type ~= "character" then e.destroy() end end
  local tiles = {}
  for x = -48, 47 do for y = -48, 47 do tiles[#tiles + 1] = {name = "grass-1", position = {x, y}} end end
  s.set_tiles(tiles)
  BUILD["@BENCHMARK@"]()
end)
