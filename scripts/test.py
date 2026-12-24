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
    aquilo, platform = surfaces["aquilo"], surfaces["platform-1"]
    unmet = {u["item"]: (u["short"], u["on_the_way"]) for u in nauvis["unmet_requests"]["items"]}
    patches = nauvis["patches"]["nearest"]
    checks = {
        "where a small group is": (sorted((p["x"], p["count"], p["working"], p["finished"]) for c in nauvis["crafting"] if c["recipe"] == "iron-gear-wheel" for p in c["places"])[0], (10, 1, 1, 900)),
        # Two inserters on one machine count once, and so does a chest that two machines share. A machine is
        # capped only if every inserter to a chest is, whatever else it feeds.
        "output chests": (sorted((o["recipe"], o["machines"], o["capped"], o["held"], o["room"], o["room_uncapped"], [(c["x"], c["room"], c["capped"]) for c in o["chests"]]) for o in nauvis["outputs"]),
                          [("iron-gear-wheel", 2, 1, 700, 4700, 4700, [(10, 4700, False)]),
                           ("plastic-bar", 2, 1, 0, 800, 300, [(20, 300, False), (24, 500, True)]),
                           ("utility-science-pack", 1, 1, 0, 700, 0, [(28, 700, True)])]),
        "rounding": (next(c["crafts_per_min_max"] for c in nauvis["crafting"] if c["recipe"] == "utility-science-pack"), 1097 / 256),
        "totals": ((nauvis["totals"]["items"]["iron-plate"], nauvis["totals"]["items"]["speed-module"], nauvis["totals"]["fluids"]["water"]),
                   ({"made": 900, "used": 800}, {"made": 4, "used": 0}, {"made": 12000, "used": 11000})),
        "research that can start": (sorted((t["name"], t.get("units"), t.get("unit_seconds"), t.get("trigger"), len(t["packs"])) for t in report["research"]["tech"]["available"]),
                                    [("calcite-processing", None, None, "mine-entity", 0), ("steel-plate-productivity", 1500, 60, None, 1)]),
        "armor": ([(p["armor"], p["equipment"]) for p in report["players"]], [("power-armor", {"battery-equipment": 2, "exoskeleton-equipment": 1})]),
        "turret kills": ([a for a in nauvis["defense"]["turret_areas"] if a["kills"]][0]["kills"], 321),
        "artillery low on shells": ([(t["x"], t["ammo"]) for t in nauvis["defense"]["turret_problems"] if t["name"] == "artillery-turret"], [(160, 1)]),
        "gun turrets low on ammo": ([t["ammo"] for t in nauvis["defense"]["turret_problems"] if t["name"] == "gun-turret"], [4]),
        "a drill that takes half the ore": ([(g["speed"], g["drain"]) for g in nauvis["mining"] if g["drill"] == "electric-mining-drill" and g["resource"] == "(none)"], [(2.5, 0.5)]),
        "drills without ore": ((nauvis["drills_without_ore_count"], len(nauvis["drills_without_ore"])), (1, 1)),
        "what tells a robot network apart": (nauvis["logistics"][0]["oldest_roboport"], {"x": 640, "y": 600}),
        "joined tanks": (next((q["tanks"], q["amount"], q["feeds"]) for q in nauvis["tank_groups"] if q["fluid"] == "water"), (2, 400, {"flamethrower-turret": 1})),
        "crafts finished": (next(c["finished"] for c in nauvis["crafting"] if c["recipe"] == "iron-gear-wheel"), 1000),
        "history": (nauvis["history"]["items"]["iron-plate"], {"1h": [900, 450, 450, 450, 450]}),
        "quality": (nauvis["quality"], [{"item": "speed-module", "quality": "rare", "made": 4, "used": 0, "made_1h": 4, "used_1h": 0}]),
        "tanks": (next(x for x in nauvis["tanks"] if x["fluid"] == "water"),
                  {"fluid": "water", "tanks": 2, "amount": 400, "capacity": 50000, "systems": 1, "system_amount": 450, "system_capacity": 50200}),
        # One lab at speed 2.5, and one at 5 that needs half of each pack. A unit takes a minute.
        "labs": ([nauvis["labs"][k] for k in ("module_slots", "modules", "units_per_min_max", "avg_productivity")], [6, {"productivity-module@normal": 2}, 7.5, 0.1]),
        "packs labs could use": (nauvis["labs"]["packs_per_min_max"]["space-science-pack"], 5),
        "research queue": ([(q["name"], q["units"], q["unit_seconds"], q["progress"]) for q in report["research"]["queue_cost"]],
                           [("mining-productivity-3", 1000, 60, 0.42), ("rocket-fuel-productivity", 500, 30, 0.25)]),
        "power": ([round(nauvis["electric"][0][k]) for k in ("max_production", "demand", "peak_1h", "average_1h")], [240000000, 120000000, 540000000, 324000000]),
        "power satisfaction": (nauvis["electric"][0]["satisfaction"], 0.75),
        "reactors": ([(r["neighbours"], round(r["heat_mw"]), round(r["heat_mw_full"])) for r in nauvis["nuclear"]["reactors"]], [(1, 40, 80), (0, 80, 80)]),
        "requests on the way": (unmet, {"low-density-structure": (36, 10), "processing-unit": (40, 40)}),
        "robots waiting": ([nauvis["logistics"][0][k] for k in ("charging", "waiting_to_charge", "longest_queue")], [9, 9, {"waiting": 7, "x": 640, "y": 600}]),
        "combat": (nauvis["combat"], {"big-biter": {"killed": 700, "killed_1h": 42000}, "stone-wall": {"lost": 5, "lost_1h": 300}}),
        "pollution": (nauvis["pollution_sources"]["boiler"]["made"], 1201),
        "built": ((nauvis["built"]["transport-belt"]["built"], nauvis["built"]["transport-belt"]["removed"]), (300, 40)),
        "combinators": (sorted(c["does"] for c in nauvis["combinators"]["list"]), [
            "(not set up)",
            "count: count_signal = signal-N", "if signal-A < 20 AND coal@rare (red) > signal-B then signal-C = its input else signal-D = 7",
            "iron-plate / 100 = signal-A", "iron-plate = 120"]),
        "launches": (report["launches"], {"rockets": 40, "items": {"solar-panel": 57}}),
        "silos": ([(s["status"], s["parts"]) for s in nauvis["silos"]], [("building_rocket", 37)]),
        "platform": ([platform["platform"][k] for k in ("completed_trips", "damaged_tiles", "items_thrown_out", "last_location")], [3, 2, 1, "nauvis"]),
        "player": ([(p["surface"], p["empty_slots"], p["inventory"]) for p in report["players"]], [("nauvis", 79, {"iron-plate": 100})]),
        # The iron is in two chunks that touch at a corner, one of them mined. The oil is in a part nobody has seen.
        "ore patches": (sorted((p["resource"], p["tiles"], p["chunks"], p["mined_chunks"]) for p in patches), [("copper-ore", 1, 1, 1), ("iron-ore", 3, 2, 1)]),
        "belts": (sorted((b["item"], b["lanes"], b["full_lanes"], b["count"]) for b in nauvis["belts"]["items"]), [("iron-gear-wheel", 1, 0, 1), ("iron-plate", 1, 1, 4)]),
        "a belt with two qualities": ([(b["item"], b["lanes"], b["full_lanes"], b["count"]) for b in aquilo["belts"]["items"]], [("bioflux", 1, 1, 2)]),
        "only cold planets have heating": ("heating" in nauvis, False),
        "frozen": ((aquilo["heating"]["frozen"], aquilo["heating"]["by_name"]), (1, {"assembling-machine-2": 1})),
        "cold heat pipes": (aquilo["heating"]["heat_pipes"], {"count": 2, "under_30": 1, "min_temp": 15, "max_temp": 500}),
        "spoilage": (aquilo["spoilage"], {"bioflux": {"count": 202, "where": {"container": 200, "belt": 2}, "avg_pct": 72.0, "worst_pct": 95, "over_90_pct": 100, "first_spoils_in_min": 6}}),
        "trains": ((aquilo["trains"]["states"], aquilo["trains"]["out_of_fuel"]), ({"wait_station": 1, "no_path": 1}, 1)),
        "a train": ([aquilo["trains"]["trains"][0][k] for k in ("locomotives", "cargo_wagons", "stop", "route", "cargo", "fuel")],
                    [2, 2, "Base", ["Base", "Mine", "(a place on the rails)"], {"iron-ore": 700}, {"coal": 20}]),
        "train stops": ([(s["name"], s["stops"], s["trains"], s.get("limit")) for s in aquilo["trains"]["stops"]], [("Base", 1, 1, None), ("Mine", 2, 0, 3)]),
        "plastic plants' missing ingredients": (plastic, {"petroleum-gas": 1, "coal": 1}),
        "steam tanks": (nauvis["nuclear"]["steam_tanks"], {"count": 1, "steam": 20000, "capacity": 25000}),
        "thruster fuel": (surfaces["platform-1"]["ship"]["thrusters"]["fluids"]["thruster-fuel"], 1700),
        # 300 and 150 crafts a minute, with 20% from research on top of the machines' own 10% and 0%.
        "productivity from research": (next((round(c["avg_productivity"], 3), round(c["out_per_min_max"]["iron-gear-wheel"], 1))
                                            for c in nauvis["crafting"] if c["recipe"] == "iron-gear-wheel"), (0.25, 570)),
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

# While Steam updates the game there's nothing to run. That has to be an error --every can carry on after.
os.environ["FACTORIO_FOLDER"] = str(OUT)
try:
    report.installation()
    sys.exit("FAILED: scripts/report.py found a game where there is none")
except report.Failed:
    pass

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

# The installable mod's timer.
done = subprocess.run([lua, str(build.ROOT / "test" / "mod-control.lua"), (build.ROOT / "mod").as_posix()], cwd=OUT, capture_output=True, text=True)
if done.returncode:
    sys.exit(f"FAILED: the mod's timer\n{done.stderr}")
print("PASS: the script, the one-liner and both mods")
