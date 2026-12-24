"""Run the example from README.md in a copy of this folder, and check what the scripts say.

Usage: scripts/test-example.py        needs only Python
"""
import json
import os
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent

# Stands in for Factorio when testing scripts/report.py: checks what it was given, and "reports" the JSON inside the save.
FAKE_GAME = """
import json, pathlib, re, sys, zipfile
args = sys.argv[1:]
value = lambda name: pathlib.Path(args[args.index(name) + 1])
mods = value("--mod-directory")
assert (mods / "factory-report-once_0.0.1" / "control.lua").exists()
enabled = [m["name"] for m in json.loads((mods / "mod-list.json").read_text(encoding="utf-8"))["mods"] if m["enabled"]]
assert enabled == ["base", "factory-report-once"], enabled
out = pathlib.Path(re.search("write-data=(.+)", value("--config").read_text(encoding="utf-8")).group(1)) / "script-output"
out.mkdir()
with zipfile.ZipFile(value("--benchmark")) as save:
    if "report.json" not in save.namelist():
        sys.exit("this save crashed the game")
    (out / "factory-report.json").write_bytes(save.read("report.json"))
"""


def fake_game(folder):
    """Set up Factorio's folder, with a program that runs FAKE_GAME. Returns the program."""
    (folder / "fake.py").write_text(FAKE_GAME, encoding="utf-8")
    if sys.platform == "win32":
        program = folder / "factorio.cmd"
        program.write_text(f'@"{sys.executable}" -I "{folder / "fake.py"}" %*\n', encoding="utf-8")
    else:
        program = folder / "factorio"
        program.write_text(f'#!/bin/sh\nexec "{sys.executable}" -I "{folder / "fake.py"}" "$@"\n', encoding="utf-8")
        program.chmod(0o755)
    (folder / "mods").mkdir()
    (folder / "mods" / "mod-list.json").write_text('{"mods": [{"name": "base", "enabled": true}]}', encoding="utf-8")
    (folder / "factorio-current.log").write_text(
        "   0.001 2026-01-01 12:00:00; Factorio 2.1.0 (build 1, test)\n"
        f'   0.002 Program arguments: "{program}" \n   0.002 Read data path: {folder.as_posix()}\n', encoding="utf-8")
    return program


def make_save(path, text, when):
    with zipfile.ZipFile(path, "w") as save:
        save.writestr("report.json" if text else "empty.txt", text)
    os.utime(path, (when, when))


def main():
    # Work in a copy, so your own maps/ folder is never touched.
    with tempfile.TemporaryDirectory() as temp:
        copy = pathlib.Path(temp) / "copy"
        shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns(".git", "maps", "out", "__pycache__"))
        game = pathlib.Path(temp) / "game"
        (game / "script-output").mkdir(parents=True)
        (game / "saves").mkdir()

        def run(script, *args, expect, fails=False):
            done = subprocess.run([sys.executable, "-I", str(copy / script), *args], cwd=copy, capture_output=True, encoding="utf-8",
                                  env={**os.environ, "FACTORIO_FOLDER": str(game)})
            text = done.stdout + done.stderr
            wanted = [expect] if isinstance(expect, str) else expect
            # Columns are padded with spaces, so compare with single spaces.
            missing = [w for w in wanted if w not in " ".join(text.split())]
            if missing or fails != bool(done.returncode):
                sys.exit(f"FAILED: {script} {' '.join(args)}\nexit code {done.returncode}, missing {missing}\n{text}")

        before = {p.name: p.read_text(encoding="utf-8") for p in (copy / "example").glob("*.json")}
        run("example/make-example.py", expect="report-2.json")
        after = {p.name: p.read_text(encoding="utf-8") for p in (copy / "example").glob("*.json")}
        if before != after:
            sys.exit("FAILED: the example reports don't match example/make-example.py. Run it again")

        # The sample simulation, which needs no map and no game.
        run("scripts/simulate.py", "--read", "example/simulation.json", "--page", "simulation.html", expect=[
            "Test ship is destroyed", "No iron plate left in storage on nauvis", "iron ore on nauvis: 60 -> 90", "wrote"])
        if "Test ship is destroyed" not in (copy / "simulation.html").read_text(encoding="utf-8"):
            sys.exit("FAILED: the page of the sample simulation doesn't tell its story")
        run("scripts/simulate.py", "--read", "example/report-1.json", expect="isn't a file made with --out", fails=True)
        run("scripts/simulate.py", "--minutes", "0", expect="--minutes needs a whole number from 1 to 1440", fails=True)
        run("scripts/simulate.py", expect="no map is tracked yet", fails=True)

        run("scripts/compare.py", expect="no map is tracked yet", fails=True)
        run("scripts/report.py", expect="no map is tracked yet", fails=True)
        run("scripts/new-map.py", "example", expect="created maps/example")
        run("import-report.py", "example/report-1.json", expect="no tracked map has seed", fails=True)
        run("import-report.py", "example/report-1.json", "--map", "example", expect="imported snapshot 1")
        run("scripts/compare.py", expect="only one snapshot", fails=True)

        # The second report comes from where the game would write it.
        shutil.copy(copy / "example" / "report-2.json", game / "script-output" / "factory-report.json")
        run("import-report.py", expect="imported snapshot 2")
        run("import-report.py", expect="already imported")
        run("scripts/compare.py", expect=[
            "chemical-science-pack prod 9.0 -> 15.0",
            "n=4 item_ingredient_shortage=2 working=2 -> n=4 working=4",
            "engine-unit assembling-machine-2 | n=2 working=2 -> n=4 working=4",
            "=== real use in the 120 minutes", "chemical-science-pack assembling-machine-2 n=4 100%",
            "petroleum-gas 82% of 50000 -> 46% of 50000", "2 network 1: 11.0 of 12.6, 100% met, peak 11.4",
            "chemical-science-pack made 15.0 used 15.0", "petroleum-gas made 562.5", "iron-gear-wheel 180 (",
            "iron-gear-wheel +3000 to 3600: iron-plate 50 0 of 1 machines have a condition, room in the chests of the others for 1200",
            # Two of the engine machines are new, so what they made and used isn't counted.
            "steel-plate 9 engine-unit 9 (100%)", "because the machines changed: engine-unit (2 assembling-machine-2) ===",
            "416,96: 30", "2 no modules in 20 slots, 20 units", "assembling-machine-2 built 2", "small-biter killed 35", "rockets launched 0 -> 0",
        ])
        run("scripts/compare.py", "1", "2", "--map", "example", "--surface", "vulcanus", expect="on vulcanus")
        run("scripts/show.py", expect=[
            "example snapshot 2", '"chemical-science-pack": 15.0', "low-density-structure level 1: 520 units left, 1.0 h, set by chemical-science-pack",
            "chemical-science-pack 1h: 8.8 8.4 8 ", "petroleum-gas 23000 of 50000 in 2 tank(s)", "copper-ore 2500000 at -240,180, 349 tiles",
            "crude-oil 500% at 500,400", "if steam < 2000 then signal-A = 1 (low steam)", "electric-mining-drill 13000", "77 of 80 slots empty",
            "advanced-oil-processing level 1: 75 units, 4 min", "low-density-structure level 1: 520 units, 26 min", "steam-power: not with packs, but by craft item",
            "petroleum-gas: 2 joined at 180,60 to 183,60, 46% full", "iron-gear-wheel 1 of 1 machines, room for 1200, 3600 held (104,80: 1200)",
            "416,96: 230 by 6 turret(s)", "wears modular-armor with {'solar-panel-equipment': 8"])
        run("scripts/show.py", "1", "--map", "example", expect="example snapshot 1")

        # Checks and the page. The decision is kept in the map's folder.
        run("scripts/checks.py", expect=["example snapshot 2, 22.0 h, compared with 1", "=== labs working: 8 of 10. What limits them: Chemical science pack",
                                         "[warning] Iron gear wheel keeps piling up", "no-limit/nauvis/iron-gear-wheel"])
        run("scripts/checks.py", "--accept", "no-limit/nauvis/iron-gear-wheel", "--why", "for the mall", expect="accepted: no-limit/nauvis/iron-gear-wheel")
        run("scripts/checks.py", "--all", expect=["=== accepted: 1 [warning] Iron gear wheel keeps piling up", "Because: for the mall"])
        run("scripts/checks.py", "--accept", "no-limit/nauvis/iron-gear", expect="Did you mean: no-limit/nauvis/iron-gear-wheel", fails=True)
        run("scripts/checks.py", "1", expect="Some checks need two reports")
        run("scripts/checks.py", "9", expect="example has snapshots 1, 2", fails=True)
        run("scripts/checks.py", "--rules", expect="no-limit A machine that fills chests without a limit")
        run("scripts/page.py", expect="report.html")
        made = (copy / "maps" / "example" / "report.html").read_text(encoding="utf-8")
        if '"why": "for the mall"' not in made or "/*DATA*/" in made:
            sys.exit("FAILED: the page doesn't hold the report")
        run("scripts/page.py", "2", "1", expect="isn't at least 5 minutes older", fails=True)

        run("scripts/compare.py", "1", expect="Usage:", fails=True)
        run("scripts/compare.py", "2", "2", expect="the same snapshot", fails=True)
        run("scripts/compare.py", "2", "1", expect="comparing snapshot 1 -> 2")
        run("scripts/show.py", "latest", expect="Usage:", fails=True)

        # A report from another map must not get into this one.
        other = copy / "example" / "other.json"
        other.write_text(before["report-1.json"].replace("1234567890", "42"), encoding="utf-8")
        run("import-report.py", "example/other.json", "--map", "example", expect="Nothing imported", fails=True)

        # Reports made from saves, in the order the game would have made them.
        report, saves, day = "scripts/report.py", game / "saves", 1700000000
        later = json.loads(before["report-2.json"])
        later["game"]["tick"] += 600
        fake_game(game)
        run(report, expect="no example.zip", fails=True)
        make_save(saves / "example.zip", before["report-1.json"], day)
        make_save(saves / "_autosave1.zip", json.dumps(later), day + 100)
        make_save(saves / "_autosave2.zip", other.read_text(encoding="utf-8"), day + 200)
        make_save(saves / "crash.zip", "", day - 100)
        (saves / "broken.zip").write_text("not a save", encoding="utf-8")
        run(report, "--list", expect=["_autosave2 autosave", "example example"])
        run(report, expect=["_autosave2.zip", "from another map, so it was skipped", "_autosave1.zip", "imported snapshot 3"])
        run(report, "--save", "example", expect="already imported")
        run(report, "--save", "_autosave2", "--map", "example", expect="Nothing imported", fails=True)
        run(report, "--save", "example", "--out", "copy.json", expect="wrote")
        if (copy / "copy.json").read_text(encoding="utf-8") != before["report-1.json"]:
            sys.exit("FAILED: --out didn't write the same report")
        run(report, "--save", "crash", expect="this save crashed the game", fails=True)
        run(report, "--save", "broken", expect="couldn't copy broken.zip", fails=True)
        run(report, "--save", "nothing", expect="no save called", fails=True)

        # A save that can't be read doesn't stop it from using the next one, unless that has nothing new.
        for i in (1, 2):
            (saves / f"_autosave{i}.zip").unlink()
        make_save(saves / "_autosave3.zip", "", day + 300)
        run(report, expect=["this save crashed the game", "Trying the next save", "isn't newer than the last report"], fails=True)
        later["game"]["tick"] += 600
        make_save(saves / "_autosave1.zip", json.dumps(later), day + 250)
        run(report, expect=["Trying the next save", "_autosave1.zip", "imported snapshot 4"])
        run(report, "--every", "0", expect="--every needs a number", fails=True)

        # Reports from the installable mod.
        watch, written = "scripts/watch.py", game / "script-output" / "factory-report"

        def from_mod(seed, ticks):
            data = json.loads(before["report-2.json"])
            data["game"].update(seed=seed, tick=ticks)
            (written / seed).mkdir(parents=True, exist_ok=True)
            (written / seed / f"{ticks}.json").write_text(json.dumps(data), encoding="utf-8")

        run(watch, "--once", expect="0 new report(s)")
        now = later["game"]["tick"]
        for ticks in (now + 10000, now + 2000, 5):  # the last is from before the map's other reports
            from_mod("1234567890", ticks)
        (written / "1234567890" / f"{now + 20000}.json").write_text('{"game": {"ti', encoding="utf-8")
        from_mod("77", 1000)
        run(watch, "--once", expect=[f"imported snapshot 5 (tick {now + 2000},", f"imported snapshot 6 (tick {now + 10000},",
                                     "isn't tracked (seed 77)", "2 new report(s)"])
        run(watch, "--once", expect="0 new report(s)")
        run("scripts/new-map.py", "second", expect="created maps/second")
        # The only untracked reports may still be from another game, so it doesn't guess.
        run(watch, "--once", "--map", "second", expect=["say which of these it is", "seed 77: 1 report(s)"], fails=True)
        run(watch, "--once", "--map", "second", "--seed", "78", expect="no reports from a new map with seed 78", fails=True)
        run(watch, "--once", "--map", "second", "--seed", "77", expect=["second: stored map seed 77", "imported snapshot 1", "1 new report(s)"])
        run(watch, "--once", "--map", "second", "--seed", "78", expect="second already has seed 77", fails=True)
        run(watch, "--once", "--seed", "77", expect="Usage:", fails=True)
        run(watch, "--map", "nothing", expect="no map called", fails=True)

        # A failed import doesn't tie a map to that report's seed. Save names can be in any script.
        run("scripts/new-map.py", "Фабрика 1", expect="created maps/фабрика-1")
        make_save(saves / "Фабрика 1.zip", before["report-1.json"], day)
        run(report, "--list", expect="Фабрика 1 фабрика-1")
        two = json.loads(before["report-1.json"])
        two["game"]["seed"] = "99"
        nauvis = two["surfaces"][0]
        (copy / "bad.json").write_text(json.dumps({**two, "surfaces": [nauvis, nauvis]}), encoding="utf-8")
        run("import-report.py", "bad.json", "--map", "фабрика-1", expect="UNIQUE constraint failed", fails=True)
        if json.loads((copy / "maps" / "фабрика-1" / "map.json").read_text(encoding="utf-8"))["seed"]:
            sys.exit("FAILED: a failed import stored the map's seed")
        for script in ("checks", "page", "show", "compare"):  # that import left an empty history behind
            run(f"scripts/{script}.py", "--map", "фабрика-1", expect="фабрика-1 has no snapshots yet", fails=True)

        # Two planets with the same network number, and one machine in two qualities.
        vulcanus, rare = json.loads(json.dumps(nauvis)), json.loads(json.dumps(nauvis["crafting"][0]))
        vulcanus.update(name="vulcanus", planet="vulcanus", mining=[])
        vulcanus["labs"]["count"] = 3
        vulcanus["logistics"][0].update(roboports=1, contents={"iron-plate": 7})
        rare.update(machine_quality="rare", count=1, status={"working": 1})
        # What only other planets have, as the game would write it.
        vulcanus.update(
            spoilage={"bioflux": {"count": 30, "avg_pct": 50, "worst_pct": 95, "over_90_pct": 10, "first_spoils_in_min": 6, "where": {"belt": 30}}},
            heating={"frozen": 2, "by_name": {"inserter": 2}, "hotspots": [], "heat_pipes": {"count": 5, "under_30": 1, "min_temp": 15, "max_temp": 500}},
            silos=[{"x": 1, "y": 2, "status": "rocket_ready", "parts": 50}], quality=[{"item": "pipe", "quality": "rare", "made": 4, "used": 0, "made_1h": 1, "used_1h": 0}],
            trains={"count": 1, "states": {"no_path": 1}, "out_of_fuel": 1, "stops": [{"name": "Mine", "stops": 2, "trains": 0, "limit": 3, "status": {"normal": 2}}],
                    "trains": [{"id": 7, "state": "no_path", "group": "", "x": 3, "y": 4, "locomotives": 1, "cargo_wagons": 2, "fluid_wagons": 0, "route": ["Mine"], "cargo": [], "fuel": []}]})
        nauvis["crafting"].append(rare)
        two["surfaces"].append(vulcanus)
        for file in ("two-1.json", "two-2.json"):
            (copy / file).write_text(json.dumps(two), encoding="utf-8")
            run("import-report.py", file, "--map", "фабрика-1", expect="imported snapshot")
            two["game"]["tick"] += 600
            rare.update(count=2, status={"working": 2})
            vulcanus["quality"][0]["made"] = 9
        run("scripts/compare.py", "--map", "фабрика-1", expect=[
            "iron-plate electric-furnace (rare) | n=1 working=1 -> n=2 working=2", "1 (10, ", "iron-plate 1200 -> 1200"])
        run("scripts/compare.py", "--map", "фабрика-1", "--surface", "vulcanus", expect=[
            "1 (3, ", "=== mining after === entities changed", "1 [(1, 1, 40,", "iron-plate 7 -> 7", "pipe (rare): 5"])
        run("scripts/show.py", "--map", "фабрика-1", "--surface", "vulcanus", expect=[
            "train 7 at 3,4: no_path, route ['Mine']", "locomotives out of fuel: 1", "bioflux 30 items, 50% spoiled", "frozen 2 {'inserter': 2}",
            "pipe (rare): made 9", "'status': 'rocket_ready'"])

        # A history from before the script read all this: the importer adds what's missing, and the old snapshot still shows.
        old = json.loads(before["report-1.json"])
        for part, names in ((old, ("launches", "players")), (old["research"], ("queue_cost",)), (old["surfaces"][0], (
                "totals", "outputs", "tank_groups", "tanks", "history", "built", "combat", "pollution_sources", "patches", "belts", "combinators"))):
            for name in names:
                del part[name]
        for group in old["surfaces"][0]["crafting"]:
            del group["finished"], group["places"]
        del old["research"]["tech"]["available"], old["surfaces"][0]["defense"]["turret_areas"], old["surfaces"][0]["logistics"][0]["contents"]["iron-gear-wheel"]
        for name in ("modules", "module_slots", "avg_productivity", "units_per_min_max", "packs_per_min_max"):
            del old["surfaces"][0]["labs"][name]
        old["game"]["seed"] = "55"
        (copy / "old.json").write_text(json.dumps(old), encoding="utf-8")
        run("scripts/new-map.py", "old", expect="created maps/old")
        run("import-report.py", "old.json", "--map", "old", expect="imported snapshot 1")
        db = sqlite3.connect(copy / "maps" / "old" / "factory-history.sqlite")
        db.execute("DROP TABLE tanks")
        # DROP COLUMN needs a newer SQLite than Python 3.9 may have, so make the table again.
        db.execute("CREATE TABLE temporary AS SELECT snapshot_id, surface, item, chests_short, short, network_stock FROM unmet_requests")
        db.execute("DROP TABLE unmet_requests")
        db.execute("ALTER TABLE temporary RENAME TO unmet_requests")
        db.commit()
        db.close()
        run("scripts/show.py", "--map", "old", expect="old snapshot 1")
        new = json.loads(before["report-2.json"])
        new["game"]["seed"] = "55"
        new["surfaces"][0]["unmet_requests"]["items"] = [{"item": "pipe", "chests_short": 1, "short": 9, "on_the_way": 4, "network_stock": 50}]
        (copy / "new.json").write_text(json.dumps(new), encoding="utf-8")
        run("import-report.py", "new.json", expect="imported snapshot 2")
        db = sqlite3.connect(copy / "maps" / "old" / "factory-history.sqlite")
        found = db.execute("SELECT short, on_the_way FROM unmet_requests").fetchall() + db.execute("SELECT fluid FROM tanks").fetchall()
        db.close()
        if found != [(9, 4), ("petroleum-gas",)]:
            sys.exit(f"FAILED: the importer didn't bring an old history up to date: {found}")
        run("scripts/compare.py", "--map", "old", expect=["chemical-science-pack prod 9.0 -> 15.0", "snapshot 1 has no more on nauvis"])

        # Upgraded machines keep their count, which must not look like new work. And the labs need half of each pack.
        first, second = (json.loads(before[f"report-{i}.json"]) for i in (1, 2))
        nauvis = second["surfaces"][0]
        next(c for c in nauvis["crafting"] if c["recipe"] == "iron-gear-wheel")["machine"] = "assembling-machine-3"
        nauvis["labs"]["packs_per_min_max"] = {pack: n / 2 for pack, n in nauvis["labs"]["packs_per_min_max"].items()}
        # As reports were before room_uncapped: one of three engine machines has a condition.
        nauvis["outputs"][0].update(machines=3)
        del nauvis["outputs"][0]["room_uncapped"], nauvis["outputs"][0]["chests"][0]["capped"]
        run("scripts/new-map.py", "upgraded", expect="created maps/upgraded")
        for i, data in enumerate((first, second)):
            data["game"]["seed"] = "66"
            (copy / f"upgraded-{i}.json").write_text(json.dumps(data), encoding="utf-8")
            run("import-report.py", f"upgraded-{i}.json", "--map", "upgraded", expect="imported snapshot")
        run("scripts/compare.py", "--map", "upgraded", expect=[
            "engine-unit (2 assembling-machine-2), iron-gear-wheel (2 assembling-machine-2), iron-gear-wheel (2 assembling-machine-3) ===",
            "iron-plate 165 electronic-circuit 90 (55%)"])
        # A save from before the first report, imported last. The newest is still the one with the most time played.
        first["game"]["tick"] -= 600
        (copy / "earlier.json").write_text(json.dumps(first), encoding="utf-8")
        run("import-report.py", "earlier.json", "--map", "upgraded", expect="imported snapshot 3")
        run("scripts/show.py", "--map", "upgraded", expect="upgraded snapshot 2")
        run("scripts/show.py", "--map", "upgraded", expect=[
            "low-density-structure level 1: 520 units left, 0.5 h", "processing-unit level 1: 300 units left, 0.3 h",
            "engine-unit 2 of 3 machines, room for 2355, but that includes the machines with a condition, 45 held by all 3"])
        db = sqlite3.connect(copy / "maps" / "upgraded" / "factory-history.sqlite")
        found = db.execute("SELECT item, room_uncapped FROM output_chests WHERE snapshot_id = 2 ORDER BY item").fetchall()
        db.close()
        if found != [("engine-unit", None), ("iron-gear-wheel", 1200)]:
            sys.exit(f"FAILED: the room in output chests was imported wrong: {found}")

        run("scripts/build-mod.py", "--install", expect=["built dist/factory-report_", "installed in"])
        if not list((game / "mods").glob("factory-report_*.zip")):
            sys.exit("FAILED: the mod wasn't installed")
    print("PASS: the example imports and compares as described, and reports arrive from saves and from the mod")


if __name__ == "__main__":
    main()
