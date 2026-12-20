"""Make a report from a save without opening the game, then import it.

Usage:
    scripts/report.py                     the newest save or autosave of the tracked map
    scripts/report.py --map slug          the same, when several maps are tracked
    scripts/report.py --save "name"       one save: a name from Factorio's saves folder, or a path
    scripts/report.py --every 60          keep running and record one report every 60 minutes
    scripts/report.py --out file.json     write the report there instead of importing it
    scripts/report.py --list              list the saves, newest first

--map, --save and --every can be combined. Stop --every with Ctrl+C.

It copies the save to a temporary folder and opens the copy in a second Factorio
that has no window, its own settings, and a small mod that runs factory-report.lua.
The real save, mods and achievements are never touched, and the game can stay open.

A save only holds what was true when it was made, so save the game first if the
last few minutes matter.
"""
import json
import os
import pathlib
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import zipfile
from contextlib import contextmanager

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import maps

MOD = "factory-report-once"
INSTALLED = "factory-report"  # the mod from scripts/build-mod.py. Not needed in the copy.
TICKS = 300  # 5 seconds of game time. The mod reports on a tick divisible by 120, so this always includes one.
TIMEOUT = 600  # seconds

# The whole script becomes one function. It waits a moment because machines have no status on the first tick.
CONTROL = """local function report()
{script}
end
local done = false
script.on_nth_tick(120, function()
  if done then return end
  done = true
  report()
end)
"""


class Failed(Exception):
    """This report couldn't be made. --every carries on after one of these."""


@contextmanager
def temporary_folder():
    """Like tempfile.TemporaryDirectory, but a file that is still locked doesn't turn a good report into an error."""
    folder = tempfile.mkdtemp(prefix="factory-report-")
    try:
        yield pathlib.Path(folder)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def control_lua():
    return CONTROL.replace("{script}", (maps.ROOT / "factory-report.lua").read_text(encoding="utf-8"))


def installation():
    """(program, data folder, game version), read from the log the game wrote the last time it ran."""
    log = maps.factorio_folder() / "factorio-current.log"
    if not log.exists():
        raise Failed(f"no {log}. Start Factorio once, or set FACTORIO_FOLDER if its folder is somewhere else.")
    with open(log, encoding="utf-8", errors="replace") as f:
        head = "".join(line for _, line in zip(range(60), f))
    program = re.search(r'Program arguments: "([^"]+)"', head)
    data = re.search(r"Read data path: (.+?)(?: \[[^\]]*\])?\s*$", head, re.M)
    version = re.search(r"Factorio (\d+\.\d+)\.", head)
    exe = os.environ.get("FACTORIO_EXE") or (program and program.group(1))
    if not (exe and data and version) or not pathlib.Path(exe).is_file():
        raise Failed(f"can't tell where Factorio is installed from {log}. Start the game once, or set FACTORIO_EXE to the program.")
    return exe, data.group(1), version.group(1)


def saves():
    """Every finished save in Factorio's folder, newest first. The game uses .tmp.zip while it is still writing one."""
    found = [p for p in (maps.factorio_folder() / "saves").glob("*.zip") if not p.name.endswith(".tmp.zip")]
    return sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)


def is_autosave(path):
    return path.name.startswith("_autosave")


def find_save(name):
    folder = maps.factorio_folder() / "saves"
    for path in (pathlib.Path(name), folder / name, folder / f"{name}.zip"):
        if path.is_file():
            return path.resolve()
    sys.exit(f"no save called {name!r}. See the names with --list")


def choose_map(slug):
    """Like maps.choose, but a map with no reports yet is fine."""
    known = maps.all_maps()
    if not known:
        sys.exit("no map is tracked yet. Add one with scripts/new-map.py")
    if slug is None and len(known) == 1:
        return next(iter(known))
    if slug not in known:
        sys.exit((f"no map called {slug!r}. " if slug else "say which map with --map, or which save with --save. ") + "Tracked maps: " + ", ".join(known))
    return slug


def when(path):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(path.stat().st_mtime))


def copy_save(source, target):
    """Copy a save, making sure the game wasn't replacing it at the time. Returns when it was saved."""
    for _ in range(5):
        try:
            before = source.stat().st_mtime_ns
            shutil.copyfile(source, target)
            if source.stat().st_mtime_ns == before and zipfile.is_zipfile(target):
                return before
        except OSError:
            pass  # the game has it open
        time.sleep(2)
    raise Failed(f"couldn't copy {source.name}: it is missing, damaged, or still being written")


def run_game(save, game, files, output, ticks, timeout=TIMEOUT, still_running=None):
    """Run a copy of the save for a number of ticks, with a small mod in it. "game" is what installation() returns.

    files are the mod's: {name: text}. output is the file the mod writes in script-output.
    still_running is called about once a second with that folder, and once at the end. It can raise something to stop the game.
    Returns (text of the output, when the save was made).
    """
    exe, data, version = game
    with temporary_folder() as tmp:
        saved = copy_save(save, tmp / "save.zip")

        # Use the same mods as the game, so the save opens unchanged, plus the small one.
        mods = tmp / "mods"
        real = maps.factorio_folder() / "mods"
        if real.is_dir():
            shutil.copytree(real, mods)
        mod = mods / f"{MOD}_0.0.1"
        mod.mkdir(parents=True)
        for name, text in files.items():
            (mod / name).write_text(text, encoding="utf-8")
        (mod / "info.json").write_text(json.dumps({
            "name": MOD, "version": "0.0.1", "title": "Factory report", "author": "-",
            "factorio_version": version, "dependencies": ["base"]}), encoding="utf-8")
        listing = mods / "mod-list.json"
        enabled = json.loads(listing.read_text(encoding="utf-8")) if listing.exists() else {"mods": []}
        enabled["mods"] = [m for m in enabled["mods"] if m["name"] not in (MOD, INSTALLED)] + [
            {"name": INSTALLED, "enabled": False}, {"name": MOD, "enabled": True}]
        listing.write_text(json.dumps(enabled), encoding="utf-8")

        config = tmp / "config.ini"
        config.write_text(f"[path]\nread-data={data}\nwrite-data={(tmp / 'data').as_posix()}\n", encoding="utf-8")
        (tmp / "data").mkdir()

        results = tmp / "data" / "script-output"
        log = tmp / "log.txt"  # a file, because a pipe that nobody empties would stop the game
        with open(log, "wb") as lines:
            run = subprocess.Popen(
                [exe, "--config", str(config), "--mod-directory", str(mods), "--benchmark", str(tmp / "save.zip"),
                 "--benchmark-ticks", str(ticks), "--disable-audio"],
                stdin=subprocess.DEVNULL, stdout=lines, stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            stop = time.monotonic() + timeout
            try:
                while run.poll() is None:
                    if time.monotonic() > stop:
                        raise Failed(f"Factorio was still running after {timeout / 60:.0f} minutes, so it was stopped")
                    if still_running:
                        still_running(results)
                    try:
                        run.wait(1)
                    except subprocess.TimeoutExpired:
                        pass
            finally:
                if run.poll() is None:
                    run.kill()
                    run.wait()
        if still_running:
            still_running(results)  # once more, for what happened in the last second
        result = results / output
        if run.returncode or not result.exists():
            raise Failed(f"Factorio made no report from {save.name}. The end of its log:\n"
                         + "\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-15:]))
        return result.read_text(encoding="utf-8"), saved


def make_report(save, game):
    """Run the report on a copy of the save. Returns (text of the report, when the save was made)."""
    return run_game(save, game, {"control.lua": control_lua()}, "factory-report.json", TICKS)


def report_for(slug, save, skip=()):
    """(save used, report, when saved, whether a newer save failed), or None if the newest usable save is in skip.

    Without a save, tries the map's own, newest first.
    """
    if save:
        options = [save]
        seed = None  # the importer checks it
    else:
        settings = maps.all_maps()[slug]
        seed = settings.get("seed")
        # Autosaves don't say which map they are from. Their seed does, so they only count once the map's seed is known.
        options = [p for p in saves() if p.name.lower() == settings["save"].lower() or (seed and is_autosave(p))]
        if not options:
            raise Failed(f"no {settings['save']} in {maps.factorio_folder() / 'saves'}. Fix its name in maps/{slug}/map.json, or use --save")
    game = installation()  # before the loop, because without it no save will work
    failed = False
    for path in options:
        if (path, path.stat().st_mtime_ns) in skip:
            return None
        print(f"reading {path.name}, saved {when(path)}...", flush=True)
        try:
            text, saved = make_report(path, game)
        except Failed as e:
            if len(options) == 1:
                raise
            # It may be damaged, or an autosave from another map that needs other mods.
            print(f"  {e}\n  Trying the next save.", flush=True)
            failed = True
            continue
        if seed is None or json.loads(text)["game"].get("seed") == seed:
            return path, text, saved, failed
        print("  that one is from another map, so it was skipped", flush=True)
    raise Failed("none of the saves could be used" if failed else f"none of the saves are from {slug}")


def deliver(text, saved, slug, out):
    """Write the report to a file, or import it. The file is dated when the save was made, which the history records."""
    if out:
        out.write_text(text, encoding="utf-8")
        os.utime(out, ns=(saved, saved))
        print(f"wrote {out}")
        return
    with temporary_folder() as tmp:
        file = tmp / "factory-report.json"
        file.write_text(text, encoding="utf-8")
        os.utime(file, ns=(saved, saved))
        command = [sys.executable, "-I", str(maps.ROOT / "import-report.py"), str(file)] + (["--map", slug] if slug else [])
        if subprocess.run(command).returncode:
            raise Failed("not imported")


def is_old(text):
    """Is this report no newer than the last one in its map's history? Those are skipped when nobody chose the save."""
    game = json.loads(text)["game"]
    for slug, settings in maps.all_maps().items():
        if settings.get("seed") == game.get("seed") and maps.database(slug).exists():
            db = sqlite3.connect(maps.database(slug))
            last = db.execute("SELECT MAX(game_tick) FROM snapshots").fetchone()[0]
            db.close()
            return last is not None and game["tick"] <= last
    return False


def list_saves():
    names = {}
    for slug, settings in maps.all_maps().items():
        names[settings["save"].lower()] = slug
        names[settings.get("analysis_save", "").lower()] = f"{slug} (analysis copy)"
    for path in saves():
        note = names.get(path.name.lower(), "autosave" if is_autosave(path) else "")
        print(f"{when(path)}  {path.stem:40s} {note}".rstrip())


def main():
    args = sys.argv[1:]
    if args == ["--list"]:
        return list_saves()
    slug, name, every, out = (maps.take_option(args, o) for o in ("--map", "--save", "--every", "--out"))
    if args or (every and out):
        sys.exit(__doc__)
    try:
        minutes = float(every) if every else None
    except ValueError:
        minutes = 0
    if minutes is not None and not 1 <= minutes <= 1440:
        sys.exit("--every needs a number of minutes, from 1 to 1440")
    save = find_save(name) if name else None
    if slug or not save:
        slug = choose_map(slug)
    out = pathlib.Path(out).resolve() if out else None

    if not minutes:
        try:
            _, text, saved, failed = report_for(slug, save)
            if failed and not out and is_old(text):
                raise Failed("the newest save can't be read, and the next one isn't newer than the last report. Nothing imported")
            deliver(text, saved, slug, out)
        except Failed as e:
            sys.exit(f"FAILED: {e}")
        return

    print(f"recording a report every {minutes:g} minutes, if there is a newer save. Ctrl+C stops it.", flush=True)
    seen = set()
    while True:
        try:
            result = report_for(slug, save, seen)
            if result:
                path, text, saved, _ = result
                if is_old(text):
                    print("  not newer than the last report, so it was skipped", flush=True)
                else:
                    deliver(text, saved, slug, None)
                seen = {(path, saved)}
            else:
                print(f"{time.strftime('%H:%M')}  no newer save", flush=True)
        except (Failed, OSError) as e:
            print(f"{time.strftime('%H:%M')}  skipped: {e}", flush=True)
        time.sleep(minutes * 60)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("stopped")
