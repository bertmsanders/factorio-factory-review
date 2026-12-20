---
name: factory-review
description: Pull, import and review reports of the user's Factorio factories, and start tracking a new map. Use this whenever the user wants to run the Factorio report script or get "the command", says a report is "written", "done" or "ready", asks to check or compare the factory, asks what is limiting it, what is unused, what to build or upgrade next, or wants the to-do list or timeline. Also use it when they mention a new map, save or playthrough to track. Use it even if they only say "ran it" or "check again" in this project.
---

# Factory review

A script reads a factory's state from a copy of its save and loads it into that map's history, and you turn the numbers into "what limits the factory now, and what to do about it".

Run everything from the repository root. The commands here are for Windows. On a Mac or Linux, type `python3` instead of `py`. On Windows avoid plain `python`, which can open the Microsoft Store.

## Where you're running

The scripts need this computer's Factorio folder and `maps/`, so check that you can do the job from here:

- **In a sandbox:** `report.py` writes to the system's temporary folder and starts a second Factorio, and `build.py --copy` uses the clipboard. If one fails, suspect the sandbox first. It doesn't always look like an access error: "no ...factorio-current.log", "can't tell where Factorio is installed" and "couldn't copy" can all mean the sandbox hides Factorio's folder. Ask the user to let that command run outside the sandbox and try again, before you ask them to start the game or change a setting. Don't change the script to get around it.
- **In WSL, with Factorio installed in Windows:** the scripts look for a Linux copy of the game and won't find it. Ask the user to run you in Windows itself, or to make the reports from a Windows terminal.
- **In the cloud** (a hosted agent working on a copy of the repository): there is no game and there are no saves, so you can't make a report. Git normally ignores `maps/` too, but some users keep theirs in a private repository. If it's there, review the reports already in it and say how old the last one is. If not, you can only work on the code: tell the user to run you on the computer they play on.
- **In a chat with uploaded files only:** skip the scripts. Open the uploaded `factory-history.sqlite` as a SQLite database, with `references/report-data.md` as the guide, and follow "Review it" below. Give the user the text for their notes instead of writing files.

## Which map

Each map has a folder, `maps/<slug>/`:

| File | Holds |
|---|---|
| `map.json` | Save name, analysis save name, map seed |
| `factory-notes.md` | Design intent, layout, snapshot log, to-do list |
| `timeline.md` | One-page history |
| `factory-history.sqlite` | Every imported report |
| `checks.json` | Findings of `checks.py` that the user accepted or ignored, with the reason |
| other `.md` files | Plans, e.g. for a trip to another planet |

With one map tracked, the scripts pick it themselves. With several, add `--map <slug>` to `report.py`, `compare.py` and `show.py`. The last two cover Nauvis unless you add `--surface <name>`. If it isn't clear which map the user means, ask.

`maps/` doesn't exist until the first map is added. If it's missing, start with "Track a new map" below.

Read the map's `factory-notes.md` before giving advice, "Design intent" above all. It records choices that look like mistakes but aren't.

## Get a report

Run `py -I scripts/report.py`. It reads the newest save or autosave of the map and imports it, in about 5 seconds. It works on a temporary copy, so it's safe while the user plays and doesn't affect achievements. The user has nothing to do but save first.

It prints which save it read and when that was saved. Tell the user, and if the save is from before the changes they want checked, ask them to save and run it again. If they just loaded or built something big, the 10-minute rates need 10–15 minutes of play to catch up.

| The user wants | Add |
|---|---|
| A certain map | `--map <slug>` |
| A certain save, such as an older one | `--save "<name or path>"`. An older save gets the highest snapshot number, so ask before importing one, or use `--out` |
| To see which saves there are | `--list` |
| Regular reports while they play | `--every 60`. It runs until stopped, so have them run it in their own terminal |
| To look without recording | `--out <file.json>` |

If Factorio itself fails, it shows the end of the game's log. If you can't get it to work from here, ask the user to run the same command in their own terminal. That imports the report, so then go straight to "Review it" and don't run it again. Only if it fails there too, fall back to the command below.

The mod list comes from the game's own mods folder. If a save was played with other mods than the ones enabled now, its report may be missing things.

If it can't find Factorio, and a sandbox or WSL isn't the reason (above), ask the user to start the game once, or set `FACTORIO_EXE` to the program. On Mac and Linux the script has only been tested with a stand-in for the game, so say so if it fails there.

### From the mod

Some users play with the project's mod, which writes reports on a timer. Run `py -I scripts/watch.py --once` to import what it has written. For a map's first report, run it with `--map <slug>`: it lists the seeds it found, with when each was last played. Check with the user which one is this map, then add `--seed <seed>`. To follow along, they can leave `scripts/watch.py` running in their own terminal. Don't install the mod for someone who doesn't use mods: it moves them to a separate set of achievements that Steam doesn't count. README has its settings.

### By hand, in the game

Only when the script can't run, or the user asks for "the command".

1. Put the command on the clipboard: `py -I scripts/build.py --copy`
2. Give the user the steps, with the save names from `map.json`:
   - Save the game, then copy the save to its analysis save in Factorio's `saves` folder (`%APPDATA%\Factorio\saves`, `~/Library/Application Support/factorio/saves` on a Mac, `~/.factorio/saves` on Linux) and load the copy.
   - Let it run for 1–2 minutes, or 10–15 after big changes, so the 10-minute rates have caught up.
   - Open the console, paste, and press Enter. The first `/c` command only shows a warning, so it may need pasting twice.
   - Say when it's written.

The copy matters: any `/c` command turns off achievements in the save it runs in, for good. Never suggest running one in the main save.

## Import it

`report.py` does this itself. After a report made by hand, run `py -I import-report.py`.

The importer finds the map by the seed in the report. It stops, importing nothing, when it can't be sure:

| Message | What to do |
|---|---|
| No tracked map has this seed | First report for a known map: add `--map <slug>`, which stores the seed. New map: add it first (below) |
| From another map | Check with the user which save they loaded. Don't work around it: mixed histories are hard to untangle |
| No report at ... | The command hasn't been run on this computer, or Factorio's folder is elsewhere: set `FACTORIO_FOLDER` |
| Already imported | The game didn't write a new file. Ask the user to run the command again |
| Earlier than the last snapshot (a warning; it does import) | Probably an old copy of the save. Check with the user |

Then look at the report's own `errors`. A failed section means missing data, not a zero.

## Review it

Start with `py -I scripts/checks.py`: it names the likely limit and lists common mistakes, by fixed rules. Treat it as a first draft. It doesn't know the user's plans and can miss odd causes, so confirm what you pass on.

Then run `py -I scripts/compare.py <last reviewed> <latest>` for what changed. The last reviewed snapshot is the last one in the notes. Without numbers it compares the last two, which is wrong if hourly reports were recorded in between. Run `py -I scripts/show.py` for detail. For anything else, query the database. `references/report-data.md` lists the tables, example queries and the traps in the data; read it before drawing conclusions from a table you haven't used.

Work through it in this order:

1. **Did the user's changes work?** The notes list what they said they did since the last report. Confirm each one from the data.
2. **What limits the factory now?** Start at the labs: which pack is missing, which machines make it, what they're short of, and so on back to the first thing that is at its maximum. That is the bottleneck. Everything after it is a symptom.
3. **What will run out?** Stock falling faster than it's made, ore nearly gone, reserves not refilling, power peaks close to the most that can be made. For ore, `show.py` lists the nearest patches nothing mines.
4. **What is wasted?** Start at "what piled up" in `compare.py`: it shows the raw materials in everything that only went into storage, and whether the machines will stop by themselves. Then idle stock with a good use, empty module slots in labs, one oil product filling its tanks while another runs short.
5. **What is broken?** Only where it applies: trains with no path or fuel, frozen buildings, items spoiling before they're used, robots queueing to charge, buildings lost to biters.

How to read a machine's status:
- **Short of ingredients:** look upstream.
- **Output full:** it has spare capacity. Often fine.
- **Disabled by a condition:** usually a cap doing its job.
- **All working, none waiting:** at its maximum, so it may be the limit.

Status is one moment. `compare.py` also prints real use between the two reports, which settles it: near 100% is a limit, and a low share with "working" now is luck. `show.py` prints how production grew over the whole game, so a first report already shows trends, how long the research queue will take, and which research can start now.

Follow a material both ways. `compare.py` also lists who used the iron, steel, stone, plastic and red circuits. When one of them is short, that list often holds a cheaper fix than making more.

Before recommending something, check it against the numbers: enough input for it, enough power, parts in stock. Give the expected gain, and a GPS tag for every place the user has to go, as `AGENTS.md` describes.

Be careful about two things:
- **A condition on an unrelated signal can be a deliberate off switch.** Ask before calling it a mistake. The same goes for anything else `checks.py` finds.
- **Say how sure you are.** Check game facts you aren't certain of on wiki.factorio.com, and say when something is from memory. If a reading looks odd in the same way everywhere, suspect the script before the factory. A game update can remove a field the script reads, and the value then just goes missing.

## Look ahead, or try a change

`py -I scripts/simulate.py --minutes 120` runs a copy of the save ahead in the real game and tells what happens: losses, stock and ore that run out, what slows down and why, flights, stuck research. Use it when the user asks what will happen, whether something will last, or whether a change is worth building. It takes a few minutes, so run it in the background if you can. A sandbox gets in the way as it does for `report.py`.

- **Try a change before you recommend it:** write it as Lua in a temporary file and add `--change <file>`. It runs both versions and prints the difference. End the file with `assert`s that the buildings you meant were found, or a wrong position looks like "no effect".
- **Simulate at least an hour.** A short run is flattered by what is already on belts and in chests. If something speeds up and then falls back, look at the end for the new limit.
- **A paused platform stays paused.** To see it fly, unpause it in the change: `platform.paused = false`.
- It uses the map's own save, not an autosave. Add `--save` for another one.

Tell the user it was a simulation in which nobody plays, what you changed in it, and from which save. Say which of your advice was tried this way and which wasn't.

## Write it down

In the map's folder:
1. **`factory-notes.md`:** add a snapshot section to the progress log (changes, before and after table, findings). Update the one to-do list in place and move finished items to Done.
2. **`timeline.md`:** add one row and one column. Keep it to a page.
3. Record any new design choice the user tells you under "Design intent". If it explains a finding, also run `py -I scripts/checks.py --accept <id> --why "<their reason>"`, so it stays away until it gets much worse. Use `--ignore` only when they never want to see it. Never accept or ignore one that the user hasn't said is fine.

Git ignores `maps/`, so don't commit any of this unless the user has chosen to (README, "Your data stays yours"). The database is the only copy of the old reports: suggest a backup now and then.

## Tell the user

Lead with the one-sentence result. Then: what worked, the new bottleneck with the chain behind it, what to do next in order (quick fixes first), and small issues last. Use plain words and the numbers that matter, not the whole table.

For charts, or to go through the findings themselves, have the user run `py -I scripts/page.py --serve` in their own terminal. It opens a page where they can accept and ignore with a click.

## Track a new map

1. Create its files: `py -I scripts/new-map.py "<save name>"`, e.g. `"my factory"` for `my factory.zip`. This makes `maps/my-factory/` with `map.json`, `factory-notes.md` and `timeline.md`. If the save has another name, fix `map.json`.
2. Run `py -I scripts/report.py --map <slug>`. This first report creates the database and ties the map to its seed. Autosaves count for this map only after that, so it reads the named save.
3. Check the save name and play time it prints are the ones the user meant.
4. With one snapshot there's nothing to compare, so use `show.py --map <slug>`. Fill in the notes: game version, surfaces, layout from the coordinates, the first bottleneck and a first to-do list.
5. Ask the user what they're aiming for and what they've set up on purpose (reserves, backups, off switches), and record it under "Design intent". Don't carry over choices from another map.

To add another document to a map, such as a trip plan, put it in the map's folder and link it from its `factory-notes.md`.

Two saves of the same map share a seed. The importer refuses to store one seed twice, so they can't both be tracked. Tell the user that, and suggest one history per map.

## Change the report

Edit `factory-report.lua` and follow "Changing the report script" in `AGENTS.md`. To keep a new section in the history, also add a table and an insert in `import-report.py`.
