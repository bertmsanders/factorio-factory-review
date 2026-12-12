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


def report(hours, progress, crafting, items, labs, stock, engines_waiting, megawatts):
    gas = items["chemical-science-pack"]["prod_10m"] * 37.5  # for its plastic and sulfur
    return {
        "errors": [],
        "notes": "invented example data; item/fluid rates are per minute; electric values are watts",
        "game": {"tick": hours * HOUR, "ticks_played": hours * HOUR, "force": "player", "seed": "1234567890",
                 "mods": {"base": "2.1.0", "space-age": "2.1.0", "quality": "2.1.0", "elevated-rails": "2.1.0"}},
        "research": {
            "current": "low-density-structure", "progress": progress, "queue": ["low-density-structure", "processing-unit"],
            "recipe_productivity": {}, "bonuses": {"mining_drill_productivity_bonus": 0.1, "laboratory_speed_modifier": 0},
            "tech": {"researched_count": 60, "levels": {"mining-productivity": 1}, "planets_discovered": [],
                     "key": {"logistic-system": False, "space-science-pack": False}},
        },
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
                        "ghost_hotspots": [], "base_center": {"x": 100, "y": 100}},
            "other": [
                {"name": "lab", "type": "lab", "quality": "normal", "count": 10, "status": labs["status"]},
                {"name": "steam-engine", "type": "generator", "quality": "normal", "count": 14, "status": {"working": 14}},
                {"name": "boiler", "type": "boiler", "quality": "normal", "count": 7, "status": {"working": 7}},
                {"name": "roboport", "type": "roboport", "quality": "normal", "count": 4, "status": {"working": 4}},
            ],
            "labs": labs,
            "electric": [{"id": 1, "input_total": megawatts * 1e6, "output_total": megawatts * 1e6,
                          "input": {"electric-furnace": 4e6, "assembling-machine-2": 3e6, "electric-mining-drill": (megawatts - 7) * 1e6},
                          "output": {"steam-engine": megawatts * 1e6}}],
            "logistics": [{"roboports": 4, "logistic_total": 40, "logistic_idle": 35, "construction_total": 30, "construction_idle": 30,
                           "contents": stock}],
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
            "missing": {"chemical-science-pack": waiting}, "research_needs": needs}


REPORTS = {
    "report-1.json": report(
        20, 0.25, factory(9, 330, 150, {"working": 2}, {"working": 2, "item_ingredient_shortage": 2}, {"engine-unit": 2}),
        rates(9, 9, 330, 150), lab_group(5),
        {"steel-plate": 800, "advanced-circuit": 300, "iron-plate": 1200}, True, 9.5),
    "report-2.json": report(
        22, 0.8, factory(15, 400, 190, {"working": 4}, {"working": 4}, {}),
        rates(15, 16, 400, 190), lab_group(8),
        {"steel-plate": 760, "advanced-circuit": 260, "engine-unit": 45, "iron-plate": 1150}, False, 11),
}


def text(data):
    return json.dumps(data, indent=1) + "\n"


if __name__ == "__main__":
    for name, data in REPORTS.items():
        (HERE / name).write_bytes(text(data).encode("utf-8"))
        print(f"wrote example/{name}")
