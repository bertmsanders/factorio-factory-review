"""Write the two example reports, report-1.json and report-2.json.

Usage: example/make-example.py

The factory is invented: every number below is made up for this example, to look like
what the report command writes. It has ten labs and one problem. In report 1, chemical
science waits for engine units. In report 2, two more engine machines have been added,
and chemical science itself is at its maximum.
"""
import json
import math
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
HOUR = 216000  # game ticks

SPEED = {"assembling-machine-2": 0.75, "electric-furnace": 2, "chemical-plant": 1, "oil-refinery": 1}


def made(recipe, machine, count, seconds, makes, uses, status, missing=None, at=None, product=None):
    """One crafting group. makes and uses are amounts per craft; seconds is the recipe's time."""
    crafts = count * SPEED[machine] / seconds * 60
    group = {
        "recipe": recipe, "machine": machine, "machine_quality": "normal", "count": count, "status": status,
        "speed_sum": count * SPEED[machine], "modules": {}, "recipe_quality": {"normal": count}, "missing": missing or {},
        "avg_productivity": 0, "avg_beacons": 0, "recipe_time": seconds, "crafts_per_min_max": crafts,
        "out_per_min_max": {product or recipe: crafts * makes},
        "in_per_min_max": {item: crafts * amount for item, amount in uses.items()},
    }
    if at:
        group["sample_starved"] = {"x": at[0], "y": at[1]}
    return group


def rate(prod, cons, hour_prod=None, hour_cons=None):
    return {"prod_10m": prod, "cons_10m": cons,
            "prod_1h": prod if hour_prod is None else hour_prod, "cons_1h": cons if hour_cons is None else hour_cons}


def split(needed, each, count, idle):
    """Status of a group where just enough machines run to cover what is needed."""
    working = min(count, math.ceil(needed / each))
    return {"working": working, idle: count - working} if working < count else {"working": working}


def drills(resource, drill, count, status, x, y):
    return {"drill": drill, "resource": resource, "quality": "normal", "count": count, "status": status, "modules": {},
            "avg_productivity": 0.1, "chunks": [{"x": x, "y": y, "count": count}]}


def report(hours, progress, crafting, items, labs, stock, engines_waiting, megawatts, tank):
    gas = items["chemical-science-pack"]["prod_10m"] * 37.5  # for its plastic and sulfur
    return {
        "errors": [],
        "notes": "invented example data; item/fluid rates are per minute; electric values are watts",
        "game": {"tick": hours * HOUR, "ticks_played": hours * HOUR, "force": "player", "seed": "1234567890",
                 "mods": {"base": "2.1.0", "space-age": "2.1.0", "quality": "2.1.0", "elevated-rails": "2.1.0"}},
        "research": {
            "current": "low-density-structure", "progress": progress, "queue": ["low-density-structure", "processing-unit"],
            "queue_cost": [
                {"name": "low-density-structure", "level": 1, "units": 2600, "unit_seconds": 30, "progress": progress, "packs": {item: 1 for item in labs["research_needs"]}},
                {"name": "processing-unit", "level": 1, "units": 300, "unit_seconds": 30, "progress": 0, "packs": {item: 1 for item in labs["research_needs"]}}],
            "recipe_productivity": {}, "bonuses": {"mining_drill_productivity_bonus": 0.1, "laboratory_speed_modifier": 0},
            "tech": {"researched_count": 60, "levels": {"mining-productivity": 1}, "planets_discovered": [],
                     "available": [
                         {"name": "low-density-structure", "level": 1, "units": 2600, "unit_seconds": 30, "packs": {item: 1 for item in labs["research_needs"]}},
                         {"name": "advanced-oil-processing", "level": 1, "units": 75, "unit_seconds": 30, "packs": {item: 1 for item in labs["research_needs"]}},
                         {"name": "steam-power", "level": 1, "trigger": "craft-item", "packs": {}}],
                     "key": {"logistic-system": False, "space-science-pack": False}},
        },
        "launches": {"rockets": 0, "items": {}},
        "players": [{"index": 1, "surface": "nauvis", "slots": 80, "empty_slots": 77, "inventory": {"engine-unit": 12, "pipe": 100, "steel-plate": 50},
                     "armor": "modular-armor", "equipment": {"solar-panel-equipment": 8, "personal-roboport-equipment": 1}}],
        "surfaces": [{
            "name": "nauvis", "planet": "nauvis", "pollution": 5000, "evolution": 0.3,
            "crafting": crafting,
            "mining": [
                drills("iron-ore", "electric-mining-drill", 14, split(items["iron-ore"]["prod_10m"], 33, 14, "waiting_for_space_in_destination"), 208, 16),
                drills("copper-ore", "electric-mining-drill", 8, split(items["copper-ore"]["prod_10m"], 33, 8, "waiting_for_space_in_destination"), 208, 112),
                drills("coal", "electric-mining-drill", 6, {"working": 6}, 304, 16),
                drills("crude-oil", "pumpjack", 4, {"working": 4}, 400, 208),
            ],
            "ore": [
                {"resource": "iron-ore", "tiles": 400, "amount": 1200000, "drills": 14, "infinite": False,
                 "buckets": {"under_25k": 1, "25k_100k": 5, "100k_500k": 8}, "lowest": [{"amount": 9000, "x": 200, "y": 10}]},
                {"resource": "copper-ore", "tiles": 250, "amount": 900000, "drills": 8, "infinite": False,
                 "buckets": {"25k_100k": 3, "100k_500k": 5}, "lowest": [{"amount": 60000, "x": 200, "y": 100}]},
                {"resource": "crude-oil", "tiles": 4, "amount": 660000, "drills": 4, "infinite": True, "normal_amount": 300000,
                 "avg_yield_pct": 55, "buckets": {}, "lowest": []},
            ],
            "drills_without_ore": [],
            "defense": {"damaged": {}, "ghosts": {}, "turret_problems": [], "low_ammo_turrets": 0, "damaged_hotspots": [],
                        "ghost_hotspots": [], "base_center": {"x": 100, "y": 100},
                        "turret_areas": [{"x": 416, "y": 96, "turrets": 6, "kills": 200 if engines_waiting else 230}, {"x": -32, "y": 96, "turrets": 4, "kills": 40 if engines_waiting else 45}]},
            "other": [
                {"name": "lab", "type": "lab", "quality": "normal", "count": 10, "status": labs["status"]},
                {"name": "steam-engine", "type": "generator", "quality": "normal", "count": 14, "status": {"working": 14}},
                {"name": "boiler", "type": "boiler", "quality": "normal", "count": 7, "status": {"working": 7}},
                {"name": "roboport", "type": "roboport", "quality": "normal", "count": 4, "status": {"working": 4}},
            ],
            "labs": labs,
            "electric": [{"id": 1, "input_total": megawatts * 1e6, "output_total": megawatts * 1e6,
                          "input": {"electric-furnace": 4e6, "assembling-machine-2": 3e6, "electric-mining-drill": (megawatts - 7) * 1e6},
                          "output": {"steam-engine": megawatts * 1e6},
                          "demand": megawatts * 1e6, "max_production": 14 * 0.9e6, "satisfaction": 1,
                          "peak_1h": (megawatts + 0.4) * 1e6, "average_1h": megawatts * 1e6}],
            "logistics": [{"roboports": 4, "logistic_total": 40, "logistic_idle": 35, "construction_total": 30, "construction_idle": 30,
                           "charging": 2, "waiting_to_charge": 0, "contents": stock}],
            "tanks": [{"fluid": "petroleum-gas", "tanks": 2, "amount": tank, "capacity": 50000, "systems": 1, "system_amount": tank + 900, "system_capacity": 52000}],
            "tank_groups": [{"fluid": "petroleum-gas", "tanks": 2, "amount": tank, "capacity": 50000, "x1": 180, "y1": 60, "x2": 183, "y2": 60, "feeds": {}}],
            # The gears have no condition, so they pile up until the chest is full.
            "outputs": [
                {"recipe": "engine-unit", "item": "engine-unit", "machines": 1, "capped": 1, "held": stock.get("engine-unit", 0), "room": 2400 - stock.get("engine-unit", 0),
                 "chests": [{"x": 122, "y": 80, "held": stock.get("engine-unit", 0), "room": 2400 - stock.get("engine-unit", 0)}]},
                {"recipe": "iron-gear-wheel", "item": "iron-gear-wheel", "machines": 1, "capped": 0, "held": stock["iron-gear-wheel"], "room": 4800 - stock["iron-gear-wheel"],
                 "chests": [{"x": 104, "y": 80, "held": stock["iron-gear-wheel"], "room": 4800 - stock["iron-gear-wheel"]}]}],
            "history": {"note": "items made per minute, latest first. 5h = one point per 5 hours, and so on", "items": history(hours, items)},
            "built": {"assembling-machine-2": {"built": sum(c["count"] for c in crafting if c["machine"] == "assembling-machine-2") + 3, "removed": 3},
                      "inserter": {"built": 160 if engines_waiting else 168, "removed": 12}},
            "combat": {"small-biter": {"killed": 240 if engines_waiting else 275}, "stone-wall": {"lost": 6}},
            "pollution_sources": {"electric-mining-drill": {"made": 90000, "made_1h": 13000}, "boiler": {"made": 60000, "made_1h": 9000}, "tree-proxy": {"absorbed": 40000, "absorbed_1h": 3000}},
            "patches": {"count": 3, "nearest": [
                {"resource": "iron-ore", "amount": 1200000, "tiles": 400, "chunks": 2, "mined_chunks": 2, "x": 208, "y": 16, "distance": 137},
                {"resource": "copper-ore", "amount": 2500000, "tiles": 600, "chunks": 3, "mined_chunks": 0, "x": -240, "y": 180, "distance": 349},
                {"resource": "crude-oil", "amount": 1500000, "tiles": 5, "chunks": 1, "mined_chunks": 0, "x": 500, "y": 400, "distance": 500, "yield_pct": 500}]},
            "belts": {"belts": 900, "items": [{"item": "iron-plate", "belt": "transport-belt", "lanes": 300, "full_lanes": 120, "count": 900},
                                              {"item": "engine-unit", "belt": "transport-belt", "lanes": 40, "full_lanes": 0, "count": 6 if engines_waiting else 70}]},
            "combinators": {"count": 1, "list": [{"type": "decider-combinator", "x": 90, "y": 70, "does": "if steam < 2000 then signal-A = 1", "description": "low steam"}]},
            "storage": [],
            # An inserter that stops once the robots hold enough: a cap, not a problem.
            "circuit_controlled": {"count": 1, "entities": [
                {"mode": "logistic", "condition": "engine-unit < 200", "name": "inserter", "type": "inserter",
                 "status": "waiting_for_source_items" if engines_waiting else "working", "x": 120, "y": 80,
                 "pickup": {"name": "assembling-machine-2", "recipe": "engine-unit"}, "drop": {"name": "passive-provider-chest"}}]},
            "unmet_requests": {"requester_chests": 2, "items": []},
            "reserves": {"chests": 2, "full_chests": 0, "items": [{"item": "steel-plate", "count": 1600}, {"item": "stone-wall", "count": 400}]},
            "items": items,
            "fluids": {"petroleum-gas": rate(gas, gas), "crude-oil": rate(gas / 0.45, gas / 0.45)},
        }],
        "unautomated": [{"recipe": "accumulator", "product": "accumulator", "category": "crafting"},
                        {"recipe": "solar-panel", "product": "solar-panel", "category": "crafting"}],
        "rocket": {"lift_weight": 1000000, "per_rocket": {}},
    }


def history(hours, items):
    """Growth in a straight line up to the latest hour, which is the hour's average."""
    def line(now, size):
        return [round(now * max(hours - (i + 0.5) * size, 0) / hours, 1) for i in range(min(10, math.ceil(hours / size)))]
    return {item: {"1h": line(r["prod_1h"], 1), "5h": line(r["prod_1h"], 5)} for item, r in items.items()
            if item in ("chemical-science-pack", "engine-unit", "iron-plate")}


def add_finished(reports):
    """Crafts finished so far: what the working machines make in 20 hours, and in the 2 hours after."""
    total = {}
    for data, hours in zip(reports.values(), (20, 2)):
        for group in data["surfaces"][0]["crafting"]:
            crafts = group["crafts_per_min_max"] * group["status"].get("working", 0) / group["count"] * hours * 60
            total[group["recipe"]] = group["finished"] = total.get(group["recipe"], 0) + round(crafts)


def add_places(reports):
    """Where the machines are: a row for each recipe, one machine every 4 tiles. The first ones do the work."""
    for data in reports.values():
        for row, group in enumerate(data["surfaces"][0]["crafting"]):
            working = group["status"].get("working", 0)
            group["places"] = [{"x": 100 + 4 * i, "y": 8 * row, "count": 1, "working": int(i < working),
                                "finished": group["finished"] // group["count"]} for i in range(group["count"])]


def add_totals(reports):
    """Made and used since the start. Between the reports, exactly what the second one's rates say."""
    total = {}
    for data, minutes in zip(reports.values(), (600, 120)):
        nauvis = data["surfaces"][0]
        nauvis["totals"] = {}
        for kind in ("items", "fluids"):
            for name, r in nauvis[kind].items():
                made, used = total.get(name, (0, 0))
                total[name] = made + round(r["prod_10m"] * minutes), used + round(r["cons_10m"] * minutes)
            nauvis["totals"][kind] = {name: {"made": total[name][0], "used": total[name][1]} for name in nauvis[kind]}


def factory(per_minute, iron, copper, engine_status, chemical_status, chemical_missing):
    """The same factory in both reports, apart from the engine machines and what they change."""
    am2, furnace = "assembling-machine-2", "electric-furnace"
    return [
        made("iron-plate", furnace, 12, 3.2, 1, {"iron-ore": 1}, split(iron, 37.5, 12, "full_output")),
        made("copper-plate", furnace, 6, 3.2, 1, {"copper-ore": 1}, split(copper, 37.5, 6, "full_output")),
        made("steel-plate", furnace, 4, 16, 1, {"iron-plate": 5}, split(per_minute, 7.5, 4, "full_output")),
        made("automation-science-pack", am2, 3, 5, 1, {"copper-plate": 1, "iron-gear-wheel": 1}, split(per_minute, 9, 3, "full_output")),
        made("logistic-science-pack", am2, 3, 6, 1, {"inserter": 1, "transport-belt": 1}, split(per_minute, 7.5, 3, "full_output")),
        made("iron-gear-wheel", am2, 2, 0.5, 1, {"iron-plate": 2}, {"working": 1, "full_output": 1}),
        made("copper-cable", am2, 2, 0.5, 2, {"copper-plate": 1}, split(per_minute * 15, 180, 2, "full_output")),
        made("electronic-circuit", am2, 2, 0.5, 1, {"iron-plate": 1, "copper-cable": 3}, {"working": 1, "full_output": 1}),
        made("basic-oil-processing", "oil-refinery", 2, 5, 45, {"crude-oil": 100}, split(per_minute * 37.5, 540, 2, "full_output"), product="petroleum-gas"),
        made("plastic-bar", "chemical-plant", 1, 1, 2, {"petroleum-gas": 20, "coal": 1}, {"working": 1}),
        made("sulfur", "chemical-plant", 1, 1, 2, {"petroleum-gas": 30, "water": 30}, {"full_output": 1}),
        made("advanced-circuit", am2, 4, 6, 1, {"electronic-circuit": 2, "plastic-bar": 2, "copper-cable": 4}, split(per_minute * 1.5, 7.5, 4, "full_output")),
        made("engine-unit", am2, sum(engine_status.values()), 10, 1, {"steel-plate": 1, "iron-gear-wheel": 1, "pipe": 2}, engine_status),
        made("chemical-science-pack", am2, 4, 24, 2, {"engine-unit": 2, "advanced-circuit": 3, "sulfur": 1}, chemical_status,
             chemical_missing, (150, 60) if chemical_missing else None),
    ]


def rates(per_minute, engines, iron, copper):
    """Rates per minute. Labs use one of each pack. The hour's average still shows the old speed."""
    return {
        "automation-science-pack": rate(per_minute, per_minute),
        "logistic-science-pack": rate(per_minute, per_minute),
        "chemical-science-pack": rate(per_minute, per_minute, 9, 9),
        "engine-unit": rate(engines, per_minute, 9, 9),
        "advanced-circuit": rate(per_minute * 1.5, per_minute * 1.5),
        "sulfur": rate(per_minute * 0.5, per_minute * 0.5),
        "plastic-bar": rate(per_minute * 3, per_minute * 3),
        "iron-plate": rate(iron, iron), "iron-ore": rate(iron, iron),
        "copper-plate": rate(copper, copper), "copper-ore": rate(copper, copper),
        "steel-plate": rate(engines, engines),
    }


def lab_group(working):
    needs = ["automation-science-pack", "logistic-science-pack", "chemical-science-pack"]
    waiting = 10 - working
    return {"count": 10, "status": {"working": working, "missing_science_packs": waiting},
            "missing": {"chemical-science-pack": waiting}, "research_needs": needs,
            # A lab needs 30 seconds for a unit, so ten of them can do 20 a minute.
            "modules": {}, "module_slots": 20, "avg_productivity": 0, "units_per_min_max": 20, "packs_per_min_max": {item: 20 for item in needs}}


REPORTS = {
    "report-1.json": report(
        20, 0.25, factory(9, 330, 150, {"working": 2}, {"working": 2, "item_ingredient_shortage": 2}, {"engine-unit": 2}),
        rates(9, 9, 330, 150), lab_group(5),
        {"steel-plate": 800, "advanced-circuit": 300, "iron-plate": 1200, "iron-gear-wheel": 600}, True, 9.5, 41000),
    "report-2.json": report(
        22, 0.8, factory(15, 400, 190, {"working": 4}, {"working": 4}, {}),
        rates(15, 16, 400, 190), lab_group(8),
        {"steel-plate": 760, "advanced-circuit": 260, "engine-unit": 45, "iron-plate": 1150, "iron-gear-wheel": 3600}, False, 11, 23000),
}
add_finished(REPORTS)
add_places(REPORTS)
add_totals(REPORTS)


def text(data):
    return json.dumps(data, indent=1) + "\n"


if __name__ == "__main__":
    for name, data in REPORTS.items():
        (HERE / name).write_bytes(text(data).encode("utf-8"))
        print(f"wrote example/{name}")
