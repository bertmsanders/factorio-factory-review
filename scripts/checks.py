"""Look for common mistakes and problems in a factory, and remember which ones are fine.

Usage:
    scripts/checks.py                          what's wrong in the latest report
    scripts/checks.py 12                       the same for snapshot 12
    scripts/checks.py --all                    also what you accepted or ignored
    scripts/checks.py --rules                  everything it looks for
    scripts/checks.py --accept ID --why "..."  this one is fine as it is. It comes back if it gets much worse
    scripts/checks.py --ignore ID --why "..."  never show this one again. A rule's name ignores all of its findings
    scripts/checks.py --undo ID                take that back

Add --map slug when several maps are tracked. --why is optional, but helps later. What you accept
or ignore is kept in maps/<slug>/checks.json, so it belongs to that map and to every later report.
"""
import datetime
import difflib
import json
import math
import os
import pathlib
import re
import sys
import threading

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import maps
from analysis import BUSY, FULL, OFF, STARVED, count, limits, load, number, part, patches, rows, several, words

LEVELS = ["problem", "warning", "tip"]
WORSE = 1.5  # an accepted finding comes back when its size is this many times what it was

# Module slots of the game's own machines. There are no more than this in a report, so a machine
# from another mod is left out.
SLOTS = {
    "assembling-machine-2": 2, "assembling-machine-3": 4, "electric-furnace": 2, "chemical-plant": 3, "oil-refinery": 3,
    "centrifuge": 2, "rocket-silo": 4, "foundry": 4, "electromagnetic-plant": 5, "cryogenic-plant": 8, "biochamber": 4, "crusher": 2,
}

LOCK = threading.RLock()  # for checks.json: page.py answers several requests at once


class Refused(Exception):
    """A decision that can't be read or saved. The text says why."""


RULES = {}  # {name: (what it looks for, function)}, in the order to show them


def rule(name, about):
    def add(function):
        RULES[name] = (about, function)
        return function
    return add


class Look:
    """What a check gets to see: a surface now (s) and in the report before (old, or None)."""

    def __init__(self, report, before, surface):
        self.report, self.s, self.data = report, surface, surface.data
        self.old = before.surfaces.get(surface.name) if before else None
        self.minutes = (report.tick - before.tick) / 3600 if self.old else 0


def found(key, title, fix, level="warning", size=None, at=()):
    """One finding. key tells it apart from others of its rule and must stay the same from report to report.

    size says how bad it is, where more is worse. It's only compared with the same finding later.
    """
    return {"key": str(key), "title": title, "fix": fix, "level": level, "size": size, "at": [list(p) for p in at]}


def names(items, most=4):
    """plastic bar, stone and 3 more"""
    items = [words(i) for i in items]
    if len(items) > most:
        items = items[:most - 1] + [f"{len(items) - most + 1} more"]
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def counted(status_rows, names_):
    """{name of building: how many have one of these statuses}, over machines, drills and everything else."""
    out = {}
    for g in status_rows:
        n = count(part(g, "status"), names_)
        if n:
            name = g.get("machine") or g.get("drill") or g.get("name")
            out[name] = out.get(name, 0) + n
    return out


def group_key(g):
    """What tells a group of machines apart: rail:assembling-machine-2, and :rare after it for rare machines."""
    quality = g.get("machine_quality") or "normal"
    return f"{g['recipe']}:{g['machine']}" + ("" if quality == "normal" else f":{quality}")


def machines_for(g):
    """rail machines, or rail machines of rare quality"""
    quality = g.get("machine_quality") or "normal"
    return f"{words(g['recipe'])} machines" + ("" if quality == "normal" else f" of {quality} quality")


def buildings(look):
    return look.s.crafting + rows(look.data, "mining") + rows(look.data, "other")


# ----------------------------------------------------------------------------
# Conditions and limits
# ----------------------------------------------------------------------------

CONDITION = re.compile(r"(\S+) (<|>|=|≤|≥|≠|<=|>=|!=) (-?[\d.]+|\S+)")


def controlled(look):
    """(machine or inserter, item, comparator, number or signal) for each single condition."""
    for e in rows(part(look.data, "circuit_controlled"), "entities"):
        m = CONDITION.fullmatch(e.get("condition") or "")
        if m:
            yield e, m[1], m[2], m[3]


def what(e):
    """What to call a machine or inserter with a condition."""
    recipe = e.get("recipe") or part(e, "pickup").get("recipe") or part(e, "drop").get("recipe")
    if e.get("type") == "inserter":
        return f"{words(e['name'])}" + (f" of the {words(recipe)} machine" if recipe else "")
    return f"{words(recipe)} machine" if recipe else words(e["name"])


def place(e):
    return f"{e['x']},{e['y']}"


@rule("no-limit", "A machine that fills chests without a limit, so it keeps taking materials that nothing needs")
def no_limit(look):
    needed = set(rows(look.s.labs, "research_needs"))
    for o in rows(look.data, "outputs"):
        item, free = o["item"], o["machines"] - o["capped"]
        # Reports made before room_uncapped was added can't tell whose room it is.
        room = o.get("room_uncapped")
        if not free or not room or item in needed:
            continue
        # What isn't used by machines goes into storage, even if you take it out again to build with.
        growth = look.s.rate(item) - look.s.rate(item, "cons")
        if look.old:
            growth = max(growth, (look.s.stock.get(item, 0) - look.old.stock.get(item, 0)) / look.minutes)
        if growth < 0.2:
            continue
        raw = {r: growth * look.s.cost(item, r) for r in ("iron-plate", "copper-plate", "stone", "plastic-bar") if r != item}
        raw = {r: n for r, n in raw.items() if n >= 5}
        takes = ", using " + names([f"{number(n)} {r}" for r, n in raw.items()]) + " a minute" if raw else ""
        most = f"{o['capped']} of the {o['machines']} machines have a limit, but the others carry on" if o["capped"] else "Nothing limits the machines that make it"
        stock = look.s.stock.get(item, 0)
        yield found(item if o["recipe"] == item else f"{item}:{o['recipe']}", f"{words(item).capitalize()} keeps piling up: {number(growth)} a minute{takes}",
                    f"{most}, and there are {number(stock)} in the robot network. Set a condition such as {item} < {nice(stock)} on each of them, or on the inserters to their chests.",
                    "warning" if sum(raw.values()) >= 50 else "tip", stock,
                    [(c["x"], c["y"]) for c in rows(o, "chests") if not c.get("capped")][:6])


def nice(n):
    """A round number below n, as an example of a limit that takes effect right away."""
    return max((x for x in (10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000) if x < n), default=10)


@rule("other-signal", "A machine whose condition is about another item than the one it makes or uses")
def other_signal(look):
    for e, item, sign, value in controlled(look):
        recipe = e.get("recipe") or part(e, "pickup").get("recipe") or part(e, "drop").get("recipe")
        if not recipe or recipe not in {g["recipe"] for g in look.s.crafting} or item.startswith("signal-"):
            continue
        known = {recipe, part(e, "pickup").get("name"), part(e, "drop").get("name")}
        for g in look.s.crafting:
            if g["recipe"] in (recipe, part(e, "drop").get("recipe")):
                known |= set(part(g, "out_per_min_max")) | set(part(g, "in_per_min_max"))
        if item not in known:
            # With the item in the key, another wrong condition on the same machine is a new finding.
            yield found(f"{place(e)}:{item}", f"The {what(e)} at {e['x']}, {e['y']} looks at {words(item)}: {item} {sign} {value}",
                        f"If that's a deliberate off switch, accept it. If not, it should probably say {recipe} {sign} {value}.", at=[(e["x"], e["y"])])


@rule("no-wire", "A circuit condition without a wire, which the game ignores")
def no_wire(look):
    for e in rows(part(look.data, "circuit_controlled"), "entities"):
        if e.get("wires") == "none" and "circuit" in (e.get("mode") or ""):
            yield found(place(e), f"The condition of the {what(e)} at {e['x']}, {e['y']} does nothing: it has no wire",
                        f"Connect a red or green wire, or use the logistic condition. It says {e['condition']}.", at=[(e["x"], e["y"])])


@rule("empty-wire", "A limit on a wire that carries no signals, so it never switches off")
def empty_wire(look):
    for e, item, sign, value in controlled(look):
        wires = e.get("wires")
        if sign == "<" and isinstance(wires, dict) and wires and not any(w.get("signal_count") for w in wires.values()) and number_above(value, 0):
            yield found(place(e), f"The {what(e)} at {e['x']}, {e['y']} never stops: nothing is on its wire",
                        f"{item} {sign} {value} is always true while the wire is empty. Check what's at the other end, for example a chest or tank that should report its contents.", at=[(e["x"], e["y"])])


def number_above(text, low):
    try:
        return float(text) > low
    except ValueError:
        return False


@rule("never-on", "A condition that can never be true, so the machine is always off")
def never_on(look):
    for e, item, sign, value in controlled(look):
        if sign == "<" and re.fullmatch(r"-?[\d.]+", value) and not number_above(value, 0) and not item.startswith("signal-"):
            yield found(place(e), f"The {what(e)} at {e['x']}, {e['y']} can never run: {item} {sign} {value}",
                        "There are never fewer than 0 of an item. If it's a deliberate off switch, accept it.", "tip", at=[(e["x"], e["y"])])


@rule("different-limits", "Machines that make the same item with different limits, where only the highest one counts")
def different_limits(look):
    limits_ = {}
    for e, item, sign, value in controlled(look):
        if e.get("recipe") == item and sign == "<" and number_above(value, 0):
            limits_.setdefault(item, []).append((float(value), e))
    for item, found_ in sorted(limits_.items()):
        values = sorted({v for v, _ in found_})
        if len(values) > 1:
            yield found(item, f"The {words(item)} machines have different limits: " + ", ".join(number(v) for v in values),
                        f"Only the highest counts, so they stop at {number(values[-1])}. Give them all the same number, unless you want some to start first.", "tip",
                        at=[(e["x"], e["y"]) for _, e in found_])


@rule("limit-blocks", "A limit that switches off every machine for an item that others are waiting for")
def limit_blocks(look):
    for item, groups in look.s.makers.items():
        total = sum(g["count"] for g in groups)
        if total and sum(count(part(g, "status"), OFF) for g in groups) == total:
            n, who = look.s.waiting_for(item)
            if n:
                yield found(item, f"Every machine for {words(item)} is switched off, but {several(n, 'machine')} could use it",
                            f"The machines for {names(who)} need it. Raise the limit, or look at how it gets there: the robot network may hold enough that can't reach them.", size=n)


# ----------------------------------------------------------------------------
# Machines
# ----------------------------------------------------------------------------

@rule("no-power", "Machines without power")
def no_power(look):
    for name, n in counted(buildings(look), {"no_power", "not_plugged_in_electric_network"}).items():
        if name != "solar-panel":  # that's what they say at night
            yield found(name, f"{several(n, name)} without power", "Check for a missing power pole, or a pole that isn't connected.", "problem", n)


@rule("no-fuel", "Machines that burn something and have run out")
def no_fuel(look):
    for name, n in counted(buildings(look), {"no_fuel"}).items():
        # Reactors are left out: with fuel control they are often between two cells.
        if "reactor" not in name:
            yield found(name, f"{several(n, name)} without fuel", "Check what feeds them. If they are a backup that is meant to be off, accept this.", size=n)


@rule("no-recipe", "Assemblers that aren't set to make anything")
def no_recipe(look):
    n = sum(count(part(g, "status"), {"no_recipe"}) for g in look.s.crafting)
    if n:
        yield found("all", f"{several(n, 'machine')} without a recipe", "Set one, or pick them up to use elsewhere.", "tip", n)


@rule("stuck", "Machines that made nothing since the last report, because something never arrives")
def stuck(look):
    if look.minutes < 10:
        return
    before = {group_key(g): g for g in look.old.crafting}
    # Machines that get nothing because the inserter in front of them has a condition.
    held = {part(e, "drop").get("recipe") for e in rows(part(look.data, "circuit_controlled"), "entities") if e.get("status") in OFF}
    for g in look.s.crafting:
        old = before.get(group_key(g))
        if not old or g["recipe"] in held or g.get("finished") is None or g["finished"] != old.get("finished") or g["count"] != old["count"]:
            continue
        if count(part(g, "status"), STARVED) == g["count"] and part(g, "missing"):
            missing = part(g, "missing")
            wanted = look.s.waiting_for(g["recipe"])[0]
            at = part(g, "sample_starved")
            yield found(group_key(g), f"{several(g['count'], 'machine')} for {words(g['recipe'])} made nothing in {look.minutes:.0f} minutes: no {names(sorted(missing, key=missing.get, reverse=True))}",
                        "Check that it's on the right belt, that the inserter can reach, and that something makes it.",
                        "warning" if wanted else "tip", at=[(at["x"], at["y"])] if at else ())


@rule("uneven-supply", "Enough of an item is made, but it doesn't reach the machines that need it")
def uneven_supply(look):
    for item in sorted({i for g in look.s.crafting for i in part(g, "missing")}):
        waiting, who = look.s.waiting_for(item)
        groups = look.s.makers.get(item, [])
        if groups:
            total, blocked = sum(g["count"] for g in groups), sum(count(part(g, "status"), FULL) for g in groups)
            makers = "machines that make it"
        else:
            total, status = look.s.drills(item)
            blocked, makers = count(status, FULL), "drills"
        users = sum(g["count"] for g in look.s.users.get(item, []))
        if waiting >= max(2, 0.1 * users) and blocked >= max(2, 0.05 * total):
            yield found(item, f"{waiting} machines wait for {words(item)}, while {blocked} of the {total} {makers} have no room to put it",
                        f"So enough is made, but it isn't spread well. Look at the belts and splitters to the machines for {names(who)}. A full belt also stops at its top speed, so a faster belt can help.", size=waiting)


@rule("uneven-work", "Machines for the same item where some do far more than others")
def uneven_work(look):
    def places(g):
        return {(p["x"], p["y"], p["count"]): p["finished"] for p in rows(g, "places")}
    if not look.old:
        return
    before = {group_key(g): places(g) for g in look.old.crafting}
    switched = [(e.get("recipe") or part(e, "pickup").get("recipe"), e["x"], e["y"]) for e in rows(part(look.data, "circuit_controlled"), "entities") if e.get("status") in OFF]
    for g in look.s.crafting:
        key, now = group_key(g), places(g)
        # Only where nothing was built or removed in between.
        if len(now) < 2 or set(now) != set(before.get(key, {})):
            continue
        done = {at: n - before[key][at] for at, n in now.items()}
        total, n = sum(done.values()), sum(at[2] for at in done)
        if total < 20 or min(done.values()) < 0:
            continue
        share = {at: d / total / (at[2] / n) for at, d in done.items()}
        least = min(share, key=share.get)
        # Where the idle ones are switched off, that's a choice and not a fault.
        if any(r == g["recipe"] and abs(x - least[0]) <= 20 and abs(y - least[1]) <= 20 for r, x, y in switched):
            continue
        if count(part(g, "status"), STARVED) and max(share.values()) > 1.2 and share[least] < 0.25:
            yield found(key, f"Some {machines_for(g)} do far less than the others: those near {least[0]}, {least[1]} made {done[least] / total:.0%}",
                        f"That is {least[2]} of the {n} machines. Compare what reaches them with what reaches the busy ones.", "tip", at=[least[:2]])


@rule("empty-slots", "Machines that can't keep up, with empty module slots")
def empty_slots(look):
    have = {m: look.s.stock.get(m, 0) for m in ("speed-module", "speed-module-2", "speed-module-3")}
    for g in look.s.crafting:
        slots = SLOTS.get(g["machine"], 0) * g["count"]
        free = slots - sum(part(g, "modules").values())
        # Only where more would help: machines or labs wait for it, or they use more than is made.
        made = [i for i in part(g, "out_per_min_max") if look.s.waiting_for(i)[0] >= 2 or part(look.s.labs, "missing").get(i)
                or i in rows(look.s.labs, "research_needs") and look.s.rate(i, "cons") > 1.02 * look.s.rate(i)]
        if not made or free < 0.25 * slots or not free:
            continue
        item = made[0]
        if look.s.rate(item) >= BUSY * look.s.most(item) and count(part(g, "status"), {"working"}) >= BUSY * g["count"]:
            stock = [f"{number(n)} {words(m)}" for m, n in have.items() if n]
            yield found(group_key(g), f"The {machines_for(g)} are at their maximum, with {free} of {slots} module slots empty",
                        "Speed modules make them faster." + (f" You have {names(stock)} in the robot network." if stock else "") + " They use more power, so check that too.", "tip", free)


@rule("speed-and-quality", "Speed modules together with quality modules, which lower the chance of quality")
def speed_and_quality(look):
    for g in look.s.crafting:
        modules = part(g, "modules")
        if any(m.startswith("quality-module") for m in modules) and any(m.startswith("speed-module") for m in modules):
            yield found(group_key(g), f"The {machines_for(g)} have both speed and quality modules",
                        "Speed modules lower the chance of better quality. Use one or the other in each machine.", "tip")


# ----------------------------------------------------------------------------
# Ore, fluids and belts
# ----------------------------------------------------------------------------

@rule("empty-drill", "Drills with nothing left to mine")
def empty_drill(look):
    drills = rows(look.data, "drills_without_ore")
    if drills:
        n = look.data.get("drills_without_ore_count") or len(drills)  # the list stops at 25
        yield found("all", f"{several(n, 'drill')} with nothing left to mine", "Pick them up and use them elsewhere.", "tip", n, [(d["x"], d["y"]) for d in drills])


@rule("ore-low", "Ore that runs out soon at the present rate")
def ore_low(look):
    for o in rows(look.data, "ore"):
        rate = look.s.rate(o["resource"], window="1h")
        if o.get("infinite") or not rate:
            continue
        drills = [d for d in rows(look.data, "mining") if d.get("resource") == o["resource"]]
        bonus = max((d.get("avg_productivity") or 0 for d in drills), default=0)
        # A big drill takes only half of what it mines out of the ground, and a better one less. Older reports don't say.
        power = sum(d["count"] * d["speed"] for d in drills if d.get("speed"))
        drain = sum(d["count"] * d["speed"] * d["drain"] for d in drills if d.get("speed")) / power if power else 1
        hours = o["amount"] * (1 + bonus) / (rate * drain) / 60
        if hours < 30:
            yield found(o["resource"], f"{words(o['resource']).capitalize()} under the drills lasts about {number(hours)} more hours",
                        f"Less than that for some drills, because the ore isn't spread evenly.{patches(look.s, o['resource'])}", "problem" if hours < 10 else "warning", 1 / max(hours, 0.01))


@rule("drills-nearly-empty", "A good share of the drills on a resource that are nearly out")
def drills_nearly_empty(look):
    for o in rows(look.data, "ore"):
        n = part(o, "buckets").get("under_25k", 0)
        if not o.get("infinite") and n >= 2 and n >= 0.1 * o["drills"]:
            yield found(o["resource"], f"{n} of the {o['drills']} drills on {words(o['resource'])} have under 25,000 left",
                        "Plan their replacement, before the belt runs thin.", "tip", n, [(p["x"], p["y"]) for p in rows(o, "lowest") if p["amount"] < 25000])


OILS = ("heavy-oil", "light-oil", "petroleum-gas")


@rule("oil-blocked", "One oil product with full tanks, which stops the refineries from making the others")
def oil_blocked(look):
    share = {t["fluid"]: t["amount"] / t["capacity"] for t in rows(look.data, "tanks") if t["fluid"] in OILS and t.get("capacity")}
    full = [f for f in OILS if share.get(f, 0) >= 0.95]
    for f in OILS:
        short = look.s.waiting_for(f)[0]
        others = [x for x in full if x != f]
        if others and (short or share.get(f, 1) <= 0.2):
            how = "Crack it into what you need" if "petroleum-gas" not in others else "Use more of it, for example for solid fuel"
            yield found(f, f"{words(f).capitalize()} is short while the tanks of {names(others)} are full",
                        f"Refineries stop when any product has no room. {how}.", size=max(short, 1))


@rule("lone-tank", "A storage tank that is nearly empty and feeds nothing")
def lone_tank(look):
    for t in rows(look.data, "tank_groups"):
        if t["tanks"] == 1 and not part(t, "feeds") and t.get("capacity") and t["amount"] < 0.05 * t["capacity"]:
            fluid = "" if t["fluid"].startswith("(") else f" of {words(t['fluid'])}"
            yield found(f"{t['x1']},{t['y1']}", f"The tank{fluid} at {t['x1']}, {t['y1']} is nearly empty and not joined to another",
                        "Connect it to its neighbors, or remove it.", "tip", at=[(t["x1"], t["y1"])])


@rule("belt-emptying", "A material whose belts are running empty")
def belt_emptying(look):
    def lanes(s):
        out = {}
        for b in rows(part(s.data, "belts"), "items"):
            a = out.setdefault(b["item"], [0, 0])
            a[0] += b["lanes"]
            a[1] += b["full_lanes"]
        return out
    if not look.old:
        return
    before = lanes(look.old)
    for item, (n, full) in lanes(look.s).items():
        old_n, old_full = before.get(item, (0, 0))
        if old_full >= 100 and old_full >= 0.3 * old_n and full < 0.6 * old_full and (item in look.s.users or look.s.rate(item, "cons")):
            made, used = look.s.rate(item), look.s.rate(item, "cons")
            yield found(item, f"The belts of {words(item)} are emptying: {number(old_full)} full lanes became {number(full)} in {look.minutes:.0f} minutes",
                        f"{number(made)} a minute is made and {number(used)} used. Once the belts are empty, the machines get only what is made.", size=old_full / max(full, 1))


# ----------------------------------------------------------------------------
# Power
# ----------------------------------------------------------------------------

@rule("power-short", "Too little power, or close to it")
def power_short(look):
    plant = part(look.data, "nuclear")
    # The report has one limit for all reactors of a planet, so with turbines on two networks it can't tell whose it is.
    nuclear = [n for n in rows(look.data, "electric") if any("turbine" in k for k in part(n, "output"))]
    for n in rows(look.data, "electric"):
        if "demand" not in n or n["demand"] < 1e5:
            continue
        most, why = n["max_production"], ""
        # The game adds up the turbines, but they can't make more than the heat exchangers give them.
        turbines = (plant.get("turbine_max_mw") or 0) * 1e6
        limit = (plant.get("limit_mw") or 0) * 1e6
        if limit and limit < turbines and nuclear == [n]:
            most, why = max(most - turbines + limit, 0), " The turbines could make more than the heat exchangers and reactors behind them can give, so more turbines won't help."
        peak = max(n.get("peak_1h") or 0, n["demand"])
        if n["satisfaction"] < 0.99:
            # Not the key of the warning below, so that accepting that one doesn't hide this.
            yield found(f"short-{n['id']}", f"Power is short: only {n['satisfaction']:.0%} of what is asked for",
                        f"{number(n['demand'] / 1e6)} MW is asked for. Everything runs slower until you add power or switch something off.{why}", "problem", 1 / max(n["satisfaction"], 0.01))
        elif peak > 0.9 * most:
            yield found(f"network-{n['id']}", f"Power is nearly used up: a peak of {number(peak / 1e6)} of {number(most / 1e6)} MW in the last hour",
                        f"Add power before you build more.{why}", size=peak / max(most, 1))


@rule("accumulators-low", "Accumulators that are nearly empty")
def accumulators_low(look):
    n = sum(o["count"] for o in rows(look.data, "other") if o.get("type") == "accumulator")
    charge = look.data.get("accumulator_charge")
    if n and charge is not None and charge < 0.2:
        yield found("all", f"The {n} accumulators are only {charge:.0%} full", "Normal at the end of a night on solar power. At any other time, power is short.", size=1 / max(charge, 0.01))


@rule("steam-low", "Nearly no steam left behind the nuclear plant")
def steam_low(look):
    plant = part(look.data, "nuclear")
    tanks = part(plant, "steam_tanks")
    if rows(plant, "reactors") and tanks.get("capacity") and tanks["steam"] < 0.15 * tanks["capacity"]:
        full = tanks["steam"] / tanks["capacity"]
        yield found("all", f"The steam tanks are only {full:.0%} full", "If that is normal for your fuel control, accept it. If not, check that the reactors get fuel cells.", size=1 / max(full, 0.01))


# ----------------------------------------------------------------------------
# Robots and storage
# ----------------------------------------------------------------------------

@rule("request-unfilled", "Requester chests that wait for something the robot network doesn't have")
def request_unfilled(look):
    for u in rows(part(look.data, "unmet_requests"), "items"):
        short = u["short"] - (u.get("on_the_way") or 0)
        if short > 0 and not u.get("network_stock"):
            waiting = look.s.waiting_for(u["item"])[0]
            yield found(u["item"], f"{number(short)} {words(u['item'])} requested, and there is none in the robot network",
                        "Put some in, make more, or remove the request" + (f". {several(waiting, 'machine')} could use it." if waiting else "."), "warning" if waiting else "tip", short)


@rule("robots-busy", "Too few robots, or too few places to charge them")
def robots_busy(look):
    # Requests the networks have the items for. Which network they belong to isn't in the report.
    late = sum(max(0, min(u["short"] - (u.get("on_the_way") or 0), u.get("network_stock") or 0)) for u in rows(part(look.data, "unmet_requests"), "items"))
    for i, n in enumerate(rows(look.data, "logistics"), 1):
        # The number is only its place in this report. Its oldest roboport tells it apart, but older reports don't have that.
        oldest = part(n, "oldest_roboport")
        key = f"{oldest['x']},{oldest['y']}" if oldest else i
        total, waiting = n.get("logistic_total") or 0, n.get("waiting_to_charge") or 0
        if waiting >= max(10, 0.05 * (total + (n.get("construction_total") or 0))):
            queue = part(n, "longest_queue")
            yield found(f"charging-{key}", f"{waiting} robots queue to charge in robot network {i}", "Add roboports where they queue.", size=waiting,
                        at=[(queue["x"], queue["y"])] if "x" in queue else ())
        elif total >= 20 and not n.get("logistic_idle"):
            yield found(f"idle-{key}", f"All {total} logistic robots of robot network {i} are busy", "Deliveries are waiting. Add robots, or move the busiest items to belts.", size=1 + late)


@rule("storage-full", "A landing pad or platform hub without room")
def storage_full(look):
    for box in rows(look.data, "storage"):
        for inv in rows(box, "inventories"):
            if inv.get("slots") and not inv.get("empty_slots") and "trash" not in inv["name"]:
                contents = part(inv, "contents")
                top = max(contents, key=contents.get) if contents else "nothing"
                yield found(box["name"], f"The {words(box['name'])} of {look.s.title} is full, mostly with {words(top)}",
                            "Nothing more can be stored there. That is fine if you have plenty of it.", "tip" if look.s.platform else "warning")


# ----------------------------------------------------------------------------
# Defense
# ----------------------------------------------------------------------------

@rule("turret", "Turrets without power, ammo or fluid")
def turret(look):
    for t in rows(part(look.data, "defense"), "turret_problems"):
        ammo, status = t.get("ammo"), t.get("status")
        # Inserters load 10 rounds into a gun turret and 5 shells into artillery, so just under that is still full.
        limit = 2 if t["name"] == "artillery-turret" else 5
        low = ammo is not None and ammo < limit
        if not low and status in ("working", "normal"):
            continue  # reports from older versions of the script list it too soon
        size = limit - ammo if low else 1 if status == "low_power" else 2
        what_ = f"has {several(ammo, 'round')} left" if low else words((status or "has a problem").replace("_", " "))
        yield found(f"{t['x']},{t['y']}", f"The {words(t['name'])} at {t['x']}, {t['y']}: {what_}", "Check its ammo, power or pipe.", "problem", size, at=[(t["x"], t["y"])])


ROBOTS = {"construction-robot", "logistic-robot"}


@rule("losses", "Buildings, mines and robots lost to enemies in the last hour")
def losses(look):
    lost = {k: v["lost_1h"] for k, v in part(look.data, "combat").items() if v.get("lost_1h")}
    built = {k: n for k, n in lost.items() if k not in ROBOTS and k != "land-mine"}
    n = sum(built.values())
    if n >= 1:
        yield found("buildings", f"{several(round(n), 'building')} lost in the last hour: {names(sorted(built, key=built.get, reverse=True))}",
                    "The map shows where turrets kill the most. Add turrets or walls there.", "warning" if n >= 10 else "tip", n)
    robots = sum(lost.get(k, 0) for k in ROBOTS)
    if robots >= 10:
        yield found("robots", f"{number(round(robots))} robots lost in the last hour", "They often die while repairing or replacing things under attack, such as mines. Move those back, or stop replacing them.", size=robots)
    mines = lost.get("land-mine", 0)
    if mines >= 20:
        yield found("mines", f"{number(round(mines))} land mines used up in the last hour", "That's how mines work, but each costs steel and explosives, and a robot trip to the front.", "tip", mines)


@rule("ghosts", "Buildings that are planned but never built")
def ghosts(look):
    waiting = part(part(look.data, "defense"), "ghosts")
    # Only what was there last time too: robots need a moment.
    if look.old:
        before = part(part(look.old.data, "defense"), "ghosts")
        waiting = {k: min(n, before[k]) for k, n in waiting.items() if k in before}
    n = sum(waiting.values())
    if n:
        yield found("all", f"{several(n, 'building')} still to be built: {names(sorted(waiting, key=waiting.get, reverse=True))}", "Robots may not reach them, or the item isn't in the network.", "warning" if n >= 20 else "tip", n)


# ----------------------------------------------------------------------------
# Research, trains and other planets
# ----------------------------------------------------------------------------

@rule("research-queue", "A research queue that is empty or nearly so")
def research_queue(look):
    if look.report.lab_surface() is not look.s:
        return
    n = len(rows(part(look.report.raw, "research"), "queue"))
    if n < 2:
        yield found("all", "Nothing is being researched" if not n else "Only one research in the queue", "Add a few, so that the labs never stop.", "problem" if not n else "tip", 2 - n)


@rule("lab-slots", "Labs with empty module slots")
def lab_slots(look):
    slots, used = look.s.labs.get("module_slots") or 0, sum(part(look.s.labs, "modules").values())
    if slots > used:
        yield found("all", f"{slots - used} of the {slots} module slots in the labs are empty", "Productivity modules in labs give more research for the same packs, and that saves everything upstream.", "tip", slots - used)


@rule("stock-falling", "Stock of something in use that is gone within 2 hours")
def stock_falling(look):
    if not look.old:
        return
    packs = look.report.needed_packs()
    # Where a condition refills the stock, falling to that number is how it's meant to work.
    refill = {}
    for _, item, sign, value in controlled(look):
        if sign == "<" and number_above(value, 0):
            refill[item] = max(refill.get(item, 0), float(value))
    for item, old in look.old.stock.items():
        now = look.s.stock.get(item, 0)
        fall = (old - now) / look.minutes
        # Things you build with go down when you build. So only packs, and what machines use faster than it's made.
        used = item in packs or (item in look.s.users and look.s.rate(item, "cons") > 1.02 * look.s.rate(item))
        if old >= 100 and fall > 0.5 and used and now / fall < 120 and now >= 0 and not now > 0.5 * refill.get(item, math.inf):
            left = now / fall
            yield found(item, f"{words(item).capitalize()} runs out in about {number(left)} minutes: {number(now)} left, {number(fall)} fewer a minute",
                        f"{number(look.s.rate(item))} a minute is made and {number(look.s.rate(item, 'cons'))} used.", "problem" if item in packs and left < 45 else "warning", 1 / max(left, 1))


@rule("pack-unused", "A science pack that is still made, while no research in the queue needs it")
def pack_unused(look):
    packs = look.report.needed_packs()
    if not packs:
        return
    for item in look.s.makers:
        if item.endswith("-science-pack") and item not in packs and look.s.rate(item, window="1h") > 0.5:
            stock = look.s.stock.get(item, 0)
            if stock >= 1000:
                yield found(item, f"{words(item).capitalize()} is still made, but no research in the queue needs it", f"{number(stock)} are in stock. Queue something that uses it, or set a limit.", "tip", stock)


@rule("train", "Trains that are stuck or out of fuel")
def train(look):
    t = part(look.data, "trains")
    if t.get("out_of_fuel"):
        yield found("fuel", f"{several(t['out_of_fuel'], 'locomotive')} out of fuel", "Put an inserter with fuel at a stop they all visit.", "problem", t["out_of_fuel"])
    lost = [x for x in rows(t, "trains") if x.get("state") in ("no_path", "path_lost", "no_schedule")]
    if lost:
        yield found("path", f"{several(len(lost), 'train')} can't get to their next stop", "Check the rails, the signals and the name of the stop.", "problem", len(lost), [(x["x"], x["y"]) for x in lost])


@rule("spoiling", "Items that are about to spoil")
def spoiling(look):
    for item, x in part(look.data, "spoilage").items():
        if x.get("over_90_pct"):
            yield found(item, f"{number(x['over_90_pct'])} of {number(x['count'])} {words(item)} are about to spoil", "Make less, or use it sooner. Take spoiled items off the belt with a filter, or they block it.", size=x["over_90_pct"])


@rule("frozen", "Buildings that stand still because they are frozen")
def frozen(look):
    n = part(look.data, "heating").get("frozen")
    if n:
        yield found("all", f"{several(n, 'building')} frozen", "Bring a heat pipe next to them, or make more heat.", "problem", n)


@rule("report-errors", "Parts of the report that failed, so checks may be missing something")
def report_errors(look):
    errors = rows(look.report.raw, "errors")
    if errors and look.s is next(iter(look.report.surfaces.values())):
        yield found("all", f"{several(len(errors), 'part')} of the report failed", f"Missing here doesn't mean zero. The first: {str(errors[0])[:160]}", size=len(errors))


# ----------------------------------------------------------------------------
# Running them, and what the user decided
# ----------------------------------------------------------------------------

def run(report, before):
    """Every finding in a report, worst first. Each gets an id such as no-limit/nauvis/rail."""
    out = []
    for name, (_, function) in RULES.items():
        for surface in report.surfaces.values():
            for f in function(Look(report, before, surface)):
                f.update(id=f"{name}/{surface.name}/{f.pop('key')}", rule=name, surface=surface.title)
                if len(f["at"]) == 1 and "{}, {}".format(*f["at"][0]) in f["title"]:
                    f["at"] = []  # it already says where
                out.append(f)
    return sorted(out, key=lambda f: LEVELS.index(f["level"]))  # in the order of the rules within a level


def decisions_file(slug):
    return maps.MAPS / slug / "checks.json"


def decisions(slug):
    """What the user accepted or ignored on this map: {"accepted": {id: {...}}, "ignored": {id or rule: {...}}}."""
    file = decisions_file(slug)
    if not file.exists():
        return {"accepted": {}, "ignored": {}}
    try:
        with LOCK:
            text = file.read_text(encoding="utf-8")
    except OSError as error:
        raise Refused(f"can't read {file} now: {error.strerror}. Try again") from None
    try:
        data = json.loads(text)
        return {kind: {current(i, x): x for i, x in (data.get(kind) or {}).items()} for kind in ("accepted", "ignored")}
    except (ValueError, AttributeError, TypeError) as error:
        # Never carry on as if there were none: the next decision would then overwrite them all.
        raise Refused(f"can't read {file}: {error}. Fix it, or delete it to start again") from None


def current(id_, entry):
    """The id a finding has now. A power shortage used to share its id with the warning that power is nearly used up."""
    rule_, _, key = id_.rpartition("/")
    if rule_.startswith("power-short/") and key.startswith("network-") and entry.get("title", "").startswith("Power is short"):
        return f"{rule_}/short-{key[len('network-'):]}"
    return id_


def save(slug, data):
    file = decisions_file(slug)
    new = file.with_suffix(".json.new")
    try:
        with LOCK:
            new.write_bytes((json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"))
            os.replace(new, file)  # all or nothing, so a crash can't leave half a file
    except OSError as error:  # Windows doesn't replace a file that another program has open
        try:
            new.unlink()
        except OSError:
            pass
        raise Refused(f"can't save {file}: {error.strerror}. Try again") from None


def sort_out(findings, data):
    """Split findings into open, accepted and ignored. Adds why they are there, and "worse" to accepted ones that came back."""
    out = {"open": [], "accepted": [], "ignored": []}
    for f in findings:
        name = next((p for p in data["ignored"] if f["id"] == p or f["id"].startswith(p + "/")), None)
        ok = data["accepted"].get(f["id"])
        if name is not None:
            out["ignored"].append({**f, "why": data["ignored"][name].get("why", ""), "by": name})
        elif ok is None:
            out["open"].append(f)
        elif f["size"] is not None and ok.get("size") is not None and f["size"] > WORSE * ok["size"]:
            out["open"].append({**f, "worse": True, "why": ok.get("why", "")})
        else:
            out["accepted"].append({**f, "why": ok.get("why", ""), "by": f["id"]})
    return out


def decide(slug, action, wanted, why, report, findings):
    """Accept, ignore or undo. Returns what to tell the user. Raises Refused if there's no such finding, or it can't be saved."""
    with LOCK:  # from reading the file to writing it back, so that two decisions at once are both kept
        return decide_alone(slug, action, wanted, why, report, findings)


def decide_alone(slug, action, wanted, why, report, findings):
    data = decisions(slug)
    if action == "undo":
        kinds = [k for k in ("accepted", "ignored") if wanted in data[k]]
        if not kinds:
            raise Refused(unknown(wanted, [*data["accepted"], *data["ignored"]], "nothing accepted or ignored is called"))
        for k in kinds:
            del data[k][wanted]
        save(slug, data)
        return f"undone: {wanted}"
    now = {f["id"]: f for f in findings}
    if wanted not in now and not (action == "ignore" and wanted in RULES):
        raise Refused(unknown(wanted, [*now, *(RULES if action == "ignore" else ())], "no finding in this report is called"))
    entry = {"why": why or "", "snapshot": report.id, "date": datetime.date.today().isoformat()}
    if wanted in now:
        entry["title"] = now[wanted]["title"]  # so the file can be read by itself
    if action == "accept":
        entry["size"] = now[wanted]["size"]
    kind, other = ("accepted", "ignored") if action == "accept" else ("ignored", "accepted")
    data[other].pop(wanted, None)
    data[kind][wanted] = entry
    save(slug, data)
    return f"{kind}: {wanted}"


def unknown(wanted, known, text):
    close = difflib.get_close_matches(wanted, known, 3, 0.5)
    return f"{text} {wanted!r}." + (" Did you mean: " + ", ".join(close) if close else "")


def show(title, findings):
    print(f"=== {title}: {len(findings)}")
    for f in findings:
        print(f"[{f['level']}] {f['title']}" + (f" ({f['surface']})" if f["surface"] != "Nauvis" else ""))
        if f.get("worse"):
            print("    You accepted this, but it is much worse now." + (f" You said: {f['why']}" if f["why"] else ""))
        elif f.get("why"):
            print(f"    Because: {f['why']}")
        print(f"    {f['fix']}" + (" At " + "  ".join(f"{x},{y}" for x, y in f["at"][:6]) if f["at"] else ""))
        print(f"    {f['id']}")


def main():
    args = sys.argv[1:]
    if args == ["--rules"]:
        for name, (about, _) in RULES.items():
            print(f"{name:20s} {about}")
        return
    slug, why = maps.take_option(args, "--map"), maps.take_option(args, "--why")
    wanted = [(a, maps.take_option(args, f"--{a}")) for a in ("accept", "ignore", "undo")]
    wanted = [(a, w) for a, w in wanted if w is not None]
    everything = "--all" in args
    args = [a for a in args if a != "--all"]
    if len(args) > 1 or not all(a.isdigit() for a in args) or len(wanted) > 1:
        sys.exit(__doc__)
    slug = maps.choose(slug)
    report, before = load(slug, int(args[0]) if args else None)
    findings = run(report, before)
    if wanted:
        print(decide(slug, *wanted[0], why, report, findings))
        return
    print(f"{slug} snapshot {report.id}, {report.hours:.1f} h" + (f", compared with {before.id}" if before else ". Some checks need two reports at least 5 minutes apart"))
    limit = limits(report)
    if limit:
        print(f"=== labs working: {limit['working']} of {limit['labs']}. What limits them: {limit['text']}")
        for c in limit["chains"]:
            if c["short"] >= 0.05:
                print("    " + " <- ".join(f"{s['item']} ({number(s['made'])}" + (f" of {number(s['most'])}" if s["most"] else "") + f" a minute, {s.get('working', 0)}/{s['machines']} working)" for s in c["steps"]))
                print(f"    {c['advice']}")
    out = sort_out(findings, decisions(slug))
    show("to look at", out["open"])
    if everything:
        show("accepted", out["accepted"])
        show("ignored", out["ignored"])
    elif out["accepted"] or out["ignored"]:
        print(f"=== hidden: {len(out['accepted'])} accepted, {len(out['ignored'])} ignored. See them with --all")


if __name__ == "__main__":
    try:
        main()
    except Refused as e:
        sys.exit(str(e))
