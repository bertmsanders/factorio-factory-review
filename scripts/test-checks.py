"""Test checks.py, analysis.py and page.py with an invented factory. Usage: scripts/test-checks.py

Every check has to stay quiet about a healthy factory and find the fault put into a broken one.
"""
import http.client
import json
import pathlib
import socket
import sqlite3
import sys
import tempfile
import threading

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import analysis
import checks
import maps
import page

HOUR = 216000  # ticks


def fail(text):
    sys.exit(f"FAILED: {text}")


def same(what, got, expected):
    if got != expected:
        fail(f"{what}: expected {expected!r}, got {got!r}")


def group(recipe, n, made=10, uses=(), machine="assembling-machine-2", status=None, missing=None, **more):
    """Machines that make up to "made" a minute of an item with the recipe's name."""
    return {"recipe": recipe, "machine": machine, "machine_quality": "normal", "count": n, "status": status or {"working": n}, "missing": missing or {},
            "crafts_per_min_max": made, "out_per_min_max": {recipe: made}, "in_per_min_max": dict(uses), "modules": {}, "finished": 1000, **more}


def rates(made, used):
    return {"prod_10m": made, "cons_10m": used, "prod_1h": made, "cons_1h": used}


def healthy():
    """(raw report): red science from gears and copper, with all labs working."""
    return {
        "errors": {},
        "game": {"tick": 30 * HOUR, "seed": "1"},
        "research": {"queue": ["a", "b"], "queue_cost": [{"name": "a", "packs": {"automation-science-pack": 1}}]},
        "surfaces": [{
            "name": "nauvis", "planet": "nauvis",
            "crafting": [
                group("automation-science-pack", 10, 60, {"iron-gear-wheel": 60, "copper-plate": 60}),
                group("iron-gear-wheel", 4, 120, {"iron-plate": 240}),
                group("iron-plate", 10, 400, {"iron-ore": 400}, "electric-furnace"),
                group("copper-plate", 10, 400, {"copper-ore": 400}, "electric-furnace"),
            ],
            "items": {"automation-science-pack": rates(50, 50), "iron-gear-wheel": rates(60, 60), "iron-plate": rates(120, 120), "copper-plate": rates(60, 60),
                      "iron-ore": rates(120, 120), "copper-ore": rates(60, 60)},
            "fluids": {}, "other": [],
            "mining": [{"drill": "electric-mining-drill", "resource": r, "status": {"working": 10}, "avg_productivity": 0} for r in ("iron-ore", "copper-ore")],
            "ore": [{"resource": r, "amount": 5_000_000, "drills": 10, "infinite": False, "buckets": {"over_500k": 10}, "lowest": []} for r in ("iron-ore", "copper-ore")],
            "patches": {"nearest": [{"resource": "iron-ore", "amount": 900_000, "mined_chunks": 0, "x": 70, "y": 80}]},
            "labs": {"count": 10, "status": {"working": 10}, "missing": {}, "modules": {"productivity-module@normal": 20}, "module_slots": 20, "research_needs": ["automation-science-pack"]},
            "logistics": [{"logistic_total": 50, "logistic_idle": 40, "construction_total": 10, "waiting_to_charge": 0, "contents": {"automation-science-pack": 500, "speed-module": 8}}],
            "electric": [{"id": 1, "demand": 5e6, "satisfaction": 1, "peak_1h": 6e6, "max_production": 10e6, "output": {"steam-engine": 5e6}}],
            "defense": {"turret_problems": {}, "ghosts": {}}, "combat": {}, "belts": {"items": [{"item": "iron-plate", "belt": "transport-belt", "lanes": 400, "full_lanes": 300}]},
            "history": {"items": {"iron-plate": {"1h": [120] * 10, "5h": [100] * 6, "25h": [60, 10]}}},
        }],
    }


def condition(text, kind="assembling-machine", **more):
    return {"circuit_controlled": {"count": 1, "entities": [{"name": "assembling-machine-2", "type": kind, "mode": "logistic", "condition": text, "status": "working", "x": 3, "y": 4, **more}]}}


def output(**more):
    return {"recipe": "iron-gear-wheel", "item": "iron-gear-wheel", "machines": 4, "capped": 0, "held": 10, "room": 900, "room_uncapped": 900, "chests": [{"x": 1, "y": 2, "capped": False}], **more}


def find(s, recipe):
    return next(g for g in s["crafting"] if g["recipe"] == recipe)


# What to break for each check: (how, the key of the finding). "how" gets the surface now, the one before, and the report.
BROKEN = {
    "no-limit": (lambda s, old, raw: (s.update(outputs=[output(capped=3)]), s["items"].update({"iron-gear-wheel": rates(100, 60)})), "iron-gear-wheel"),
    "other-signal": (lambda s, old, raw: s.update(condition("wooden-chest < 5", recipe="iron-gear-wheel")), "3,4:wooden-chest"),
    "no-wire": (lambda s, old, raw: s.update(condition("iron-gear-wheel < 5", mode="circuit", wires="none", recipe="iron-gear-wheel")), "3,4"),
    "empty-wire": (lambda s, old, raw: s.update(condition("iron-gear-wheel < 5", mode="circuit", wires={"red": {"signal_count": 0}}, recipe="iron-gear-wheel")), "3,4"),
    "never-on": (lambda s, old, raw: s.update(condition("iron-gear-wheel < 0", recipe="iron-gear-wheel")), "3,4"),
    "different-limits": (lambda s, old, raw: (s.update(condition("iron-gear-wheel < 50", recipe="iron-gear-wheel")), s["circuit_controlled"]["entities"].append(
        {**s["circuit_controlled"]["entities"][0], "condition": "iron-gear-wheel < 200", "x": 9})), "iron-gear-wheel"),
    "limit-blocks": (lambda s, old, raw: (find(s, "iron-gear-wheel").update(status={"disabled_by_control_behavior": 4}),
                                          find(s, "automation-science-pack").update(missing={"iron-gear-wheel": 1})), "iron-gear-wheel"),
    "no-power": (lambda s, old, raw: s["other"].append({"name": "laser-turret", "type": "electric-turret", "count": 5, "status": {"no_power": 2, "working": 3}}), "laser-turret"),
    "no-fuel": (lambda s, old, raw: s["other"].append({"name": "boiler", "type": "boiler", "count": 5, "status": {"no_fuel": 5}}), "boiler"),
    "no-recipe": (lambda s, old, raw: s["crafting"].append({"recipe": "(idle)", "machine": "assembling-machine-2", "count": 2, "status": {"no_recipe": 2}}), "all"),
    "stuck": (lambda s, old, raw: [x["crafting"].append(group("rail", 2, 10, {"stone": 5}, status={"item_ingredient_shortage": 2}, missing={"stone": 2})) for x in (s, old)], "rail:assembling-machine-2"),
    "uneven-supply": (lambda s, old, raw: (find(s, "automation-science-pack").update(status={"working": 7, "item_ingredient_shortage": 3}, missing={"iron-gear-wheel": 3}),
                                           find(s, "iron-gear-wheel").update(status={"working": 2, "full_output": 2})), "iron-gear-wheel"),
    "uneven-work": (lambda s, old, raw: [find(x, "iron-gear-wheel").update(status={"working": 3, "item_ingredient_shortage": 1}, places=[
        {"x": 0, "y": 0, "count": 2, "finished": a}, {"x": 99, "y": 0, "count": 2, "finished": 100}]) for x, a in ((s, 900), (old, 100))], "iron-gear-wheel:assembling-machine-2"),
    "empty-slots": (lambda s, old, raw: (s["items"].update({"iron-gear-wheel": rates(119, 119)}), find(s, "automation-science-pack").update(missing={"iron-gear-wheel": 2})), "iron-gear-wheel:assembling-machine-2"),
    "speed-and-quality": (lambda s, old, raw: find(s, "iron-gear-wheel").update(modules={"speed-module@normal": 1, "quality-module@normal": 1}), "iron-gear-wheel:assembling-machine-2"),
    "empty-drill": (lambda s, old, raw: s.update(drills_without_ore=[{"name": "electric-mining-drill", "x": 1, "y": 1}]), "all"),
    "ore-low": (lambda s, old, raw: s["ore"][0].update(amount=50_000), "iron-ore"),
    "drills-nearly-empty": (lambda s, old, raw: s["ore"][0].update(buckets={"under_25k": 3}, lowest=[{"amount": 10, "x": 1, "y": 1}]), "iron-ore"),
    "oil-blocked": (lambda s, old, raw: s.update(tanks=[{"fluid": "heavy-oil", "amount": 25000, "capacity": 25000}, {"fluid": "petroleum-gas", "amount": 100, "capacity": 25000}]), "petroleum-gas"),
    "lone-tank": (lambda s, old, raw: s.update(tank_groups=[{"fluid": "(empty)", "tanks": 1, "amount": 0, "capacity": 25000, "x1": 5, "y1": 6, "x2": 5, "y2": 6, "feeds": {}}]), "5,6"),
    "belt-emptying": (lambda s, old, raw: s["belts"]["items"][0].update(full_lanes=50), "iron-plate"),
    "power-short": (lambda s, old, raw: s["electric"][0].update(satisfaction=0.8), "short-1"),
    "accumulators-low": (lambda s, old, raw: (s["other"].append({"name": "accumulator", "type": "accumulator", "count": 9, "status": {}}), s.update(accumulator_charge=0.05)), "all"),
    "steam-low": (lambda s, old, raw: s.update(nuclear={"reactors": [{}], "steam_tanks": {"steam": 10, "capacity": 25000}}), "all"),
    "request-unfilled": (lambda s, old, raw: s.update(unmet_requests={"items": [{"item": "rail", "short": 50, "on_the_way": 10, "network_stock": 0}]}), "rail"),
    "robots-busy": (lambda s, old, raw: s["logistics"][0].update(waiting_to_charge=20), "charging-1"),
    "storage-full": (lambda s, old, raw: s.update(storage=[{"name": "cargo-landing-pad", "inventories": [{"name": "cargo_landing_pad_main", "slots": 80, "empty_slots": 0, "contents": {"ice": 5}}]}]), "cargo-landing-pad"),
    "turret": (lambda s, old, raw: s["defense"].update(turret_problems=[{"name": "gun-turret", "status": "working", "ammo": 4, "x": 7, "y": 8}]), "7,8"),
    "losses": (lambda s, old, raw: s.update(combat={"pipe": {"lost": 5, "lost_1h": 5}}), "buildings"),
    "ghosts": (lambda s, old, raw: [x["defense"].update(ghosts={"pipe": 3}) for x in (s, old)], "all"),
    "research-queue": (lambda s, old, raw: raw["research"].update(queue=[]), "all"),
    "lab-slots": (lambda s, old, raw: s["labs"].update(modules={}), "all"),
    "stock-falling": (lambda s, old, raw: s["logistics"][0]["contents"].update({"automation-science-pack": 200}), "automation-science-pack"),
    "pack-unused": (lambda s, old, raw: (s["crafting"].append(group("military-science-pack", 2)), s["items"].update({"military-science-pack": rates(5, 0)}),
                                         [x["logistics"][0]["contents"].update({"military-science-pack": 2000}) for x in (s, old)]), "military-science-pack"),
    "train": (lambda s, old, raw: s.update(trains={"out_of_fuel": 1, "trains": []}), "fuel"),
    "spoiling": (lambda s, old, raw: s.update(spoilage={"bioflux": {"count": 50, "over_90_pct": 9}}), "bioflux"),
    "frozen": (lambda s, old, raw: s.update(heating={"frozen": 3}), "all"),
    "report-errors": (lambda s, old, raw: raw.update(errors=["nauvis/trains: oops"]), "all"),
}


def test_artillery():
    """Inserters load only 5 shells, so 5 is full. They load 10 rounds into a gun turret, so 9 is nearly full."""
    def turrets(s, old, raw):
        s["defense"].update(turret_problems=[{"name": n, "status": status, "ammo": ammo, "x": x, "y": 0} for x, (n, status, ammo) in enumerate([
            ("artillery-turret", "working", 5), ("artillery-turret", "working", 1), ("artillery-turret", "no_ammo", 0), ("gun-turret", "working", 4), ("gun-turret", "working", 9)])])
    same("artillery", [f["id"] for f in checks.run(*reports(turrets)) if f["id"].startswith("turret/")], ["turret/nauvis/1,0", "turret/nauvis/2,0", "turret/nauvis/3,0"])


def reports(how=None):
    """(now, 30 minutes before), with something broken."""
    now, old = healthy(), healthy()
    old["game"]["tick"] -= HOUR // 2
    if how:
        how(now["surfaces"][0], old["surfaces"][0], now)
    return analysis.Report(2, now), analysis.Report(1, old)


def test_rules():
    same("a healthy factory", [f["id"] for f in checks.run(*reports())], [])
    same("a healthy factory, first report", [f["id"] for f in checks.run(reports()[0], None)], [])
    same("rules without a test", set(checks.RULES) - set(BROKEN), set())
    for name, (how, key) in BROKEN.items():
        found = checks.run(*reports(how))
        wanted = f"{name}/nauvis/{key}"
        if wanted not in [f["id"] for f in found]:
            fail(f"{name} didn't find {wanted}. Found: {[f['id'] for f in found]}")
        checks.run(reports(how)[0], None)  # must not need a report before
    # Everything at once. A key that isn't unique would make one decision count for two findings.
    def all_of_them(*a):
        for how, _ in BROKEN.values():
            how(*a)
    ids = [f["id"] for f in checks.run(*reports(all_of_them))]
    same("findings with the same id", len(ids) - len(set(ids)), 0)

    # A report with nothing in it: older versions had fewer sections, and the game writes empty ones as [].
    bare = analysis.Report(1, {"surfaces": [{"name": "nauvis", "crafting": [], "labs": [], "items": [], "logistics": {}}]})
    checks.run(bare, None)
    same("limits without labs", analysis.limits(bare), None)


def test_quiet():
    """What looks wrong but isn't."""
    def quiet(what, how, name):
        found = [f["id"] for f in checks.run(*reports(how)) if f["rule"] == name]
        same(what, found, [])
    quiet("a limit on every machine", lambda s, old, raw: (s.update(outputs=[output(capped=4)]), s["items"].update({"iron-gear-wheel": rates(100, 60)})), "no-limit")
    quiet("a science pack the labs use", lambda s, old, raw: (s.update(outputs=[output(item="automation-science-pack")]), s["items"].update({"automation-science-pack": rates(60, 50)})), "no-limit")
    quiet("a condition on an ingredient", lambda s, old, raw: s.update(condition("iron-plate > 400", recipe="iron-gear-wheel")), "other-signal")
    quiet("a condition on a signal", lambda s, old, raw: s.update(condition("signal-A < 20", recipe="iron-gear-wheel")), "other-signal")
    quiet("solar panels at night", lambda s, old, raw: s["other"].append({"name": "solar-panel", "type": "solar-panel", "count": 5, "status": {"no_power": 5}}), "no-power")
    quiet("a reactor between fuel cells", lambda s, old, raw: s["other"].append({"name": "nuclear-reactor", "type": "reactor", "count": 4, "status": {"no_fuel": 4}}), "no-fuel")
    quiet("stock that a condition refills", lambda s, old, raw: (s["logistics"][0]["contents"].update({"automation-science-pack": 200}),
                                                               s.update(condition("automation-science-pack < 300", recipe="automation-science-pack"))), "stock-falling")


def test_limits():
    same("healthy", analysis.limits(reports()[0])["found"], False)

    def short(s, old, raw):
        s["labs"].update(status={"working": 4, "missing_science_packs": 6}, missing={"automation-science-pack": 6})
        find(s, "automation-science-pack").update(status={"working": 3, "item_ingredient_shortage": 7}, missing={"iron-gear-wheel": 7, "copper-plate": 1})
        s["items"].update({"automation-science-pack": rates(20, 20), "iron-gear-wheel": rates(118, 118)})
    limit = analysis.limits(reports(short)[0])
    same("the chain", [(s["item"], s["why"]) for s in limit["chains"][0]["steps"]], [("automation-science-pack", "waiting"), ("iron-gear-wheel", "maximum")])
    same("the limit", limit["text"], "Iron gear wheel, which holds up automation science pack")

    def ore(s, old, raw):
        short(s, old, raw)
        s["items"].update({"iron-gear-wheel": rates(50, 50), "iron-plate": rates(100, 100)})
        find(s, "iron-gear-wheel").update(status={"item_ingredient_shortage": 4}, missing={"iron-plate": 4})
        find(s, "iron-plate").update(status={"working": 2, "no_ingredients": 8}, missing={"iron-ore": 8})
    limit = analysis.limits(reports(ore)[0])
    same("down to the ore", limit["chains"][0]["steps"][-1]["why"], "ore")
    if "70, 80, with 900,000" not in limit["chains"][0]["advice"]:
        fail(f"the advice doesn't say where there is ore: {limit['chains'][0]['advice']}")

    def loop(s, old, raw):  # two things made from each other
        short(s, old, raw)
        s["items"].update({"iron-gear-wheel": rates(1, 1)})
        find(s, "iron-gear-wheel").update(status={"item_ingredient_shortage": 4}, missing={"automation-science-pack": 4})
    same("a loop ends", len(analysis.limits(reports(loop)[0])["chains"][0]["steps"]), 2)

    made = analysis.changes(*reversed(reports(short)), "nauvis")["made"]
    same("changes", [(c["item"], c["before"], c["after"]) for c in made], [("automation-science-pack", 50, 20), ("iron-gear-wheel", 60, 118)])

    now = reports()[0]
    points = analysis.history(now, now.surfaces["nauvis"])["iron-plate"]
    same("history is in order, without overlap", [h for h, _ in points], [2.5, 7.5, 12.5, 17.5] + [20.5 + i for i in range(10)])


def test_limit_causes():
    """What the limit says when more machines wouldn't help."""
    def worst(how):
        limit = analysis.limits(reports(how)[0])
        return limit["chains"][0]["steps"][-1]["why"], limit["chains"][0]["advice"], limit["text"]

    def short(s, status, n=10):
        s["labs"].update(status={"working": 4, "missing_science_packs": 6}, missing={"automation-science-pack": 6})
        s["items"]["automation-science-pack"] = rates(0, 0)
        find(s, "automation-science-pack").update(status={status: n, "working": 10 - n} if n < 10 else {status: n})

    for status, text in (("no_power", "10 of the 10 machines that make automation science pack have no power."), ("low_power", "have too little power"),
                         ("no_fuel", "have no fuel"), ("frozen", "have frozen parts"), ("not_plugged_in_electric_network", "have no power pole nearby")):
        why, advice, _ = worst(lambda s, old, raw: short(s, status))
        same(status, (why, text in advice, "Add machines" in advice), ("stopped", True, False))
    same("one machine without power", worst(lambda s, old, raw: short(s, "no_power", 1))[1].split(".")[0], "1 of the 10 machines that make automation science pack has no power")

    def waiting(s, item):
        short(s, "item_ingredient_shortage")
        find(s, "automation-science-pack").update(missing={item: 10})

    def drills(status):
        def how(s, old, raw):
            waiting(s, "iron-ore")
            s["mining"][0].update(status=status)
        return how
    same("drills without power", worst(drills({"no_power": 10}))[0], "stopped")
    same("drills that work", worst(drills({"working": 10}))[0], "ore")
    same("drills that are full", worst(drills({"waiting_for_space_in_destination": 9, "no_power": 1}))[0], "delivery")
    same("drills on empty ground", "nothing left to mine" in worst(drills({"no_minable_resources": 10}))[1], True)

    # Water comes from pumps, which aren't machines with a recipe.
    def water(pumps, planet="nauvis"):
        def how(s, old, raw):
            waiting(s, "water")
            s["planet"] = planet
            s["other"] += [{"name": "offshore-pump", "type": "offshore-pump", "count": pumps, "status": {"working": pumps}}] if pumps else []
        return worst(how)[:2]
    same("water with pumps", (water(3)[0], "3 of 3 are working" in water(3)[1]), ("pumped", True))
    same("water without pumps", "no offshore pump for water" in water(0)[1], True)
    same("lava pumps don't give water", water(3, "vulcanus")[0], "not made")

    # A pack that is shipped in: one lab without it is no more than one lab.
    def shipped(s, old, raw):
        short(s, "item_ingredient_shortage")
        find(s, "automation-science-pack").update(missing={"iron-gear-wheel": 10})
        s["labs"].update(missing={"automation-science-pack": 6, "space-science-pack": 1}, research_needs=["automation-science-pack", "space-science-pack"])
        s["items"].update({"space-science-pack": rates(0, 50), "automation-science-pack": rates(50, 50)})
    same("a shipped pack that one lab lacks", [c["pack"] for c in analysis.limits(reports(shipped)[0])["chains"]], ["automation-science-pack", "space-science-pack"])


def test_costs():
    """Raw materials in an item, also where foundries cast the parts."""
    def cost(item, raw, *groups):
        return round(analysis.Surface({"name": "x", "crafting": list(groups)}).cost(item, raw), 3)

    def cast(recipe, item, made, uses):
        return {**group(recipe, 1, made, uses, "foundry"), "out_per_min_max": {item: made}}
    rail = group("rail", 1, 10, {"steel-plate": 5, "stone": 10})
    steel = group("steel-plate", 1, 10, {"iron-plate": 50})
    casting = cast("casting-steel", "steel-plate", 60, {"molten-iron": 1800})
    same("steel from plates", cost("rail", "iron-plate", rail, steel), 2.5)
    same("steel from a foundry", cost("rail", "iron-plate", rail, casting), 1.5)
    same("the recipe that makes the most", cost("rail", "iron-plate", rail, steel, casting), 1.5)
    same("stone", cost("rail", "stone", rail, casting), 1)
    recycling = {**group("rail-recycling", 1, 100, {"rail": 100}, "recycler"), "out_per_min_max": {"steel-plate": 100}}
    same("recyclers don't count", cost("rail", "iron-plate", rail, steel, recycling), 2.5)
    same("a loop", cost("a", "iron-plate", group("a", 1, 1, {"b": 1}), group("b", 1, 1, {"a": 1})), 0)


def test_details():
    """Findings that are easy to get wrong."""
    def ids(how, name):
        return [f["id"].split("/", 2)[2] for f in checks.run(*reports(how)) if f["rule"] == name]

    def title(how, name):
        return next(f["title"] for f in checks.run(*reports(how)) if f["rule"] == name)

    # One nuclear limit for the planet, and turbines on one or two networks.
    def grids(*demands):
        def how(s, old, raw):
            s["nuclear"] = {"turbine_max_mw": 400, "limit_mw": 200}
            s["electric"] = [{"id": i, "demand": n * 1e6, "satisfaction": 1, "max_production": most * 1e6, "output": {"steam-turbine": n * 1e6}} for i, (n, most) in enumerate(demands, 1)]
        return how
    same("one network", ids(grids((190, 400)), "power-short"), ["network-1"])
    same("two networks", ids(grids((175, 350), (25, 50)), "power-short"), [])
    same("a limit far below the turbines", [f["size"] > 0 for f in checks.run(*reports(grids((25, 50)))) if f["rule"] == "power-short"], [True])

    # Big drills take half of what they mine from the ground: 100,000 ore at 120 a minute.
    def ore(**drill):
        return lambda s, old, raw: (s["ore"][0].update(amount=100_000), s["mining"][0].update(count=10, **drill))
    same("ore with normal drills", "about 14 more hours" in title(ore(speed=0.5, drain=1), "ore-low"), True)
    same("ore with big drills", "about 28 more hours" in title(ore(speed=2.5, drain=0.5), "ore-low"), True)
    same("ore in an older report", "about 14 more hours" in title(ore(), "ore-low"), True)

    # The same network, wherever it is in the list.
    def networks(turned):
        def how(s, old, raw):
            s["logistics"] = [{**s["logistics"][0], "waiting_to_charge": 20 if x == 5 else 0, "oldest_roboport": {"x": x, "y": 0}} for x in (5, 9)]
            if turned:
                s["logistics"].reverse()
        return how
    same("a robot network", ids(networks(False), "robots-busy"), ["charging-5,0"])
    same("in another place", ids(networks(True), "robots-busy"), ["charging-5,0"])

    # Two qualities of one machine.
    def mixed(s, old, raw):
        modules = {"speed-module@normal": 1, "quality-module@normal": 1}
        s["crafting"] += [group("rail", 2, modules=modules), group("rail", 2, modules=modules, machine_quality="rare")]
    same("two qualities", ids(mixed, "speed-and-quality"), ["rail:assembling-machine-2", "rail:assembling-machine-2:rare"])

    def uneven(s, old, raw):
        BROKEN["uneven-work"][0](s, old, raw)
        for x in (s, old):
            x["crafting"].append(group("iron-gear-wheel", 1, machine_quality="rare", places=[{"x": 5, "y": 5, "count": 1, "finished": 7}]))
    same("uneven work with another quality", ids(uneven, "uneven-work"), ["iron-gear-wheel:assembling-machine-2"])
    same("all empty drills", title(lambda s, old, raw: s.update(drills_without_ore=[{"x": i, "y": 1} for i in range(25)], drills_without_ore_count=40), "empty-drill"),
         "40 drills with nothing left to mine")


def test_accepted_comes_back():
    """What was accepted has to come back when it gets much worse."""
    slug = "back"
    (maps.MAPS / slug).mkdir(parents=True)

    def back(what, before, after):
        now, old = reports(before)
        findings = checks.run(now, old)
        same(f"{what}: findings", len(findings), 1)
        checks.decide(slug, "accept", findings[0]["id"], "", now, findings)
        same(f"{what}: accepted", len(checks.sort_out(findings, checks.decisions(slug))["accepted"]), 1)
        same(f"{what}: much worse", [f["rule"] for f in checks.sort_out(checks.run(*reports(after)), checks.decisions(slug))["open"]], [findings[0]["rule"]])

    def electric(**values):
        return lambda s, old, raw: s["electric"][0].update(values)
    back("nearly used up, then short", electric(demand=9.5e6, peak_1h=9.5e6), electric(demand=14e6, satisfaction=0.71))

    def charge(x):
        return lambda s, old, raw: (s["other"].append({"name": "accumulator", "type": "accumulator", "count": 9, "status": {}}), s.update(accumulator_charge=x))
    back("accumulators", charge(0.19), charge(0))

    def steam(x):
        return lambda s, old, raw: s.update(nuclear={"reactors": [{}], "steam_tanks": {"steam": x, "capacity": 100}})
    back("steam", steam(14), steam(1))

    def ammo(x):
        return lambda s, old, raw: s["defense"].update(turret_problems=[{"name": "gun-turret", "status": "working" if x else "no_ammo", "ammo": x, "x": 7, "y": 8}])
    back("ammo", ammo(4), ammo(0))

    def empty(n):
        return lambda s, old, raw: s.update(drills_without_ore=[{"x": i, "y": 1} for i in range(25)], drills_without_ore_count=n)
    back("empty drills", empty(25), empty(60))

    def robots(n):
        return lambda s, old, raw: (s["logistics"][0].update(logistic_idle=0), s.update(unmet_requests={"items": [{"item": "rail", "short": n, "on_the_way": 0, "network_stock": 900}]}))
    back("busy robots", robots(10), robots(100))

    # Saved when a shortage and the warning still shared an id.
    file, id_ = checks.decisions_file(slug), "power-short/nauvis/network-1"
    for title, now in (("Power is short: only 80% of what is asked for", "power-short/nauvis/short-1"), ("Power is nearly used up: a peak", id_)):
        file.write_text(json.dumps({"accepted": {id_: {"title": title, "size": 1.25}}}), encoding="utf-8")
        same("an older decision", list(checks.decisions(slug)["accepted"]), [now])


def test_save_refused():
    """A file that another program holds on to: a clear message, and nothing left behind."""
    slug, replace = "busy", checks.os.replace
    (maps.MAPS / slug).mkdir(parents=True)

    def held(*_):
        raise PermissionError(13, "Access is denied")
    checks.os.replace = held
    try:
        checks.save(slug, {"accepted": {}, "ignored": {}})
        fail("a save that didn't work was reported as done")
    except checks.Refused as e:
        same("the message", "Try again" in str(e), True)
    finally:
        checks.os.replace = replace
    same("files left behind", list((maps.MAPS / slug).iterdir()), [])

    # Many decisions while others read, as two tabs of the page do.
    now, old = reports(BROKEN["no-fuel"][0])
    findings, problems = checks.run(now, old), []

    def work(job):
        try:
            for _ in range(40):
                job()
        except Exception as e:
            problems.append(repr(e))
    threads = [threading.Thread(target=work, args=(job,)) for job in (
        lambda: checks.decide(slug, "accept", findings[0]["id"], "", now, findings), lambda: checks.decide(slug, "ignore", "ghosts", "", now, findings),
        lambda: checks.decisions(slug), lambda: checks.decisions(slug))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    same("reading and saving at once", problems, [])
    same("both decisions kept", (list(checks.decisions(slug)["accepted"]), list(checks.decisions(slug)["ignored"])), ([findings[0]["id"]], ["ghosts"]))


def test_empty_history():
    """What a first import that failed leaves behind."""
    for slug, sql in (("nothing", ""), ("no-snapshots", "CREATE TABLE snapshots (id INTEGER)")):
        (maps.MAPS / slug).mkdir(parents=True)
        (maps.MAPS / slug / "map.json").write_text("{}", encoding="utf-8")
        db = sqlite3.connect(maps.database(slug))
        db.executescript(sql + ";")
        db.close()
        maps.database(slug).touch()
        try:
            maps.choose(slug)
            fail(f"{slug} was chosen")
        except SystemExit as e:
            same(slug, "has no snapshots yet" in str(e), True)
        (maps.MAPS / slug / "map.json").unlink()


def test_decisions():
    for slug in ("one", "two"):
        (maps.MAPS / slug).mkdir(parents=True)
    now, old = reports(BROKEN["no-fuel"][0])
    found, boiler = checks.run(now, old), "no-fuel/nauvis/boiler"

    def sorted_out(slug, findings):
        return {k: [f["id"] for f in v] for k, v in checks.sort_out(findings, checks.decisions(slug)).items() if v}
    checks.decide("one", "accept", boiler, "a backup", now, found)
    same("accepted", sorted_out("one", found), {"accepted": [boiler]})
    same("another map", sorted_out("two", found), {"open": [boiler]})
    same("the reason", checks.sort_out(found, checks.decisions("one"))["accepted"][0]["why"], "a backup")

    def more(n):
        return checks.run(*reports(lambda s, old, raw: s["other"].append({"name": "boiler", "type": "boiler", "count": n, "status": {"no_fuel": n}})))
    same("a little worse", sorted_out("one", more(7)), {"accepted": [boiler]})
    same("much worse", sorted_out("one", more(8)), {"open": [boiler]})
    checks.decide("one", "accept", boiler, "", now, more(8))
    same("accepted again", sorted_out("one", more(8)), {"accepted": [boiler]})

    checks.decide("one", "ignore", boiler, "", now, found)
    same("ignored, however bad", sorted_out("one", more(500)), {"ignored": [boiler]})
    same("a decision replaces the one before", list(checks.decisions("one")["accepted"]), [])
    checks.decide("one", "undo", boiler, "", now, found)
    same("undone", sorted_out("one", found), {"open": [boiler]})
    checks.decide("one", "ignore", "no-fuel", "", now, found)
    same("a whole rule", sorted_out("one", found), {"ignored": [boiler]})

    for action, wanted in (("accept", "no-fuel/nauvis/boiled"), ("accept", "no-fuel"), ("ignore", "no-such-rule"), ("undo", boiler)):
        try:
            checks.decide("one", action, wanted, "", now, found)
            fail(f"{action} {wanted} was saved")
        except checks.Refused:
            pass
    file = checks.decisions_file("two")
    file.write_text("{ broken", encoding="utf-8")
    try:
        checks.decide("two", "accept", boiler, "", now, found)
        fail("a broken file was overwritten")
    except checks.Refused:
        same("a broken file", file.read_text(encoding="utf-8"), "{ broken")


def test_page():
    """A page from two reports, its safety, and its buttons."""
    slug, nasty = "page", "</script><script>alert(1)</script>"
    (maps.MAPS / slug).mkdir()
    (maps.MAPS / slug / "map.json").write_text(json.dumps({"name": nasty, "save": "x.zip", "seed": "1"}), encoding="utf-8")
    db = sqlite3.connect(maps.database(slug))
    db.executescript("""CREATE TABLE snapshots (id INTEGER, game_tick INTEGER, hours_played REAL, raw_json TEXT);
        CREATE TABLE labs (snapshot_id, surface, status_json); CREATE TABLE power (snapshot_id, surface, consumption_w);
        CREATE TABLE robot_network_contents (snapshot_id, surface, item, count);""")
    for r in reversed(reports(BROKEN["no-fuel"][0])):
        db.execute("INSERT INTO snapshots VALUES (?, ?, ?, ?)", (r.id, r.tick, r.hours, json.dumps(r.raw)))
        db.execute("INSERT INTO labs VALUES (?, 'nauvis', '{\"working\": 10}')", (r.id,))
        db.execute("INSERT INTO robot_network_contents VALUES (?, 'nauvis', 'automation-science-pack', ?)", (r.id, 5 - 4 * r.id))
    db.commit()
    db.close()

    facts = page.facts(slug)
    same("which reports", (facts["snapshot"], facts["before"]), (2, 1))
    stock = next(c for g in facts["charts"] for c in g["charts"] if c["title"] == "Automation science pack in stock")
    same("stock is never below 0", [v for _, v in stock["points"]], [1, 0])
    text = page.render(facts)
    same("scripts in the page", text.count("<script"), 1)
    same("ends of scripts in the page", text.count("</script"), 1)
    if "/*DATA*/" in text or nasty in text:
        fail("the data wasn't put into the page safely")

    server = page.live(slug)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]

    def ask(method="GET", body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request(method, "/", body, headers)
        r = c.getresponse()
        return r.status, r.read().decode("utf-8")
    spare = socket.create_connection(("127.0.0.1", port))  # says nothing, as browsers do, and must not block the rest
    try:
        same("only this computer can reach it", server.server_address[0], "127.0.0.1")
        status, text = ask()
        same("the live page", status, 200)
        token = json.loads(text.split("const DATA = ", 1)[1].split(";\n", 1)[0])["token"]
        body = json.dumps({"action": "accept", "id": "no-fuel/nauvis/boiler", "why": "a backup"})
        same("another website's name", ask(Host="example.com")[0], 403)
        same("no token", ask("POST", body)[0], 403)
        same("a wrong token", ask("POST", body, **{"X-Token": "x"})[0], 403)
        same("nonsense", ask("POST", "[]", **{"X-Token": token})[0], 400)
        same("an unknown finding", ask("POST", body.replace("boiler", "x"), **{"X-Token": token})[0], 409)
        same("nothing saved so far", checks.decisions_file(slug).exists(), False)
        same("accept", ask("POST", body, **{"X-Token": token})[0], 200)
        same("saved", checks.decisions(slug)["accepted"]["no-fuel/nauvis/boiler"]["why"], "a backup")
    finally:
        spare.close()
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        maps.MAPS = pathlib.Path(temp) / "maps"  # so your own maps are never touched
        for test in (test_rules, test_artillery, test_quiet, test_limits, test_limit_causes, test_costs, test_details, test_decisions,
                     test_accepted_comes_back, test_save_refused, test_empty_history, test_page):
            test()
    print(f"PASS: {len(checks.RULES)} checks, the limit, what you accept or ignore, and the page")
