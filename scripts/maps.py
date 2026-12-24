"""Shared by the other scripts: finds the maps being tracked. Each one is a folder maps/<slug>/ with a map.json."""
import json
import os
import pathlib
import sqlite3
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
MAPS = ROOT / "maps"

# Save names can be in any script. On Windows, Python before 3.15 can't print them all to a pipe or file.
for stream in (sys.stdout, sys.stderr):
    stream.reconfigure(encoding="utf-8")


def factorio_folder():
    """Where Factorio keeps its saves and script-output. Set FACTORIO_FOLDER if yours is somewhere else."""
    if os.environ.get("FACTORIO_FOLDER"):
        return pathlib.Path(os.environ["FACTORIO_FOLDER"])
    if sys.platform == "win32":
        return pathlib.Path(os.environ["APPDATA"]) / "Factorio"
    if sys.platform == "darwin":
        return pathlib.Path.home() / "Library" / "Application Support" / "factorio"
    return pathlib.Path.home() / ".factorio"


def all_maps():
    """{slug: settings} for every tracked map."""
    return {p.parent.name: json.loads(p.read_text(encoding="utf-8")) for p in sorted(MAPS.glob("*/map.json"))}


def save(slug, settings):
    (MAPS / slug / "map.json").write_bytes((json.dumps(settings, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))


def database(slug):
    return MAPS / slug / "factory-history.sqlite"


def take_option(args, name):
    """Remove "--name value" from args and return the value, or None."""
    if name not in args:
        return None
    i = args.index(name)
    if i + 1 >= len(args):
        sys.exit(f"{name} needs a value")
    value = args[i + 1]
    del args[i:i + 2]
    return value


def has_snapshots(slug):
    """Is there a report in the map's history? A first import that failed leaves an empty one."""
    if not database(slug).exists():
        return False
    db = sqlite3.connect(database(slug))
    try:
        return db.execute("SELECT 1 FROM snapshots LIMIT 1").fetchone() is not None
    except sqlite3.OperationalError as error:
        if "no such table" in str(error):
            return False
        raise
    finally:
        db.close()


def choose(slug):
    """The map to read: the one asked for, or the only one there is."""
    maps = all_maps()
    if not maps:
        sys.exit("no map is tracked yet. Add one with scripts/new-map.py")
    if slug is None and len(maps) == 1:
        slug = next(iter(maps))
    if slug not in maps:
        sys.exit((f"no map called {slug!r}. " if slug else "more than one map is tracked. ") + "Use --map with one of: " + ", ".join(maps))
    if not has_snapshots(slug):
        sys.exit(f"{slug} has no snapshots yet. Import a report first.")
    return slug
