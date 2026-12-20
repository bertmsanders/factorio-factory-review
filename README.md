# Factorio factory review

Find out what is holding your Factorio factory back.

A script reads the state of your whole factory from a copy of your save: machines and what they're waiting for, production rates and how they grew, power, fluids, ore left, robots, labs, trains, platforms. It loads each report into a history, so you can see what changed since the last one. From that it makes a [page for your browser](#see-the-results) with what limits the factory, common mistakes, and charts. You can use that by itself, or let an [AI assistant](#with-an-ai-assistant) review them with you: Claude Code, Codex, OpenCode or GitHub Copilot.

It can also [run a copy of your factory ahead](#see-what-happens-next) to show what breaks or runs out in the next hours, and what a change would do.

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

The same example on the page for your browser:

![The report page: four numbers at the top, then what limits the factory, two warnings with Accept and Ignore buttons, and a table of what changed](docs/images/report.png)

It worked: science went from 9 to 15 packs a minute. Two labs are still waiting for chemical science, and all four machines that make it are now busy, so those machines are the next limit. With an AI assistant, you get that kind of answer in words, with what to build next.

## What you need

- Python 3.9 or later, with nothing extra to install.
- Factorio 2.1 to make your own reports. It has been used with Space Age, in single player. Without Space Age it has only been tried on a small test factory, and other mods haven't been tried.
- An [AI assistant](#with-an-ai-assistant), only if you want one to do the reviewing.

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
py -I scripts/page.py --open
```

On a Mac or Linux:

```
python3 -I scripts/new-map.py "example"
python3 -I import-report.py example/report-1.json --map example
python3 -I import-report.py example/report-2.json
python3 -I scripts/page.py --open
```

`new-map.py` notes that there is no save called `example.zip`. That's expected here. When you're done, delete the folder `maps/example`.

There is a sample [simulation](#see-what-happens-next) too. It needs no map:

```
py -I scripts/simulate.py --read example/simulation.json --page simulation.html --open
```

| Sample in `example/` | What it is |
|---|---|
| `report-1.json`, `report-2.json` | Reports of an invented factory, two hours apart. Made by `make-example.py` |
| `simulation.json` | An hour in the real game, on an empty map with seven small invented factories that each have one problem. Made by `make-simulation.py` |
| `change.lua` | The change that was tried in that simulation |

## Review your own factory

### 1. Add your map (once)
Use the name of your save. For `my factory.zip`:

```
py -I scripts/new-map.py "my factory"
```

This makes `maps/my-factory/`, with a page for notes and one for a timeline.

### 2. Get a report
Save your game, then run this. The first time, name the map; that ties it to the map's seed:

```
py -I scripts/report.py --map my-factory
py -I scripts/page.py --serve
```

It takes a few seconds, and the game can stay open. After that it finds the newest save or autosave of the map by itself. Whenever you've changed something, play for 10 to 15 minutes so the rates catch up, save, run `report.py` again and reload the page.

| Option | Does |
|---|---|
| `--list` | Lists your saves, newest first |
| `--map my-factory` | Picks the map, when more than one is tracked |
| `--save "my factory"` | Reads that save: a name from the saves folder, or a path |
| `--every 60` | Keeps running, and records a report every 60 minutes if there is a newer save. Ctrl+C stops it |
| `--out report.json` | Writes the report to a file instead of importing it |

With more than one map, the other scripts need `--map` too. `compare.py` and `show.py` print every detail as text. Apart from the lists that name a surface, those two cover Nauvis; for somewhere else, add for example `--surface vulcanus`.

**How it works.** The script copies the save to a temporary folder and opens the copy in a second Factorio. That one has no window, its own settings, and copies of your mods plus a small one that writes the report. Your real save and mods aren't changed, so your achievements aren't affected. Everything temporary is deleted afterwards.

**If it can't find Factorio:** it looks in the log of the last time you played, so start the game once. If that doesn't help, set the environment variable `FACTORIO_EXE` to the program. The script has been used with the Steam version on Windows. On Mac and Linux it has only been tested with a stand-in for the game, so use the command below if it doesn't work there.

### Or use the mod
If you already play with mods, the mod can make reports on a timer while you play. It doesn't change the factory, and works in small steps so the game doesn't freeze: in a 61-hour factory, the slowest step took 70 to 90 ms.

If you don't use mods, stay with `report.py`: with any mod installed, achievements are counted separately and don't register on Steam.

1. In the game, open Mods > Install, search for **Factory Report** and install it. If it isn't there yet, or you changed it, build it yourself and restart the game:
   ```
   py -I scripts/build-mod.py --install
   ```
2. Play. The first report comes after a minute, then one every 30 minutes.
3. Import the reports. This keeps running and picks up new ones as they appear; Ctrl+C stops it:
   ```
   py -I scripts/watch.py
   ```
   Use `--once` to import what's there and stop. A map with no reports yet needs its seed the first time. Run `py -I scripts/watch.py --map my-factory` to see which seeds there are, then add `--seed` and the right one.

The settings are under Settings > Mod settings > Map, and you can change them while you play:

| Setting | Default | |
|---|---|---|
| Make reports automatically | on | Off leaves only the command |
| Minutes between reports | 30 | 1 to 1440, in game time |
| Ticks between steps | 1 | Higher is gentler. It speeds up by itself if the report would still be running when the next one is due. 0 does it all at once, with a short freeze |
| Reports to keep | 100 | Older files are deleted. 0 keeps them all |
| Say when a report is written | off | A message in the console |
| Multiplayer: who saves reports | The server | Or admins, or everyone |

Type `/factory-report` in the console for a report right now, or `/factory-report status` to see when the next one is due. In multiplayer, only admins can.

Reports go to `script-output/factory-report/<map seed>/<tick>.json` in Factorio's folder, so other tools can use them too. Each is one JSON object, about 210 KB for a big factory. It includes what every player on the team carries and wears, with numbers instead of names.

**Multiplayer is untested.** The mod has been used in single player and on a dedicated server with nobody connected. Other players joining, and a game hosted from the menu, haven't been tried. If you try it, please open an issue to say how it went.

### Or run the command in the game
Use this if you can't use either of the others.

> [!WARNING]
> **Only run the command in a copy of your save.** Any `/c` command turns off achievements for good in the save it runs in. The steps below make a copy first. Never save over your real game with it.

1. Save your game and go back to the main menu.
2. In the `saves` folder inside Factorio's folder, copy `my factory.zip` to `my factory - analysis.zip`.
3. Load the copy in the game. Let it run for a minute or two, or 10 to 15 minutes if you just changed a lot, so the rates catch up.
4. Build the command and copy it to the clipboard:
   ```
   py -I scripts/build.py --copy
   ```
   On Linux this needs `wl-copy` or `xclip`. You can also copy the whole text of [factory-report-command.txt](factory-report-command.txt) by hand.
5. In the game, open the console, paste, and press Enter. The console key is the one left of `1`; you can change it under Settings > Controls > Toggle chat (and Lua console). The first time, the game may only show a warning about achievements. If so, paste and press Enter again.
6. Wait for "Factory report written". The game may freeze for a moment in a big factory. Load your real save again before you keep playing.
7. Import it. Add `--map my-factory` if it's the map's first report:
   ```
   py -I import-report.py
   ```

### See the results

```
py -I scripts/page.py --serve
```

This opens a page in your browser. It needs no AI and no internet, and only your own computer can reach it. It shows:

- **What limits the factory:** from each science pack the labs are short of, back to the machines or drills that can't keep up.
- **What to look at:** nearly 40 checks for common mistakes and problems. For example: a machine that fills chests without a limit, a condition on the wrong item, a limit on a wire that carries nothing, enough of an item made but not reaching the machines, refineries stopped by one full product, ore or stock that runs out soon, and turrets without ammo.
- **What changed** since the report before.
- **Charts** of science, materials, power and labs. The game's own graphs go back to the start, so your first report already has them.

Some findings will be there on purpose. Each has two buttons:

| Button | Does |
|---|---|
| Accept | It's fine as it is. It stays away until it gets much worse: half as much again |
| Ignore | Never show it again. You can also ignore every finding of that kind |

Your choices and reasons are kept in `maps/<map>/checks.json`, so they belong to that map and hold for all its later reports. You can take them back at the bottom of the list.

Without `--serve`, `page.py` writes the page to `maps/<map>/report.html`, a single file to keep or send to someone. It can't save what you accept, so its buttons give you a command instead. Add two snapshot numbers, such as `page.py 3 7`, to compare those.

The same checks in the terminal:

```
py -I scripts/checks.py
py -I scripts/checks.py --accept no-fuel/nauvis/boiler --why "Backup power"
py -I scripts/checks.py --rules
```

The last one lists everything it looks for. The checks follow fixed rules, so they can be wrong about your factory: they don't know your plans.

### See what happens next

```
py -I scripts/simulate.py --minutes 120
```

This runs a copy of your save two hours ahead, without a window, and tells what happens: what is destroyed, which stock and ore run out, what slows down and why, how platforms survive their flights, and whether research stands still. It is the real game, so belts, robots, biters and asteroids do what they always do. Your save and achievements aren't touched, and nothing is added to your reports.

![The simulation page: what the change does, then a timeline in which a ship is destroyed, plates run out, a drill has no more ore and the power fails](docs/images/simulation.png)

| Option | Does |
|---|---|
| `--minutes 120` | How far ahead, in game time. Normally 60 |
| `--every 10` | Minutes between measurements. Normally 5 |
| `--change change.lua` | Runs it a second time with a change, at the same time, and compares the two |
| `--page result.html --open` | Makes a page with charts, and opens it |
| `--out result.json` | Keeps the measurements. `--read result.json` tells the story again |
| `--map my-factory`, `--save "my factory"` | Picks the map or save, as for `report.py`. Without `--save` it uses the map's own save, not an autosave |

On one PC, a 77-hour factory ran at about 14 times normal speed, so two hours took 9 minutes. Each run needed 0.6 GB of memory.

**To try a change,** describe it in a file of Lua, the language of Factorio's mods. It runs once at the start, in the copy. For example, this puts speed modules in every chemical plant that has room for them:

```lua
for _, plant in pairs(game.surfaces.nauvis.find_entities_filtered{name = "chemical-plant", force = "player"}) do
  plant.get_module_inventory().insert{name = "speed-module", count = 3}
end
```

[`example/change.lua`](example/change.lua) builds turrets and a drill. An AI assistant can write one for you. Read a file that somebody else wrote before you use it, as you would a mod.

**What it can't tell you:**
- **Nobody is playing.** No one repairs, refuels or reacts, and a paused platform stays paused.
- **A change is instant and free.** It doesn't check that you have the parts.
- **Short runs flatter.** A change can look good until a chest runs empty, so simulate at least an hour.
- **Asteroids and attacks depend on the moment.** The same save always gives the same result, but your game won't play out exactly like it. A ship that just makes it here may not next time.

### How to read it
To follow the limit yourself, start at the labs. Which pack is missing? Which machines make it, and what are they short of? Follow that back until you reach machines that are all working with none waiting. They are at their maximum, so they are the limit.

| Status | Usually means |
|---|---|
| `item_ingredient_shortage`, `no_ingredients`, `fluid_ingredient_shortage` | Look at what makes the missing ingredient |
| `full_output` | It has capacity to spare. Often fine |
| `disabled_by_control_behavior` | A condition switched it off, usually on purpose |
| All `working` | At its maximum, so it may be the limit |

Everything is in `maps/<map>/factory-history.sqlite`, which any SQLite tool can open. [The data reference](.agents/skills/factory-review/references/report-data.md) lists the tables, some queries, and the traps in the numbers.

## With an AI assistant

The project comes with a [skill](.agents/skills/factory-review/SKILL.md), a set of instructions that covers all of the above. Open this folder in one of these, on the computer you play on:

| Tool | Finds the skill by itself | To ask for it by name |
|---|---|---|
| [Claude Code](https://claude.com/claude-code) | Yes | `/factory-review` |
| [Codex](https://developers.openai.com/codex), in the ChatGPT desktop app, a terminal or your editor | Yes | `$factory-review` |
| [OpenCode](https://opencode.ai) | Yes | "Use the factory-review skill" |
| [GitHub Copilot](https://github.com/features/copilot), in agent mode or a terminal | Yes, where Copilot supports skills. Elsewhere its instructions point to the skill | "Use the factory-review skill" |

Then just say:

- "Track a new map"
- "Check the factory"
- "What should I build next?"

It makes the report, works out what limits the factory, and keeps the map's notes, to-do list and timeline up to date. Tell it what you've built on purpose, such as backup power or reserve chests, and it records that so later reviews respect it.

The project was made and used with Claude Code. Support for the others follows their documentation and hasn't been tried in them yet, so please open an issue if something doesn't work.

**If it can't make a report:** some tools run commands in a sandbox, which can stop the script from starting Factorio. Allow that command when the tool asks, or run `report.py` yourself and then ask for the review.

**On Windows, run the assistant in Windows itself, not in WSL.** From WSL the scripts can't find a game that is installed in Windows.

**Agents in the cloud can't make reports.** Codex cloud and Copilot's cloud agent work on a copy of the repository, without your game or saves. They can help with the code, and review reports you already have only if you [keep your maps in a private repository](#your-data-stays-yours).

### With ChatGPT or another chat in the browser
A chat can't run the scripts on your computer, but you can give it the results. Make a report as above, then upload these four files:

- `maps/<map>/factory-history.sqlite`
- `maps/<map>/factory-notes.md`
- [`SKILL.md`](.agents/skills/factory-review/SKILL.md) and [`report-data.md`](.agents/skills/factory-review/references/report-data.md) from `.agents/skills/factory-review`

Then ask: "Review my Factorio factory from these files, following SKILL.md. You can't run the project's scripts." The chat needs to be able to run Python on your files. Copy what it says into your notes yourself.

### What it sends
An assistant reads your reports and notes to do this, so their contents go to the company that runs its AI model. The scripts themselves send nothing anywhere.

## Your data stays yours

Git ignores `maps/`, so your notes, save names, map seeds and reports don't end up in a commit by accident. That also means Git doesn't back them up. Each map's `factory-history.sqlite` is the only copy of your old reports, so back up the folder now and then.

To keep your maps in Git, use a **private** repository of your own, and remove the `/maps/` line from `.gitignore`. Don't use a fork for it: a fork of a public repository is public too.

## Known limits

- **The report is one moment.** A machine counted as short of something may only be between deliveries. The rates (10 minutes and 1 hour) show what happens over time.
- **Not recorded:** what's on underground belts and splitters.
- **Some readings have never met a real factory.** Trains, spoilage, freezing and items above normal quality were tested in the game on ones a script made. If one looks wrong, please open an issue.
- **The checks were tuned on one big Nauvis factory.** Those for trains, spoilage and freezing have only met invented data. If one is often wrong for you, please open an issue.
- **`compare.py` and `show.py` list a fixed set of common items.** The rest is in the database.
- **Game updates can break readings quietly.** The script skips fields the game no longer has, so a value can go missing without an error. It was written for 2.1.
- **Two saves of the same map share a seed.** The importer can't tell them apart, so keep one history per map.

## Change the report script

Edit [factory-report.lua](factory-report.lua), never `factory-report-command.txt`, then run:

```
py -I scripts/test.py
```

That builds the one-line command, runs the script in each form it has against a mock of the game, and checks the results. It needs Lua 5.4 or later, which nothing else does:

| Windows | Mac | Debian or Ubuntu |
|---|---|---|
| `winget install DEVCOM.Lua` | `brew install lua` | `sudo apt install lua5.4` |

After changing one of the Python scripts, run `py -I scripts/test-example.py`, `py -I scripts/test-checks.py` and `py -I scripts/test-simulate.py`.

With `--game`, the last one also tests the simulation in the real game, which takes about a minute. It makes seven small maps where you can work out by hand what will happen, such as 300 ore under a drill that mines 30 a minute, and checks that the simulation says the same. GitHub can't run that part, because it has no game.

 To add a check, write a function in `scripts/checks.py` and put a factory that has the fault in `scripts/test-checks.py`. After changing the instructions for AI assistants, which [AGENTS.md](AGENTS.md) explains, run `py -I scripts/test-agents.py`. GitHub runs all the other tests on Windows, Mac and Linux for every push.

Please don't include your own map's data in an issue or pull request unless you mean to publish it. A report holds your map's seed, coordinates, platform and train stop names, what players carry and wear, and your list of mods.

## License

[MIT](LICENSE)
