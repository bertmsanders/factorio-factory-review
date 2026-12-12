"""Import the reports that the installable mod writes, and keep importing new ones as you play.

Usage:
    scripts/watch.py                 import what's there, then wait for more. Ctrl+C stops it
    scripts/watch.py --once          import what's there and stop
    scripts/watch.py --map slug      needed once, for a map's first report

The mod writes script-output/factory-report/<map seed>/<tick>.json in Factorio's folder.
Reports from before a map's last one are left alone: they come from going back to an
older save. Import one by hand with import-report.py if you want it.
"""
import json
import pathlib
import sqlite3
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import maps

FOLDER = maps.factorio_folder() / "script-output" / "factory-report"
EVERY = 10  # seconds between looks


def last_tick(slug):
    if not maps.database(slug).exists():
        return -1
    db = sqlite3.connect(maps.database(slug))
    try:
        return db.execute("SELECT MAX(game_tick) FROM snapshots").fetchone()[0] or -1
    finally:
        db.close()


def finished(file):
    """The game may still be writing it."""
    try:
        json.loads(file.read_text(encoding="utf-8"))
        return True
    except (ValueError, OSError):
        return False


def look(wanted, told):
    """Import everything new, oldest first. told holds what has already been mentioned."""
    by_seed = {m["seed"]: slug for slug, m in maps.all_maps().items() if m.get("seed")}
    folders = {p.name: p for p in FOLDER.glob("*") if p.is_dir()}
    unknown = sorted(set(folders) - set(by_seed))

    # A new map's first report: --map says which one it is, if there's only one it can be.
    if wanted and not maps.all_maps()[wanted].get("seed"):
        if len(unknown) == 1:
            by_seed[unknown[0]] = wanted
        elif unknown:
            sys.exit(f"reports from several new maps: {', '.join(unknown)}. Import one from {wanted} by hand first:\n"
                     f"  import-report.py <file in {FOLDER}> --map {wanted}")

    count = 0
    for seed, folder in sorted(folders.items()):
        slug = by_seed.get(seed)
        if not slug:
            if seed not in told:
                told.add(seed)
                print(f"left alone: reports from a map that isn't tracked (seed {seed}). Add it with scripts/new-map.py, then use --map", flush=True)
            continue
        if wanted and slug != wanted:
            continue
        last = last_tick(slug)
        new = sorted((p for p in folder.glob("*.json") if p.stem.isdigit() and int(p.stem) > last), key=lambda p: int(p.stem))
        for file in new:
            if file in told or not finished(file):
                continue
            command = [sys.executable, "-I", str(maps.ROOT / "import-report.py"), str(file), "--map", slug]
            if subprocess.run(command).returncode:
                told.add(file)  # it said why; don't repeat that every few seconds
            else:
                count += 1
    return count


def main():
    args = sys.argv[1:]
    wanted = maps.take_option(args, "--map")
    once = args == ["--once"]
    if args and not once:
        sys.exit(__doc__)
    known = maps.all_maps()
    if not known:
        sys.exit("no map is tracked yet. Add one with scripts/new-map.py")
    if wanted and wanted not in known:
        sys.exit(f"no map called {wanted!r}. Tracked maps: {', '.join(known)}")
    told = set()
    count = look(wanted, told)
    if once:
        print(f"{count} new report(s)")
        return
    print(f"waiting for reports in {FOLDER}. Ctrl+C stops it.", flush=True)
    while True:
        time.sleep(EVERY)
        look(wanted, told)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("stopped")
