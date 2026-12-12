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
--   2. Game and research
--   3. One pass over each surface (planet or platform), in sections:
--        pollution, evolution, platform, ship, crafting, mining, ore, defense,
--        other, nuclear, accumulators, electric, logistics, labs, storage,
--        circuit, requests, reserves, items, fluids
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
--   - A reactor between fuel cells has no neighbour bonus, so it reads 40 MW.
--   - Modules in labs, and the settings of combinators, are not recorded.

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

-- Logistic requests of a chest, landing pad or platform hub.
local function sections(e)
  local ok, ls = call(e, "get_logistic_sections")
  if not ok or not ls then
    return nil
  end
  local out = {}
  for _, sec in pairs(ls.sections) do
    local T = {active = prop(sec, "active"), group = prop(sec, "group"), filters = {}}
    for _, f in pairs(prop(sec, "filters") or {}) do
      -- A filter is either a plain name or {name, quality}.
      local v = f.value
      local nm = type(v) == "table" and v.name or v
      if type(nm) == "string" then
        table.insert(T.filters, {
          name = nm,
          quality = type(v) == "table" and qstr(v.quality) or "normal",
          min = f.min,
          max = f.max,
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
--   cnt   true = total over the window, false = rate per tick
--   useq  true = add up all qualities
local function flow(st, n, cat, prec, cnt, useq)
  if useq then
    local tot, any = 0, false
    for _, q in pairs(QUALS) do
      local ok, v = call(st, "get_flow_count", {
        name = {name = n, quality = q},
        category = cat,
        precision_index = prec,
        count = cnt,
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
  local ok, v = call(st, "get_flow_count", {name = n, category = cat, precision_index = prec, count = cnt})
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
        prod_1h = p60 / 60,
        cons_1h = c60 / 60,
        prod_10m = flow(st, n, "input", FP.ten_minutes, true, useq) / 10,
        cons_10m = flow(st, n, "output", FP.ten_minutes, true, useq) / 10,
      }
    end
  end
  return out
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
  for _, t in pairs(prop(force, "research_queue") or {}) do
    table.insert(r.queue, t.name)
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
  R.research = R.research or {}
  R.research.tech = T
end)

-- ============================================================================
-- 3. Surfaces
-- ============================================================================
-- One entry per planet or platform. Surfaces where the player has nothing are skipped.
-- Every type of building that owned() is asked for.
local TYPES = {
  ["accumulator"] = true, ["agricultural-tower"] = true, ["ammo-turret"] = true,
  ["artillery-turret"] = true, ["assembling-machine"] = true,
  ["asteroid-collector"] = true, ["beacon"] = true, ["boiler"] = true,
  ["burner-generator"] = true, ["cargo-landing-pad"] = true, ["container"] = true,
  ["electric-pole"] = true, ["electric-turret"] = true, ["entity-ghost"] = true,
  ["fluid-turret"] = true, ["furnace"] = true, ["fusion-generator"] = true,
  ["fusion-reactor"] = true, ["generator"] = true, ["heat-pipe"] = true,
  ["inserter"] = true, ["lab"] = true, ["lightning-attractor"] = true,
  ["logistic-container"] = true, ["mining-drill"] = true, ["offshore-pump"] = true,
  ["pump"] = true, ["radar"] = true, ["reactor"] = true, ["roboport"] = true,
  ["rocket-silo"] = true, ["solar-panel"] = true, ["space-platform-hub"] = true,
  ["storage-tank"] = true, ["thruster"] = true,
}

R.surfaces = {}
for _, s in pairs(game.surfaces) do
  if s.count_entities_filtered{force = force, limit = 1} > 0 then
    local S = {name = s.name}
    table.insert(R.surfaces, S)
    local pl = prop(s, "planet")
    S.planet = pl and pl.name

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

            -- Fewer than 10 rounds left counts as low on ammo.
            if tot < 10 then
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
            modules = {},
            recipe_quality = {},
            missing = {},
          }
          C[key] = g
        end
        g.count = g.count + 1
        local sn = stat(e)
        inc(g.status, sn)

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
        local sp, pb = prop(e, "crafting_speed") or 0, prop(e, "productivity_bonus") or 0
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

        -- Drop the working sums; they are not part of the report.
        g.prod_sum = nil
        g.eff_sum = nil
        g.beacon_sum = nil
        table.insert(S.crafting, g)
      end
      table.sort(S.crafting, function(a, b) return a.count > b.count end)
    end)

    -- [mining] drills and pumpjacks by type and resource, with their 8 busiest chunks.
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
      local seen, ORE, perdrill, depleted = {}, {}, {}, {}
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

        -- List up to 25 drills with nothing left to mine.
        if not any and #depleted < 25 then
          table.insert(depleted, {name = d.name, x = math.floor(p.x), y = math.floor(p.y)})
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
      for _, t in pairs(owned({"ammo-turret", "electric-turret", "fluid-turret", "artillery-turret"})) do
        local sn = stat(t)

        -- Only ammo and artillery turrets hold ammo.
        local ammo = nil
        if t.type == "ammo-turret" or t.type == "artillery-turret" then
          local ok, inv = call(t, "get_inventory", t.type == "ammo-turret" and INV.turret_ammo or INV.artillery_turret_ammo)
          if ok and inv then
            ammo = 0
            for _, c in pairs(contents(inv)) do
              ammo = ammo + c
            end
          end
          if ammo and ammo < 10 then
            D.low_ammo_turrets = D.low_ammo_turrets + 1
          end
        end
        if (sn ~= "working" and sn ~= "normal") or (ammo and ammo < 10) then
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

    -- [defense, damage] looks at every building the player owns, belts and pipes too, so
    -- it works in batches. The mod can then spread them over several ticks.
    try(s.name .. "/damage", function()
      local D, HS = S.defense, {}
      local list = s.find_entities_filtered{force = force}
      for first = 1, #list, 2000 do
        try(s.name .. "/damage", function()
          for i = first, math.min(first + 1999, #list) do
            local e = list[i]
            local ok, hr = call(e, "get_health_ratio")
            if ok and hr and hr < 1 then
              inc(D.damaged, e.name)
              inc(HS, chunkkey(e.position))
            end
          end
        end)
      end
      try(s.name .. "/damage", function() D.damaged_hotspots = top(HS, 10) end)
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

    -- [nuclear] reactors, exchangers, heat pipes and turbines, and the weakest link.
    try(s.name .. "/nuclear", function()
      local okR, rs = pcall(owned, "reactor")
      if not okR or #rs == 0 then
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
        temperature_unit = "C",
        heat_mw_note = "reactor heat = max energy usage x (1 + neighbour_bonus)",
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
      for _, v in pairs({N.heat_mw, N.heat_exchangers and N.heat_exchangers.max_mw or 0, tmw}) do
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
            N.input[n] = v
            N.input_total = N.input_total + v
          end
        end
        for n in pairs(st.output_counts) do
          local v = flow(st, n, "output", FP.one_minute, false, true) * 60
          if v > 0 then
            N.output[n] = v
            N.output_total = N.output_total + v
          end
        end
        if N.input_total > 0 or N.output_total > 0 then
          table.insert(S.electric, N)
        end
      end
    end)

    -- [logistics] robots (total and idle), roboports and contents of each network.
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
        }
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

    -- [labs] status, and which of the current research's packs each lab is out of.
    try(s.name .. "/labs", function()
      local cr = prop(force, "current_research")
      local ings = cr and prop(cr, "research_unit_ingredients")
      local L = {count = 0, status = {}, missing = {}}
      if ings then
        L.research_needs = {}
        for _, ing in pairs(ings) do
          table.insert(L.research_needs, ing.name)
        end
      end
      for _, e in pairs(owned("lab")) do
        L.count = L.count + 1
        inc(L.status, stat(e))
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

    -- [circuit] machines and inserters switched on or off by a condition.
    try(s.name .. "/circuit", function()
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
            local nid = net and prop(net, "network_id") or 0
            for it, w in pairs(want) do
              local h = have[it] or 0
              if h < w then
                local g = need[it]
                if not g then
                  g = {item = it, chests_short = 0, short = 0}
                  need[it] = g
                end
                g.chests_short = g.chests_short + 1
                g.short = g.short + (w - h)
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
          note = "request minimum minus chest contents; items already in flight count as short, so small shortfalls are normal",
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
      S.items = statsdump(force.get_item_production_statistics(s), true)
    end)

    try(s.name .. "/fluids", function()
      S.fluids = statsdump(force.get_fluid_production_statistics(s), false)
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
