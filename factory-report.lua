-- factory-report.lua: dumps the state of a Factorio factory to a JSON file.
--
-- This is the file to edit. The game's console needs it on one line, so
-- scripts/build.py strips the comments and joins it into
-- factory-report-command.txt:
--   scripts/build.py --copy    build and copy it, ready to paste
--   scripts/test.py            build and test it against a mock of the game
-- scripts/report.py runs this file as it is, in a temporary mod on a copy of a save.
-- Comments must start with two dashes; [[ ]] strings and comments aren't supported.
--
-- WHAT IT DOES
--   Reads the state of the factory and writes it to
--   script-output/factory-report.json. It only reads: it never builds, removes or
--   changes anything in the game. Running it as a /c command does turn off
--   achievements in that save, so only run it in a copy of the save.
--
-- HOW IT IS ORGANISED
--   1. Setup and helpers
--   2. Game, research, rocket launches and players
--   3. One pass over each surface (planet or platform), in sections:
--        pollution, evolution, platform, ship, crafting, outputs, mining, ore,
--        defense, combat, built, patches, buildings (damage, belts, frozen), other, tanks,
--        nuclear, accumulators, electric, logistics, labs, storage, silos, trains,
--        spoilage, circuit, combinators, requests, reserves,
--        items (with quality and history), fluids
--   4. Recipes nothing makes, and rocket capacities
--   5. Write the file
--
-- COMMON SHORT NAMES
--   R       the whole report             S       the current surface's part of it
--   s       the current surface          e       an entity (a placed building)
--   g       a group of like entities     p       a position (or a product)
--   ok...   "did that read work?"        prop    safe read of a field
--   inc     add to a counter             call    safe call of a method
--
-- KNOWN LIMITS
--   - Safe reads hide fields that a game update removes: the value is just missing.
--     After an update, check the fields against the API docs (see "fluids" below).
--   - A belt lane that is full looks the same whether it moves or stands still.

-- ============================================================================
-- 1. Setup and helpers
-- ============================================================================
-- Everything collected goes into R, which becomes the JSON file.
local R = {
  errors = {},
  notes = "item/fluid rates are per minute; *_max values are theoretical capacity at 100% uptime, net of any ingredient the recipe also produces; electric values are watts",
}

-- The player's side. Falls back to "player" when run without a player.
local force = game.player and game.player.force or game.forces.player

-- Safe read of o[k]. The game raises an error for a field that does not exist,
-- so this returns nil instead. The catch: a removed field looks like "no value".
local function prop(o, k)
  local ok, v = pcall(function() return o[k] end)
  if ok then
    return v
  end
  return nil
end

-- Safe method call. Returns true plus the results, or false plus the error.
local function call(o, k, ...)
  local a = {...}
  return pcall(function() return o[k]((table.unpack or unpack)(a)) end)
end

-- Runs one section of the report. If it fails, the error is noted in R.errors and
-- the other sections still run.
--
-- HOST only exists in the installable mod (mod/control.lua). Its defer() runs the
-- section in a later tick, in the same order, so the game doesn't freeze. Anything
-- that needs a section's result must therefore be in a section itself.
local function try(label, f)
  local function run()
    local ok, err = pcall(f)
    if not ok then
      table.insert(R.errors, label .. ": " .. tostring(err))
    end
  end
  if HOST then
    HOST.defer(run)
  else
    run()
  end
end

-- Adds n (default 1) to the counter t[k].
local function inc(t, k, n)
  t[k] = (t[k] or 0) + (n or 1)
end

-- Rounds a number for the parts of the report that hold many. The game writes 49.9 as
-- 49.89999999999999857891452847979962825775146484375, but a multiple of 1/16 stays short.
-- Small numbers get finer steps, so that a rate of one an hour isn't lost.
local function short(x)
  if x >= 1000 then
    return math.floor(x + 0.5)
  end
  local n = x < 1 and 4096 or x < 10 and 256 or 16
  return math.floor(x * n + 0.5) / n
end

-- Status numbers to names, e.g. 1 -> "working".
local ST = {}
for k, v in pairs(defines.entity_status) do
  ST[v] = k
end

-- The same for space platform states.
local PS = {}
if defines.space_platform_state then
  for k, v in pairs(defines.space_platform_state) do
    PS[v] = k
  end
end

-- And for trains and rocket silos.
local TS, RS = {}, {}
for k, v in pairs(defines.train_state or {}) do
  TS[v] = k
end
for k, v in pairs(defines.rocket_silo_status or {}) do
  RS[v] = k
end

-- Time windows for production statistics (one minute, ten minutes, one hour).
local FP = defines.flow_precision_index

-- All visible quality levels. Item statistics are kept per quality.
local QUALS = {}
for qn, qp in pairs(prototypes.quality) do
  if not qp.hidden then
    table.insert(QUALS, qn)
  end
end

-- Quality name of an entity.
local function qname(e)
  local q = prop(e, "quality")
  return q and q.name or "normal"
end

-- Status name of an entity, e.g. "working" or "full_output".
local function stat(e)
  local v = prop(e, "status")
  return v and (ST[v] or tostring(v)) or "n/a"
end

-- Inventory numbers. The input slot's name has changed between game versions, so
-- take whichever exists (crafter_input in 2.1).
local INV = defines.inventory
local INV_IN = INV.crafter_input or INV.assembling_machine_input or INV.furnace_source

-- Statuses that mean "waiting for ingredients".
local STARVED = {
  item_ingredient_shortage = true,
  no_ingredients = true,
  fluid_ingredient_shortage = true,
}

-- Quality given either as a name or as an object.
local function qstr(q)
  return type(q) == "string" and q or (q and q.name) or "normal"
end

-- Inventory contents as {item name = count}, adding all qualities together.
local function contents(inv)
  local t = {}
  if inv then
    for _, it in pairs(inv.get_contents()) do
      inc(t, it.name, it.count)
    end
  end
  return t
end

-- Fluids in an entity as {fluid name = amount}, or nil if they cannot be read.
-- Without this check, a game update that changed the method would make every tank look
-- empty and every starved machine look short of its fluid. A failure is reported once
-- in R.errors instead. (Factorio 2.1 did remove the older "fluidbox" field.)
local FLUID_ERR = false

local function fluids(e)
  local ok, c = call(e, "get_fluid_contents")
  if ok and type(c) == "table" then
    local t = {}
    for n, a in pairs(c) do
      inc(t, n, a)
    end
    return t
  end
  if not FLUID_ERR then
    FLUID_ERR = true
    table.insert(R.errors, "fluids: cannot read fluid contents, so fluid readings are left out: " .. tostring(c))
  end
  return nil
end

-- Which ingredients a machine is short of, for one craft of recipe rp.
local function missing(e, rp)
  local okI, inv = call(e, "get_inventory", INV_IN)
  local have = contents(okI and inv or nil)
  local fl, out = nil, {}
  for _, ing in pairs(rp.ingredients) do
    if ing.type == "fluid" then
      -- Read fluids only when the recipe needs one. false = unreadable, so skip it
      -- rather than call it missing.
      if fl == nil then
        fl = fluids(e) or false
      end
      if fl and (fl[ing.name] or 0) < ing.amount then
        table.insert(out, ing.name)
      end
    elseif (have[ing.name] or 0) < ing.amount then
      table.insert(out, ing.name)
    end
  end
  return out
end

-- Logistic requests of a chest, landing pad or platform hub. A section has a multiplier,
-- which the game applies to every amount in it.
local function sections(e)
  local ok, ls = call(e, "get_logistic_sections")
  if not ok or not ls then
    return nil
  end
  local out = {}
  for _, sec in pairs(ls.sections) do
    local T = {active = prop(sec, "active"), group = prop(sec, "group"), filters = {}}
    local times = prop(sec, "multiplier") or 1
    for _, f in pairs(prop(sec, "filters") or {}) do
      -- A filter is either a plain name or {name, quality}.
      local v = f.value
      local nm = type(v) == "table" and v.name or v
      if type(nm) == "string" then
        table.insert(T.filters, {
          name = nm,
          quality = type(v) == "table" and qstr(v.quality) or "normal",
          min = f.min and short(f.min * times),
          max = f.max and short(f.max * times),
        })
      end
    end
    table.insert(out, T)
  end
  return out
end

-- Map chunk (32 x 32 tiles) a position is in, as "x,y". Used to find hotspots.
local function chunkkey(p)
  return math.floor(p.x / 32) .. "," .. math.floor(p.y / 32)
end

-- The n busiest chunks, as the map position of their centres.
local function top(t, n)
  local a = {}
  for k, c in pairs(t) do
    local cx, cy = k:match("^(-?%d+),(-?%d+)$")
    table.insert(a, {x = tonumber(cx) * 32 + 16, y = tonumber(cy) * 32 + 16, count = c})
  end
  table.sort(a, function(p, q) return p.count > q.count end)
  local o = {}
  for i = 1, math.min(n, #a) do
    o[i] = a[i]
  end
  return o
end

-- Every inventory of an entity, with free slots. Tries 8 if the number is unknown.
local function inventories(e)
  local out = {}
  local okm, maxi = call(e, "get_max_inventory_index")
  for i = 1, (okm and maxi or 8) do
    local ok, inv = call(e, "get_inventory", i)
    if ok and inv and #inv > 0 then
      table.insert(out, {
        index = i,
        name = prop(inv, "name"),
        slots = #inv,
        empty_slots = inv.count_empty_stacks(),
        contents = contents(inv),
      })
    end
  end
  return out
end

-- Adds an entity's modules to t, as "name@quality".
local function addmods(t, e)
  local okm, mi = call(e, "get_module_inventory")
  if okm and mi then
    for _, it in pairs(mi.get_contents()) do
      local q = it.quality
      q = type(q) == "string" and q or (q and q.name) or "normal"
      inc(t, it.name .. "@" .. q, it.count)
    end
  end
end

-- One production statistic.
--   cat   "input" = made, "output" = used (for power, "input" = consumed)
--   cnt   true = total over the window, false = rate: per tick for power, per minute for
--         everything else
--   n     a name, or {name, quality}. A plain name counts normal quality only
--   useq  true = add up all qualities of a plain name
--   at    optional: one of the window's 300 samples, 1 = the latest
local function flow(st, n, cat, prec, cnt, useq, at)
  if useq then
    local tot, any = 0, false
    for _, q in pairs(QUALS) do
      local ok, v = call(st, "get_flow_count", {
        name = {name = n, quality = q},
        category = cat,
        precision_index = prec,
        count = cnt,
        sample_index = at,
      })
      if ok and v then
        tot = tot + v
        any = true
      end
    end
    if any then
      return tot
    end
  end
  local ok, v = call(st, "get_flow_count", {
    name = n,
    category = cat,
    precision_index = prec,
    count = cnt,
    sample_index = at,
  })
  if ok and v then
    return v
  end
  return 0
end

-- Made and used per minute for every item or fluid that moved in the last hour.
local function statsdump(st, useq)
  local out, names = {}, {}
  for n in pairs(st.input_counts) do
    names[n] = true
  end
  for n in pairs(st.output_counts) do
    names[n] = true
  end
  for n in pairs(names) do
    local p60 = flow(st, n, "input", FP.one_hour, true, useq)
    local c60 = flow(st, n, "output", FP.one_hour, true, useq)

    -- An hour's total / 60 and ten minutes' total / 10 both give a rate per minute.
    if p60 > 0 or c60 > 0 then
      out[n] = {
        prod_1h = short(p60 / 60),
        cons_1h = short(c60 / 60),
        prod_10m = short(flow(st, n, "input", FP.ten_minutes, true, useq) / 10),
        cons_10m = short(flow(st, n, "output", FP.ten_minutes, true, useq) / 10),
      }
    end
  end
  return out
end

-- Everything made and used since the start of the game. The difference between two reports
-- divided by the time between them is the exact average.
local function totals(st, useq)
  local out = {}
  for _, side in ipairs({{"input", "made"}, {"output", "used"}}) do
    for _, names in pairs(useq and st[side[1] .. "_quality_counts"] or {st[side[1] .. "_counts"]}) do
      for n, c in pairs(names) do
        if c > 0 then
          out[n] = out[n] or {made = 0, used = 0}
          out[n][side[2]] = short(out[n][side[2]] + c)
        end
      end
    end
  end
  return out
end

-- Totals since the start of the game, and in the last hour, from any statistics.
--   made, used   what to call the two sides, e.g. "built" and "removed"
--   keep         optional: function(name, side) that says which ones to include
local function tally(st, made, used, useq, keep)
  local out = {}
  for _, side in ipairs({{"input", st.input_counts, made}, {"output", st.output_counts, used}}) do
    for n, c in pairs(side[2]) do
      if c > 0 and (not keep or keep(n, side[1])) then
        local g = out[n]
        if not g then
          g = {}
          out[n] = g
        end
        g[side[3]] = short(c)
        local h = flow(st, n, side[1], FP.one_hour, true, useq)
        if h > 0 then
          g[side[3] .. "_1h"] = short(h)
        end
      end
    end
  end
  return out
end

-- Name of a signal, which can be nested one level deep.
local function sig(x)
  if type(x) ~= "table" then
    return nil
  end
  local n = prop(x, "name")
  if type(n) ~= "string" then
    n = n and prop(n, "name")
  end
  return n
end

-- Production graphs. The game keeps 300 samples for each of these windows, so a report
-- can show what happened before the first one. Each window becomes 10 points. The first
-- number is the hours per point.
local GRAPHS = {
  {1, FP.ten_hours}, {5, FP.fifty_hours}, {25, FP.two_hundred_fifty_hours}, {100, FP.one_thousand_hours},
}

-- Items that get a graph, besides all science packs and the 10 most made.
local GRAPHED = {}
for _, n in pairs({
  "iron-plate", "copper-plate", "steel-plate", "plastic-bar", "sulfur", "electronic-circuit",
  "advanced-circuit", "processing-unit", "low-density-structure", "rocket-fuel", "battery",
  "engine-unit", "electric-engine-unit", "flying-robot-frame", "uranium-fuel-cell",
  "tungsten-plate", "tungsten-carbide", "holmium-plate", "supercapacitor", "superconductor",
  "bioflux", "carbon-fiber", "lithium-plate", "quantum-processor",
}) do
  GRAPHED[n] = true
end

-- Can this item spoil? Remembers the answer, because it is asked for every belt.
local CANSPOIL = {}
local function spoils(n)
  if CANSPOIL[n] == nil then
    local ok, ticks = call(prop(prototypes.item, n), "get_spoil_ticks")
    CANSPOIL[n] = ok and ticks > 0
  end
  return CANSPOIL[n]
end

-- Adds one stack of an item that can spoil to t. "where" is what holds it.
local function addspoil(t, st, where)
  local n, c = st.name, st.count
  local g = t[n]
  if not g then
    g = {count = 0, pct_sum = 0, worst_pct = 0, over_90_pct = 0, where = {}}
    t[n] = g
  end
  local pct = st.spoil_percent * 100
  g.count = g.count + c
  g.pct_sum = g.pct_sum + pct * c
  g.worst_pct = math.max(g.worst_pct, pct)
  if pct >= 90 then
    g.over_90_pct = g.over_90_pct + c
  end
  local left = math.max(st.spoil_tick - game.tick, 0) / 3600
  g.first_spoils_in_min = math.min(g.first_spoils_in_min or left, left)
  inc(g.where, where, c)
end

-- ============================================================================
-- 2. Game and research
-- ============================================================================
-- The map seed tells the importer which map a report belongs to. Kept as text so a
-- large number isn't rounded.
local nv = prop(game.surfaces, "nauvis")
local mgs = nv and prop(nv, "map_gen_settings")
local seed = mgs and prop(mgs, "seed")
R.game = {
  tick = game.tick,
  ticks_played = game.ticks_played,
  force = force.name,
  seed = seed and tostring(seed),
  mods = script.active_mods,
}

-- Current research, the queue, and researched bonuses.
try("research", function()
  local r = {queue = {}, recipe_productivity = {}, bonuses = {}}
  local cr = prop(force, "current_research")
  if cr then
    r.current = cr.name
    r.progress = prop(force, "research_progress")
  end

  -- What each one in the queue costs. Science packs still needed are
  -- units x (1 - progress) x the number in "packs".
  r.queue_cost = {}
  for _, t in pairs(prop(force, "research_queue") or {}) do
    table.insert(r.queue, t.name)
    local packs = {}
    for _, ing in pairs(prop(t, "research_unit_ingredients") or {}) do
      packs[ing.name] = ing.amount
    end
    table.insert(r.queue_cost, {
      name = t.name,
      level = prop(t, "level"),
      units = prop(t, "research_unit_count"),
      unit_seconds = (prop(t, "research_unit_energy") or 0) / 60,
      progress = t.name == r.current and r.progress or prop(t, "saved_progress") or 0,
      packs = packs,
    })
  end
  for _, k in pairs({
    "mining_drill_productivity_bonus", "laboratory_productivity_bonus",
    "laboratory_speed_modifier", "inserter_stack_size_bonus",
    "bulk_inserter_capacity_bonus", "belt_stack_size_bonus",
    "worker_robots_speed_modifier", "worker_robots_battery_modifier",
    "worker_robots_storage_bonus",
  }) do
    r.bonuses[k] = prop(force, k)
  end

  -- Recipes with a productivity bonus from research.
  for n, rc in pairs(force.recipes) do
    local pb = prop(rc, "productivity_bonus")
    if pb and pb > 0 then
      r.recipe_productivity[n] = pb
    end
  end
  R.research = r
end)

-- Which technologies are done: a count, the highest level of numbered ones,
-- discovered planets, and a yes/no list of those that matter for planning.
try("research/tech", function()
  local T = {researched_count = 0, levels = {}, planets_discovered = {}, key = {}}
  local techs = prop(force, "technologies") or {}
  for name, t in pairs(techs) do
    -- Split "mining-productivity-3" into its name and level.
    local base, sfx = name:match("^(.-)%-(%d+)$")
    sfx = tonumber(sfx)
    if prop(t, "researched") then
      T.researched_count = T.researched_count + 1
      if base and (T.levels[base] or 0) < sfx then
        T.levels[base] = sfx
      end
      if name:find("^planet%-discovery%-") then
        table.insert(T.planets_discovered, name:sub(18))
      end
    else
      -- Endless technologies: the level shown is the one being researched, so the
      -- last finished one is one lower.
      local lv = prop(t, "level")
      if base and lv and lv > sfx and (T.levels[base] or 0) < lv - 1 then
        T.levels[base] = lv - 1
      end
    end
  end
  for _, k in pairs({
    "space-platform-thruster", "planet-discovery-vulcanus", "planet-discovery-fulgora",
    "planet-discovery-gleba", "planet-discovery-aquilo", "calcite-processing",
    "tungsten-carbide", "foundry", "big-mining-drill", "metallurgic-science-pack",
    "rocket-turret", "asteroid-reprocessing", "heating-tower", "nuclear-power",
    "kovarex-enrichment-process", "logistic-system", "effect-transmission",
    "speed-module-2", "speed-module-3", "productivity-module-2",
    "productivity-module-3", "efficiency-module-2", "efficiency-module-3",
    "coal-liquefaction", "uranium-ammo", "artillery", "space-science-pack",
  }) do
    local t = prop(techs, k)
    if t then
      T.key[k] = prop(t, "researched") and true or false
    end
  end
  table.sort(T.planets_discovered)

  -- What could be researched next: everything whose prerequisites are done. A few are unlocked
  -- by doing something, such as mining an item, instead of with science packs ("trigger").
  T.available = {}
  for name, t in pairs(techs) do
    if prop(t, "enabled") and not prop(t, "researched") then
      local ready = true
      for _, p in pairs(prop(t, "prerequisites") or {}) do
        ready = ready and prop(p, "researched")
      end
      if ready then
        local tr, packs = prop(prop(t, "prototype"), "research_trigger"), {}
        for _, ing in pairs(prop(t, "research_unit_ingredients") or {}) do
          packs[ing.name] = ing.amount
        end
        table.insert(T.available, {
          name = name,
          level = prop(t, "level"),
          units = not tr and prop(t, "research_unit_count") or nil,
          unit_seconds = not tr and (prop(t, "research_unit_energy") or 0) / 60 or nil,
          trigger = tr and tr.type or nil,
          packs = packs,
        })
      end
    end
  end
  R.research = R.research or {}
  R.research.tech = T
end)

-- Rockets launched since the start, and what they carried.
try("launches", function()
  local items = {}
  for n, c in pairs(prop(force, "items_launched") or {}) do
    items[n] = c
  end
  R.launches = {rockets = prop(force, "rockets_launched"), items = items}
end)

-- What each player carries, by number instead of name. Read from the character, because
-- a player who is looking at the map has no inventory of their own.
try("players", function()
  R.players = {}
  for _, p in pairs(game.players) do
    if p.force == force then
      local T = {index = p.index}
      local sf = prop(p, "physical_surface") or prop(p, "surface")
      T.surface = sf and sf.name
      local ok, inv = call(prop(p, "character") or p, "get_main_inventory")
      if ok and inv then
        T.slots = #inv
        T.empty_slots = inv.count_empty_stacks()
        T.inventory = contents(inv)
      end

      -- The armor they wear, and what is fitted in it.
      local oka, worn = call(prop(p, "character") or p, "get_inventory", INV.character_armor)
      local suit = oka and worn and worn[1]
      if suit and prop(suit, "valid_for_read") then
        T.armor = suit.name
        T.equipment = {}
        for _, q in pairs(prop(prop(suit, "grid"), "equipment") or {}) do
          inc(T.equipment, q.name)
        end
      end
      table.insert(R.players, T)
    end
  end
end)

-- ============================================================================
-- 3. Surfaces
-- ============================================================================
-- One entry per planet or platform. Surfaces where the player has nothing are skipped.
-- Every type of building that owned() is asked for.
local TYPES = {
  ["accumulator"] = true, ["agricultural-tower"] = true, ["ammo-turret"] = true,
  ["arithmetic-combinator"] = true, ["artillery-turret"] = true, ["assembling-machine"] = true,
  ["asteroid-collector"] = true, ["beacon"] = true, ["boiler"] = true,
  ["burner-generator"] = true, ["cargo-landing-pad"] = true, ["container"] = true,
  ["constant-combinator"] = true, ["decider-combinator"] = true, ["electric-pole"] = true, ["electric-turret"] = true, ["entity-ghost"] = true,
  ["fluid-turret"] = true, ["furnace"] = true, ["fusion-generator"] = true,
  ["fusion-reactor"] = true, ["generator"] = true, ["heat-pipe"] = true,
  ["inserter"] = true, ["lab"] = true, ["lightning-attractor"] = true,
  ["logistic-container"] = true, ["mining-drill"] = true, ["offshore-pump"] = true,
  ["pump"] = true, ["radar"] = true, ["reactor"] = true, ["roboport"] = true,
  ["rocket-silo"] = true, ["selector-combinator"] = true, ["solar-panel"] = true, ["space-platform-hub"] = true,
  ["storage-tank"] = true, ["thruster"] = true,
}

R.surfaces = {}
for _, s in pairs(game.surfaces) do
  if s.count_entities_filtered{force = force, limit = 1} > 0 then
    local S = {name = s.name}
    table.insert(R.surfaces, S)
    local pl = prop(s, "planet")
    S.planet = pl and pl.name

    -- Filled by one section and used by a later one: the chunks the drills mine, and the
    -- items that can spoil.
    local MINED, SPOIL = {}, {}

    -- On Aquilo, buildings freeze without heat.
    local plp = pl and prop(pl, "prototype")
    local COLD = plp and prop(plp, "entities_require_heating") or false

    -- Searching a whole surface is slow whatever it looks for, so do it once for all the
    -- types the sections below need. owned(types) then picks from that, in the same order.
    local found, kind = {}, {}
    local function owned(types)
      local want = {}
      for _, ty in pairs(type(types) == "table" and types or {types}) do
        if not TYPES[ty] then
          error("add " .. ty .. " to TYPES")
        end
        want[ty] = true
      end
      local out = {}
      for i, e in ipairs(found) do
        -- When the mod spreads the report over ticks, a building can be gone by now.
        if want[kind[i]] and e.valid then
          table.insert(out, e)
        end
      end
      return out
    end
    try(s.name .. "/search", function()
      local list = {}
      for ty in pairs(TYPES) do
        table.insert(list, ty)
      end
      local ok, res = call(s, "find_entities_filtered", {force = force, type = list})
      if not ok then
        -- One type the game doesn't know fails the whole search, so leave that one out.
        local known = {}
        for _, ty in pairs(list) do
          local okt, err = call(s, "count_entities_filtered", {force = force, type = ty, limit = 1})
          if okt then
            table.insert(known, ty)
          else
            table.insert(R.errors, s.name .. "/search: " .. tostring(err))
          end
        end
        res = s.find_entities_filtered{force = force, type = known}
      end
      found = res
      for i, e in ipairs(found) do
        kind[i] = e.type
      end
    end)

    try(s.name .. "/pollution", function() S.pollution = s.get_total_pollution() end)
    try(s.name .. "/evolution", function() S.evolution = game.forces.enemy.get_evolution_factor(s) end)
    -- [platform] where a space platform is, its weight and speed, and its schedule.
    try(s.name .. "/platform", function()
      local pf = prop(s, "platform")
      if pf then
        local P = {
          name = pf.name,
          state = PS[pf.state] or pf.state,
          weight = prop(pf, "weight"),
          speed = prop(pf, "speed"),
          paused = prop(pf, "paused"),
          distance = prop(pf, "distance"),
        }
        local loc = prop(pf, "space_location")
        P.location = loc and loc.name
        local con = prop(pf, "space_connection")
        P.connection = con and con.name
        local last = prop(pf, "last_visited_space_location")
        P.last_location = last and last.name
        P.completed_trips = prop(pf, "completed_trips")
        P.damaged_tiles = #(prop(pf, "damaged_tiles") or {})
        P.items_thrown_out = #(prop(pf, "ejected_items") or {})
        local sch = prop(pf, "schedule")
        if sch and sch.records then
          P.schedule = {}
          P.schedule_current = prop(sch, "current")
          for _, rec in pairs(sch.records) do
            local w = {}
            for _, wc in pairs(prop(rec, "wait_conditions") or {}) do
              table.insert(w, tostring(prop(wc, "type")))
            end
            table.insert(P.schedule, {station = prop(rec, "station"), waits = w})
          end
        end
        S.platform = P
      end
    end)

    -- [ship] size, thrusters, turrets and tanks of a space platform.
    try(s.name .. "/ship", function()
      if not prop(s, "platform") then
        return
      end
      local SH = {}
      local okt, tiles = call(s, "find_tiles_filtered", {name = "space-platform-foundation"})
      if okt and tiles then
        -- Width and height from the outermost foundation tiles.
        local x0, x1, y0, y1
        for _, t in pairs(tiles) do
          local p = t.position
          x0 = math.min(x0 or p.x, p.x)
          x1 = math.max(x1 or p.x, p.x)
          y0 = math.min(y0 or p.y, p.y)
          y1 = math.max(y1 or p.y, p.y)
        end
        SH.foundation_tiles = #tiles
        if x0 then
          SH.width = x1 - x0 + 1
          SH.height = y1 - y0 + 1
        end
      end
      local okh, th = pcall(owned, "thruster")
      if okh then
        local g = {count = 0, status = {}, fluids = {}}
        for _, e in pairs(th) do
          g.count = g.count + 1
          inc(g.status, stat(e))
          for n, a in pairs(fluids(e) or {}) do
            inc(g.fluids, n, a)
          end
        end
        SH.thrusters = g
      end
      local okr, tu = pcall(owned, {"ammo-turret", "electric-turret", "fluid-turret"})
      if okr then
        local g = {count = 0, by_name = {}, status = {}, ammo = {}, low_ammo = 0}
        for _, e in pairs(tu) do
          g.count = g.count + 1
          inc(g.by_name, e.name)
          inc(g.status, stat(e))
          local oka, inv = call(e, "get_inventory", INV.turret_ammo)
          if oka and inv then
            local c = contents(inv)
            local tot = 0
            for n, a in pairs(c) do
              inc(g.ammo, n, a)
              tot = tot + a
            end

            -- Fewer than 5 rounds left counts as low on ammo. Inserters load 10, so a turret that
            -- has just fired one or two isn't short.
            if tot < 5 then
              g.low_ammo = g.low_ammo + 1
            end
          end
        end
        SH.turrets = g
      end
      local okk, tk = pcall(owned, "storage-tank")
      if okk then
        local f = {}
        for _, e in pairs(tk) do
          for n, a in pairs(fluids(e) or {}) do
            inc(f, n, a)
          end
        end
        SH.tank_fluids = f
      end
      S.ship = SH
    end)

    -- [crafting] assemblers, furnaces, chemical plants, refineries, centrifuges and
    -- silos, grouped by recipe, machine and quality. This is the heart of the report.
    try(s.name .. "/crafting", function()
      local C, RP = {}, {}
      for _, e in pairs(owned({"assembling-machine", "furnace", "rocket-silo"})) do
        -- An empty furnace has no current recipe, so use its previous one.
        local okr, rec, rq = call(e, "get_recipe")
        local rn = okr and rec and rec.name or nil
        if not rn then
          local pr = prop(e, "previous_recipe")
          if pr then
            local n = pr.name
            rn = type(n) == "string" and n or (n and n.name)
          end
        end
        rn = rn or "(idle)"
        local mq = qname(e)
        local key = rn .. "|" .. e.name .. "|" .. mq
        local g = C[key]
        if not g then
          g = {
            recipe = rn,
            machine = e.name,
            machine_quality = mq,
            count = 0,
            status = {},
            speed_sum = 0,
            prod_sum = 0,
            eff_sum = 0,
            beacon_sum = 0,
            finished = 0,
            modules = {},
            recipe_quality = {},
            missing = {},
            single = {},
            chunk = {},
          }
          C[key] = g

          -- Research can make a recipe more productive (steel, for example). A machine's own bonus
          -- leaves that out, and the two add up, as far as the recipe allows.
          g.research = prop(prop(force.recipes, rn), "productivity_bonus") or 0
          g.bonus_limit = prop(prop(prototypes.recipe, rn), "maximum_productivity") or math.huge
        end
        g.count = g.count + 1
        local sn = stat(e)
        inc(g.status, sn)

        -- Crafts these machines have ever finished, with the extra ones from productivity. Two
        -- reports together give their real use.
        local made = prop(e, "products_finished") or 0
        g.finished = g.finished + made

        -- Where they are: one by one for the first 6, and per chunk.
        local pos = e.position
        local ck = chunkkey(pos)
        local at = g.chunk[ck]
        if not at then
          at = {x = math.floor(pos.x / 32) * 32 + 16, y = math.floor(pos.y / 32) * 32 + 16, count = 0, working = 0, finished = 0}
          g.chunk[ck] = at
        end
        local places = {at}
        if g.count <= 6 then
          local one = {x = math.floor(pos.x), y = math.floor(pos.y), count = 0, working = 0, finished = 0}
          table.insert(g.single, one)
          table.insert(places, one)
        end
        for _, a in pairs(places) do
          a.count = a.count + 1
          a.working = a.working + (sn == "working" and 1 or 0)
          a.finished = a.finished + made
        end

        -- For a starved machine, note what it lacks and where one example is.
        -- RP remembers recipes already looked up.
        if STARVED[sn] then
          if RP[rn] == nil then
            RP[rn] = prop(prototypes.recipe, rn) or false
          end
          if RP[rn] then
            local okx, miss = pcall(missing, e, RP[rn])
            if okx then
              for _, m in pairs(miss) do
                inc(g.missing, m)
              end
            end
          end
          if not g.sample_starved then
            local p = e.position
            g.sample_starved = {x = math.floor(p.x), y = math.floor(p.y)}
          end
        end

        -- Add up speed, and speed including productivity, to get the group's capacity.
        local sp = prop(e, "crafting_speed") or 0
        local pb = math.min((prop(e, "productivity_bonus") or 0) + g.research, g.bonus_limit)
        g.speed_sum = g.speed_sum + sp
        g.prod_sum = g.prod_sum + pb
        g.eff_sum = g.eff_sum + sp * (1 + pb)
        local okb, bs = call(e, "get_beacons")
        if okb and bs then
          g.beacon_sum = g.beacon_sum + #bs
        end
        addmods(g.modules, e)
        if okr and rq then
          inc(g.recipe_quality, rq.name)
        end
      end
      S.crafting = {}
      for _, g in pairs(C) do
        -- Turn the sums into averages and the most the group could make per minute.
        local rp = prop(prototypes.recipe, g.recipe)
        g.avg_productivity = g.prod_sum / g.count
        g.avg_beacons = g.beacon_sum / g.count
        if rp and rp.energy > 0 then
          local crafts = g.speed_sum / rp.energy * 60
          local crafts_eff = g.eff_sum / rp.energy * 60
          g.recipe_time = rp.energy
          g.crafts_per_min_max = crafts
          g.out_per_min_max = {}
          g.in_per_min_max = {}
          for _, p in pairs(rp.products) do
            -- Average amount per craft, allowing for random amounts and chances. A chance is
            -- the product's own, or a range of one roll shared with the other products (U-235
            -- gets 0 to 0.007 of it, U-238 the rest). This was "probability" before 2.1.
            local each = p.amount or ((p.amount_min or 0) + (p.amount_max or 0)) / 2
            local roll = p.shared_probability
            local chance = (p.independent_probability or 1) * (roll and roll.max - roll.min or 1)
            local a = each * chance + (p.extra_count_fraction or 0)

            -- Some output is not raised by productivity (e.g. what Kovarex puts back in).
            local ign = math.min(p.ignored_by_productivity or 0, each) * chance
            inc(g.out_per_min_max, p.name, crafts * ign + crafts_eff * (a - ign))
          end
          for _, p in pairs(rp.ingredients) do
            inc(g.in_per_min_max, p.name, crafts * p.amount)
          end

          -- If a recipe both uses and makes an item, keep only the difference.
          for nm, v in pairs(g.in_per_min_max) do
            local o = g.out_per_min_max[nm]
            if o then
              local net = o - v
              if net >= 0 then
                g.out_per_min_max[nm] = net
                g.in_per_min_max[nm] = nil
              else
                g.in_per_min_max[nm] = -net
                g.out_per_min_max[nm] = nil
              end
            end
          end
        end

        -- Round what is left, now that nothing more is worked out from it.
        g.avg_productivity = short(g.avg_productivity)
        g.avg_beacons = short(g.avg_beacons)
        g.speed_sum = short(g.speed_sum)
        g.crafts_per_min_max = g.crafts_per_min_max and short(g.crafts_per_min_max)
        for _, side in pairs({"in_per_min_max", "out_per_min_max"}) do
          for nm, v in pairs(g[side] or {}) do
            g[side][nm] = short(v)
          end
        end

        -- A small group lists every machine. A big one lists chunks, with the middle of each as
        -- the position. Two blocks that make the same thing can then be told apart.
        g.places = g.single
        if g.count > 6 then
          g.places = {}
          for _, a in pairs(g.chunk) do
            table.insert(g.places, a)
          end
        end
        g.single = nil
        g.chunk = nil

        -- Drop the working sums; they are not part of the report.
        g.prod_sum = nil
        g.eff_sum = nil
        g.beacon_sum = nil
        g.research = nil
        g.bonus_limit = nil
        table.insert(S.crafting, g)
      end
      table.sort(S.crafting, function(a, b) return a.count > b.count end)
    end)

    -- [outputs] the chests that assemblers are emptied into. A machine without a condition
    -- stops by itself once its chest is full, so "room_uncapped" is how many more those make.
    -- A machine counts as capped if it has a condition, or if every inserter that puts its
    -- products in a chest does. It may also feed a belt or another machine; that isn't counted.
    try(s.name .. "/outputs", function()
      local function controlled(e)
        local okc, cb = call(e, "get_control_behavior")
        return okc and cb and (prop(cb, "connect_to_logistic_network") or prop(cb, "circuit_enable_disable")) and true or false
      end

      -- First every machine with all the chests it fills: one inserter without a condition is
      -- enough to keep it going.
      local M = {}
      for _, e in pairs(owned("inserter")) do
        local m, c = prop(e, "pickup_target"), prop(e, "drop_target")
        local ct = m and c and prop(m, "type") == "assembling-machine" and prop(c, "type")
        if ct == "logistic-container" or ct == "container" then
          local g = M[m.unit_number]
          if not g then
            g = {machine = m, own = controlled(m), capped = true, into = {}}
            M[m.unit_number] = g
          end
          local free = not g.own and not controlled(e)
          if free then
            g.capped = false
          end
          table.insert(g.into, {chest = c, free = free})
        end
      end

      local O, seen = {}, {}
      for _, k in pairs(M) do
        local okr, rec = call(k.machine, "get_recipe")
        local rp = okr and rec and prop(prototypes.recipe, rec.name)

        -- The first product that is an item. Fluids don't go into chests.
        local item = nil
        for _, p in pairs(rp and rp.products or {}) do
          item = item or (p.type == "item" and p.name or nil)
        end
        local counted = false
        for _, to in pairs(item and k.into or {}) do
          local c = to.chest
          local oki, inv = call(c, "get_inventory", INV.chest)
          if oki and inv then
            local g = O[rec.name]
            if not g then
              g = {recipe = rec.name, item = item, machines = 0, capped = 0, held = 0, room = 0, room_uncapped = 0, chests = {}}
              O[rec.name] = g
            end
            if not counted then
              counted = true
              g.machines = g.machines + 1
              g.capped = g.capped + (k.capped and 1 or 0)
            end

            -- Two inserters can fill one chest, and so can two machines. One without a condition
            -- is enough for the chest to fill up. The position is that of a machine.
            local ck = rec.name .. c.unit_number
            local at = seen[ck]
            if not at then
              local okn, n = call(inv, "get_insertable_count", item)
              at = {held = contents(inv)[item] or 0, room = okn and n or 0, capped = true}
              seen[ck] = at
              g.held = g.held + at.held
              g.room = g.room + at.room
              table.insert(g.chests, at)
            end
            if not at.x or (at.capped and to.free) then
              at.x = math.floor(k.machine.position.x)
              at.y = math.floor(k.machine.position.y)
            end
            if at.capped and to.free then
              at.capped = false
              g.room_uncapped = g.room_uncapped + at.room
            end
          end
        end
      end
      if next(O) then
        S.outputs = {}
        for _, g in pairs(O) do
          -- At most 12 chests: those without a condition first, the fullest of them first.
          table.sort(g.chests, function(p, q)
            if p.capped ~= q.capped then
              return q.capped
            end
            return p.room < q.room
          end)
          for i = #g.chests, 13, -1 do
            g.chests[i] = nil
          end
          table.insert(S.outputs, g)
        end
      end
    end)

    -- [mining] drills and pumpjacks by type and resource, with their 8 busiest chunks.
    -- speed is without modules. drain is how much ore leaves the ground for each one mined:
    -- 0.5 for a big drill, and less for one of better quality.
    try(s.name .. "/mining", function()
      local M = {}
      for _, e in pairs(owned("mining-drill")) do
        local t = prop(e, "mining_target")
        local res = t and t.valid and t.name or "(none)"
        local key = e.name .. "|" .. res .. "|" .. qname(e)
        local g = M[key]
        if not g then
          g = {
            drill = e.name,
            resource = res,
            quality = qname(e),
            count = 0,
            status = {},
            prod_sum = 0,
            modules = {},
            chunks = {},
            speed = prop(e.prototype, "mining_speed"),
            drain = short((prop(e.prototype, "resource_drain_rate_percent") or 100) / 100
              * (prop(e.quality, "mining_drill_resource_drain_multiplier") or 1)),
          }
          M[key] = g
        end
        g.count = g.count + 1
        inc(g.status, stat(e))
        inc(g.chunks, chunkkey(e.position))
        g.prod_sum = g.prod_sum + (prop(e, "productivity_bonus") or 0)
        addmods(g.modules, e)
      end
      S.mining = {}
      for _, g in pairs(M) do
        g.avg_productivity = g.prod_sum / g.count
        g.prod_sum = nil
        g.chunks = top(g.chunks, 8)
        table.insert(S.mining, g)
      end
    end)

    -- [ore] how much is left under the drills, and which drills run out first.
    try(s.name .. "/ore", function()
      local seen, ORE, perdrill, depleted, empty = {}, {}, {}, {}, 0
      for _, d in pairs(owned("mining-drill")) do
        local dp = d.prototype
        local r = prop(dp, "mining_drill_radius")
        if not r then
          local okr, rr = call(dp, "get_mining_drill_radius", d.quality)
          r = okr and rr or 2.49
        end
        local p = d.position
        local own = {}
        for _, res in pairs(s.find_entities_filtered{type = "resource", area = {{p.x - r, p.y - r}, {p.x + r, p.y + r}}}) do
          local rn = res.name
          local O = ORE[rn]
          if not O then
            local rp = res.prototype
            O = {
              resource = rn,
              tiles = 0,
              amount = 0,
              drills = 0,
              infinite = prop(rp, "infinite_resource") or false,
              normal_amount = prop(rp, "normal_resource_amount"),
              buckets = {},
              lowest = {},
            }
            ORE[rn] = O
          end
          local k = res.position.x .. "," .. res.position.y

          -- Drill areas overlap: count each ore tile once in the total, but let every drill
          -- count all the ore it can reach.
          if not seen[k] then
            seen[k] = true
            MINED[rn .. "|" .. chunkkey(res.position)] = true
            O.tiles = O.tiles + 1
            O.amount = O.amount + res.amount
          end
          inc(own, rn, res.amount)
        end
        local any = false
        for rn, a in pairs(own) do
          any = true
          ORE[rn].drills = ORE[rn].drills + 1
          table.insert(perdrill, {resource = rn, amount = a, x = math.floor(p.x), y = math.floor(p.y)})
        end

        -- Count the drills with nothing left to mine, and list up to 25.
        if not any then
          empty = empty + 1
          if #depleted < 25 then
            table.insert(depleted, {name = d.name, x = math.floor(p.x), y = math.floor(p.y)})
          end
        end
      end

      -- Emptiest drills first: sort them into buckets and keep the 5 lowest per ore.
      table.sort(perdrill, function(a, b) return a.amount < b.amount end)
      for _, pd in pairs(perdrill) do
        local O = ORE[pd.resource]
        if not O.infinite then
          inc(O.buckets,
            pd.amount < 25000 and "under_25k"
            or pd.amount < 100000 and "25k_100k"
            or pd.amount < 500000 and "100k_500k"
            or "over_500k")
          if #O.lowest < 5 then
            table.insert(O.lowest, {amount = pd.amount, x = pd.x, y = pd.y})
          end
        end
      end
      S.ore = {}
      for _, O in pairs(ORE) do
        -- Oil never runs out. Report its average yield instead.
        if O.infinite and O.normal_amount and O.normal_amount > 0 and O.tiles > 0 then
          O.avg_yield_pct = O.amount / O.tiles / O.normal_amount * 100
        end
        table.insert(S.ore, O)
      end
      S.drills_without_ore = depleted
      S.drills_without_ore_count = empty
    end)

    -- [defense] damage, unbuilt ghosts, turret problems and nearby biters.
    try(s.name .. "/defense", function()
      local D = {damaged = {}, ghosts = {}, turret_problems = {}, low_ammo_turrets = 0}
      S.defense = D
      local GH = {}
      for _, g in pairs(owned("entity-ghost")) do
        inc(D.ghosts, prop(g, "ghost_name") or "?")
        inc(GH, chunkkey(g.position))
      end
      D.ghost_hotspots = top(GH, 10)

      -- Enemies killed by the turrets in each area of 64 x 64 tiles, to show where attacks come.
      local KA = {}
      for _, t in pairs(owned({"ammo-turret", "electric-turret", "fluid-turret", "artillery-turret"})) do
        local sn = stat(t)
        local ax, ay = math.floor(t.position.x / 64), math.floor(t.position.y / 64)
        local area = KA[ax .. "," .. ay]
        if not area then
          area = {x = ax * 64 + 32, y = ay * 64 + 32, turrets = 0, kills = 0}
          KA[ax .. "," .. ay] = area
        end
        area.turrets = area.turrets + 1
        area.kills = area.kills + (prop(t, "kills") or 0)

        -- Only ammo and artillery turrets hold ammo. Fewer than 5 rounds left counts as low:
        -- inserters load 10, so a turret that has just fired one or two isn't short. They load
        -- just 5 shells into an artillery turret, so there it's fewer than 2.
        local ammo = nil
        local low = t.type == "artillery-turret" and 2 or 5
        if t.type == "ammo-turret" or t.type == "artillery-turret" then
          local ok, inv = call(t, "get_inventory", t.type == "ammo-turret" and INV.turret_ammo or INV.artillery_turret_ammo)
          if ok and inv then
            ammo = 0
            for _, c in pairs(contents(inv)) do
              ammo = ammo + c
            end
          end
          if ammo and ammo < low then
            D.low_ammo_turrets = D.low_ammo_turrets + 1
          end
        end
        if (sn ~= "working" and sn ~= "normal") or (ammo and ammo < low) then
          if #D.turret_problems < 25 then
            local p = t.position
            table.insert(D.turret_problems, {
              name = t.name,
              status = sn,
              ammo = ammo,
              x = math.floor(p.x),
              y = math.floor(p.y),
            })
          end
        end
      end

      D.turret_areas = {}
      for _, a in pairs(KA) do
        table.insert(D.turret_areas, a)
      end

      -- Biters exist only on planets. Measure from the average roboport position,
      -- within 1,000 tiles.
      if S.planet then
        local cx, cy, nr = 0, 0, 0
        for _, r in pairs(owned("roboport")) do
          cx = cx + r.position.x
          cy = cy + r.position.y
          nr = nr + 1
        end
        if nr > 0 then
          cx = cx / nr
          cy = cy / nr
        end
        D.base_center = {x = math.floor(cx), y = math.floor(cy)}
        local okE, sp = call(s, "find_entities_filtered", {force = "enemy", type = "unit-spawner", position = {cx, cy}, radius = 1000})
        if okE and sp then
          D.spawners_within_1000 = #sp
          local best = nil
          for _, e in pairs(sp) do
            local dd = math.sqrt((e.position.x - cx) ^ 2 + (e.position.y - cy) ^ 2)
            if not best or dd < best then
              best = dd
            end
          end
          D.nearest_spawner_distance = best and math.floor(best) or nil
        end
        local okW, wn = call(s, "count_entities_filtered", {force = "enemy", type = "turret", position = {cx, cy}, radius = 1000})
        if okW then
          D.worms_within_1000 = wn
        end
        local ef = game.forces.enemy

        -- How much of biter evolution comes from pollution, time and destroyed nests.
        for _, k in pairs({"pollution", "time", "killing_spawners"}) do
          local okf, v = pcall(function() return ef["get_evolution_factor_by_" .. k](s) end)
          if okf then
            D["evolution_from_" .. k] = v
          end
        end
      end
    end)

    -- [combat] enemies killed and buildings lost, and where the pollution comes from.
    try(s.name .. "/combat", function()
      local enemy = {
        ["unit"] = true, ["unit-spawner"] = true, ["turret"] = true, ["spider-unit"] = true,
        ["segmented-unit"] = true, ["segment"] = true, ["asteroid"] = true,
      }
      S.combat = tally(force.get_kill_count_statistics(s), "killed", "lost", true, function(n, side)
        -- The game also counts trees, rocks and the player's own buildings as kills.
        if side == "output" then
          return true
        end
        local p = prop(prototypes.entity, n)
        return p and enemy[p.type]
      end)
      if S.planet then
        S.pollution_sources = tally(game.get_pollution_statistics(s), "made", "absorbed", false)
      end
    end)

    -- [built] buildings placed and removed, by the player and by robots.
    try(s.name .. "/built", function()
      S.built = tally(force.get_entity_build_count_statistics(s), "built", "removed", true)
    end)

    -- [patches] every ore patch on the part of the map the player has seen. This is the
    -- slowest section, because a map has tens of thousands of ore tiles. So it works in
    -- batches, like "buildings" below.
    try(s.name .. "/patches", function()
      if not S.planet then
        return
      end
      local list, cells = s.find_entities_filtered{type = "resource"}, {}
      for first = 1, #list, 4000 do
        try(s.name .. "/patches", function()
          for i = first, math.min(first + 3999, #list) do
            local e = list[i]
            if e.valid then
              local p, n = e.position, e.name
              local cx, cy = math.floor(p.x / 32), math.floor(p.y / 32)
              local k = n .. "|" .. cx .. "," .. cy
              local c = cells[k]
              if c == nil then
                c = force.is_chunk_charted(s, {cx, cy})
                  and {resource = n, cx = cx, cy = cy, amount = 0, tiles = 0, x = 0, y = 0, mined = MINED[k]}
                cells[k] = c
              end
              if c then
                c.amount = c.amount + e.amount
                c.tiles = c.tiles + 1
                c.x = c.x + p.x
                c.y = c.y + p.y
              end
            end
          end
        end)
      end

      -- Chunks with the same ore that touch, also diagonally, are one patch.
      try(s.name .. "/patches", function()
        local all, near = {}, {}
        local mid = S.defense and S.defense.base_center or {x = 0, y = 0}
        for _, c in pairs(cells) do
          if c and not c.seen then
            c.seen = true
            local g = {resource = c.resource, amount = 0, tiles = 0, chunks = 0, mined_chunks = 0}
            local x, y, todo = 0, 0, {c}
            while #todo > 0 do
              local o = table.remove(todo)
              g.amount = g.amount + o.amount
              g.tiles = g.tiles + o.tiles
              g.chunks = g.chunks + 1
              g.mined_chunks = g.mined_chunks + (o.mined and 1 or 0)
              x = x + o.x
              y = y + o.y
              for dx = -1, 1 do
                for dy = -1, 1 do
                  local nb = cells[o.resource .. "|" .. (o.cx + dx) .. "," .. (o.cy + dy)]
                  if nb and not nb.seen then
                    nb.seen = true
                    table.insert(todo, nb)
                  end
                end
              end
            end
            g.x = math.floor(x / g.tiles)
            g.y = math.floor(y / g.tiles)
            g.distance = math.floor(math.sqrt((g.x - mid.x) ^ 2 + (g.y - mid.y) ^ 2))

            -- Oil never runs out, so its amount means little. Report the total yield.
            local rp = prop(prototypes.entity, g.resource)
            local normal = rp and prop(rp, "infinite_resource") and prop(rp, "normal_resource_amount")
            if normal and normal > 0 then
              g.yield_pct = math.floor(g.amount / normal * 100)
            end
            table.insert(all, g)
          end
        end

        -- Nearest to the base first, at most 150.
        table.sort(all, function(p, q) return p.distance < q.distance end)
        for i = 1, math.min(150, #all) do
          near[i] = all[i]
        end
        S.patches = {count = #all, nearest = near}
      end)
    end)

    -- [buildings] looks at every building the player owns, belts and pipes too, so it works
    -- in batches. The mod can then spread them over several ticks. It fills in:
    --   defense   what is damaged
    --   belts     what is on the belts, by item and type of belt
    --   heating   what is frozen, on planets where that happens
    try(s.name .. "/buildings", function()
      local D, HS, FZ = S.defense, {}, {}
      local B = {belts = 0, items = {}}
      local H = {frozen = 0, by_name = {}}
      local list = s.find_entities_filtered{force = force}

      -- One tile of one lane of a belt has room for 4 items, or 4 stacks of them.
      local function belt(e)
        B.belts = B.belts + 1
        for lane = 1, 2 do
          local line = e.get_transport_line(lane)
          local n = #line

          -- The game lists each quality by itself, so add them up first.
          for name, count in pairs(n > 0 and contents(line) or {}) do
            local key = name .. "|" .. e.name
            local g = B.items[key]
            if not g then
              g = {item = name, belt = e.name, lanes = 0, full_lanes = 0, count = 0}
              B.items[key] = g
            end
            g.lanes = g.lanes + 1
            g.full_lanes = g.full_lanes + (n >= 4 and 1 or 0)
            g.count = g.count + count
            if spoils(name) then
              for _, d in pairs(line.get_detailed_contents()) do
                if d.stack.name == name then
                  addspoil(SPOIL, d.stack, "belt")
                end
              end
            end
          end
        end
      end

      for first = 1, #list, 1500 do
        try(s.name .. "/buildings", function()
          for i = first, math.min(first + 1499, #list) do
            local e = list[i]
            if e.valid then
              local ok, hr = call(e, "get_health_ratio")
              if ok and hr and hr < 1 then
                inc(D.damaged, e.name)
                inc(HS, chunkkey(e.position))
              end
              if COLD and prop(e, "frozen") then
                H.frozen = H.frozen + 1
                inc(H.by_name, e.name)
                inc(FZ, chunkkey(e.position))
              end
              if e.type == "transport-belt" then
                belt(e)
              end
            end
          end
        end)
      end
      try(s.name .. "/buildings", function()
        D.damaged_hotspots = top(HS, 10)
        if B.belts > 0 then
          S.belts = {belts = B.belts, items = {}}
          for _, g in pairs(B.items) do
            table.insert(S.belts.items, g)
          end
          table.sort(S.belts.items, function(p, q) return p.count > q.count end)
        end
        if COLD then
          H.hotspots = top(FZ, 10)

          -- A heat pipe warms what is beside it from 30 degrees.
          local g = {count = 0, under_30 = 0}
          for _, e in pairs(owned("heat-pipe")) do
            local temp = prop(e, "temperature") or 0
            g.count = g.count + 1
            g.min_temp = math.min(g.min_temp or temp, temp)
            g.max_temp = math.max(g.max_temp or temp, temp)
            if temp < 30 then
              g.under_30 = g.under_30 + 1
            end
          end
          H.heat_pipes = g
          S.heating = H
        end
      end)
    end)

    -- [other] count and status of everything else worth watching.
    try(s.name .. "/other", function()
      local O = {}
      local list = owned({
        "lab", "boiler", "generator", "reactor", "burner-generator", "fusion-reactor",
        "fusion-generator", "agricultural-tower", "asteroid-collector", "thruster",
        "roboport", "beacon", "offshore-pump", "pump", "ammo-turret", "electric-turret",
        "fluid-turret", "artillery-turret", "lightning-attractor", "inserter",
        "solar-panel", "accumulator", "cargo-landing-pad", "space-platform-hub", "radar",
      })
      for _, e in pairs(list) do
        local key = e.name .. "|" .. qname(e)
        local g = O[key]
        if not g then
          g = {name = e.name, type = e.type, quality = qname(e), count = 0, status = {}}
          O[key] = g
        end
        g.count = g.count + 1
        inc(g.status, stat(e))
      end
      S.other = {}
      for _, g in pairs(O) do
        table.insert(S.other, g)
      end
    end)

    -- [tanks] fluid in storage tanks. A system is everything joined by pipes, so it holds
    -- a little more than its tanks.
    try(s.name .. "/tanks", function()
      local T, seen, groups = {}, {}, {}
      for _, e in pairs(owned("storage-tank")) do
        local fl = fluids(e)
        if fl then
          local n, a = next(fl)
          n = n or "(empty)"
          local g = T[n]
          if not g then
            g = {fluid = n, tanks = 0, amount = 0, capacity = 0, systems = 0, system_amount = 0, system_capacity = 0}
            T[n] = g
          end
          local okc, c = call(e, "get_fluid_capacity", 1)
          g.tanks = g.tanks + 1
          g.amount = g.amount + (a or 0)
          g.capacity = g.capacity + (okc and c or 0)
          local oki, id = call(e, "get_fluid_segment_id", 1)

          -- Tanks joined by pipes are one group, with the corners of the area it covers.
          local px, py = math.floor(e.position.x), math.floor(e.position.y)
          local gk = oki and id or "tank " .. e.unit_number
          local q = groups[gk]
          if not q then
            q = {fluid = n, tanks = 0, amount = 0, capacity = 0, x1 = px, y1 = py, x2 = px, y2 = py, feeds = {}}
            groups[gk] = q
          end
          q.tanks = q.tanks + 1
          q.amount = q.amount + (a or 0)
          q.capacity = q.capacity + (okc and c or 0)
          q.x1, q.y1 = math.min(q.x1, px), math.min(q.y1, py)
          q.x2, q.y2 = math.max(q.x2, px), math.max(q.y2, py)
          if oki and id and not seen[id] then
            seen[id] = true
            local okf, f = call(e, "get_fluid_segment_fluid", 1)
            local oks, sc = call(e, "get_fluid_segment_capacity", 1)
            g.systems = g.systems + 1
            g.system_amount = g.system_amount + (okf and f and f.amount or 0)
            g.system_capacity = g.system_capacity + (oks and sc or 0)
          end
        end
      end
      if next(T) then
        S.tanks = {}
        for _, g in pairs(T) do
          for _, k in pairs({"amount", "capacity", "system_amount", "system_capacity"}) do
            g[k] = short(g[k])
          end
          table.insert(S.tanks, g)
        end

        -- Turrets, turbines and drills that are on a group's pipes. The game doesn't say this
        -- for machines with recipes, or for pumps.
        for _, e in pairs(owned({"fluid-turret", "generator", "mining-drill"})) do
          local oki, id = call(e, "get_fluid_segment_id", 1)
          local q = oki and id and groups[id]
          if q then
            inc(q.feeds, e.name)
          end
        end
        S.tank_groups = {}
        for _, q in pairs(groups) do
          q.amount = short(q.amount)
          q.capacity = short(q.capacity)
          table.insert(S.tank_groups, q)
        end
      end
    end)

    -- [nuclear] reactors, exchangers, heat pipes and turbines, and the weakest link.
    try(s.name .. "/nuclear", function()
      -- To the game a heating tower is a reactor too, but one that burns ordinary fuel. Those are
      -- left out here. "other" counts them, with their status.
      local rs = {}
      for _, e in pairs(owned("reactor")) do
        local bp = prop(prop(e, "prototype"), "burner_prototype")
        if not prop(bp and prop(bp, "fuel_categories"), "chemical") then
          table.insert(rs, e)
        end
      end
      if #rs == 0 then
        return
      end

      -- A number from the entity's prototype. Newer versions use a method that takes the
      -- quality; older ones use a plain field. Try both.
      local function protonum(e, m, p2)
        local p = prop(e, "prototype")
        if not p then
          return nil
        end
        local ok, v = call(p, m, prop(e, "quality"))
        if ok and type(v) == "number" then
          return v
        end
        v = prop(p, p2)
        if type(v) == "number" then
          return v
        end
        return nil
      end
      local N = {
        reactors = {},
        heat_mw = 0,
        heat_mw_full = 0,
        temperature_unit = "C",
        heat_mw_note = "max energy usage x (1 + neighbour bonus). heat_mw uses the bonus right now, which is low between fuel cells; heat_mw_full is with every reactor burning",
      }
      for _, e in pairs(rs) do
        local b = prop(e, "neighbour_bonus") or 0
        local r = {
          name = e.name,
          x = math.floor(e.position.x),
          y = math.floor(e.position.y),
          status = stat(e),
          neighbour_bonus = b,
          temperature = prop(e, "temperature"),
        }

        -- The game gives energy per tick: x 60 = watts, / 1e6 = MW.
        local mu = protonum(e, "get_max_energy_usage", "max_energy_usage")
        if mu then
          r.heat_mw = mu * 60 * (1 + b) / 1e6
          N.heat_mw = N.heat_mw + r.heat_mw

          -- The bonus only counts neighbours that are burning, so count the neighbours too.
          -- A neighbour has several connections; "first" marks the one that counts.
          local near = {}
          r.neighbours = 0
          for _, c in pairs(prop(e, "neighbour_connectable_connections") or {}) do
            local o = c.first and c.target
            if o and not near[o.unit_number] then
              near[o.unit_number] = true
              r.neighbours = r.neighbours + 1
            end
          end
          local each = prop(e.prototype, "neighbour_bonus") or 1
          r.heat_mw_full = mu * 60 * (1 + math.max(b, r.neighbours * each)) / 1e6
          N.heat_mw_full = N.heat_mw_full + r.heat_mw_full
        end

        -- Fuel waiting, spent cells, and what is left of the cell now burning.
        local bu = prop(e, "burner")
        if bu then
          r.fuel = contents(prop(bu, "inventory"))
          r.spent = contents(prop(bu, "burnt_result_inventory"))
          local cb = prop(bu, "currently_burning")
          local cn = cb and prop(cb, "name")
          if cn and type(cn) ~= "string" then
            cn = prop(cn, "name")
          end
          r.burning = cn
          r.remaining_mj = (prop(bu, "remaining_burning_fuel") or 0) / 1e6
        end
        if r.temperature then
          N.min_reactor_temp = math.min(N.min_reactor_temp or r.temperature, r.temperature)
        end
        table.insert(N.reactors, r)
      end

      -- Count, status, temperatures and capacity of one type of heat entity. Coal boilers
      -- share the "boiler" type with heat exchangers but have no temperature, so
      -- onlyheated leaves them out.
      local function heat(ty, onlyheated, m, p2)
        local ok, list = pcall(owned, ty)
        if not ok then
          return nil
        end
        local g = {count = 0, status = {}, max_mw = 0}
        local sum, n = 0, 0
        for _, e in pairs(list) do
          local t = prop(e, "temperature")
          if t or not onlyheated then
            g.count = g.count + 1
            inc(g.status, stat(e))
            if t then
              n = n + 1
              sum = sum + t
              g.min_temp = math.min(g.min_temp or t, t)
              g.max_temp = math.max(g.max_temp or t, t)
            end
            local mw = m and protonum(e, m, p2)
            if mw and mw > 0 then
              g.max_mw = g.max_mw + mw * 60 / 1e6
            end
          end
        end
        if n > 0 then
          g.avg_temp = sum / n
        end
        return g
      end
      N.heat_exchangers = heat("boiler", true, "get_max_energy_usage", "max_energy_usage")
      N.heat_pipes = heat("heat-pipe", false)

      -- Steam turbines and steam engines, with their maximum output.
      N.generators = {}
      local okG, gens = pcall(owned, "generator")
      if okG then
        for _, e in pairs(gens) do
          local g = N.generators[e.name]
          if not g then
            g = {count = 0, max_mw = 0}
            N.generators[e.name] = g
          end
          g.count = g.count + 1
          local mw = protonum(e, "get_max_power_output", "max_power_output")
          if mw then
            g.max_mw = g.max_mw + mw * 60 / 1e6
          end
        end
      end
      local tmw = 0
      for nm, g in pairs(N.generators) do
        if nm:find("turbine") then
          tmw = tmw + g.max_mw
        end
      end
      N.turbine_max_mw = tmw

      -- Steam stored in tanks.
      local okT, tanks = pcall(owned, "storage-tank")
      if okT then
        local st = {count = 0, steam = 0, capacity = 0}
        for _, e in pairs(tanks) do
          local fl = fluids(e)
          if fl and fl.steam then
            st.count = st.count + 1
            st.steam = st.steam + fl.steam
            local okc, c = call(e, "get_fluid_capacity", 1)
            if okc and type(c) == "number" then
              st.capacity = st.capacity + c
            end
          end
        end
        if st.count > 0 then
          N.steam_tanks = st
        end
      end

      -- The plant can deliver no more than its smallest stage.
      local lim
      for _, v in pairs({N.heat_mw_full, N.heat_exchangers and N.heat_exchangers.max_mw or 0, tmw}) do
        if v > 0 then
          lim = math.min(lim or v, v)
        end
      end
      N.limit_mw = lim
      S.nuclear = N
    end)

    -- [accumulators] charge of all of them together, from 0 to 1.
    try(s.name .. "/accumulators", function()
      local en, cap = 0, 0
      for _, e in pairs(owned("accumulator")) do
        en = en + e.energy
        cap = cap + (prop(e, "electric_buffer_size") or 0)
      end
      if cap > 0 then
        S.accumulator_charge = en / cap
      end
    end)

    -- [electric] watts used and made by each type of building, per power network.
    -- Any one pole can report for its whole network.
    try(s.name .. "/electric", function()
      local nets = {}
      for _, p in pairs(owned("electric-pole")) do
        local id = p.electric_network_id
        if id and not nets[id] then
          nets[id] = p
        end
      end
      S.electric = {}
      for id, p in pairs(nets) do
        local st = p.electric_network_statistics
        local N = {id = id, input = {}, output = {}, input_total = 0, output_total = 0}

        -- One-minute average per tick, x 60 = watts.
        for n in pairs(st.input_counts) do
          local v = flow(st, n, "input", FP.one_minute, false, true) * 60
          if v > 0 then
            N.input[n] = short(v)
            N.input_total = N.input_total + v
          end
        end
        for n in pairs(st.output_counts) do
          local v = flow(st, n, "output", FP.one_minute, false, true) * 60
          if v > 0 then
            N.output[n] = short(v)
            N.output_total = N.output_total + v
          end
        end
        if N.input_total > 0 or N.output_total > 0 then
          table.insert(S.electric, N)

          -- Right now: what could be made, what is asked for, and whether everyone gets it
          -- (1 = yes). A power switch that is on joins networks, and these figures are for all
          -- the joined ones together.
          local part = prop(p, "electric_network")
          local net = part and prop(part, "parent_network")
          local now = net and prop(net, "flow_last_tick")
          if now then
            N.max_production = now.maximum_production * 60
            N.demand = now.maximum_consumption * 60
            N.satisfaction = now.consumption_satisfaction
          end

          -- The highest and the average use in the last hour, from 12-second averages. In its
          -- own step, because it takes 300 readings for each type of building and quality.
          try(s.name .. "/electric", function()
            if not p.valid then
              return
            end
            local sum, peak, all = {}, 0, 0
            for q, names in pairs(st.input_quality_counts) do
              for n in pairs(names) do
                local one = {name = n, quality = q}

                -- Skip what used nothing all hour, but not what is only off right now.
                if flow(st, one, "input", FP.one_hour, true) > 0 then
                  for i = 1, 300 do
                    sum[i] = (sum[i] or 0) + flow(st, one, "input", FP.one_hour, false, false, i)
                  end
                end
              end
            end
            for _, v in ipairs(sum) do
              peak = math.max(peak, v)
              all = all + v
            end
            N.peak_1h = peak * 60
            N.average_1h = all / math.max(#sum, 1) * 60
          end)
        end
      end
    end)

    -- [logistics] robots (total and idle), roboports and contents of each network. The game
    -- can list the networks in another order next time, so the place of the oldest roboport
    -- tells which is which. Unit numbers only go up, so new roboports don't change it.
    try(s.name .. "/logistics", function()
      local L = (force.logistic_networks or {})[s.name]
      S.logistics = {}
      for _, n in pairs(L or {}) do
        local T = {
          logistic_total = n.all_logistic_robots,
          logistic_idle = n.available_logistic_robots,
          construction_total = n.all_construction_robots,
          construction_idle = n.available_construction_robots,
          roboports = #n.cells,
          charging = 0,
          waiting_to_charge = 0,
        }

        -- A queue of robots at a roboport means there are too few roboports there.
        local first
        for _, c in pairs(n.cells) do
          local o = prop(c, "owner")
          local id = o and o.type == "roboport" and prop(o, "unit_number")
          if id and (not first or id < first) then
            first = id
            T.oldest_roboport = {x = math.floor(o.position.x), y = math.floor(o.position.y)}
          end
          local w = prop(c, "to_charge_robot_count") or 0
          T.charging = T.charging + (prop(c, "charging_robot_count") or 0)
          T.waiting_to_charge = T.waiting_to_charge + w
          if w > 0 and w > (T.longest_queue and T.longest_queue.waiting or 0) then
            local p = c.owner.position
            T.longest_queue = {waiting = w, x = math.floor(p.x), y = math.floor(p.y)}
          end
        end
        local okc, c = call(n, "get_contents")
        if okc and c then
          T.contents = {}
          for _, it in pairs(c) do
            inc(T.contents, it.name, it.count)
          end
        end
        table.insert(S.logistics, T)
      end
    end)

    -- [labs] status, modules, the most they could use, and which of the current
    -- research's packs each lab is out of.
    try(s.name .. "/labs", function()
      local cr = prop(force, "current_research")
      local ings = cr and prop(cr, "research_unit_ingredients")
      local L = {count = 0, status = {}, missing = {}, modules = {}, module_slots = 0}
      local speed, drain, prod = 0, 0, 0
      if ings then
        L.research_needs = {}
        for _, ing in pairs(ings) do
          table.insert(L.research_needs, ing.name)
        end
      end
      for _, e in pairs(owned("lab")) do
        L.count = L.count + 1
        inc(L.status, stat(e))
        addmods(L.modules, e)
        local okm, mi = call(e, "get_module_inventory")
        L.module_slots = L.module_slots + (okm and mi and #mi or 0)

        -- Research speed, and how much of a pack a lab uses up: a biolab needs half.
        local ep = prop(e, "prototype")
        local okr, base = call(ep, "get_researching_speed", prop(e, "quality"))
        local sp = (okr and base or 1) * (1 + (prop(e, "speed_bonus") or 0))
        speed = speed + sp
        drain = drain + sp * (ep and prop(ep, "science_pack_drain_rate_percent") or 100) / 100
        prod = prod + (prop(e, "productivity_bonus") or 0)
        if ings then
          local ok, inv = call(e, "get_inventory", INV.lab_input)
          local have = contents(ok and inv or nil)
          for _, ing in pairs(ings) do
            if (have[ing.name] or 0) < 1 then
              inc(L.missing, ing.name)
            end
          end
        end
      end
      if L.count > 0 then
        L.avg_productivity = prod / L.count

        -- Units and packs per minute if every lab worked all the time.
        local secs = cr and (prop(cr, "research_unit_energy") or 0) / 60 or 0
        if secs > 0 then
          L.units_per_min_max = speed / secs * 60
          L.packs_per_min_max = {}
          for _, ing in pairs(ings or {}) do
            L.packs_per_min_max[ing.name] = drain / secs * 60 * ing.amount
          end
        end
        S.labs = L
      end
    end)

    -- [storage] contents and requests of the landing pad and platform hub.
    try(s.name .. "/storage", function()
      S.storage = {}
      for _, ty in pairs({"cargo-landing-pad", "space-platform-hub"}) do
        local ok, list = pcall(owned, ty)
        if ok then
          for _, e in pairs(list) do
            table.insert(S.storage, {
              name = e.name,
              type = ty,
              status = stat(e),
              requests = sections(e),
              inventories = inventories(e),
            })
          end
        end
      end
    end)

    -- [silos] how far each rocket silo is.
    try(s.name .. "/silos", function()
      local list = owned("rocket-silo")
      if #list > 0 then
        S.silos = {}
        for _, e in pairs(list) do
          local v = prop(e, "rocket_silo_status")
          table.insert(S.silos, {
            x = math.floor(e.position.x),
            y = math.floor(e.position.y),
            status = RS[v] or tostring(v),
            parts = prop(e, "rocket_parts"),
          })
        end
      end
    end)

    -- [trains] every train (at most 150) and the stops, grouped by name.
    try(s.name .. "/trains", function()
      local trains = game.train_manager.get_trains{force = force, surface = s}
      local stops = game.train_manager.get_train_stops{force = force, surface = s}
      if #trains == 0 and #stops == 0 then
        return
      end
      local T = {count = #trains, states = {}, out_of_fuel = 0, trains = {}, stops = {}}
      for _, tr in pairs(trains) do
        local state = TS[tr.state] or tostring(tr.state)
        inc(T.states, state)
        local g = {id = tr.id, state = state, group = tr.group, cargo = {}, fuel = {}, locomotives = 0}
        for _, side in pairs(tr.locomotives) do
          for _, e in pairs(side) do
            g.locomotives = g.locomotives + 1
            local okf, inv = call(e, "get_fuel_inventory")
            local fuel = contents(okf and inv or nil)
            for n, c in pairs(fuel) do
              inc(g.fuel, n, c)
            end

            -- What is burning now still counts as fuel.
            local bu = prop(e, "burner")
            if not next(fuel) and (bu and prop(bu, "remaining_burning_fuel") or 0) <= 0 then
              T.out_of_fuel = T.out_of_fuel + 1
            end
          end
        end
        g.cargo_wagons = #tr.cargo_wagons
        g.fluid_wagons = #tr.fluid_wagons
        for _, it in pairs(tr.get_contents()) do
          inc(g.cargo, it.name, it.count)
        end
        for n, a in pairs(tr.get_fluid_contents()) do
          inc(g.cargo, n, a)
        end
        local p = tr.carriages[1].position
        g.x = math.floor(p.x)
        g.y = math.floor(p.y)
        local stop = prop(tr, "station") or prop(tr, "path_end_stop")
        g.stop = stop and stop.backer_name
        g.route = {}
        local sch = prop(tr, "schedule")
        for _, rec in pairs(sch and sch.records or {}) do
          table.insert(g.route, prop(rec, "station") or "(a place on the rails)")
        end
        if #T.trains < 150 then
          table.insert(T.trains, g)
        end
      end

      -- "trains" counts the ones at the stop or on their way to it.
      local by = {}
      for _, e in pairs(stops) do
        local n = e.backer_name
        local g = by[n]
        if not g then
          g = {name = n, stops = 0, trains = 0, status = {}}
          by[n] = g
          table.insert(T.stops, g)
        end
        g.stops = g.stops + 1
        g.trains = g.trains + (prop(e, "trains_count") or 0)
        inc(g.status, stat(e))

        -- With no limit set, the game gives the largest number there is.
        local lim = prop(e, "trains_limit")
        if lim and lim < 1000000 then
          g.limit = (g.limit or 0) + lim
        end
      end
      S.trains = T
    end)

    -- [spoilage] items that go bad, such as most of what Gleba makes, in chests, machines,
    -- labs and hubs. The ones on belts come from "buildings" above.
    try(s.name .. "/spoilage", function()
      local craft = {INV_IN, INV.crafter_output or INV.assembling_machine_output}
      for ty, ids in pairs({
        ["assembling-machine"] = craft, ["furnace"] = craft, ["lab"] = {INV.lab_input},
        ["container"] = {INV.chest}, ["logistic-container"] = {INV.chest},
        ["cargo-landing-pad"] = {INV.cargo_landing_pad_main}, ["space-platform-hub"] = {INV.hub_main},
        ["agricultural-tower"] = {INV.agricultural_tower_input, INV.agricultural_tower_output},
      }) do
        for _, e in pairs(owned(ty)) do
          for _, id in pairs(ids) do
            local ok, inv = call(e, "get_inventory", id)
            local any = false
            for n in pairs(contents(ok and inv or nil)) do
              any = any or spoils(n)
            end

            -- Look at the single stacks only where something can spoil.
            for i = 1, any and #inv or 0 do
              local st = inv[i]
              if st.valid_for_read and spoils(st.name) then
                addspoil(SPOIL, st, ty)
              end
            end
          end
        end
      end
      if next(SPOIL) then
        for _, g in pairs(SPOIL) do
          g.avg_pct = short(g.pct_sum / g.count)
          g.worst_pct = short(g.worst_pct)
          g.first_spoils_in_min = short(g.first_spoils_in_min)
          g.pct_sum = nil
        end
        S.spoilage = SPOIL
      end
    end)

    -- [circuit] machines and inserters switched on or off by a condition.
    try(s.name .. "/circuit", function()
      -- A condition as text, e.g. "iron-plate < 1000".
      local function cstr(c)
        if type(c) ~= "table" then
          return nil
        end
        local cc = prop(c, "condition") or c
        local a = sig(prop(cc, "first_signal"))
        if not a then
          return nil
        end
        local b = sig(prop(cc, "second_signal")) or tostring(prop(cc, "constant") or 0)
        return a .. " " .. tostring(prop(cc, "comparator") or "<") .. " " .. b
      end

      -- What an inserter takes from or drops into, with its recipe if it has one.
      local function target(t)
        if not t then
          return nil
        end
        local o = {name = prop(t, "name")}
        local ok, rc = call(t, "get_recipe")
        if ok and rc then
          o.recipe = rc.name
        end
        return o
      end

      -- The signals a condition uses, so their live values can be looked up.
      local function csigs(c)
        if type(c) ~= "table" then
          return {}
        end
        local cc = prop(c, "condition") or c
        local w = {}
        local a = sig(prop(cc, "first_signal"))
        if a then
          w[a] = true
        end
        local b = sig(prop(cc, "second_signal"))
        if b then
          w[b] = true
        end
        return w
      end

      -- Red and green wire numbers. The name differs between game versions.
      local WC = defines.wire_connector_id
      local WT = defines.wire_type
      local WIRES = {
        {"red", (WC and WC.circuit_red) or (WT and WT.red)},
        {"green", (WC and WC.circuit_green) or (WT and WT.green)},
      }

      -- Live signals on an entity's wires: the 12 largest per colour, plus the value of
      -- each signal in "want", added across both colours. Returns nil if nothing is wired.
      local function nets(e, want)
        local o, vals = nil, {}
        for nm in pairs(want or {}) do
          vals[nm] = 0
        end
        for _, w in ipairs(WIRES) do
          if w[2] then
            local ok, net = call(e, "get_circuit_network", w[2])
            if ok and net then
              local sl = {}
              for _, s2 in pairs(prop(net, "signals") or {}) do
                local nm = sig(prop(s2, "signal"))
                local ct = prop(s2, "count") or 0
                if nm then
                  table.insert(sl, {nm, ct})
                  if vals[nm] then
                    vals[nm] = vals[nm] + ct
                  end
                end
              end
              table.sort(sl, function(p, q) return math.abs(p[2]) > math.abs(q[2]) end)
              local t = {network_id = prop(net, "network_id"), signal_count = #sl, signals = {}}
              for i = 1, math.min(#sl, 12) do
                t.signals[sl[i][1]] = sl[i][2]
              end
              o = o or {}
              o[w[1]] = t
            end
          end
        end
        return o, vals
      end
      local out, n = {}, 0

      -- Wired roboports: what they send, and on which signals. Stops at 40.
      local robo = {}
      local okrb, rlist = pcall(owned, "roboport")
      if okrb then
        for _, e in pairs(rlist) do
          local w = nets(e)
          if w then
            local okc, cb = call(e, "get_control_behavior")
            local r = {x = math.floor(e.position.x), y = math.floor(e.position.y), wires = w}
            if okc and cb then
              r.read_items = prop(cb, "read_items_mode") or prop(cb, "read_logistics")
              r.read_robot_stats = prop(cb, "read_robot_stats")
              r.available_logistic_signal = sig(prop(cb, "available_logistic_output_signal"))
              r.total_logistic_signal = sig(prop(cb, "total_logistic_output_signal"))
              r.available_construction_signal = sig(prop(cb, "available_construction_output_signal"))
              r.total_construction_signal = sig(prop(cb, "total_construction_output_signal"))
            end
            if #robo < 40 then
              table.insert(robo, r)
            end
          end
        end
      end
      if #robo > 0 then
        S.circuit_roboports = robo
      end
      local okl, list = pcall(owned, {
        "assembling-machine", "furnace", "rocket-silo", "inserter", "mining-drill", "pump",
        "offshore-pump",
      })
      if not okl then
        return
      end

      -- Everything that can be switched. An entity is listed only if a condition is on.
      for _, e in pairs(list) do
        local okc, cb = call(e, "get_control_behavior")
        if okc and cb then
          local rec = nil

          -- Condition on the robot network's contents.
          if prop(cb, "connect_to_logistic_network") then
            local c = cstr(prop(cb, "logistic_condition"))
            if c then
              rec = {mode = "logistic", condition = c}
            end
          end

          -- Condition on a wire signal. With both, both must be true.
          if prop(cb, "circuit_enable_disable") then
            local c = cstr(prop(cb, "circuit_condition"))
            if c then
              if rec then
                rec.mode = "logistic+circuit"
                rec.condition = rec.condition .. " AND " .. c
              else
                rec = {mode = "circuit", condition = c}
              end
            end
          end
          if rec then
            n = n + 1
            rec.name = e.name
            rec.type = e.type
            rec.status = stat(e)
            rec.x = math.floor(e.position.x)
            rec.y = math.floor(e.position.y)
            local okr, rc = call(e, "get_recipe")
            if okr and rc then
              rec.recipe = rc.name
            end
            if e.type == "inserter" then
              rec.pickup = target(prop(e, "pickup_target"))
              rec.drop = target(prop(e, "drop_target"))
            end

            -- "none" = a wire condition with no wire attached, which the game ignores.
            if rec.mode ~= "logistic" then
              local w, vals = nets(e, csigs(prop(cb, "circuit_condition")))
              if w then
                rec.wires = w
                rec.signal_values = vals
              else
                rec.wires = "none"
              end
            end

            -- Lists at most 250, but the count includes all of them.
            if n <= 250 then
              table.insert(out, rec)
            end
          end
        end
      end
      if n > 0 then
        S.circuit_controlled = {count = n, entities = out}
      end
    end)

    -- [combinators] what each one does, as text. At most 200.
    try(s.name .. "/combinators", function()
      -- A signal, with its quality if that is set, and the wire if only one is read.
      local function name(x, wires)
        local n = sig(x)
        if not n then
          return nil
        end
        local q = prop(x, "quality")
        if q and qstr(q) ~= "normal" then
          n = n .. "@" .. qstr(q)
        end
        if wires and wires.red ~= wires.green then
          n = n .. (wires.red and " (red)" or " (green)")
        end
        return n
      end
      local function outputs(list)
        local o = {}
        for _, x in pairs(list or {}) do
          if x.copy_count_from_input == false then
            table.insert(o, (name(x.signal) or "?") .. " = " .. (x.constant or 1))
          else
            table.insert(o, (name(x.signal, x.networks) or "?") .. " = its input")
          end
        end
        return table.concat(o, ", ")
      end
      local kinds = {}
      kinds["decider-combinator"] = function(cb)
        local p, o = cb.parameters, "if "
        for i, c in ipairs(p.conditions or {}) do
          if i > 1 then
            o = o .. (c.compare_type == "and" and " AND " or " OR ")
          end
          o = o .. (name(c.first_signal, c.first_signal_networks) or "?") .. " " .. (c.comparator or "<") .. " "
            .. (name(c.second_signal, c.second_signal_networks) or tostring(c.constant or 0))
        end
        local other = outputs(p.else_outputs)
        return o .. " then " .. outputs(p.outputs) .. (other ~= "" and " else " .. other or "")
      end
      kinds["arithmetic-combinator"] = function(cb)
        local p = cb.parameters
        return (name(p.first_signal, p.first_signal_networks) or tostring(p.first_constant or 0))
          .. " " .. (p.operation or "*") .. " "
          .. (name(p.second_signal, p.second_signal_networks) or tostring(p.second_constant or 0))
          .. " = " .. (name(p.output_signal) or "nothing")
      end
      kinds["selector-combinator"] = function(cb)
        local o, p = {}, cb.parameters
        for k, v in pairs(p) do
          if k ~= "operation" then
            table.insert(o, k .. " = " .. (type(v) == "table" and (name(v) or "(set)") or tostring(v)))
          end
        end
        table.sort(o)
        return (p.operation or "select") .. (#o > 0 and ": " .. table.concat(o, ", ") or "")
      end
      kinds["constant-combinator"] = function(cb)
        local o = {}
        for _, sec in pairs(cb.sections) do
          for _, f in pairs(sec.active and sec.filters or {}) do
            -- An empty slot has no value.
            if f.value then
              table.insert(o, (name(f.value) or tostring(f.value)) .. " = " .. (f.min or 0) * (prop(sec, "multiplier") or 1))
            end
          end
        end
        return (cb.enabled and "" or "off: ") .. table.concat(o, ", ")
      end
      local out, n = {}, 0
      for ty, describe in pairs(kinds) do
        for _, e in pairs(owned(ty)) do
          n = n + 1

          -- One that was never set up has no settings to read.
          local cb = e.get_control_behavior()
          local text = cb and describe(cb) or "(not set up)"
          if n <= 200 then
            table.insert(out, {
              type = ty,
              x = math.floor(e.position.x),
              y = math.floor(e.position.y),
              does = text,
              description = prop(e, "combinator_description"),
            })
          end
        end
      end
      if n > 0 then
        S.combinators = {count = n, list = out}
      end
    end)

    -- [requests] requester and buffer chests holding less than they ask for.
    try(s.name .. "/requests", function()
      local okl, list = pcall(owned, "logistic-container")
      if not okl then
        return
      end
      local need, nreq, stockc = {}, 0, {}
      for _, e in pairs(list) do
        local p = prop(e, "prototype")
        local mode = p and prop(p, "logistic_mode")
        if mode == "requester"
          or mode == "buffer"
          or (not mode and (e.name:find("requester") or e.name:find("buffer")))
        then
          nreq = nreq + 1
          local want = {}
          for _, sec in pairs(sections(e) or {}) do
            -- Add up the minimums of all active request sections.
            if sec.active ~= false then
              for _, f in pairs(sec.filters) do
                if f.min and f.min > 0 then
                  inc(want, f.name, f.min)
                end
              end
            end
          end
          if next(want) then
            local ok, inv = call(e, "get_inventory", INV.chest)
            local have = contents(ok and inv or nil)
            local net = prop(e, "logistic_network")

            -- What robots are already bringing.
            local coming, member = {}, defines.logistic_member_index.logistic_container
            local okp, point = call(e, "get_logistic_point", member)
            for _, it in pairs(okp and point and prop(point, "targeted_items_deliver") or {}) do
              inc(coming, it.name, it.count)
            end
            local nid = net and prop(net, "network_id") or 0
            for it, w in pairs(want) do
              local h = have[it] or 0
              if h < w then
                local g = need[it]
                if not g then
                  g = {item = it, chests_short = 0, short = 0, on_the_way = 0}
                  need[it] = g
                end
                g.chests_short = g.chests_short + 1
                g.short = g.short + (w - h)
                g.on_the_way = g.on_the_way + math.min(coming[it] or 0, w - h)
                if net then
                  -- Stock in the chest's own robot network, looked up once per item. Zero stock means
                  -- a real shortage; otherwise robots are probably on their way.
                  local key = nid .. "|" .. it
                  if stockc[key] == nil then
                    local okg, c = call(net, "get_item_count", it)
                    stockc[key] = okg and c or false
                  end
                  if stockc[key] then
                    g.network_stock = math.max(g.network_stock or 0, stockc[key])
                  end
                end
              end
            end
          end
        end
      end

      -- Worst first, at most 60 items.
      local arr = {}
      for _, g in pairs(need) do
        table.insert(arr, g)
      end
      table.sort(arr, function(a, b)
        return a.chests_short > b.chests_short
          or (a.chests_short == b.chests_short and a.short > b.short)
      end)
      local o = {}
      for i = 1, math.min(60, #arr) do
        o[i] = arr[i]
      end
      if nreq > 0 then
        S.unmet_requests = {
          requester_chests = nreq,
          items = o,
          note = "short = request minimum minus chest contents; on_the_way = the part of it that robots are already bringing",
        }
      end
    end)

    -- [reserves] contents of plain chests, which robots cannot see, such as reserves kept
    -- beside a rocket silo. At most 80 items.
    try(s.name .. "/reserves", function()
      local okc, list = pcall(owned, "container")
      if not okc then
        return
      end
      local tot, nch, full = {}, 0, 0
      for _, e in pairs(list) do
        local ok, inv = call(e, "get_inventory", INV.chest)
        if ok and inv and #inv > 0 then
          nch = nch + 1
          for n, a in pairs(contents(inv)) do
            inc(tot, n, a)
          end
          local oke, em = call(inv, "count_empty_stacks")
          if oke and em == 0 then
            full = full + 1
          end
        end
      end
      local arr = {}
      for n, a in pairs(tot) do
        table.insert(arr, {item = n, count = a})
      end
      table.sort(arr, function(p, q) return p.count > q.count end)
      local o = {}
      for i = 1, math.min(80, #arr) do
        o[i] = arr[i]
      end
      if nch > 0 then
        S.reserves = {
          chests = nch,
          full_chests = full,
          items = o,
          note = "plain (non-logistic) chests: off-network reserves plus any buffer chests",
        }
      end
    end)

    -- [items and fluids] made and used per minute. Fluids have no quality.
    try(s.name .. "/items", function()
      local st = force.get_item_production_statistics(s)
      S.items = statsdump(st, true)
      S.totals = {items = totals(st, true)}

      -- [quality] items made and used above normal quality, in total and in the last hour.
      try(s.name .. "/quality", function()
        local Q = {}
        for _, side in ipairs({{"input", "made"}, {"output", "used"}}) do
          for q, names in pairs(st[side[1] .. "_quality_counts"]) do
            for n, c in pairs(q ~= "normal" and names or {}) do
              if c > 0 then
                local key = n .. "@" .. q
                Q[key] = Q[key] or {item = n, quality = q, made = 0, used = 0, made_1h = 0, used_1h = 0}
                Q[key][side[2]] = c
                Q[key][side[2] .. "_1h"] = short(flow(st, {name = n, quality = q}, side[1], FP.one_hour, true))
              end
            end
          end
        end
        if next(Q) then
          S.quality = {}
          for _, g in pairs(Q) do
            table.insert(S.quality, g)
          end
        end
      end)

      -- [history] made per minute over time, for the main items. One item per step, because
      -- each takes 300 readings per window.
      try(s.name .. "/history", function()
        local names, most = {}, {}
        for n, c in pairs(st.input_counts) do
          if GRAPHED[n] or n:find("science%-pack$") then
            names[n] = true
          else
            table.insert(most, {n, c})
          end
        end
        table.sort(most, function(p, q) return p[2] > q[2] end)
        for i = 1, math.min(10, #most) do
          names[most[i][1]] = true
        end
        if not next(names) then
          return
        end
        local hours = game.tick / 216000
        S.history = {note = "items made per minute, latest first. 5h = one point per 5 hours, and so on", items = {}}
        for n in pairs(names) do
          try(s.name .. "/history", function()
            -- Only look at the qualities it was made in.
            local quals, G = {}, {}
            for q, made in pairs(st.input_quality_counts) do
              if (made[n] or 0) > 0 then
                table.insert(quals, q)
              end
            end
            for i, w in ipairs(GRAPHS) do
              -- A longer window says nothing new until the shorter one is full.
              if i == 1 or hours > GRAPHS[i - 1][1] * 10 then
                local line = {}
                for pt = 1, math.min(10, math.ceil(hours / w[1])) do
                  local sum = 0
                  for at = pt * 30 - 29, pt * 30 do
                    for _, q in pairs(quals) do
                      sum = sum + flow(st, {name = n, quality = q}, "input", w[2], false, false, at)
                    end
                  end
                  line[pt] = short(sum / 30)
                end
                G[w[1] .. "h"] = line
              end
            end
            S.history.items[n] = G
          end)
        end
      end)
    end)

    try(s.name .. "/fluids", function()
      local st = force.get_fluid_production_statistics(s)
      S.fluids = statsdump(st, false)
      S.totals = S.totals or {}
      S.totals.fluids = totals(st, false)
    end)
  end
end

-- ============================================================================
-- 4. Unautomated recipes and rocket capacities
-- ============================================================================
-- Unlocked recipes that no machine on any surface is set to. Recycling, barrels, blueprint
-- parameters and hidden recipes are left out.
try("unautomated", function()
  local used = {}
  for _, S in pairs(R.surfaces) do
    for _, g in pairs(S.crafting or {}) do
      used[g.recipe] = true
    end
  end
  local out = {}
  for n, rc in pairs(force.recipes) do
    -- A list since 2.1; it was a single "category" before. "parameters" are the stand-in
    -- recipes for blueprints.
    local cats, skip = prop(rc, "categories") or {}, false
    for _, c in pairs(cats) do
      skip = skip or c == "recycling" or c == "parameters"
    end
    if prop(rc, "enabled")
      and not used[n]
      and not skip
      and not n:find("recycling")
      and not n:find("barrel")
    then
      local p = prop(rc, "prototype")
      if not (p and prop(p, "hidden")) then
        local mp = p and prop(p, "main_product")
        local prods = p and prop(p, "products")
        local pn = (mp and mp.name) or (prods and prods[1] and prods[1].name) or nil
        table.insert(out, {recipe = n, product = pn, category = table.concat(cats, ", ")})
      end
    end
  end
  table.sort(out, function(a, b) return a.recipe < b.recipe end)
  R.unautomated = out
end)

-- How many of each item fit in one rocket: lift capacity / item weight.
try("rocket", function()
  local uc = prop(prototypes, "utility_constants")

  -- The 2.1.25 API docs do not list this constant, so the 1,000 kg fallback
  -- (1,000,000 g) is probably what gets used. It matches the game.
  local lift = uc and prop(uc, "rocket_lift_weight") or 1000000
  local items = prop(prototypes, "item")
  local o = {lift_weight = lift, per_rocket = {}}
  for _, n in pairs({
    "space-platform-starter-pack", "space-platform-foundation", "thruster",
    "asteroid-collector", "crusher", "chemical-plant", "gun-turret", "rocket-turret",
    "firearm-magazine", "piercing-rounds-magazine", "solar-panel", "accumulator",
    "cargo-landing-pad", "cargo-bay", "steam-turbine", "steam-engine", "pumpjack",
    "electric-mining-drill", "assembling-machine-2", "assembling-machine-3",
    "electric-furnace", "medium-electric-pole", "big-electric-pole", "substation",
    "express-transport-belt", "express-underground-belt", "express-splitter",
    "fast-inserter", "bulk-inserter", "inserter", "long-handed-inserter", "pipe",
    "pipe-to-ground", "pump", "storage-tank", "roboport", "construction-robot",
    "logistic-robot", "storage-chest", "requester-chest", "passive-provider-chest",
    "steel-chest", "radar", "repair-pack", "concrete", "rocket-silo", "lab",
    "processing-unit", "low-density-structure", "rocket-fuel", "electric-engine-unit",
    "steel-plate", "copper-plate", "iron-plate", "metallurgic-science-pack", "foundry",
    "big-mining-drill", "tungsten-carbide", "tungsten-plate",
  }) do
    local ip = items and prop(items, n)
    local w = ip and prop(ip, "weight")

    -- The tiny addition stops rounding from turning 50 into 49.
    if type(w) == "number" and w > 0 then
      o.per_rocket[n] = math.floor(lift / w + 1e-6)
    end
  end
  R.rocket = o
end)

-- ============================================================================
-- 5. Write the file
-- ============================================================================
-- In the mod, HOST decides where it goes. From the console, the file is written only on
-- the computer of the player who ran the command.
if HOST then
  HOST.defer(function() HOST.finish(R) end)
else
  local fn = "factory-report.json"
  helpers.write_file(fn, helpers.table_to_json(R), false, game.player and game.player.index or nil)
  game.print("Factory report written to script-output/" .. fn .. " (" .. #R.errors .. " errors)")
end
