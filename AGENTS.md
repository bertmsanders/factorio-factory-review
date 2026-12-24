# Factorio factory review

Reviews Factorio 2.1 factories from reports that a script makes from their saves. [README.md](README.md) explains the project to people; this file is for AI coding agents.

Each map the user tracks has a folder, `maps/<slug>/`, with its notes, timeline and report history. Git ignores `maps/`, because it holds the user's own data.

**Use the `factory-review` skill** to pull, import or review a report, or to track a new map. If it isn't in your list of skills, read [.agents/skills/factory-review/SKILL.md](.agents/skills/factory-review/SKILL.md) and follow it.

## Rules
- `/c` commands run only in a map's analysis save (named in its `map.json`), a copy made for this. They turn off achievements in the save they run in, for good. `scripts/report.py` avoids this by working on a temporary copy, so prefer it.
- Respect "Design intent" in the map's `factory-notes.md`. Something that looks like a mistake may be deliberate, so ask before calling it one.
- **Give every map location as a GPS tag** with its surface, such as `[gps=10.5,-20.5,nauvis]`, in answers, notes and to-do lists. Never write bare coordinates like (10, -20).
  - The user pastes the tag into the game's console, presses Enter and clicks it to see the place. It's a chat message, not a `/c` command, so it's safe in the main save.
  - Put each tag in its own inline code, so it can be copied exactly.
  - The surface is the game's own name: `nauvis`, `vulcanus`, and one like `platform-1` for a space platform, not the platform's name.
  - Point at the thing to click or change (the chest, not the inserter next to it), at its center. Reports round positions down, so take the exact one from the save if you can, and check what stands there.
- Check game facts you aren't sure of against wiki.factorio.com, and say when something is from memory.
- Keep the user's map data (notes, seeds, coordinates, reports) out of commits, issues and pull requests unless they ask for it to be there.

## Changing the report script
- Edit `factory-report.lua`, the commented master, and keep its comments up to date. `scripts/build.py` strips the comments and joins it into `factory-report-command.txt`; never edit that file, but do commit it.
- `prop` and `call` hide fields that don't exist. Check new ones against the installed API docs (`doc-html/runtime-api.json` in the folder the game is installed in) or lua-api.factorio.com, and recheck them all after a game update.
- Use `--` comments and normal strings. The build refuses `[[ ]]`.
- `scripts/report.py` runs the whole script as one function inside a temporary mod. Keep it working there too: no `game.player` without a fallback.
- `mod/` is the installable mod. `scripts/build-mod.py` adds `factory-report.lua` to it as a function that gets `HOST`, which runs each `try` section in a later tick. So code outside a section can't use a section's result, and buildings can disappear between sections.
- In `mod/control.lua`, `storage` must change the same way on every computer in a multiplayer game. Read the comment at its top first. Raise the version in `mod/info.json` and add to `mod/changelog.txt` when the mod changes. `test/mod-control.lua` tests its timer, and `docs/mod-portal.md` is the text of its page on the mod portal.
- Searching a surface is slow. Get the player's own buildings with `owned(types)`, which shares one search, and add new types to `TYPES`.
- Reports hold long lists, so round numbers with `short`. Loops over thousands of things work in batches, each in its own `try`.
- Run `scripts/test.py` after every change, and if Factorio is installed, `scripts/report.py --out test/out/real.json` to try it in the real game. Two mock errors are expected: "no stats for platform in mock" and "Unknown entity type: lightning-attractor".
- `test/mock-harness.lua` and `example/` hold invented data only. Never copy numbers or coordinates from a real map into them.

## Instructions for AI agents
Several tools read these, so each thing is written once and the other files only point to it:

| File | Read by |
|---|---|
| `AGENTS.md` | Codex, OpenCode, Copilot. The project's rules |
| `.agents/skills/factory-review/` | Codex, OpenCode, Copilot. The skill |
| `CLAUDE.md` | Claude Code. Imports `AGENTS.md` |
| `.claude/skills/factory-review/SKILL.md` | Claude Code. Sends it to the real skill |
| `.github/copilot-instructions.md` | Copilot where it doesn't read `AGENTS.md`. Sends it there |

- Edit `AGENTS.md` and the skill in `.agents/`, not the pointers. The one exception is the skill's `name` and `description`: tools pick a skill by those, so copy any change to them into `.claude/skills/factory-review/SKILL.md`.
- Write for any of these tools: say what to do, not which tool's command or button to use.
- Run `scripts/test-agents.py` after changing any of them.

## Scripts
- Keep every script in Python 3.9 or later, standard library only, and working on Windows, Mac and Linux. Anything that differs by system (Factorio's folder, the clipboard) goes through `scripts/maps.py`, `scripts/build.py` or `scripts/report.py`.
- On Windows run them with `py -I`: `python` can open the Microsoft Store instead. On a Mac or Linux use `python3 -I`.
- A new table or column must also reach databases that already exist: add tables to `SCHEMA` and columns to `ADDED` in `import-report.py`, and let `compare.py` and `show.py` cope with reports that don't have it.
- `scripts/analysis.py` works out the limit, changes and charts. `scripts/checks.py` holds the checks and what the user accepted or ignored, and `scripts/page.py` puts both into `templates/page.html`. Put a calculation there once, so the page, the terminal and the review give the same numbers.
- A check's finding needs a key that stays the same from report to report and is unique within its rule: the user's decisions hang on it. Renaming a rule or changing its keys loses them.
- On the page, put everything from a report in as text, never as HTML: a platform or train stop can have any name.
- `scripts/simulate.py` runs a copy of a save ahead, with `simulate.lua` as the recorder. Both it and `scripts/report.py` start the game through `report.run_game`. `scripts/test-simulate.py` tests the story without the game, and with `--game` also on the maps of `test/benchmarks.lua`. Run that after changing `simulate.lua`, `simulate.py` or `run_game`. Each of those maps needs a result you can work out by hand: check the tool against that, never against what the tool said before.
- After changing `test/benchmarks.lua`, `example/change.lua` or what `simulate.lua` records, run `example/make-simulation.py` and commit the new sample. The pictures in `docs/images/` show the example and that sample, never a real map.
- Run `scripts/test-example.py`, `scripts/test-checks.py` and `scripts/test-simulate.py` after changing one. If you change `example/make-example.py`, run it and commit the new reports too.
