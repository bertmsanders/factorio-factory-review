-- Runs mod/control.lua with a stand-in for the game, to check its timer. Run by scripts/test.py:
-- lua test/mod-control.lua <mod folder>
--
-- Each made-up report has STEPS steps, and one of them adds as many again.
local folder = arg[1]
local STEPS = 100
local MINUTE = 3600

-- Plays for some minutes. Returns what happened to each report, and the mod's storage.
local function play(minutes, values, commands_at)
  local handlers, on_init, command = {}, nil, nil
  local written, log, storage_now = {}, {started = 0, most_waiting = 0, gaps = {}}, {}
  local setting = {enabled = true, interval = 30, ["step-gap"] = 1, keep = 100, announce = false, who = "server"}
  for k, v in pairs(values) do
    setting[k] = v
  end
  local last_step
  local env = setmetatable({
    storage = storage_now,
    settings = {global = setmetatable({}, {__index = function(_, name)
      return {value = setting[name:gsub("^factory%-report%-", "")]}
    end})},
    defines = {events = {on_tick = 1, on_runtime_mod_setting_changed = 2}},
    script = {
      on_event = function(event, f) handlers[event] = f end,
      on_init = function(f) on_init = f end,
    },
    commands = {add_command = function(_, _, f) command = f end},
    helpers = {
      table_to_json = function(report) return report.name end,
      write_file = function(name) table.insert(written, name) end,
      remove_path = function() end,
    },
    rcon = {print = function() end},
    game = {
      tick = 0,
      surfaces = {nauvis = {map_gen_settings = {seed = 1}}},
      is_multiplayer = function() return false end,
      print = function() end,
    },
  }, {__index = _G})

  env.require = function(name)
    if name == "queue" then
      return assert(loadfile(folder .. "/queue.lua", "t", env))()
    end
    return function(HOST)
      log.started = log.started + 1
      log.most_waiting = math.max(log.most_waiting, log.started - #written)
      local function step()
        if last_step then
          local gap = env.game.tick - last_step
          log.gaps[gap] = (log.gaps[gap] or 0) + 1
        end
        last_step = env.game.tick
      end
      for i = 1, STEPS do
        HOST.defer(function()
          step()
          if i == 50 then
            for _ = 1, STEPS do HOST.defer(step) end
          end
        end)
      end
      HOST.defer(function() HOST.finish({errors = {}, name = ""}) end)
    end
  end

  assert(loadfile(folder .. "/control.lua", "t", env))()
  on_init()
  for tick = 1, minutes * MINUTE do
    env.game.tick = tick
    if commands_at and commands_at[tick] then
      command({})
    end
    handlers[1]({tick = tick})
  end
  return written, log, storage_now
end

local function check(what, got, want)
  if got ~= want then
    error(what .. ": got " .. tostring(got) .. ", expected " .. tostring(want), 0)
  end
end

-- The defaults: one after a minute, then every 30. One step a tick.
local written, log, storage = play(62, {})
check("defaults: reports written", #written, 3)
check("defaults: first report", written[1], "factory-report/1/3600.json")
check("defaults: second report", written[2], "factory-report/1/111600.json")
check("defaults: reports remembered", #storage.files, 3)

-- The slow setting is kept to when there is time for it: nearly every gap is 60 ticks.
written, log = play(10, {["step-gap"] = 60})
check("slow: reports written", #written, 1)
check("slow: steps 60 ticks apart", (log.gaps[60] or 0) >= 2 * STEPS - 2, true)

-- Slow steps and a report every minute: each one must be done before the next starts.
written, log = play(30, {["step-gap"] = 60, interval = 1})
check("slow and frequent: reports running at once", log.most_waiting, 1)
check("slow and frequent: reports written", #written, 29)

-- A few made by hand while one is running wait for their turn, and then it catches up.
written, log = play(30, {["step-gap"] = 60, interval = 1}, {[36100] = true, [36200] = true, [36300] = true})
check("by hand: reports written", #written, 32)

-- All at once.
written = play(2, {["step-gap"] = 0})
check("no gap: reports written", #written, 1)

-- Turned off: only by hand.
written = play(62, {enabled = false}, {[500] = true})
check("off: reports written", #written, 1)

-- Old files are forgotten.
written, log, storage = play(30, {interval = 1, keep = 5})
check("keep: reports remembered", #storage.files, 5)

print("PASS")
