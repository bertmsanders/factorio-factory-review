"""Run the report script against a mock of the game in each form it has, and check the results:
as written, as the one-line command, and in steps as in the installable mod.

Usage: scripts/test.py        needs Lua 5.4 or later
"""
import importlib
import json
import os
import pathlib
import shutil
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import build
import report

build_mod = importlib.import_module("build-mod")

OUT = build.ROOT / "test" / "out"
REPORT = OUT / "out-factory-report.json"


def find_lua():
    places = [
        "lua5.4", "lua54",
        # Where winget puts it. A window opened before the install doesn't have it on its PATH.
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Lua", "bin", "lua.exe"),
        "lua",
    ]
    for place in places:
        found = shutil.which(place)
        if found:
            return found
    sys.exit("Lua not found. See \"Change the report script\" in README.md for how to install it")


def in_order(x):
    """Sort lists, because Lua gives table entries in a different order every run."""
    if isinstance(x, dict):
        return {k: in_order(v) for k, v in x.items()}
    if isinstance(x, list):
        return sorted((in_order(v) for v in x), key=lambda v: json.dumps(v, sort_keys=True))
    return x


def run(lua, script, *extra):
    REPORT.unlink(missing_ok=True)
    done = subprocess.run([lua, str(build.ROOT / "test" / "mock-harness.lua"), str(script), *map(str, extra)], cwd=OUT, capture_output=True, text=True)
    if done.returncode or not REPORT.exists():
        sys.exit(f"FAILED: {script.name}\n{done.stdout}{done.stderr}")
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    errors = sorted(report.pop("errors"))
    expected = ["no stats for platform in mock", "Unknown entity type: lightning-attractor"]
    if len(errors) != 2 or any(e not in got for e, got in zip(expected, errors)):
        sys.exit(f"FAILED: {script.name} reported unexpected errors: {errors}")

    surfaces = {s["name"]: s for s in report["surfaces"]}
    nauvis = surfaces["nauvis"]
    # Two plastic plants: one short of gas, one with plenty of gas but no coal.
    plastic = next(c["missing"] for c in nauvis["crafting"] if c["recipe"] == "plastic-bar")
    checks = {
        "plastic plants' missing ingredients": (plastic, {"petroleum-gas": 1, "coal": 1}),
        "steam tanks": (nauvis["nuclear"]["steam_tanks"], {"count": 1, "steam": 20000, "capacity": 25000}),
        "thruster fuel": (surfaces["platform-1"]["ship"]["thrusters"]["fluids"]["thruster-fuel"], 1700),
        # 5 crafts a minute, doubled by productivity: 1 x 25%, and 2 x 75% of which half isn't doubled.
        "output with chances": (next(c["out_per_min_max"] for c in nauvis["crafting"] if c["recipe"] == "uranium-processing"),
                                {"uranium-235": 2.5, "uranium-238": 11.25}),
        "unautomated recipes": (sorted((u["recipe"], u["category"]) for u in report["unautomated"]), [("crusher", "crafting"), ("thruster", "crafting")]),
        "map seed": (report["game"]["seed"], "4294967295"),
    }
    for name, (got, expected) in checks.items():
        if got != expected:
            sys.exit(f"FAILED: {script.name}, {name}: expected {expected}, got {got}")
    return in_order(report)


OUT.mkdir(parents=True, exist_ok=True)
lua = find_lua()
build.build()
expected = run(lua, build.SOURCE)
if run(lua, build.COMMAND) != expected:
    sys.exit("FAILED: the script and the one-liner give different reports")
if run(lua, build.SOURCE, build.ROOT / "mod" / "queue.lua") != expected:
    sys.exit("FAILED: the installable mod, which works in steps, gives a different report")

# The temporary mod that scripts/report.py makes: check that it reports exactly once.
# And check that all the Lua in both mods can be read.
mod = OUT / "control.lua"
mod.write_text("script = {on_nth_tick = function(_, f) f() f() end}\nlocal runs = 0\n"
               + report.CONTROL.replace("{script}", "runs = runs + 1") + "\nassert(runs == 1, 'ran ' .. runs .. ' times')\n"
               + "assert(loadfile('real-control.lua'))\n"
               + "".join(f"assert(loadfile('{p.as_posix()}'))\n" for p in sorted((build.ROOT / "mod").glob("*.lua")))
               + "assert(type(assert(loadfile('report.lua'))()) == 'function')\n", encoding="utf-8")
(OUT / "report.lua").write_text(build_mod.report_lua(), encoding="utf-8")
(OUT / "real-control.lua").write_text(report.control_lua(), encoding="utf-8")
done = subprocess.run([lua, mod.name], cwd=OUT, capture_output=True, text=True)
if done.returncode:
    sys.exit(f"FAILED: the mod\n{done.stderr}")
print("PASS: the script, the one-liner and both mods")
