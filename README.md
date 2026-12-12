# Factorio factory review

Find out what is holding your Factorio factory back.

You paste a command into the game. It writes the state of your whole factory to a file: machines and what they're waiting for, production rates, power, ore left, robots, labs, platforms. Scripts load each report into a history, so you can see what changed since the last one. You can read the results yourself, or let [Claude](https://claude.com/claude-code) review them with you.

> [!WARNING]
> **Only run the command in a copy of your save.** Any `/c` command turns off achievements for good in the save it runs in. The steps below make a copy first. Never save over your real game with it.

This is an unofficial fan project. It is not affiliated with or endorsed by Wube Software. Factorio is a trademark of Wube Software.

## What it looks like

This is the [example](#try-it-without-the-game) that comes with the project, shortened. The factory is invented. In the first report half the chemical science machines are waiting for engine units, so two engine machines were added before the second.

```
example: comparing snapshot 1 -> 2 on nauvis
=== item rates per min (10m window): before -> after
chemical-science-pack      prod      9.0 ->     15.0   cons      9.0 ->     15.0
engine-unit                prod      9.0 ->     16.0   cons      9.0 ->     15.0

=== crafting groups: status before -> after
chemical-science-pack        assembling-machine-2   | n=4 item_ingredient_shortage=2 working=2  ->  n=4 working=4
engine-unit                  assembling-machine-2   | n=2 working=2  ->  n=4 working=4

=== labs
1 (10, '{"missing_science_packs": 5, "working": 5}', '{"chemical-science-pack": 5}')
2 (10, '{"missing_science_packs": 2, "working": 8}', '{"chemical-science-pack": 2}')
```

It worked: science went from 9 to 15 packs a minute. Two labs are still waiting for chemical science, and all four machines that make it are now busy, so those machines are the next limit. With Claude, you get that kind of answer in words, with what to build next.

## What you need

- Python 3.9 or later, with nothing extra to install.
- Factorio 2.1 to make your own reports. It has been used with Space Age, in single player. The base game alone, other mods and multiplayer haven't been tried.
- [Claude Code](https://claude.com/claude-code), only if you want Claude to do the reviewing.

The commands differ a little by system. This page shows the Windows form; on a Mac or Linux, type `python3` instead of `py`.

| | Windows | Mac | Linux |
|---|---|---|---|
| Run a script | `py -I scripts/build.py` | `python3 -I scripts/build.py` | same as Mac |
| Factorio's folder | `%APPDATA%\Factorio` | `~/Library/Application Support/factorio` | `~/.factorio` |

The scripts find Factorio's folder themselves. If yours is somewhere else, set the environment variable `FACTORIO_FOLDER` to it. For Steam installed through Flatpak, look in `~/.var/app/com.valvesoftware.Steam/.factorio`.

## Get the project

With Git (or use **Code > Download ZIP** on GitHub and unpack it):

```
git clone https://github.com/bertmsanders/factorio-factory-review.git
cd factorio-factory-review
```

Run everything below in that folder.

## Try it without the game

The [`example`](example) folder has two reports from an invented factory. On Windows:

```
py -I scripts/new-map.py "example"
py -I import-report.py example/report-1.json --map example
py -I import-report.py example/report-2.json
py -I scripts/compare.py
py -I scripts/show.py
```

On a Mac or Linux:

```
python3 -I scripts/new-map.py "example"
python3 -I import-report.py example/report-1.json --map example
python3 -I import-report.py example/report-2.json
python3 -I scripts/compare.py
python3 -I scripts/show.py
```

`new-map.py` notes that there is no save called `example.zip`. That's expected here. When you're done, delete the folder `maps/example`.

## Review your own factory

### 1. Add your map (once)
Use the name of your save. For `my factory.zip`:

```
py -I scripts/new-map.py "my factory"
```

This makes `maps/my-factory/`, with a page for notes and one for a timeline.

### 2. Copy your save
1. Save your game and go back to the main menu.
2. In the `saves` folder inside Factorio's folder, copy `my factory.zip` to `my factory - analysis.zip`.
3. Load the copy in the game. Let it run for a minute or two, or 10 to 15 minutes if you just changed a lot, so the rates catch up.

### 3. Run the command
1. Build the command and copy it to the clipboard:
   ```
   py -I scripts/build.py --copy
   ```
   On Linux this needs `wl-copy` or `xclip`. You can also copy the whole text of [factory-report-command.txt](factory-report-command.txt) by hand.
2. In the game, open the console, paste, and press Enter. The console key is the one left of `1`; you can change it under Settings > Controls > Toggle chat (and Lua console). The first time, the game may only show a warning about achievements. If so, paste and press Enter again.
3. Wait for "Factory report written". The game may freeze for a moment in a big factory.
4. Load your real save again before you keep playing.

### 4. Import it and look
The first time, name the map. That ties it to the map's seed:

```
py -I import-report.py --map my-factory
py -I scripts/show.py
```

After that the importer recognises the map by itself. Repeat steps 2 to 4 whenever you've changed something, and compare:

```
py -I import-report.py
py -I scripts/compare.py
```

With more than one map, add `--map <folder name>` to `compare.py` and `show.py`. Both cover Nauvis; for somewhere else, add for example `--surface vulcanus`.

### How to read it
Start at the labs. Which pack is missing? Which machines make it, and what are they short of? Follow that back until you reach machines that are all working with none waiting. They are at their maximum, so they are the limit.

| Status | Usually means |
|---|---|
| `item_ingredient_shortage`, `no_ingredients`, `fluid_ingredient_shortage` | Look at what makes the missing ingredient |
| `full_output` | It has capacity to spare. Often fine |
| `disabled_by_control_behavior` | A condition switched it off, usually on purpose |
| All `working` | At its maximum, so it may be the limit |

Everything is in `maps/<map>/factory-history.sqlite`, which any SQLite tool can open. [The data reference](.claude/skills/factory-review/references/report-data.md) lists the tables, some queries, and the traps in the numbers.

## With Claude

Open this folder in Claude Code. It comes with a [skill](.claude/skills/factory-review/SKILL.md) that covers all of the above, so you can just say:

- "Track a new map"
- "Give me the report command"
- "Report written, review it"
- "What should I build next?"

Claude imports the report, works out what limits the factory, and keeps the map's notes, to-do list and timeline up to date. Tell it what you've built on purpose, such as backup power or reserve chests, and it records that so later reviews respect it.

Claude reads your reports and notes to do this, so their contents go to Anthropic. The scripts themselves send nothing anywhere.

## Your data stays yours

Git ignores `maps/`, so your notes, save names, map seeds and reports don't end up in a commit by accident. That also means Git doesn't back them up. Each map's `factory-history.sqlite` is the only copy of your old reports, so back up the folder now and then.

To keep your maps in Git, use a **private** repository of your own, and remove the `/maps/` line from `.gitignore`. Don't use a fork for it: a fork of a public repository is public too.

## Known limits

- **The report is one moment.** A machine counted as short of something may only be between deliveries. The rates (10 minutes and 1 hour) show what happens over time.
- **Not recorded:** belts and what's on them, oil and gas tanks, modules in labs, combinator settings, and the player's inventory.
- **`compare.py` and `show.py` list a fixed set of common items.** The rest is in the database.
- **Game updates can break readings quietly.** The script skips fields the game no longer has, so a value can go missing without an error. It was written for 2.1.
- **Two saves of the same map share a seed.** The importer can't tell them apart, so keep one history per map.

## Change the report script

Edit [factory-report.lua](factory-report.lua), never `factory-report-command.txt`, then run:

```
py -I scripts/test.py
```

That builds the one-line command, runs both versions against a mock of the game, and checks the results. It needs Lua 5.4 or later, which nothing else does:

| Windows | Mac | Debian or Ubuntu |
|---|---|---|
| `winget install DEVCOM.Lua` | `brew install lua` | `sudo apt install lua5.4` |

After changing one of the Python scripts, run `py -I scripts/test-example.py`. GitHub runs both tests on Windows, Mac and Linux for every push.

Please don't include your own map's data in an issue or pull request unless you mean to publish it. A report holds your map's seed, coordinates, platform names and list of mods.

## License

[MIT](LICENSE)
