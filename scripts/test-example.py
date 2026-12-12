"""Run the example from README.md in a copy of this folder, and check what the scripts say.

Usage: scripts/test-example.py        needs only Python
"""
import json
import os
import pathlib
import shutil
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
            done = subprocess.run([sys.executable, "-I", str(copy / script), *args], cwd=copy, capture_output=True, text=True,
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
        ])
        run("scripts/compare.py", "1", "2", "--map", "example", "--surface", "vulcanus", expect="on vulcanus")
        run("scripts/show.py", expect=["example snapshot 2", '"chemical-science-pack": 15.0'])
        run("scripts/show.py", "1", "--map", "example", expect="example snapshot 1")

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
        run(watch, "--once", expect=[f"imported snapshot 4 (tick {now + 2000},", f"imported snapshot 5 (tick {now + 10000},",
                                     "isn't tracked (seed 77)", "2 new report(s)"])
        run(watch, "--once", expect="0 new report(s)")
        run("scripts/new-map.py", "second", expect="created maps/second")
        run(watch, "--once", "--map", "second", expect=["second: stored map seed 77", "imported snapshot 1", "1 new report(s)"])
        run(watch, "--map", "nothing", expect="no map called", fails=True)

        run("scripts/build-mod.py", "--install", expect=["built dist/factory-report_", "installed in"])
        if not list((game / "mods").glob("factory-report_*.zip")):
            sys.exit("FAILED: the mod wasn't installed")
    print("PASS: the example imports and compares as described, and reports arrive from saves and from the mod")


if __name__ == "__main__":
    main()
