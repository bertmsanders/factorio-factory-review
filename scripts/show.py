"""Print the details of one snapshot. Usage: scripts/show.py [snapshot] [--map slug] [--surface name]   (default: the latest, nauvis)"""
import sqlite3, sys, json, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import maps
args = sys.argv[1:]
slug = maps.choose(maps.take_option(args, "--map"))
surface = maps.take_option(args, "--surface") or "nauvis"
db = sqlite3.connect(maps.database(slug))
ids = [r[0] for r in db.execute("select id from snapshots order by game_tick")]  # an older save can be imported later
if len(args) > 1 or not all(x.isdigit() for x in args):
    sys.exit(__doc__)
sid = int(args[0]) if args else ids[-1]
if sid not in ids:
    sys.exit(f"{slug} has snapshots {sorted(ids)}")
print(slug, "snapshot", sid)
print("=== reserves (top 50)")
for r in db.execute("select surface, item, count from reserves where snapshot_id=? order by count desc limit 50", (sid,)): print(r)
raw = json.loads(db.execute("select raw_json from snapshots where id=?", (sid,)).fetchone()[0])
for S in raw["surfaces"]:
    print("=== surface", S["name"], "reserves meta:", {k: v for k, v in (S.get("reserves") or {}).items() if k != "items"})
    cc = S.get("circuit_controlled")
    if cc:
        print("circuit count", cc["count"])
        for e in cc["entities"]:
            print("  ", e.get("type"), e.get("name"), e.get("recipe"), "|", e.get("mode"), e.get("condition"), "|", e.get("status"), (e.get("x"), e.get("y")), "pick:", e.get("pickup"), "drop:", e.get("drop"))
    ur = S.get("unmet_requests")
    if ur:
        print("unmet: requesters", ur["requester_chests"])
        for u in ur["items"]: print("  ", u)
    if S.get("ship"): print("ship", json.dumps(S["ship"]))
    if S.get("platform"): print("platform", json.dumps(S["platform"]))
print("=== unautomated")
print([(u["recipe"]) for u in raw.get("unautomated", [])])
print("=== rocket per_rocket")
print(json.dumps(raw.get("rocket")))
print("=== drill chunks")
for r in db.execute("select resource, drill, x, y, count from drill_chunks where snapshot_id=? and surface=? order by resource, count desc", (sid, surface)): print(r)
print("=== nuclear")
print(db.execute("select reactors, min_neighbour_bonus, min_reactor_temp, heat_mw, heat_exchanger_max_mw, turbine_max_mw, limit_mw from nuclear where snapshot_id=? and surface=?", (sid, surface)).fetchall())
print("=== crafting max key")
for r in db.execute("select recipe, machine, machine_quality, count, status_json, max_out_json, modules_json from crafting where snapshot_id=? and surface=? and recipe in ('chemical-science-pack','processing-unit','electronic-circuit','copper-cable','advanced-circuit','engine-unit','utility-science-pack','low-density-structure','space-platform-foundation','battery','copper-plate','iron-plate','steel-plate','plastic-bar','sulfur')", (sid, surface)): print(r)
print("=== key rates")
for r in db.execute("select item, prod_10m, cons_10m from item_rates where snapshot_id=? and surface=? and item in ('battery','space-platform-foundation','sulfur','plastic-bar','engine-unit','iron-gear-wheel','space-science-pack','uranium-235','uranium-238','uranium-fuel-cell')", (sid, surface)): print(r)
idx = (db.execute("select network_idx from robot_networks where snapshot_id=? and surface=? order by roboports desc limit 1", (sid, surface)).fetchone() or [None])[0]
print("=== net stock", db.execute("select item, count from robot_network_contents where snapshot_id=? and surface=? and network_idx=? and item in ('battery','space-platform-foundation','uranium-235','uranium-238','uranium-fuel-cell','chemical-science-pack','engine-unit','advanced-circuit','steam-turbine','chemical-plant','solar-panel','asteroid-collector','gun-turret','thruster','crusher','cargo-landing-pad','space-platform-starter-pack','construction-robot','logistic-robot','storage-chest','heat-exchanger','assembling-machine-3')", (sid, surface, idx)).fetchall())

# The rest is missing from reports made by older versions of the script.
S = next((x for x in raw["surfaces"] if x["name"] == surface), {})
def part(x, key): return x.get(key) or {}  # the game writes an empty table as []
print("=== research queue: time left at the last hour's rate")
L = part(S, "labs")
now = part(L, "packs_per_min_max")
# A biolab uses less than one pack for a unit. That goes for every research, so work it out from the current one.
share = 1
for q in raw["research"].get("queue_cost") or []:
    for pack, n in (q["packs"] or {}).items():
        if q["name"] == raw["research"].get("current") and now.get(pack) and n: share = now[pack] / L["units_per_min_max"] / n
for q in raw["research"].get("queue_cost") or []:
    left, slowest = q["units"] * (1 - q["progress"]), (0, None)
    for pack, n in (q["packs"] or {}).items():
        rate = [db.execute(f"select sum({c}) from item_rates where snapshot_id=? and kind='item' and item=?", (sid, pack)).fetchone()[0] or 0 for c in ("cons_1h", "prod_1h")]
        rate = rate[0] or rate[1]  # a pack the current research doesn't use: go by what is made
        # Lab productivity gives more research for a pack.
        hours = left * n * share / (1 + L.get("avg_productivity", 0)) / rate / 60 if rate else float("inf")
        slowest = max(slowest, (hours, pack), key=lambda x: x[0])
    print(f"{q['name']} level {q['level']}: {left:.0f} units left, " + (f"{slowest[0]:.1f} h, set by {slowest[1]}" if slowest[0] < float("inf") else f"no {slowest[1]} made or used in the last hour"))
if "module_slots" in L:
    print("labs:", L["modules"] or "no modules", "in", L["module_slots"], "slots; most they could use per minute:", {k: round(v, 1) for k, v in now.items()})
print("=== research that can start now, with the minutes it takes at full lab speed if no pack runs short")
at_once = L.get("units_per_min_max", 0) * next((q["unit_seconds"] for q in raw["research"].get("queue_cost") or [] if q["name"] == raw["research"].get("current")), 0) * (1 + L.get("avg_productivity", 0))
for t in sorted(part(raw["research"], "tech").get("available") or [], key=lambda t: (t.get("units") or 0) * (t.get("unit_seconds") or 0)):
    if t.get("trigger"): print(f"{t['name']}: not with packs, but by {t['trigger'].replace('-', ' ')}")
    else:
        left = t["units"] * (1 - next((q["progress"] for q in raw["research"].get("queue_cost") or [] if q["name"] == t["name"]), 0))
        print(f"{t['name']} level {t['level']}: {left:.0f} units" + (f", {left * t['unit_seconds'] / at_once:.0f} min" if at_once else "") + ", " + ", ".join(f"{n} {p}" for p, n in sorted((t["packs"] or {}).items())))
print("=== made per minute over time, latest first (1h = one number per hour)")
for item, lines in sorted(part(part(S, "history"), "items").items()):
    print(f"{item:26s} " + "  ".join(size + ": " + " ".join(f"{v:.0f}" if v >= 10 else f"{v:.2g}" for v in line) for size, line in (lines or {}).items()))
print("=== tanks")
for x in S.get("tanks") or []: print(f"{x['fluid']:26s} {x['amount']:.0f} of {x['capacity']:.0f} in {x['tanks']} tank(s), {x['systems']} pipe system(s)")
for x in sorted(S.get("tank_groups") or [], key=lambda x: (x["fluid"], -x["tanks"])):
    where = f"{x['x1']},{x['y1']}" + (f" to {x['x2']},{x['y2']}" if x["tanks"] > 1 else "")
    print(f"  {x['fluid']}: {x['tanks']} joined at {where}, {x['amount'] / x['capacity'] if x['capacity'] else 0:.0%} full" + (", feeds " + ", ".join(f"{n} {k}" for k, n in x["feeds"].items()) if x["feeds"] else ""))
print("=== output chests: machines without a condition, and how many more they make before the chest is full")
# Reports made before "room_uncapped" was added only have the room in all the chests together.
for x in sorted(S.get("outputs") or [], key=lambda x: x.get("room_uncapped", x["room"])):
    if x["capped"] < x["machines"]:
        room, chests = x.get("room_uncapped"), [c for c in x["chests"] if not c.get("capped")]
        if room is None: room, chests = (None, []) if x["capped"] else (x["room"], chests)
        print(f"{x['recipe']:28s} {x['machines'] - x['capped']} of {x['machines']} machines, "
              + (f"room for {x['room']}, but that includes the machines with a condition" if room is None
                 else f"room for {room}" if room else "full, so stopped")
              + f", {x['held']} held" + (f" by all {x['machines']}" if x["capped"] else "") + "  " + " ".join(f"({c['x']},{c['y']}: {c['room']})" for c in chests[:6]))
print("=== where the machines are: x,y and how many of them work. A position is the middle of a chunk when there are more than 6")
for c in S.get("crafting") or []:
    if c.get("places"): print(f"{c['recipe']:28s} {c['machine']:22s} " + "  ".join(f"{x['x']},{x['y']}" + (f" {x['working']}/{x['count']}" if x["count"] > 1 else " working" if x["working"] else "") for x in c["places"]))
print("=== where turrets killed the most, since they were built (middle of each 64 x 64 area)")
for x in sorted(part(S, "defense").get("turret_areas") or [], key=lambda x: -x["kills"])[:10]: print(f"{x['x']},{x['y']}: {x['kills']} by {x['turrets']} turret(s)")
print("=== power")
for n in S.get("electric") or []:
    if "demand" in n:
        print(f"network {n['id']}: asks for {n['demand'] / 1e6:.1f} MW of the {n['max_production'] / 1e6:.1f} that can be made, {n['satisfaction']:.0%} met; last hour peak {n.get('peak_1h', 0) / 1e6:.1f}, average {n.get('average_1h', 0) / 1e6:.1f}")
print("=== robots charging and waiting")
for i, n in enumerate(S.get("logistics") or [], 1):
    if "charging" in n: print(f"network {i}: {n['roboports']} roboport(s), {n['charging']} charging, {n['waiting_to_charge']} waiting", n.get("longest_queue") or "")
print("=== pollution made in the last hour")
for k, v in sorted(part(S, "pollution_sources").items(), key=lambda x: -x[1].get("made_1h", 0)):
    if v.get("made_1h"): print(f"{k:26s} {v['made_1h']:.0f}")
print("=== nearest ore patches that nothing mines")
seen = {}
for x in part(S, "patches").get("nearest") or []:
    seen[x["resource"]] = seen.get(x["resource"], 0) + (not x["mined_chunks"])
    if not x["mined_chunks"] and seen[x["resource"]] <= 4:
        size = f"{x['yield_pct']}%" if "yield_pct" in x else x["amount"]
        print(f"{x['resource']:14s} {size:>12} at {x['x']},{x['y']}, {x['distance']} tiles from the base")
print("=== belts: items on them, and how many of the lanes are full")
for x in (part(S, "belts").get("items") or [])[:25]: print(f"{x['item']:26s} {x['belt']:24s} {x['count']:6d} items, {x['full_lanes']} of {x['lanes']} lanes full")
print("=== combinators")
for x in part(S, "combinators").get("list") or []: print(f"{x['type']} at {x['x']},{x['y']}: {x['does']}" + (f"  ({x['description']})" if x.get("description") else ""))
print("=== rockets launched:", part(raw, "launches").get("rockets"), " silos:", S.get("silos") or [])
if S.get("trains"):
    T = S["trains"]
    print("=== trains", T["count"], T["states"], "locomotives out of fuel:", T["out_of_fuel"])
    for x in T["trains"] or []:
        if x["state"] not in ("on_the_path", "wait_station", "arrive_station"): print(f"  train {x['id']} at {x['x']},{x['y']}: {x['state']}, route {x['route']}")
    for x in T["stops"] or []: print("  stop", x)
if S.get("spoilage"):
    print("=== spoilage")
    for k, x in sorted(S["spoilage"].items()): print(f"{k:26s} {x['count']} items, {x['avg_pct']:.0f}% spoiled on average, {x['over_90_pct']} over 90%, first one gone in {x['first_spoils_in_min']:.0f} min, {x['where']}")
if S.get("heating"):
    print("=== frozen", S["heating"]["frozen"], S["heating"]["by_name"], "heat pipes", S["heating"]["heat_pipes"])
if S.get("quality"):
    print("=== above normal quality")
    for x in S["quality"]: print(f"{x['item']} ({x['quality']}): made {x['made']:.0f}, used {x['used']:.0f}; last hour {x['made_1h']:.0f} and {x['used_1h']:.0f}")
print("=== players carry")
for p in raw.get("players") or []:
    print(f"player {p['index']} on {p['surface']}, {p.get('empty_slots')} of {p.get('slots')} slots empty:", p.get("inventory"))
    if p.get("armor"): print(f"  wears {p['armor']} with", p["equipment"] or "nothing in it")
