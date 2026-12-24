-- Records what happens while scripts/simulate.py runs a copy of a save ahead in time.
-- It only watches. The one thing that changes the factory is the file given with --change, which
-- scripts/simulate.py puts next to this one as change.lua.
--
-- It runs once a second of game time. Second 1 is the start: machines have no status on the very first tick.

local MINUTES, EVERY, CHANGE = @MINUTES@, @EVERY@, @CHANGE@ -- filled in by scripts/simulate.py
local change = CHANGE and require("change")

local out = {samples = {}, ships = {}, events = {}, lost = {}, rebuilt = {}, killed = {}, errors = {}}
local second = 0
local MOST_EVENTS = 5000 -- a long attack can destroy a lot

local function try(name, f)
  local ok, problem = pcall(f)
  if not ok then out.errors[name] = tostring(problem) end
end

local function names(values)
  local r = {}
  for name, value in pairs(values) do r[value] = name end
  return r
end
local STATUS, SHIP_STATE = names(defines.entity_status), names(defines.space_platform_state)

local function add(t, key, amount) t[key] = (t[key] or 0) + (amount or 1) end
local function minute() return math.floor((second - 1) / 6 + 0.5) / 10 end
local function short(x) return math.floor(x * 1000 + 0.5) / 1000 end

local function event(what, more)
  if #out.events >= MOST_EVENTS then out.events_left_out = true return end
  local e = more or {}
  e.what, e.minute = what, minute()
  out.events[#out.events + 1] = e
end

local function force() return game.forces.player end

-- Two platforms can have the same name, so they are told apart by their number.
local function key(platform) return "platform-" .. platform.index end

-- Everything in chests, including the ones robots use, landing pads and platform hubs.
local INVENTORY = {
  ["container"] = defines.inventory.chest, ["logistic-container"] = defines.inventory.chest,
  ["cargo-landing-pad"] = defines.inventory.cargo_landing_pad_main, ["space-platform-hub"] = defines.inventory.hub_main,
}
local function stored(surface)
  local r = {}
  for kind, inventory in pairs(INVENTORY) do
    for _, e in pairs(surface.find_entities_filtered{type = kind, force = force()}) do
      local held = e.get_inventory(inventory)
      for _, stack in pairs(held and held.get_contents() or {}) do add(r, stack.name, stack.count) end
    end
  end
  return r
end

-- {"machine|what it makes|status" = how many}
local function machines(surface)
  local r = {}
  for _, e in pairs(surface.find_entities_filtered{type = {"assembling-machine", "furnace", "rocket-silo"}, force = force()}) do
    local recipe = e.get_recipe()
    if not recipe and e.type == "furnace" then recipe = e.previous_recipe and e.previous_recipe.name end
    if recipe and type(recipe) ~= "string" then recipe = recipe.name end
    add(r, e.name .. "|" .. (recipe or "") .. "|" .. (STATUS[e.status] or "unknown"))
  end
  for _, e in pairs(surface.find_entities_filtered{type = "mining-drill", force = force()}) do
    add(r, e.name .. "|" .. (e.mining_target and e.mining_target.name or "") .. "|" .. (STATUS[e.status] or "unknown"))
  end
  for _, e in pairs(surface.find_entities_filtered{type = {"lab", "reactor", "generator", "boiler", "electric-turret", "roboport", "asteroid-collector", "inserter", "pump"}, force = force()}) do
    add(r, e.name .. "||" .. (STATUS[e.status] or "unknown"))
  end
  return r
end

-- Joined tanks share their fluid, so each group counts once.
local function tanks(surface)
  local r, seen = {}, {}
  for _, e in pairs(surface.find_entities_filtered{type = "storage-tank", force = force()}) do
    local group = e.has_fluid_segment(1) and e.get_fluid_segment_id(1)
    if not (group and seen[group]) then
      if group then seen[group] = true end
      local fluid = group and e.get_fluid_segment_fluid(1) or e.get_fluid(1)
      if fluid then
        local t = r[fluid.name] or {amount = 0, capacity = 0}
        t.amount = t.amount + fluid.amount
        t.capacity = t.capacity + (group and e.get_fluid_segment_capacity(1) or e.get_fluid_capacity(1))
        r[fluid.name] = t
      end
    end
  end
  return r
end

local function accumulators(surface)
  local count, charge, most = 0, 0, 0
  for _, e in pairs(surface.find_entities_filtered{type = "accumulator", force = force()}) do
    count, charge, most = count + 1, charge + e.energy, most + e.electric_buffer_size
  end
  if count > 0 then return {count = count, charge = short(charge / most)} end
end

local function turrets(surface)
  local r = {count = 0, rounds = 0, empty = 0}
  for _, e in pairs(surface.find_entities_filtered{type = "ammo-turret", force = force()}) do
    local rounds = 0
    for _, stack in pairs(e.get_inventory(defines.inventory.turret_ammo).get_contents()) do rounds = rounds + stack.count end
    r.count, r.rounds = r.count + 1, r.rounds + rounds
    if rounds == 0 then r.empty = r.empty + 1 end
  end
  if r.count > 0 then return r end
end

-- Ore the drills can reach. Two drills often share a tile, so each tile counts once.
local function ore(surface)
  local r, seen = {}, {}
  for _, drill in pairs(surface.find_entities_filtered{type = "mining-drill", force = force()}) do
    local p, reach = drill.position, drill.prototype.get_mining_drill_radius(drill.quality)
    for _, tile in pairs(surface.find_entities_filtered{type = "resource", area = {{p.x - reach, p.y - reach}, {p.x + reach, p.y + reach}}}) do
      local key = tile.position.x .. "," .. tile.position.y
      if not seen[key] and not tile.prototype.infinite_resource then
        seen[key] = true
        add(r, tile.name, tile.amount)
      end
    end
  end
  return r
end

-- Drills with nothing left: {x, y, what it is}
local function finished_drills(surface)
  local r = {}
  for _, e in pairs(surface.find_entities_filtered{type = "mining-drill", force = force()}) do
    if e.status == defines.entity_status.no_minable_resources then r[#r + 1] = {e.position.x, e.position.y, e.name} end
  end
  return r
end

-- A list that is the same length every time, without tables the game may change later.
local function ship(platform)
  local surface, guns = platform.surface, turrets(platform.surface) or {count = 0, rounds = 0, empty = 0}
  return {
    minute = minute(), state = SHIP_STATE[platform.state], at = platform.space_location and platform.space_location.name,
    tiles = surface.count_tiles_filtered{name = "space-platform-foundation"}, buildings = surface.count_entities_filtered{force = force()},
    turrets = guns.count, rounds = guns.rounds, empty = guns.empty,
  }
end

local function sample(edge)
  local r = {minute = minute(), surfaces = {}}
  for _, surface in pairs(game.surfaces) do
    try("surface " .. surface.name, function()
      local items, fluids = force().get_item_production_statistics(surface), force().get_fluid_production_statistics(surface)
      local s = {
        made = items.input_counts, used = items.output_counts, fluids_made = fluids.input_counts, fluids_used = fluids.output_counts,
        stored = stored(surface), machines = machines(surface), tanks = tanks(surface), accumulators = accumulators(surface), turrets = turrets(surface),
        platform = surface.platform and surface.platform.name, finished_drills = finished_drills(surface),
      }
      if edge then s.ore = ore(surface) end -- slower, and only the start and the end matter
      r.surfaces[surface.name] = s
    end)
  end
  try("research", function()
    local f = force()
    r.research = {current = f.current_research and f.current_research.name, progress = short(f.research_progress), queue = #f.research_queue}
  end)
  out.samples[#out.samples + 1] = r
end

local function write() helpers.write_file("simulation.json", helpers.table_to_json(out)) end

script.on_nth_tick(60, function()
  if out.done then return end
  second = second + 1
  local passed = second - 1
  if passed == 0 then
    out.game = {tick = game.tick, seed = tostring(game.surfaces[1].map_gen_settings.seed), mods = script.active_mods}
    sample(true)
    if change then
      local ok, problem = pcall(change)
      if not ok then
        -- The game would run on to the end, so scripts/simulate.py looks for this file and stops it.
        helpers.write_file("change-failed.txt", tostring(problem))
        out.done = true
        return
      end
    end
  elseif passed >= MINUTES * 60 then
    sample(true)
    out.done = true
    write()
  elseif passed % (EVERY * 60) == 0 then
    sample(false)
  end
  if passed % 30 == 0 and not out.done then
    for _, platform in pairs(force().platforms) do
      try("platform " .. platform.name, function()
        if not (platform.hub and platform.hub.valid) then return end
        local s = out.ships[key(platform)] or {log = {}}
        out.ships[key(platform)] = s
        s.name = platform.name
        s.log[#s.log + 1] = ship(platform)
      end)
    end
  end
  if passed % 60 == 0 then helpers.write_file("progress.txt", tostring(minute())) end
end)

script.on_event(defines.events.on_entity_died, function(e)
  local lost = e.entity
  if lost.force.name == "player" then
    add(out.lost, lost.surface.name .. "|" .. lost.name)
    event("lost", {name = lost.name, surface = lost.surface.name, x = lost.position.x, y = lost.position.y, by = e.cause and e.cause.valid and e.cause.name or nil})
  elseif lost.force.name == "enemy" then
    add(out.killed, lost.surface.name .. "|" .. lost.name)
  end
end)

script.on_event({defines.events.on_robot_built_entity, defines.events.on_space_platform_built_entity}, function(e)
  add(out.rebuilt, e.entity.surface.name .. "|" .. e.entity.name)
end)
script.on_event(defines.events.on_player_died, function() event("player died") end)
script.on_event(defines.events.on_research_finished, function(e) event("research finished", {name = e.research.name, level = e.research.level}) end)
script.on_event(defines.events.on_rocket_launched, function(e) event("rocket launched", {surface = e.rocket.surface.name}) end)
script.on_event(defines.events.on_space_platform_changed_state, function(e)
  local p = e.platform
  event("ship", {ship = key(p), name = p.name, from = SHIP_STATE[e.old_state], to = SHIP_STATE[p.state], at = p.space_location and p.space_location.name})
end)
