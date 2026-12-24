-- Mock Factorio 2.1 runtime for smoke-testing factory-report.lua outside the game.
-- Usage: lua mock-harness.lua <script.lua>   (a leading "/c " in the script is stripped)
-- Mock objects raise errors on unknown keys, like real LuaObjects, so prop()/pcall paths get exercised.

local function strict(kind, fields)
  return setmetatable(fields, {__index = function(_, k) error(kind .. " doesn't contain key " .. tostring(k), 2) end})
end

defines = {
  entity_status = {working = 1, no_ingredients = 2, full_output = 3, no_power = 4, low_power = 5, no_minable_resources = 6, waiting_for_source_items = 7, no_ammo = 8, item_ingredient_shortage = 9, fluid_ingredient_shortage = 10, missing_science_packs = 11, normal = 12, paused = 13, disabled_by_control_behavior = 14},
  inventory = {character_armor = 5, chest = 1, fuel = 1, crafter_input = 2, crafter_output = 3, crafter_modules = 4, lab_input = 2, lab_modules = 3, cargo_landing_pad_main = 1, cargo_landing_pad_trash = 2, hub_main = 1, hub_trash = 2, turret_ammo = 1, artillery_turret_ammo = 1, agricultural_tower_input = 1, agricultural_tower_output = 2},
  space_platform_state = {waiting_at_station = 1, on_the_path = 2},
  flow_precision_index = {five_seconds = 0, one_minute = 1, ten_minutes = 2, one_hour = 3, ten_hours = 4, fifty_hours = 5, two_hundred_fifty_hours = 6, one_thousand_hours = 7},
  train_state = {on_the_path = 0, no_path = 1, wait_station = 2},
  rocket_silo_status = {building_rocket = 0, rocket_ready = 1},
  logistic_member_index = {logistic_container = 0},
  wire_connector_id = {circuit_red = 1, circuit_green = 2},
}

local function recipe_proto(name, energy, products, ingredients)
  return strict("LuaRecipePrototype", {name = name, energy = energy, products = products, ingredients = ingredients})
end
local recipes = {
  ["iron-gear-wheel"] = recipe_proto("iron-gear-wheel", 0.5, {{type = "item", name = "iron-gear-wheel", amount = 1}}, {{type = "item", name = "iron-plate", amount = 2}}),
  ["iron-plate"] = recipe_proto("iron-plate", 3.2, {{type = "item", name = "iron-plate", amount = 1}}, {{type = "item", name = "iron-ore", amount = 1}}),
  ["scrap-recycling"] = recipe_proto("scrap-recycling", 0.2, {{type = "item", name = "iron-gear-wheel", amount = 1, independent_probability = 0.2, shared_probability = {min = 0, max = 1}}, {type = "item", name = "solid-fuel", amount_min = 0, amount_max = 2, independent_probability = 0.07, shared_probability = {min = 0, max = 1}}}, {{type = "item", name = "scrap", amount = 1}}),
  ["rocket-part"] = recipe_proto("rocket-part", 3, {{type = "item", name = "rocket-part", amount = 1, ignored_by_productivity = 0, extra_count_fraction = 0}}, {{type = "item", name = "processing-unit", amount = 1}}),
  ["kovarex-enrichment-process"] = recipe_proto("kovarex-enrichment-process", 60, {{type = "item", name = "uranium-235", amount = 41}, {type = "item", name = "uranium-238", amount = 2}}, {{type = "item", name = "uranium-235", amount = 40}, {type = "item", name = "uranium-238", amount = 5}}),
  -- one roll decides between two products, and the rare one keeps some from productivity
  ["uranium-processing"] = recipe_proto("uranium-processing", 12, {{type = "item", name = "uranium-235", amount = 1, independent_probability = 1, shared_probability = {min = 0, max = 0.25}}, {type = "item", name = "uranium-238", amount = 2, independent_probability = 1, shared_probability = {min = 0.25, max = 1}, ignored_by_productivity = 1}}, {{type = "item", name = "uranium-ore", amount = 10}}),
  ["plastic-bar"] = recipe_proto("plastic-bar", 1, {{type = "item", name = "plastic-bar", amount = 2}}, {{type = "fluid", name = "petroleum-gas", amount = 20}, {type = "item", name = "coal", amount = 1}}),
  ["utility-science-pack"] = recipe_proto("utility-science-pack", 21, {{type = "item", name = "utility-science-pack", amount = 5}}, {{type = "item", name = "low-density-structure", amount = 3}, {type = "item", name = "processing-unit", amount = 2}, {type = "item", name = "flying-robot-frame", amount = 1}}),
}
prototypes = {
  quality = {normal = strict("LuaQualityPrototype", {name = "normal", hidden = false}), rare = strict("LuaQualityPrototype", {name = "rare", hidden = false}), ["quality-unknown"] = strict("LuaQualityPrototype", {name = "quality-unknown", hidden = true})},
  recipe = setmetatable({}, {__index = function(_, k) local r = recipes[k] if r then return r end error("Key '" .. tostring(k) .. "' not found") end}),
  item = setmetatable({
    ["thruster"] = strict("LuaItemPrototype", {name = "thruster", weight = 200000}),
    ["space-platform-foundation"] = strict("LuaItemPrototype", {name = "space-platform-foundation", weight = 20000}),
    ["cargo-landing-pad"] = strict("LuaItemPrototype", {name = "cargo-landing-pad", weight = 1000000}),
    ["pipe"] = strict("LuaItemPrototype", {name = "pipe", weight = 1000 / 3}),
    ["iron-plate"] = strict("LuaItemPrototype", {name = "iron-plate", weight = 1000, get_spoil_ticks = function() return 0 end}),
    ["bioflux"] = strict("LuaItemPrototype", {name = "bioflux", weight = 1000, get_spoil_ticks = function() return 432000 end}),
  }, {__index = function(_, k) error("Key '" .. tostring(k) .. "' not found") end}),
  entity = {
    ["big-biter"] = strict("LuaEntityPrototype", {type = "unit"}), ["tree-01"] = strict("LuaEntityPrototype", {type = "tree"}),
    ["iron-ore"] = strict("LuaEntityPrototype", {type = "resource", infinite_resource = false, normal_resource_amount = 0}),
    ["copper-ore"] = strict("LuaEntityPrototype", {type = "resource", infinite_resource = false, normal_resource_amount = 0}),
    ["crude-oil"] = strict("LuaEntityPrototype", {type = "resource", infinite_resource = true, normal_resource_amount = 300000}),
  },
  utility_constants = strict("LuaUtilityConstants", {rocket_lift_weight = 1000000}),
}
local Q = prototypes.quality

local function module_inv(contents)
  return strict("LuaInventory", {get_contents = function() return contents end})
end
-- full inventory mock: contents is {name = count}; supports #inv, count_empty_stacks(), name
local function inv(name, slots, contents_by_name)
  local arr, used = {}, 0
  for n, c in pairs(contents_by_name) do table.insert(arr, {name = n, count = c, quality = "normal"}) used = used + 1 end
  local t = {name = name, get_contents = function() return arr end, count_empty_stacks = function() return slots - used end,
    get_insertable_count = function(n) return (slots - used) * 100 end}
  return setmetatable(t, {__len = function() return slots end, __index = function(_, k) error("LuaInventory doesn't contain key " .. tostring(k), 2) end})
end
local function invs(by_index) return function(i) return by_index[i] end end
-- rare: {name = count} of what was also made in rare quality. The latest 30 of the 300 samples are twice the older ones.
local function flowstats(inputs, outputs, rare)
  local calls = 0
  return strict("LuaFlowStatistics", {
    input_counts = inputs, output_counts = outputs,
    input_quality_counts = {normal = inputs, rare = rare or {}}, output_quality_counts = {normal = outputs, rare = {}},
    get_flow_count = function(a)
      calls = calls + 1
      assert(type(a) == "table" and a.category and a.precision_index, "bad get_flow_count args")
      local name, q = a.name, "normal"
      if type(name) == "table" then q = name.quality name = name.name end
      local src = a.category == "input" and inputs or outputs
      local base = src[name]
      if q ~= "normal" then return rare and a.category == "input" and rare[name] or 0 end
      if not base then return 0 end
      if a.sample_index then assert(a.sample_index >= 1 and a.sample_index <= 300 and not a.count) return a.sample_index <= 30 and base or base / 2 end
      if a.count then return base * (a.precision_index == 3 and 60 or 10) end
      return base
    end,
  })
end

-- stacks of items that can spoil: each {name, count, share spoiled}. Slots without one are empty.
local function stack(name, count, part)
  return strict("LuaItemStack", {valid_for_read = true, name = name, count = count, spoil_percent = part, spoil_tick = 1000000 + (1 - part) * 432000})
end
local function spoiling(name, slots, stacks)
  local names = {}
  for _, s in ipairs(stacks) do names[s[1]] = (names[s[1]] or 0) + s[2] end
  local i = inv(name, slots, names)
  for n = 1, slots do
    local s = stacks[n]
    rawset(i, n, s and stack(s[1], s[2], s[3]) or strict("LuaItemStack", {valid_for_read = false}))
  end
  return i
end
local idnext = 0
local function entity(f)
  idnext = idnext + 1
  f.unit_number = idnext
  f.valid = true
  f.quality = f.quality or Q.normal
  f.position = f.position or {x = 10.5 * idnext, y = -3.5}
  return strict("LuaEntity", f)
end

local nauvis_stats = flowstats({["iron-plate"] = 900, ["iron-gear-wheel"] = 400}, {["iron-plate"] = 800, ["iron-ore"] = 950}, {["speed-module"] = 4})
local nauvis_fluids = flowstats({["water"] = 12000}, {["water"] = 11000})
local killed = flowstats({["big-biter"] = 700, ["tree-01"] = 20, ["stone-wall"] = 2}, {["stone-wall"] = 5})
local built = flowstats({["transport-belt"] = 300}, {["transport-belt"] = 40})
local elec = flowstats({["assembling-machine-3"] = 5e6, ["electric-furnace"] = 3e6}, {["steam-turbine"] = 9e6}, {["assembling-machine-3"] = 1e6})
local ore = entity({name = "iron-ore", type = "resource", amount = 50000})

local subnet = strict("LuaElectricSubNetwork", {parent_network = strict("LuaElectricNetwork", {flow_last_tick = {maximum_production = 4e6, maximum_consumption = 2e6, consumption_satisfaction = 0.75}})})
local function signals(list) local o = {} for _, s in ipairs(list) do table.insert(o, {value = {type = "item", name = s[1]}, min = s[2]}) end return o end
-- two assemblers, the second with a condition, and the chest both are emptied into
local gears = entity({name = "assembling-machine-3", type = "assembling-machine", status = 1, crafting_speed = 2.5, productivity_bonus = 0.1, products_finished = 900, position = {x = 10.5, y = -3.5},
  get_recipe = function() return strict("LuaRecipe", {name = "iron-gear-wheel"}), Q.normal end,
  get_beacons = function() return {1, 2} end,
  get_module_inventory = function() return module_inv({{name = "speed-module-3", count = 4, quality = "rare"}}) end})
local capped_gears = entity({name = "assembling-machine-1", type = "assembling-machine", position = {x = 14.5, y = -3.5},
  get_recipe = function() return strict("LuaRecipe", {name = "iron-gear-wheel"}), Q.normal end,
  get_control_behavior = function() return strict("LuaAssemblingMachineControlBehavior", {connect_to_logistic_network = true}) end})
local gear_chest = entity({name = "passive-provider-chest", type = "logistic-container", get_inventory = invs({[1] = inv("chest", 48, {["iron-gear-wheel"] = 700})})})
-- machines with more than one inserter. Only some of the inserters have a condition
local function maker(recipe, x)
  return entity({name = "assembling-machine-2", type = "assembling-machine", position = {x = x, y = 20.5}, get_recipe = function() return strict("LuaRecipe", {name = recipe}), Q.normal end})
end
local function chest(free) return entity({name = "steel-chest", type = "container-x", get_inventory = invs({[1] = inv("chest", free, {})})}) end
local function inserter(from, to, capped)
  return entity({name = "inserter", type = "inserter", status = 1, pickup_target = from, drop_target = to,
    get_control_behavior = function() return capped and strict("LuaInserterControlBehavior", {connect_to_logistic_network = true}) or nil end})
end
local half_capped, all_capped, to_belt = maker("plastic-bar", 20.5), maker("plastic-bar", 24.5), maker("utility-science-pack", 28.5)
local filling, capped_chest, science_chest = chest(3), chest(5), chest(7)
for _, c in ipairs({filling, capped_chest, science_chest}) do c.type = "container" end
local nauvis_entities = {
  inserter(half_capped, filling, true), inserter(half_capped, filling, false),
  inserter(all_capped, capped_chest, true), inserter(all_capped, capped_chest, true),
  inserter(to_belt, science_chest, true), inserter(to_belt, entity({name = "transport-belt", type = "transport-belt"}), false),
  gears,
  entity({name = "inserter", type = "inserter", status = 1, pickup_target = gears, drop_target = gear_chest}),
  entity({name = "inserter", type = "inserter", status = 1, pickup_target = gears, drop_target = gear_chest}),
  entity({name = "inserter", type = "inserter", status = 1, pickup_target = capped_gears, drop_target = gear_chest}),
  -- starved: has 1 iron plate, needs 2
  entity({name = "assembling-machine-3", type = "assembling-machine", status = 9, crafting_speed = 1.25, productivity_bonus = 0, products_finished = 100,
    get_recipe = function() return strict("LuaRecipe", {name = "iron-gear-wheel"}), Q.normal end,
    get_beacons = function() return {} end,
    get_inventory = invs({[2] = inv("crafter_input", 1, {["iron-plate"] = 1})}),
    get_module_inventory = function() return module_inv({}) end}),
  -- idle furnace: get_recipe returns nil, previous_recipe holds a prototype object; empty input
  entity({name = "electric-furnace", type = "furnace", status = 2, crafting_speed = 2, productivity_bonus = 0,
    get_recipe = function() return nil end, previous_recipe = {name = recipes["iron-plate"], quality = Q.normal},
    get_beacons = function() return {} end,
    get_inventory = invs({[2] = inv("crafter_input", 1, {})}),
    get_module_inventory = function() return module_inv({}) end}),
  -- fluid-starved chem plant: has coal, only 5 petroleum (needs 20)
  entity({name = "chemical-plant", type = "assembling-machine", status = 10, crafting_speed = 1, productivity_bonus = 0,
    get_recipe = function() return strict("LuaRecipe", {name = "plastic-bar"}), Q.normal end,
    get_beacons = function() return {} end,
    get_inventory = invs({[2] = inv("crafter_input", 1, {coal = 3})}),
    get_fluid_contents = function() return {["petroleum-gas"] = 5} end,
    get_module_inventory = function() return module_inv({}) end}),
  -- item-starved chem plant: plenty of petroleum, no coal. Petroleum must not be reported as missing.
  entity({name = "chemical-plant", type = "assembling-machine", status = 9, crafting_speed = 1, productivity_bonus = 0,
    get_recipe = function() return strict("LuaRecipe", {name = "plastic-bar"}), Q.normal end,
    get_beacons = function() return {} end,
    get_inventory = invs({[2] = inv("crafter_input", 1, {})}),
    get_fluid_contents = function() return {["petroleum-gas"] = 40} end,
    get_module_inventory = function() return module_inv({}) end}),
  -- utility science: two starved, missing different things
  entity({name = "assembling-machine-2", type = "assembling-machine", status = 9, crafting_speed = 0.75, productivity_bonus = 0,
    get_recipe = function() return strict("LuaRecipe", {name = "utility-science-pack"}), Q.normal end,
    get_beacons = function() return {} end,
    get_inventory = invs({[2] = inv("crafter_input", 3, {["processing-unit"] = 10, ["flying-robot-frame"] = 2})}),
    get_module_inventory = function() return module_inv({}) end}),
  entity({name = "assembling-machine-2", type = "assembling-machine", status = 9, crafting_speed = 0.75, productivity_bonus = 0,
    get_recipe = function() return strict("LuaRecipe", {name = "utility-science-pack"}), Q.normal end,
    get_beacons = function() return {} end,
    get_inventory = invs({[2] = inv("crafter_input", 3, {["processing-unit"] = 10, ["low-density-structure"] = 1})}),
    get_module_inventory = function() return module_inv({}) end}),
  entity({name = "centrifuge", type = "assembling-machine", status = 1, crafting_speed = 1, productivity_bonus = 0,
    get_recipe = function() return strict("LuaRecipe", {name = "kovarex-enrichment-process"}), Q.normal end,
    get_beacons = function() return {} end,
    get_module_inventory = function() return module_inv({}) end}),
  entity({name = "centrifuge", type = "assembling-machine", status = 1, crafting_speed = 1, productivity_bonus = 1,
    get_recipe = function() return strict("LuaRecipe", {name = "uranium-processing"}), Q.normal end,
    get_beacons = function() return {} end,
    get_module_inventory = function() return module_inv({}) end}),
  entity({name = "cargo-landing-pad", type = "cargo-landing-pad", status = 12,
    get_max_inventory_index = function() return 2 end,
    get_inventory = invs({[1] = inv("cargo_landing_pad_main", 80, {["space-science-pack"] = 12}), [2] = inv("cargo_landing_pad_trash", 10, {})}),
    get_logistic_sections = function() return strict("LuaLogisticSections", {sections = {
      strict("LuaLogisticSection", {active = true, group = "", filters = {{value = {name = "space-science-pack", quality = Q.normal, type = "item"}, min = 1000}, {value = {name = "calcite", quality = "normal"}, min = 50, max = 100}}}),
    }}) end}),
  -- furnace never used: no recipe at all
  entity({name = "stone-furnace", type = "furnace", status = 2, crafting_speed = 1, productivity_bonus = 0,
    get_recipe = function() return nil end, previous_recipe = nil,
    get_beacons = function() return {} end,
    get_module_inventory = function() return module_inv({}) end}),
  entity({name = "recycler", type = "furnace", status = 3, crafting_speed = 0.5, productivity_bonus = 0,
    get_recipe = function() return strict("LuaRecipe", {name = "scrap-recycling"}), Q.rare end,
    get_beacons = function() return {} end,
    get_module_inventory = function() return module_inv({{name = "quality-module-3", count = 4, quality = Q.rare}}) end}),
  entity({name = "rocket-silo", type = "rocket-silo", status = 1, crafting_speed = 1, productivity_bonus = 0.5, rocket_silo_status = 0, rocket_parts = 37,
    get_recipe = function() return strict("LuaRecipe", {name = "rocket-part"}), Q.normal end,
    get_beacons = function() return {} end,
    get_module_inventory = function() return module_inv({}) end}),
  -- drills: A and B share one tile; A uses the property, B only has the method; C is depleted; pumpjack on oil
  entity({name = "electric-mining-drill", type = "mining-drill", status = 1, mining_target = ore, productivity_bonus = 0.3, position = {x = 100.5, y = 100.5},
    prototype = strict("LuaEntityPrototype", {mining_drill_radius = 2.49}),
    get_module_inventory = function() return module_inv({{name = "productivity-module", count = 3, quality = "normal"}}) end}),
  entity({name = "electric-mining-drill", type = "mining-drill", status = 1, mining_target = ore, productivity_bonus = 0.3, position = {x = 104.5, y = 100.5},
    prototype = strict("LuaEntityPrototype", {get_mining_drill_radius = function(q) return 2.49 end}),
    get_module_inventory = function() return module_inv({}) end}),
  entity({name = "electric-mining-drill", type = "mining-drill", status = 6, mining_target = nil, productivity_bonus = 0.3, position = {x = 200.5, y = 200.5},
    prototype = strict("LuaEntityPrototype", {mining_drill_radius = 2.49, mining_speed = 2.5, resource_drain_rate_percent = 50}),
    get_module_inventory = function() return module_inv({}) end}),
  entity({name = "pumpjack", type = "mining-drill", status = 1, productivity_bonus = 0.3, position = {x = 300.5, y = 300.5},
    prototype = strict("LuaEntityPrototype", {mining_drill_radius = 0.49}),
    get_module_inventory = function() return module_inv({}) end}),
  entity({name = "iron-ore", type = "resource", amount = 20000, position = {x = 99.5, y = 100.5}, prototype = strict("LuaEntityPrototype", {infinite_resource = false, normal_resource_amount = 0})}),
  entity({name = "iron-ore", type = "resource", amount = 600000, position = {x = 102.5, y = 101.5}, prototype = strict("LuaEntityPrototype", {infinite_resource = false, normal_resource_amount = 0})}),
  entity({name = "iron-ore", type = "resource", amount = 1000, position = {x = 140.5, y = 140.5}, prototype = strict("LuaEntityPrototype", {infinite_resource = false, normal_resource_amount = 0})}),
  entity({name = "copper-ore", type = "resource", amount = 80000, position = {x = 105.5, y = 99.5}, prototype = strict("LuaEntityPrototype", {infinite_resource = false, normal_resource_amount = 0})}),
  entity({name = "crude-oil", type = "resource", amount = 150000, position = {x = 300.5, y = 300.5}, prototype = strict("LuaEntityPrototype", {infinite_resource = true, normal_resource_amount = 300000})}),
  -- defense: damaged wall + ghost, low-ammo gun turret, unpowered laser turret, roboport for base centre, enemies
  entity({name = "stone-wall", type = "wall", position = {x = 410.5, y = 310.5}, get_health_ratio = function() return 0.4 end}),
  entity({name = "stone-wall", type = "wall", position = {x = 411.5, y = 311.5}, get_health_ratio = function() return 1 end}),
  entity({name = "entity-ghost", type = "entity-ghost", ghost_name = "stone-wall", position = {x = 412.5, y = 312.5}}),
  entity({name = "gun-turret", type = "ammo-turret", status = 1, kills = 321, position = {x = 408, y = 308}, get_health_ratio = function() return 0.9 end,
    get_inventory = invs({[1] = inv("turret_ammo", 1, {["firearm-magazine"] = 4})})}),
  -- has just fired one of the 10 rounds that inserters load
  entity({name = "gun-turret", type = "ammo-turret", status = 1, kills = 0, position = {x = 409, y = 308}, get_health_ratio = function() return 1 end,
    get_inventory = invs({[1] = inv("turret_ammo", 1, {["firearm-magazine"] = 9})})}),
  entity({name = "laser-turret", type = "electric-turret", status = 4, position = {x = 420, y = 308}}),
  entity({name = "flamethrower-turret", type = "fluid-turret", status = 1, position = {x = 2000, y = 2000}, get_fluid_segment_id = function() return 5 end}),
  entity({name = "roboport", type = "roboport", status = 1, position = {x = 40, y = 40}}),
  entity({name = "big-spitter-spawner", type = "unit-spawner", enemy = true, position = {x = 500, y = 500}}),
  entity({name = "biter-spawner", type = "unit-spawner", enemy = true, position = {x = 40, y = 2000}}),
  -- Inserters load 5 shells, so the first is full and the second is nearly empty.
  entity({name = "artillery-turret", type = "artillery-turret", status = 1, position = {x = 150, y = 8}, get_inventory = invs({[1] = inv("artillery_turret_ammo", 1, {["artillery-shell"] = 5})})}),
  entity({name = "artillery-turret", type = "artillery-turret", status = 1, position = {x = 160, y = 8}, get_inventory = invs({[1] = inv("artillery_turret_ammo", 1, {["artillery-shell"] = 1})})}),
  entity({name = "big-worm-turret", type = "turret", enemy = true, position = {x = 510, y = 500}}),
  entity({name = "lab", type = "lab", status = 11, speed_bonus = 1.5, productivity_bonus = 0, get_inventory = invs({[2] = inv("lab_input", 7, {["automation-science-pack"] = 5, ["space-science-pack"] = 1})}),
    prototype = strict("LuaEntityPrototype", {get_researching_speed = function() return 1 end, science_pack_drain_rate_percent = 100}),
    get_module_inventory = function() return inv("lab_modules", 2, {}) end}),
  -- a lab that is twice as fast and needs half as much of each pack
  entity({name = "biolab", type = "lab", status = 11, speed_bonus = 1.5, productivity_bonus = 0.2, get_inventory = invs({[2] = inv("lab_input", 7, {["automation-science-pack"] = 5, ["utility-science-pack"] = 2})}),
    prototype = strict("LuaEntityPrototype", {get_researching_speed = function() return 2 end, science_pack_drain_rate_percent = 50}),
    get_module_inventory = function() return inv("lab_modules", 4, {["productivity-module"] = 2}) end}),
  entity({name = "small-electric-pole", type = "electric-pole", electric_network_id = 7, electric_network_statistics = elec, electric_network = subnet}),
  entity({name = "small-electric-pole", type = "electric-pole", electric_network_id = 7, electric_network_statistics = elec, electric_network = subnet}),
  entity({name = "accumulator", type = "accumulator", energy = 2.5e6, electric_buffer_size = 5e6}),
  entity({name = "inserter", type = "inserter"}),
  -- circuit-controlled: assembler capped on a logistic condition (2.0 shape), disabled
  entity({name = "assembling-machine-2", type = "assembling-machine", status = 14, crafting_speed = 0.75, productivity_bonus = 0, position = {x = 600.5, y = 600.5},
    get_recipe = function() return strict("LuaRecipe", {name = "efficiency-module"}), Q.normal end,
    get_beacons = function() return {} end,
    get_module_inventory = function() return module_inv({}) end,
    get_control_behavior = function() return strict("LuaAssemblingMachineControlBehavior", {connect_to_logistic_network = true, circuit_enable_disable = false,
      logistic_condition = {first_signal = {type = "item", name = "efficiency-module"}, comparator = "<", constant = 200}}) end}),
  -- inserter wired to a chest, 1.1-style {condition=..., fulfilled=...}; picks from a centrifuge, drops into a provider chest
  entity({name = "fast-inserter", type = "inserter", status = 1, position = {x = 610.5, y = 600.5},
    pickup_target = entity({name = "centrifuge", type = "assembling-machine-x", get_recipe = function() return strict("LuaRecipe", {name = "kovarex-enrichment-process"}), Q.normal end}),
    drop_target = entity({name = "passive-provider-chest", type = "logistic-container-x"}),
    get_control_behavior = function() return strict("LuaInserterControlBehavior", {connect_to_logistic_network = false, circuit_enable_disable = true,
      circuit_condition = {condition = {first_signal = {type = "item", name = "uranium-235"}, comparator = ">", constant = 100}, fulfilled = true}}) end,
    get_circuit_network = function(w) if w == 1 then return strict("LuaCircuitNetwork", {network_id = 11, signals = {{signal = {type = "item", name = "uranium-235"}, count = 150}, {signal = {type = "item", name = "uranium-238"}, count = 40}}}) end return nil end}),
  -- robot inserter: condition on the item signal, but the roboport outputs robot stats on letters, so construction-robot reads 0
  entity({name = "inserter", type = "inserter", status = 7, position = {x = 620.5, y = 600.5},
    pickup_target = entity({name = "requester-chest", type = "logistic-container-x"}), drop_target = entity({name = "roboport", type = "roboport-x"}),
    get_control_behavior = function() return strict("LuaInserterControlBehavior", {connect_to_logistic_network = false, circuit_enable_disable = true,
      circuit_condition = {first_signal = {type = "item", name = "construction-robot"}, comparator = "<", constant = 50}}) end,
    get_circuit_network = function(w) if w == 1 then return strict("LuaCircuitNetwork", {network_id = 12, signals = {{signal = {type = "virtual", name = "signal-X"}, count = 100}, {signal = {type = "virtual", name = "signal-Y"}, count = 110}, {signal = {type = "virtual", name = "signal-Z"}, count = 20}, {signal = {type = "virtual", name = "signal-T"}, count = 30}}}) end return nil end}),
  -- circuit-mode inserter with no wire at all: condition is ignored in game
  entity({name = "inserter", type = "inserter", status = 7, position = {x = 621.5, y = 600.5},
    get_control_behavior = function() return strict("LuaInserterControlBehavior", {connect_to_logistic_network = false, circuit_enable_disable = true,
      circuit_condition = {first_signal = {type = "item", name = "logistic-robot"}, comparator = "<", constant = 100}}) end,
    get_circuit_network = function() return nil end}),
  -- roboport wired with robot statistics on (2.0 control behavior)
  entity({name = "roboport", type = "roboport", status = 1, position = {x = 630, y = 600},
    get_control_behavior = function() return strict("LuaRoboportControlBehavior", {read_items_mode = 0, read_robot_stats = true,
      available_logistic_output_signal = {type = "virtual", name = "signal-X"}, total_logistic_output_signal = {type = "virtual", name = "signal-Y"},
      available_construction_output_signal = {type = "virtual", name = "signal-Z"}, total_construction_output_signal = {type = "virtual", name = "signal-T"}}) end,
    get_circuit_network = function(w) if w == 1 then return strict("LuaCircuitNetwork", {network_id = 12, signals = {{signal = {type = "virtual", name = "signal-X"}, count = 100}, {signal = {type = "virtual", name = "signal-Z"}, count = 20}}}) end return nil end}),
  -- inserter with a control behavior but no condition set: must be skipped
  entity({name = "inserter", type = "inserter", status = 7, get_control_behavior = function() return strict("LuaInserterControlBehavior", {connect_to_logistic_network = false, circuit_enable_disable = false}) end}),
  -- requester chests: one short of LDS (network has none), one satisfied, one buffer short of PU; a passive provider is ignored
  entity({name = "requester-chest", type = "logistic-container", prototype = strict("LuaEntityPrototype", {logistic_mode = "requester"}),
    get_logistic_sections = function() return strict("LuaLogisticSections", {sections = {strict("LuaLogisticSection", {active = true, group = "", multiplier = 2, filters = {{value = {name = "low-density-structure", quality = "normal"}, min = 15}, {value = {name = "processing-unit", quality = "normal"}, min = 10}}})}}) end,
    get_inventory = invs({[1] = inv("chest", 48, {["low-density-structure"] = 4, ["processing-unit"] = 20})}),
    get_logistic_point = function(i) assert(i == 0) return strict("LuaLogisticPoint", {targeted_items_deliver = {{name = "low-density-structure", count = 10, quality = "normal"}}}) end,
    logistic_network = strict("LuaLogisticNetwork", {network_id = 1, get_item_count = function(n) return n == "processing-unit" and 5000 or 0 end})}),
  entity({name = "requester-chest", type = "logistic-container", prototype = strict("LuaEntityPrototype", {logistic_mode = "requester"}),
    get_logistic_sections = function() return strict("LuaLogisticSections", {sections = {strict("LuaLogisticSection", {active = true, group = "", filters = {{value = {name = "low-density-structure", quality = "normal"}, min = 10}}})}}) end,
    get_inventory = invs({[1] = inv("chest", 48, {})}),
    logistic_network = strict("LuaLogisticNetwork", {network_id = 1, get_item_count = function(n) return 0 end})}),
  entity({name = "buffer-chest", type = "logistic-container", prototype = strict("LuaEntityPrototype", {logistic_mode = "buffer"}),
    get_logistic_sections = function() return strict("LuaLogisticSections", {sections = {strict("LuaLogisticSection", {active = false, group = "", filters = {{value = {name = "rocket-fuel", quality = "normal"}, min = 99}}}), strict("LuaLogisticSection", {active = true, group = "", filters = {{value = {name = "processing-unit", quality = "normal"}, min = 50}}})}}) end,
    get_logistic_point = function(i) return strict("LuaLogisticPoint", {targeted_items_deliver = {{name = "processing-unit", count = 99, quality = "normal"}}}) end,
    get_inventory = invs({[1] = inv("chest", 48, {["processing-unit"] = 10})})}),
  entity({name = "passive-provider-chest", type = "logistic-container", prototype = strict("LuaEntityPrototype", {logistic_mode = "passive-provider"})}),
  -- off-network reserve chests: one full steel chest of PU, one partial iron chest
  entity({name = "steel-chest", type = "container", get_inventory = invs({[1] = inv("chest", 1, {["processing-unit"] = 4800})})}),
  entity({name = "iron-chest", type = "container", get_inventory = invs({[1] = inv("chest", 32, {["low-density-structure"] = 300, ["processing-unit"] = 10})})}),
  -- nuclear: reactor A uses the 2.0 method + 2.0 currently_burning pair; reactor B only has the 1.1 property and no burner
  entity({name = "nuclear-reactor", type = "reactor", status = 1, neighbour_bonus = 0, temperature = 812.5, position = {x = -50.5, y = -50.5},
    neighbour_connectable_connections = {{first = true, target = {unit_number = 9001}}, {first = true, target = {unit_number = 9001}}, {first = false, target = {unit_number = 9002}}, {first = true}},
    prototype = strict("LuaEntityPrototype", {neighbour_bonus = 1, get_max_energy_usage = function(q) return 40e6 / 60 end}),
    burner = strict("LuaBurner", {inventory = inv("fuel", 1, {["uranium-fuel-cell"] = 12}), burnt_result_inventory = inv("burnt_result", 1, {["depleted-uranium-fuel-cell"] = 3}),
      currently_burning = {name = strict("LuaItemPrototype", {name = "uranium-fuel-cell"}), quality = Q.normal}, remaining_burning_fuel = 4.2e9})}),
  entity({name = "nuclear-reactor", type = "reactor", status = 1, neighbour_bonus = 1, temperature = 790, position = {x = -45.5, y = -50.5},
    prototype = strict("LuaEntityPrototype", {max_energy_usage = 40e6 / 60})}),
  -- to the game this is a reactor too
  entity({name = "heating-tower", type = "reactor", status = 1, neighbour_bonus = 0, temperature = 20,
    prototype = strict("LuaEntityPrototype", {max_energy_usage = 16e6 / 60, burner_prototype = strict("LuaBurnerPrototype", {fuel_categories = {chemical = true}})})}),
  entity({name = "heat-exchanger", type = "boiler", status = 1, temperature = 780, prototype = strict("LuaEntityPrototype", {get_max_energy_usage = function(q) return 10e6 / 60 end})}),
  entity({name = "heat-exchanger", type = "boiler", status = 1, temperature = 650, prototype = strict("LuaEntityPrototype", {get_max_energy_usage = function(q) return 10e6 / 60 end})}),
  entity({name = "boiler", type = "boiler", status = 2, prototype = strict("LuaEntityPrototype", {get_max_energy_usage = function(q) return 1.8e6 / 60 end})}),
  entity({name = "heat-pipe", type = "heat-pipe", temperature = 700}),
  entity({name = "steam-turbine", type = "generator", status = 1, prototype = strict("LuaEntityPrototype", {get_max_power_output = function(q) return 5.82e6 / 60 end})}),
  entity({name = "steam-turbine", type = "generator", status = 1, prototype = strict("LuaEntityPrototype", {max_power_output = 5.82e6 / 60})}),
  entity({name = "steam-engine", type = "generator", status = 1, prototype = strict("LuaEntityPrototype", {get_max_power_output = function(q) return 0.9e6 / 60 end})}),
  entity({name = "storage-tank", type = "storage-tank", get_fluid_contents = function() return {steam = 20000} end, get_fluid_capacity = function(i) return 25000 end}),
  entity({name = "storage-tank", type = "storage-tank", get_fluid_contents = function() return {water = 300} end, get_fluid_capacity = function(i) return 25000 end,
    get_fluid_segment_id = function() return 5 end, get_fluid_segment_fluid = function() return {name = "water", amount = 450} end, get_fluid_segment_capacity = function() return 50200 end}),
  entity({name = "storage-tank", type = "storage-tank", get_fluid_contents = function() return {water = 100} end, get_fluid_capacity = function(i) return 25000 end,
    get_fluid_segment_id = function() return 5 end, get_fluid_segment_fluid = function() return {name = "water", amount = 450} end, get_fluid_segment_capacity = function() return 50200 end}),
  -- combinators: one of each kind, and one that was never set up
  entity({name = "decider-combinator", type = "decider-combinator", position = {x = 700.5, y = 600}, combinator_description = "backup power", get_control_behavior = function() return strict("LuaDeciderCombinatorControlBehavior", {parameters = {
    conditions = {{first_signal = {type = "virtual", name = "signal-A"}, comparator = "<", constant = 20}, {first_signal = {name = "coal", quality = "rare"}, comparator = ">", second_signal = {type = "virtual", name = "signal-B"}, compare_type = "and", first_signal_networks = {red = true, green = false}}},
    outputs = {{signal = {type = "virtual", name = "signal-C"}, copy_count_from_input = true, networks = {red = true, green = true}}}, else_outputs = {{signal = {type = "virtual", name = "signal-D"}, copy_count_from_input = false, constant = 7}}}}) end}),
  entity({name = "arithmetic-combinator", type = "arithmetic-combinator", position = {x = 702.5, y = 600}, combinator_description = "", get_control_behavior = function() return strict("LuaArithmeticCombinatorControlBehavior", {parameters = {first_signal = {name = "iron-plate"}, operation = "/", second_constant = 100, output_signal = {type = "virtual", name = "signal-A"}}}) end}),
  entity({name = "selector-combinator", type = "selector-combinator", position = {x = 704.5, y = 600}, combinator_description = "", get_control_behavior = function() return strict("LuaSelectorCombinatorControlBehavior", {parameters = {operation = "count", count_signal = {type = "virtual", name = "signal-N"}}}) end}),
  entity({name = "constant-combinator", type = "constant-combinator", position = {x = 706.5, y = 600}, combinator_description = "", get_control_behavior = function() return strict("LuaConstantCombinatorControlBehavior", {enabled = true, sections = {
    strict("LuaLogisticSection", {active = true, multiplier = 3, filters = {{value = {type = "item", name = "iron-plate", quality = "normal"}, min = 40}, {}}}), strict("LuaLogisticSection", {active = false, multiplier = 1, filters = {{value = {type = "item", name = "coal"}, min = 1}}})}}) end}),
  entity({name = "constant-combinator", type = "constant-combinator", position = {x = 708.5, y = 600}, combinator_description = "", get_control_behavior = function() return nil end}),
  -- a belt: 4 plates on one lane, 1 gear on the other
  entity({name = "transport-belt", type = "transport-belt", get_transport_line = function(lane)
    local items = lane == 1 and {{name = "iron-plate", count = 4, quality = "normal"}} or {{name = "iron-gear-wheel", count = 1, quality = "normal"}}
    return setmetatable({get_contents = function() return items end}, {__len = function() return items[1].count end})
  end}),
}
local platform_entities = {
  entity({name = "asteroid-collector", type = "asteroid-collector", status = 1}),
  entity({name = "thruster", type = "thruster", status = 1, get_fluid_contents = function() return {["thruster-fuel"] = 800, ["thruster-oxidizer"] = 600} end}),
  entity({name = "thruster", type = "thruster", status = 1, get_fluid_contents = function() return {["thruster-fuel"] = 900} end}),
  entity({name = "gun-turret", type = "ammo-turret", status = 1, get_inventory = invs({[1] = inv("turret_ammo", 1, {["firearm-magazine"] = 150})})}),
  entity({name = "gun-turret", type = "ammo-turret", status = 8, get_inventory = invs({[1] = inv("turret_ammo", 1, {})})}),
  entity({name = "space-platform-hub", type = "space-platform-hub", status = 13,
    get_max_inventory_index = function() return 2 end,
    get_inventory = invs({[1] = inv("hub_main", 65, {["space-science-pack"] = 9000, ["iron-plate"] = 400}), [2] = inv("hub_trash", 0, {})}),
    get_logistic_sections = function() return strict("LuaLogisticSections", {sections = {}}) end}),
  entity({name = "crusher", type = "assembling-machine", status = 3, crafting_speed = 1, productivity_bonus = 0,
    get_recipe = function() return nil end, previous_recipe = {name = "iron-plate", quality = "normal"},
    get_beacons = function() return {} end,
    get_module_inventory = function() return nil end}),
}

-- a cold planet: frozen and warm machines, heat pipes, things that spoil, and trains
local aquilo_entities = {
  entity({name = "assembling-machine-2", type = "assembling-machine", status = 1, frozen = true, crafting_speed = 0.75, productivity_bonus = 0, get_recipe = function() return nil end}),
  entity({name = "inserter", type = "inserter", frozen = false}),
  entity({name = "heat-pipe", type = "heat-pipe", temperature = 15}),
  entity({name = "heat-pipe", type = "heat-pipe", temperature = 500}),
  entity({name = "steel-chest", type = "container", get_inventory = invs({[1] = spoiling("chest", 48, {{"bioflux", 100, 0.5}, {"bioflux", 100, 0.95}, {"iron-plate", 5, 0}})})}),
  entity({name = "transport-belt", type = "transport-belt", get_transport_line = function(lane)
    local items = lane == 1 and {{name = "bioflux", count = 1, quality = "normal"}, {name = "bioflux", count = 1, quality = "rare"}} or {}
    return setmetatable({get_contents = function() return items end, get_detailed_contents = function() return {{stack = stack("bioflux", 2, 0.25)}} end}, {__len = function() return #items * 2 end})
  end}),
}
local function locomotive(fuel, burning)
  return entity({name = "locomotive", type = "locomotive", position = {x = 64, y = 8}, get_fuel_inventory = function() return inv("fuel", 3, fuel) end, burner = strict("LuaBurner", {remaining_burning_fuel = burning})})
end
local function train(f)
  f.group = f.group or ""
  f.carriages = f.locomotives.front_movers
  return strict("LuaTrain", f)
end
local base_stop = entity({name = "train-stop", type = "train-stop", status = 12, backer_name = "Base", trains_count = 1, trains_limit = 4294967295})
local trains = {
  train({id = 1, state = 2, locomotives = {front_movers = {locomotive({coal = 20}, 0)}, back_movers = {locomotive({}, 5)}}, cargo_wagons = {1, 2}, fluid_wagons = {}, station = base_stop,
    schedule = {current = 1, records = {{station = "Base"}, {station = "Mine"}, {rail = {}}}},
    get_contents = function() return {{name = "iron-ore", count = 700, quality = "normal"}} end, get_fluid_contents = function() return {} end}),
  -- stuck: no path and no fuel
  train({id = 2, state = 1, locomotives = {front_movers = {locomotive({}, 0)}, back_movers = {}}, cargo_wagons = {}, fluid_wagons = {1}, schedule = nil,
    get_contents = function() return {} end, get_fluid_contents = function() return {["crude-oil"] = 1234} end}),
}
local stops = {
  base_stop,
  entity({name = "train-stop", type = "train-stop", status = 12, backer_name = "Mine", trains_count = 0, trains_limit = 2}),
  entity({name = "train-stop", type = "train-stop", status = 12, backer_name = "Mine", trains_count = 0, trains_limit = 1}),
}

local function make_surface(name, ents, extra)
  local s = {
    name = name,
    get_total_pollution = function() return 12345 end,
  }
  local function find(f)
    local types = f.type
    if type(types) == "string" then types = {types} end
    local want = {}
    for _, t in ipairs(types or {}) do
      if t == "lightning-attractor" and name == "platform-1" then error("Unknown entity type: " .. t) end
      want[t] = true
    end
    local out = {}
    for _, e in ipairs(ents) do
      local ok = (not types or want[e.type])
      local isenemy = rawget(e, "enemy") == true
      if f.force == "enemy" then ok = ok and isenemy elseif f.force then ok = ok and not isenemy end
      if f.area then local p = e.position ok = ok and p.x >= f.area[1][1] and p.x <= f.area[2][1] and p.y >= f.area[1][2] and p.y <= f.area[2][2] end
      if f.radius then local p = e.position ok = ok and ((p.x - f.position[1]) ^ 2 + (p.y - f.position[2]) ^ 2) <= f.radius ^ 2 end
      if ok then table.insert(out, e) end
    end
    return out
  end
  s.find_entities_filtered = find
  s.count_entities_filtered = function(f) return #find(f) end
  for k, v in pairs(extra) do s[k] = v end
  return strict("LuaSurface", s)
end

local nauvis = make_surface("nauvis", nauvis_entities, {planet = strict("LuaPlanet", {name = "nauvis", prototype = strict("LuaSpaceLocationPrototype", {entities_require_heating = false})}), platform = nil, map_gen_settings = {seed = 4294967295}})
local aquilo = make_surface("aquilo", aquilo_entities, {planet = strict("LuaPlanet", {name = "aquilo", prototype = strict("LuaSpaceLocationPrototype", {entities_require_heating = true})}), platform = nil})
local ptiles = {}
for x = -6, 5 do for y = -10, 9 do table.insert(ptiles, strict("LuaTile", {name = "space-platform-foundation", position = {x = x, y = y}})) end end
local platform = make_surface("platform-1", platform_entities, {planet = nil, platform = strict("LuaSpacePlatform", {
  name = "Iron Ship", state = 2, weight = 120000, speed = 0.05, paused = false, distance = 0.4,
  completed_trips = 3, damaged_tiles = {1, 2}, ejected_items = {1}, last_visited_space_location = strict("LuaSpaceLocationPrototype", {name = "nauvis"}),
  space_location = nil, space_connection = strict("LuaSpaceConnectionPrototype", {name = "nauvis-vulcanus"}),
  schedule = {current = 1, records = {{station = "nauvis", wait_conditions = {{type = "item_count", compare_type = "and"}, {type = "fuel_full"}}}, {station = "vulcanus"}}}}),
  find_tiles_filtered = function(f) assert(f.name == "space-platform-foundation") return ptiles end})
local empty = make_surface("empty", {}, {planet = nil, platform = nil})

-- surfaces with no stats raise, to exercise the try() error path
local force = strict("LuaForce", {
  name = "player",
  -- gear/plate are in use; thruster + crusher are unlocked but unautomated; recycling, blueprint parameter, hidden and locked recipes must be skipped
  recipes = {
    ["iron-gear-wheel"] = strict("LuaRecipe", {productivity_bonus = 0.2, enabled = true, categories = {"crafting"}, prototype = recipes["iron-gear-wheel"]}),
    ["iron-plate"] = strict("LuaRecipe", {productivity_bonus = 0, enabled = true, categories = {"smelting"}, prototype = recipes["iron-plate"]}),
    ["thruster"] = strict("LuaRecipe", {productivity_bonus = 0, enabled = true, categories = {"crafting"}, prototype = strict("LuaRecipePrototype", {hidden = false, main_product = {type = "item", name = "thruster", amount = 1}})}),
    ["crusher"] = strict("LuaRecipe", {productivity_bonus = 0, enabled = true, categories = {"crafting"}, prototype = strict("LuaRecipePrototype", {hidden = false, main_product = nil, products = {{type = "item", name = "crusher", amount = 1}}})}),
    ["iron-plate-recycling"] = strict("LuaRecipe", {productivity_bonus = 0, enabled = true, categories = {"recycling"}, prototype = strict("LuaRecipePrototype", {hidden = false})}),
    ["parameter-0"] = strict("LuaRecipe", {productivity_bonus = 0, enabled = true, categories = {"parameters"}, prototype = strict("LuaRecipePrototype", {hidden = false})}),
    ["secret-thing"] = strict("LuaRecipe", {productivity_bonus = 0, enabled = true, categories = {"crafting"}, prototype = strict("LuaRecipePrototype", {hidden = true})}),
    ["pistol"] = strict("LuaRecipe", {productivity_bonus = 0, enabled = false, categories = {"crafting"}}),
  },
  technologies = {
    ["space-platform-thruster"] = strict("LuaTechnology", {researched = true, level = 1}),
    ["planet-discovery-vulcanus"] = strict("LuaTechnology", {researched = true, level = 1}),
    ["planet-discovery-fulgora"] = strict("LuaTechnology", {researched = false, level = 1}),
    ["physical-projectile-damage-6"] = strict("LuaTechnology", {researched = true, level = 6}),
    ["physical-projectile-damage-7"] = strict("LuaTechnology", {researched = false, level = 7}),
    ["mining-productivity-3"] = strict("LuaTechnology", {researched = false, level = 5}),
    -- one that can be started, one unlocked by mining, one that waits for the first, and one that is switched off
    ["steel-plate-productivity"] = strict("LuaTechnology", {researched = false, enabled = true, level = 2, research_unit_count = 1500, research_unit_energy = 3600, research_unit_ingredients = {{name = "automation-science-pack", amount = 1}},
      prerequisites = {done = strict("LuaTechnology", {researched = true})}, prototype = strict("LuaTechnologyPrototype", {})}),
    ["calcite-processing"] = strict("LuaTechnology", {researched = false, enabled = true, level = 1, research_unit_count = 1, research_unit_energy = 0, research_unit_ingredients = {}, prerequisites = {},
      prototype = strict("LuaTechnologyPrototype", {research_trigger = {type = "mine-entity", entity = "calcite"}})}),
    ["not-yet"] = strict("LuaTechnology", {researched = false, enabled = true, level = 1, prerequisites = {later = strict("LuaTechnology", {researched = false})}}),
    ["switched-off"] = strict("LuaTechnology", {researched = false, enabled = false, level = 1, prerequisites = {}}),
  },
  current_research = strict("LuaTechnology", {name = "mining-productivity-3", research_unit_energy = 3600, research_unit_ingredients = {{type = "item", name = "automation-science-pack", amount = 1}, {type = "item", name = "utility-science-pack", amount = 1}, {type = "item", name = "space-science-pack", amount = 1}}}),
  research_progress = 0.42,
  research_queue = {strict("LuaTechnology", {name = "mining-productivity-3", level = 5, research_unit_count = 1000, research_unit_energy = 3600, saved_progress = 0, research_unit_ingredients = {{name = "automation-science-pack", amount = 2}}}),
    strict("LuaTechnology", {name = "rocket-fuel-productivity", level = 1, research_unit_count = 500, research_unit_energy = 1800, saved_progress = 0.25, research_unit_ingredients = {}})},
  rockets_launched = 40, items_launched = {["solar-panel"] = 57},
  -- the crude oil at chunk 9,9 is outside the part of the map the player has seen
  is_chunk_charted = function(s, c) return c[1] ~= 9 end,
  get_kill_count_statistics = function(s) return killed end,
  get_entity_build_count_statistics = function(s) return built end,
  mining_drill_productivity_bonus = 0.3, laboratory_productivity_bonus = 0, laboratory_speed_modifier = 1.5,
  inserter_stack_size_bonus = 1, bulk_inserter_capacity_bonus = 6, worker_robots_speed_modifier = 0.65,
  worker_robots_battery_modifier = 0.4, worker_robots_storage_bonus = 2,
  logistic_networks = {nauvis = {strict("LuaLogisticNetwork", {all_logistic_robots = 300, available_logistic_robots = 120, all_construction_robots = 200, available_construction_robots = 190, cells = {
    strict("LuaLogisticCell", {to_charge_robot_count = 0, charging_robot_count = 4}),
    strict("LuaLogisticCell", {to_charge_robot_count = 7, charging_robot_count = 4, owner = entity({name = "roboport", type = "roboport", position = {x = 640, y = 600}})}),
    strict("LuaLogisticCell", {to_charge_robot_count = 2, charging_robot_count = 1, owner = entity({name = "roboport", type = "roboport", position = {x = 650, y = 600}})})},
    get_contents = function() return {{name = "processing-unit", count = 5000, quality = "normal"}, {name = "processing-unit", count = 3, quality = "rare"}, {name = "low-density-structure", count = 800, quality = "normal"}} end})}},
  get_item_production_statistics = function(s) if s.name == "platform-1" then error("no stats for platform in mock") end return nauvis_stats end,
  get_fluid_production_statistics = function(s) return nauvis_fluids end,
})

local printed = {}
game = strict("LuaGameScript", {
  tick = 1000000, ticks_played = 1000000,
  player = strict("LuaPlayer", {force = force, index = 1}),
  forces = {player = force, enemy = strict("LuaForce", {get_evolution_factor = function(s) return 0.61 end,
    get_evolution_factor_by_pollution = function(s) return 0.4 end, get_evolution_factor_by_killing_spawners = function(s) return 0.05 end})},
  players = {strict("LuaPlayer", {force = force, index = 1, character = entity({name = "character", type = "character",
    get_inventory = function(i) assert(i == 5) return {strict("LuaItemStack", {valid_for_read = true, name = "power-armor", grid = strict("LuaEquipmentGrid", {equipment = {{name = "battery-equipment"}, {name = "battery-equipment"}, {name = "exoskeleton-equipment"}}})})} end,
    get_main_inventory = function() return inv("character_main", 80, {["iron-plate"] = 100}) end}), physical_surface = nauvis})},
  train_manager = strict("LuaTrainManager", {
    get_trains = function(f) assert(f.force and f.surface) return f.surface.name == "aquilo" and trains or {} end,
    get_train_stops = function(f) assert(f.force and f.surface) return f.surface.name == "aquilo" and stops or {} end}),
  get_pollution_statistics = function(s) return flowstats({boiler = 1200.7}, {["tree-proxy"] = 90}) end,
  surfaces = {nauvis = nauvis, aquilo = aquilo, ["platform-1"] = platform, empty = empty},
  print = function(m) table.insert(printed, m) print("[game.print] " .. tostring(m)) end,
})
script = {active_mods = {base = "2.0.66", ["space-age"] = "2.0.66", quality = "2.0.66"}}

-- minimal JSON encoder (empty tables -> [] like Factorio's table_to_json)
local function enc(v)
  local t = type(v)
  if t == "nil" then return "null" end
  if t == "boolean" then return tostring(v) end
  if t == "number" then
    if v ~= v or v == math.huge or v == -math.huge then error("non-finite number in JSON output: " .. tostring(v)) end
    return string.format("%.14g", v)
  end
  if t == "string" then return '"' .. v:gsub('[%c"\\]', function(c) return string.format("\\u%04x", c:byte()) end) .. '"' end
  if t == "table" then
    if getmetatable(v) then error("LuaObject leaked into JSON output") end
    local n, isarr = 0, true
    for k in pairs(v) do n = n + 1 if type(k) ~= "number" then isarr = false end end
    local parts = {}
    if isarr then
      for i = 1, n do parts[i] = enc(v[i]) end
      return "[" .. table.concat(parts, ",") .. "]"
    end
    for k, x in pairs(v) do table.insert(parts, enc(tostring(k)) .. ":" .. enc(x)) end
    return "{" .. table.concat(parts, ",") .. "}"
  end
  error("cannot encode " .. t)
end

local written
helpers = {
  table_to_json = enc,
  write_file = function(fn, data, append, idx)
    assert(type(fn) == "string" and type(data) == "string", "write_file args")
    written = {fn = fn, data = data, idx = idx}
    local f = assert(io.open("out-" .. fn, "w")) f:write(data) f:close()
  end,
}

local path = assert(arg[1], "usage: lua mock-harness.lua <script.lua>")
local src = assert(io.open(path)):read("*a"):gsub("^/c ", "")
local chunk = assert(load(src, "=" .. path))
if arg[2] then
  -- Run it the way the mod does, one step at a time. arg[2] is mod/queue.lua.
  local queue, steps = assert(loadfile(arg[2]))()(), 0
  HOST = {defer = queue.defer, finish = function(report) helpers.write_file("factory-report.json", enc(report)) end}
  chunk()
  assert(not written, "the mod's report ran at once instead of in steps")
  repeat steps = steps + 1 until not queue.run()
  assert(steps > 20, "only " .. steps .. " steps")
else
  chunk()
end
assert(written, "script did not call helpers.write_file")
print("[harness] wrote out-" .. written.fn .. " (" .. #written.data .. " bytes, for player " .. tostring(written.idx) .. ")")
