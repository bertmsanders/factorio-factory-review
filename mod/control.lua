-- Makes factory reports on a timer, while you play.
--
-- report.lua is factory-report.lua from the project, wrapped in a function by
-- scripts/build-mod.py. It only reads the game. This file decides when to run it,
-- spreads it over ticks, and writes script-output/factory-report/<map seed>/<tick>.json.
--
-- storage (kept in the save):
--   next_tick   when the next automatic report is due
--   files       names of the reports written so far, oldest first
--
-- MULTIPLAYER: every computer runs this, and storage must stay the same on all of them.
-- A report in progress is not in storage, so a player who joins halfway doesn't have it.
-- So storage changes only when a report starts, never when it ends, and nothing that
-- changes storage may depend on "jobs".

local new_queue = require("queue")
local make_report = require("report")

local MINUTE = 60 * 60 -- ticks

-- Reports in progress, each {queue, next_tick}. The first one runs, the rest wait.
-- Lost on loading a save, which only means that report is never written.
local jobs = {}

local function setting(name)
  return settings.global["factory-report-" .. name].value
end

-- Ticks until the next step. The setting, unless the reports in progress would then still be
-- going when the next automatic one is due: without this they could pile up faster than they
-- finish. It aims for half the time left, because a step can add more steps.
-- A skipped report would change storage, and whether one is in progress isn't known to every
-- player (see above), so hurrying is the safe way to keep up.
local function step_gap()
  local steps = 0
  for _, job in pairs(jobs) do
    steps = steps + job.queue.left()
  end
  local fits = math.floor((storage.next_tick - game.tick) / 2 / math.max(steps, 1))
  return math.max(math.min(setting("step-gap"), fits), 1)
end

local function schedule()
  storage.next_tick = game.tick + math.floor(setting("interval") * MINUTE)
end

local function write(name, report)
  local text = helpers.table_to_json(report)
  local who = setting("who")
  if not game.is_multiplayer() or who == "everyone" then
    helpers.write_file(name, text)
  elseif who == "admins" then
    for _, player in pairs(game.connected_players) do
      if player.admin then
        helpers.write_file(name, text, false, player.index)
      end
    end
  else
    helpers.write_file(name, text, false, 0)
  end
end

-- Remembers a new file, and deletes the oldest ones over the limit.
local function remember(name)
  -- Loading an older save can reach the same tick twice.
  for i, old in pairs(storage.files) do
    if old == name then
      table.remove(storage.files, i)
      break
    end
  end
  table.insert(storage.files, name)
  local keep = setting("keep")
  while keep > 0 and #storage.files > keep do
    helpers.remove_path(table.remove(storage.files, 1))
  end
end

local function start(announce)
  local name = "factory-report/" .. game.surfaces.nauvis.map_gen_settings.seed .. "/" .. game.tick .. ".json"
  remember(name)
  local queue = new_queue()
  make_report({
    defer = queue.defer,
    finish = function(report)
      write(name, report)
      if announce then
        game.print({"factory-report.written", name, #report.errors})
      end
    end,
  })
  if setting("step-gap") == 0 then
    while queue.run() do end
  else
    table.insert(jobs, {queue = queue, next_tick = game.tick + 1})
  end
end

-- This handler must always be registered: Factorio refuses a multiplayer player whose
-- handlers differ from the server's. It does almost nothing unless a report is due.
script.on_event(defines.events.on_tick, function(event)
  if event.tick >= storage.next_tick then
    schedule()
    if setting("enabled") then
      start(setting("announce"))
    end
  end
  local job = jobs[1]
  if job and event.tick >= job.next_tick then
    if not job.queue.run() then
      table.remove(jobs, 1)
    end
    job.next_tick = event.tick + step_gap()
  end
end)

script.on_init(function()
  storage.files = {}
  -- The first one after a minute, so you can soon see that it works.
  storage.next_tick = game.tick + MINUTE
end)

script.on_event(defines.events.on_runtime_mod_setting_changed, function(event)
  if event.setting == "factory-report-interval" or event.setting == "factory-report-enabled" then
    schedule()
  end
end)

commands.add_command("factory-report", {"factory-report.help"}, function(command)
  local player = command.player_index and game.get_player(command.player_index)
  local function reply(message)
    if player then
      player.print(message)
    else
      -- The server's console, or a remote console (RCON).
      game.print(message)
      rcon.print(message)
    end
  end
  if player and game.is_multiplayer() and not player.admin then
    reply({"factory-report.admins-only"})
  elseif command.parameter == "status" then
    if setting("enabled") then
      local minutes = math.ceil(math.max(storage.next_tick - game.tick, 0) / MINUTE)
      reply({"factory-report.status-on", minutes, #storage.files})
    else
      reply({"factory-report.status-off", #storage.files})
    end
  else
    reply({"factory-report.started"})
    start(true)
  end
end)
