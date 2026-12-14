# The mod's page on the mod portal

What to fill in at [mods.factorio.com](https://mods.factorio.com). Make the repository public first, because the page links to it. The mod's internal name, `factory-report`, probably can't be changed after the first upload.

1. Build the file to upload: `py -I scripts/build-mod.py`. It makes `dist/factory-report_<version>.zip`, with the picture, the changelog and the short description inside.
2. Fill in:

| Field | Value |
|---|---|
| Category | Utilities |
| License | MIT |
| Source URL | `https://github.com/bertmsanders/factorio-factory-review` |

3. Copy everything below the line into the description.

---

Factory Report writes the state of your whole factory to a file while you play, so you can find out what is holding it back and see what changed since last time.

## What it records

- Machines: what they make, how many work, and what the others are waiting for
- Production and use of every item and fluid, now and over the whole game
- Power, fluids, belts, ore left, robots, labs and research
- Trains, rocket silos, planets and space platforms

It only reads the game. It doesn't add or change anything in your factory.

## How to use it

Install it and play. The first report comes after a minute, then one every 30 minutes. Type `/factory-report` for one right now, or `/factory-report status` to see when the next one is due.

Reports go to `script-output/factory-report/<map seed>/<tick>.json` in Factorio's folder. They are made for programs to read, not people. The free [Factorio factory review](https://github.com/bertmsanders/factorio-factory-review) scripts load them into a history, compare them and show what limits the factory. An AI assistant can do the review with you, if you want one. The scripts need Python, and the mod works without them.

## Performance

A report is made in small steps, so the game doesn't freeze. In a 61-hour Space Age factory it took 179 steps, 3 seconds in all, and the slowest step took 70 to 90 ms. You can spread the steps out further in the settings.

## Settings

Under Settings > Mod settings > Map: how often reports are made, how gently, how many to keep (100, about 200 KB each for a big factory), and in multiplayer, who saves them.

## Good to know

- **Achievements:** with any mod installed, the game counts achievements separately, and they don't register on Steam. If you play without mods, the scripts above can make a report from a copy of your save instead, without this mod.
- **Multiplayer is untested** with other players connected. Please report how it goes.
- **Without Space Age** it has only been tried on a small test factory. Other mods haven't been tried.
- **Privacy:** the mod sends nothing anywhere. A report includes your map's seed, coordinates, platform and train stop names, your list of mods, and what players carry, with numbers instead of player names. Keep that in mind before you share one.

Problems and ideas are welcome on [GitHub](https://github.com/bertmsanders/factorio-factory-review/issues).

Made with the help of Claude Code, an AI coding assistant. This is an unofficial fan project, not affiliated with or endorsed by Wube Software.
