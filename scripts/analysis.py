"""What a report says, worked out by fixed rules: what limits the factory, what changed, how to read one surface.

Used by checks.py and page.py. It reads the reports themselves (raw_json), so reports from older
versions of the script work too, with less in them.
"""
import json
import math
import sqlite3

import maps

# Statuses that mean a machine is waiting for something to work with.
STARVED = {"item_ingredient_shortage", "fluid_ingredient_shortage", "no_ingredients"}
OFF = {"disabled_by_control_behavior", "disabled"}
FULL = {"full_output", "waiting_for_space_in_destination"}

# Statuses of machines that can't work however many there are, and what to do. {n} is how many of them.
STOPPED = {
    "no_power": "{n} no power. Check the poles and wires, and whether enough power is made.",
    "not_plugged_in_electric_network": "{n} no power pole nearby. Place one.",
    "low_power": "{n} too little power, so they are slow. Add power, or switch something else off.",
    "no_fuel": "{n} no fuel. Check what feeds them.",
    "frozen": "{n} frozen parts. Bring a heat pipe next to them, or make more heat.",
    "no_minable_resources": "{n} nothing left to mine. Move them to new ore.",
}

# What offshore pumps bring up. Any other planet has water.
PUMPED = {"vulcanus": "lava", "fulgora": "heavy-oil", "aquilo": "ammoniacal-solution"}

# Foundries cast from these. Each plate they stand for takes 10, as in the recipes for casting plates.
MOLTEN = {"molten-iron": "iron-plate", "molten-copper": "copper-plate"}

# From this share of its maximum on, a group of machines counts as the limit. Never 100%, because
# arms and belts cost a little time.
BUSY = 0.9

# Two reports closer together than this say nothing about change.
MIN_MINUTES = 5


def part(x, key):
    """A table in the report. The game writes an empty one as [], and older reports may not have it."""
    value = x.get(key)
    return value if isinstance(value, dict) else {}


def rows(x, key):
    """A list in the report. The game writes an empty one as {}."""
    value = x.get(key)
    return value if isinstance(value, list) else []


def words(name):
    """low-density-structure -> low density structure"""
    return str(name).replace("-", " ")


def number(x):
    """3264.4 -> 3,264 and 4.25 -> 4.2"""
    return f"{x:,.0f}" if abs(x) >= 10 or x == int(x) else f"{x:.1f}"


def several(n, name):
    """2, "gun-turret" -> 2 gun turrets"""
    name = words(name)
    if n != 1:
        name = name[:-1] + "ies" if name.endswith("y") else name + " (several)" if name[-1].isdigit() else name + "s"
    return f"{number(n)} {name}".replace(" (several)", "")


class Report:
    """One snapshot."""

    def __init__(self, sid, raw):
        self.id, self.raw = sid, raw
        self.tick = part(raw, "game").get("tick") or 0
        self.hours = self.tick / 216000
        self.surfaces = {s["name"]: Surface(s) for s in rows(raw, "surfaces")}

    def needed_packs(self):
        """Every science pack in the research queue."""
        return {p for q in rows(part(self.raw, "research"), "queue_cost") for p in part(q, "packs")}

    def lab_surface(self):
        """The planet with the most labs, or None."""
        found = max(self.surfaces.values(), key=lambda s: s.labs.get("count") or 0, default=None)
        return found if found and found.labs.get("count") else None


class Surface:
    """One planet or platform in a report."""

    def __init__(self, data):
        self.data, self.name = data, data["name"]
        self.platform = part(data, "platform")
        self.title = self.platform.get("name") or words(self.name).capitalize()
        self.labs = part(data, "labs")
        self.crafting = rows(data, "crafting")
        self.makers, self.users = {}, {}
        for g in self.crafting:
            for item in part(g, "out_per_min_max"):
                self.makers.setdefault(item, []).append(g)
            for item in part(g, "in_per_min_max"):
                self.users.setdefault(item, []).append(g)
        self.stock = {}
        for network in rows(data, "logistics"):
            for item, n in part(network, "contents").items():
                # A little below 0 is possible, while robots are on their way.
                self.stock[item] = max(0, self.stock.get(item, 0) + n)

    def rate(self, item, side="prod", window="10m"):
        """Made ("prod") or used ("cons") per minute."""
        line = part(self.data, "items").get(item) or part(self.data, "fluids").get(item) or {}
        return line.get(f"{side}_{window}") or 0

    def most(self, item):
        """The most the machines could make per minute."""
        return sum(part(g, "out_per_min_max")[item] for g in self.makers.get(item, []))

    def drills(self, resource):
        """(drills, {status: how many}) on a resource."""
        status = {}
        for d in rows(self.data, "mining"):
            if d.get("resource") == resource:
                for k, n in part(d, "status").items():
                    status[k] = status.get(k, 0) + n
        return sum(status.values()), status

    def pumps(self, fluid):
        """(offshore pumps, {status: how many}) if they are what brings up a fluid on this planet, or None."""
        planet = self.data.get("planet")
        if not planet or PUMPED.get(planet, "water") != fluid:
            return None
        status = {}
        for g in rows(self.data, "other"):
            if g.get("type") == "offshore-pump":
                for k, n in part(g, "status").items():
                    status[k] = status.get(k, 0) + n
        return sum(status.values()), status

    def waiting_for(self, item):
        """(how many machines are short of an item, what they make)."""
        short = [(part(g, "missing")[item], g["recipe"]) for g in self.crafting if part(g, "missing").get(item)]
        return sum(n for n, _ in short), [r for _, r in sorted(short, reverse=True)]

    def cost(self, item, raw, above=()):
        """How much of a raw material is in one item, through everything it's made from. Molten metal counts as the plates it could be."""
        if item == raw:
            return 1
        if MOLTEN.get(item) == raw:
            return 0.1
        if item in above:
            return 0
        # The recipe that can make the most of it here. Its name often differs from the item, such as casting-steel.
        # Recyclers are left out: what they take apart was made from something else.
        makers = [g for g in self.makers.get(item, []) if g["out_per_min_max"][item] > 0 and not g["recipe"].endswith("-recycling")]
        if not makers:
            return 0
        g = max(makers, key=lambda g: g["out_per_min_max"][item])
        return sum(n * self.cost(i, raw, above + (item,)) for i, n in part(g, "in_per_min_max").items()) / g["out_per_min_max"][item]


def count(status, names):
    """How many machines have one of these statuses."""
    return sum(n for k, n in (status or {}).items() if k in names)


def load(slug, sid=None, earlier=None):
    """(the report, the one before it) of a map. sid is a snapshot number; the latest if it's left out.

    earlier says which one to compare with. Otherwise it's the last one at least MIN_MINUTES older, or None.
    """
    db = sqlite3.connect(maps.database(slug))
    try:
        order = db.execute("SELECT id, game_tick FROM snapshots ORDER BY game_tick").fetchall()
        ids = [i for i, _ in order]
        sid = ids[-1] if sid is None else sid
        if sid not in ids or earlier not in (None, *ids):
            raise SystemExit(f"{slug} has snapshots {', '.join(map(str, sorted(ids)))}")
        tick = dict(order)[sid]
        if earlier is not None:
            if dict(order)[earlier] > tick - MIN_MINUTES * 3600:
                raise SystemExit(f"snapshot {earlier} isn't at least {MIN_MINUTES} minutes older than {sid}")
            return read(db, sid), read(db, earlier)
        before = [i for i, t in order if t <= tick - MIN_MINUTES * 3600]
        return read(db, sid), read(db, before[-1]) if before else None
    finally:
        db.close()


def read(db, sid):
    return Report(sid, json.loads(db.execute("SELECT raw_json FROM snapshots WHERE id = ?", (sid,)).fetchone()[0]))


# ----------------------------------------------------------------------------
# What limits the factory
# ----------------------------------------------------------------------------

def step(report, surface, item):
    """One link of the chain: how an item is doing, and why there isn't more of it."""
    groups = surface.makers.get(item, [])
    total, most, made = sum(g["count"] for g in groups), surface.most(item), surface.rate(item)
    s = {"item": item, "made": made, "most": most, "machines": total, "next": None}
    if not groups:
        drills, status = surface.drills(item)
        pumps = None if drills else surface.pumps(item)
        if pumps:
            s["machines"], s["working"], s["why"] = pumps[0], pumps[1].get("working", 0), "pumped"
            return s
        s["machines"], s["working"] = drills, status.get("working", 0)
        stopped = count(status, STOPPED)
        if stopped and stopped >= max(0.1 * drills, count(status, FULL)):
            stop(s, status)
        elif drills:
            s["why"] = "ore" if count(status, FULL) < 0.1 * drills else "delivery"
        else:
            s["why"] = "elsewhere" if any(item in other.makers for other in report.surfaces.values()) else "not made"
        return s
    status, missing = {}, {}
    for g in groups:
        for k, n in part(g, "status").items():
            status[k] = status.get(k, 0) + n
        for k, n in part(g, "missing").items():
            missing[k] = missing.get(k, 0) + n
    s["working"], starved = status.get("working", 0), count(status, STARVED)
    use, stopped = made / most if most else 0, count(status, STOPPED)
    # First, because more machines wouldn't work either. But a few of many don't hide what the others wait for.
    if stopped > total / 2 or (stopped and use < BUSY and stopped >= max(0.1 * total, starved)):
        stop(s, status)
    elif use >= BUSY:
        s["why"] = "maximum"
    elif starved and missing:
        s["why"], s["next"] = "waiting", max(sorted(missing), key=missing.get)
    elif count(status, OFF) > total / 2:
        s["why"] = "switched off"
    elif count(status, FULL) >= total / 2:
        s["why"] = "delivery"
    else:
        s["why"] = "maximum"
    return s


def stop(s, status):
    """Note in a link that its machines can't work, with the most common reason."""
    s["why"], s["status"] = "stopped", max(sorted(STOPPED), key=lambda k: status.get(k, 0))
    s["stopped"] = status[s["status"]]


def chain(report, surface, item):
    """From a science pack back to the machines that hold it up."""
    steps, seen = [], set()
    while item and item not in seen:
        seen.add(item)
        steps.append(step(report, surface, item))
        item = steps[-1]["next"]
    return steps


def advice(surface, s):
    """One sentence on the last link of a chain."""
    name = words(s["item"])
    if s["why"] == "stopped":
        text = f"{s['stopped']} of the {s['machines']} machines that make {name} " + STOPPED[s["status"]].format(n="has" if s["stopped"] == 1 else "have")
        return text + (patches(surface, s["item"]) if s["status"] == "no_minable_resources" else "")
    if s["why"] == "pumped":
        if not s["machines"]:
            return f"There is no offshore pump for {name}, and no machine makes it."
        return (f"{name.capitalize()} comes from offshore pumps, and {s['working']} of {s['machines']} are working. "
                "Look for a broken or missing pipe between them and the machines that wait, and add pumps if they all work.")
    if s["why"] == "maximum":
        text = f"The machines that make {name} are at their maximum"
        text += f": {number(s['made'])} of {number(s['most'])} a minute." if s["most"] else "."
        return text + " Add machines, use faster ones, or put speed modules in them."
    if s["why"] == "ore":
        return f"All the {name} that {several(s['machines'], 'drill')} can mine is used. Add drills.{patches(surface, s['item'])}"
    if s["why"] == "delivery":
        return f"Enough {name} is made, but it doesn't all arrive: the machines that make it are waiting for room. Look at the belts, splitters and inserters in between."
    if s["why"] == "switched off":
        return f"The machines that make {name} are switched off by a condition. Check its number."
    if s["why"] == "elsewhere":
        return f"{name.capitalize()} is made somewhere else and has to be shipped here."
    if s["why"] == "not made":
        return f"No machine makes {name}."
    return f"{name.capitalize()} is in a loop: what it is made from needs {name} itself."


def patches(surface, resource, worth=100000):
    """Where to put more drills: a sentence for advice, or nothing. Leaves out patches with less than is worth it."""
    found = [p for p in rows(part(surface.data, "patches"), "nearest") if p.get("resource") == resource and (p.get("amount") or 0) >= worth]
    mined, new = [p for p in found if p.get("mined_chunks")], [p for p in found if not p.get("mined_chunks")]  # nearest first
    text = ""
    if mined:
        p = max(mined, key=lambda p: p["amount"])
        text += f" The biggest patch you mine is at {p['x']}, {p['y']}, with {number(p['amount'])} left."
    if new:
        text += f" The nearest one without drills is at {new[0]['x']}, {new[0]['y']}, with {number(new[0]['amount'])}."
    return text


def limits(report):
    """What holds the research back, worst first: {"text", "labs", "working", "chains": [...]}, or None without labs."""
    surface = report.lab_surface()
    if not surface:
        return None
    labs = surface.labs
    total, working, missing = labs["count"], part(labs, "status").get("working", 0), part(labs, "missing")
    chains = []
    for pack in rows(labs, "research_needs"):
        made, used = surface.rate(pack), surface.rate(pack, "cons")
        if pack not in surface.makers and not missing.get(pack):
            continue  # shipped in, and there is enough
        # How short the labs are of it: labs without it now, and how fast its stock falls. The second can't be
        # told for a pack that is shipped in, because the report doesn't say how much arrives.
        falls = max(0, used - made) / used if used and pack in surface.makers else 0
        short = missing.get(pack, 0) / total + falls
        steps = chain(report, surface, pack)
        chains.append({"pack": pack, "short": short, "made": made, "used": used, "steps": steps, "advice": advice(surface, steps[-1])})
    chains.sort(key=lambda c: -c["short"])
    worst = chains[0] if chains and chains[0]["short"] >= 0.05 else None
    if worst:
        last = words(worst["steps"][-1]["item"])
        text = last.capitalize() if len(worst["steps"]) == 1 else f"{last.capitalize()}, which holds up {words(worst['pack'])}"
    elif not rows(labs, "research_needs"):
        text = "Nothing is being researched"
    elif working >= BUSY * total:
        text = "The labs: they get everything they need. Add labs, or speed modules in them"
    else:
        text = "Not clear from this report"
    return {"surface": surface.name, "text": text, "labs": total, "working": working, "chains": chains, "found": bool(worst)}


# ----------------------------------------------------------------------------
# What changed
# ----------------------------------------------------------------------------

def changes(before, after, surface):
    """What was made more or less of between two reports, and which machines were added or removed."""
    a, b = before.surfaces.get(surface), after.surfaces.get(surface)
    if not a or not b:
        return None
    made = []
    for item in set(part(a.data, "items")) | set(part(b.data, "items")):
        x, y = a.rate(item), b.rate(item)
        # Small numbers jump around, and so does anything made in bursts.
        if max(x, y) >= 5 and abs(y - x) >= 0.15 * max(x, y):
            made.append({"item": item, "before": x, "after": y, "size": abs(math.log((y + 1) / (x + 1)))})
    made.sort(key=lambda c: -c["size"])

    def groups(s):
        found = {}
        for g in s.crafting:
            key = (g["recipe"], g["machine"])
            found[key] = found.get(key, 0) + g["count"]
        return found
    ga, gb = groups(a), groups(b)
    moved = [{"recipe": k[0], "machine": k[1], "before": ga.get(k, 0), "after": gb.get(k, 0)}
             for k in sorted(set(ga) | set(gb)) if ga.get(k, 0) != gb.get(k, 0)]
    return {"made": made, "machines": moved, "minutes": (after.tick - before.tick) / 3600}


# ----------------------------------------------------------------------------
# Over time
# ----------------------------------------------------------------------------

def history(report, surface):
    """{item: [(hour, made per minute)]} from the game's own graphs, so it goes back to the start of the game.

    The last 10 hours have a point each. Older ones cover 5, 25 or 100 hours, with the point in the middle.
    """
    out, now = {}, report.hours
    for item, sizes in part(part(surface.data, "history"), "items").items():
        points, end = [], now
        for size in sorted(sizes, key=lambda s: int(s[:-1])):
            hours = int(size[:-1])
            for i, value in enumerate(rows(sizes, size)):
                late, early = now - i * hours, now - (i + 1) * hours
                # A finer point already covers most of this time, or it's from before the game began.
                if (late + early) / 2 > end or late <= 0.2 * hours:
                    continue
                # The first stretch is only partly played, and the average counts the rest as nothing.
                value *= hours / (late - max(early, 0))
                points.append((round((late + max(early, 0)) / 2, 2), round(value, 2)))
                end = max(early, 0)
        if any(v for _, v in points):
            out[item] = sorted(points)
    return out


def over_reports(slug, surface, sid, packs):
    """{title: (unit, [(hour, value)])} with one point for each report up to this one."""
    db = sqlite3.connect(maps.database(slug))
    try:
        tick = db.execute("SELECT game_tick FROM snapshots WHERE id = ?", (sid,)).fetchone()[0]

        def line(sql, *more):
            return [(round(h, 2), v) for h, v in db.execute(sql, (surface, tick, *more)) if v is not None]
        out = {
            "Labs working": ("", line("""SELECT hours_played, coalesce(json_extract(status_json, '$.working'), 0) FROM labs
                JOIN snapshots ON id = snapshot_id WHERE surface = ? AND game_tick <= ? ORDER BY game_tick""")),
            "Power used": ("MW", line("""SELECT hours_played, round(sum(consumption_w) / 1e6, 1) FROM power
                JOIN snapshots ON id = snapshot_id WHERE surface = ? AND game_tick <= ? GROUP BY id ORDER BY game_tick""")),
        }
        for pack in packs:
            out[f"{words(pack).capitalize()} in stock"] = ("", line("""SELECT hours_played, max(0, coalesce(sum(count), 0)) FROM snapshots
                LEFT JOIN robot_network_contents ON id = snapshot_id AND surface = ? AND item = ?3
                WHERE game_tick <= ?2 GROUP BY id ORDER BY game_tick""", pack))
        return out
    finally:
        db.close()
