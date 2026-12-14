"""Compare two snapshots. Usage: scripts/compare.py [before after] [--map slug] [--surface name]   (default: the last two, nauvis)"""
import sqlite3, sys, json, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import maps
args = sys.argv[1:]
slug = maps.choose(maps.take_option(args, "--map"))
surface = maps.take_option(args, "--surface") or "nauvis"
db = sqlite3.connect(maps.database(slug))
ids = [r[0] for r in db.execute("select id from snapshots order by game_tick")]  # an older save can be imported later
if not args and len(ids) < 2:
    sys.exit(f"{slug} has only one snapshot, so there is nothing to compare. Use scripts/show.py")
if len(args) not in (0, 2) or not all(x.isdigit() for x in args):
    sys.exit(__doc__)
a, b = (int(args[0]), int(args[1])) if args else ids[-2:]
if a not in ids or b not in ids:
    sys.exit(f"{slug} has snapshots {sorted(ids)}")
if a == b:
    sys.exit("Those are the same snapshot. Give two different ones")
a, b = sorted((a, b), key=ids.index)  # the earliest in the game first
print(f"{slug}: comparing snapshot {a} -> {b} on {surface}")
def rates(sid, kind="item"):
    return {r[0]: r[1:] for r in db.execute("select item, prod_10m, cons_10m, prod_1h, cons_1h from item_rates where snapshot_id=? and surface=? and kind=?", (sid, surface, kind))}
A, B = rates(a), rates(b)
print("=== item rates per min (10m window): before -> after")
keys = ["automation-science-pack","logistic-science-pack","chemical-science-pack","military-science-pack","utility-science-pack","space-science-pack","production-science-pack",
        "metallurgic-science-pack","electromagnetic-science-pack","agricultural-science-pack","cryogenic-science-pack","promethium-science-pack",
        "low-density-structure","processing-unit","advanced-circuit","electronic-circuit","copper-cable","copper-plate","copper-ore","iron-plate","iron-ore","steel-plate","plastic-bar",
        "flying-robot-frame","speed-module","efficiency-module","productivity-module","logistic-robot","construction-robot","rocket","rocket-part","rocket-fuel","engine-unit","sulfur"]
for k in keys:
    if k not in A and k not in B:
        continue
    pa = A.get(k, (0,0,0,0)); pb = B.get(k, (0,0,0,0))
    print(f"{k:26s} prod {pa[0] or 0:8.1f} -> {pb[0] or 0:8.1f}   cons {pa[1] or 0:8.1f} -> {pb[1] or 0:8.1f}")
print()
print("=== crafting groups: status before -> after")
def named(name, quality): return name if quality in (None, "normal") else f"{name} ({quality})"
def craft(sid):
    out = {}
    for r in db.execute("select recipe, machine, machine_quality, count, status_json, missing_json, sample_x, sample_y from crafting where snapshot_id=? and surface=?", (sid, surface)):
        out[(r[0], named(r[1], r[2]))] = r[3:]
    return out
CA, CB = craft(a), craft(b)
def s(js): d = json.loads(js); return " ".join(f"{k}={v}" for k, v in sorted(d.items())) if d else ""
for key in sorted(set(CA) | set(CB)):
    ra = CA.get(key); rb = CB.get(key)
    sa = f"n={ra[0]} {s(ra[1])}" if ra else "(none)"
    sb = f"n={rb[0]} {s(rb[1])}" if rb else "(none)"
    mb = s(rb[2]) if rb else ""
    if sa != sb or mb:
        print(f"{key[0]:28s} {key[1]:22s} | {sa}  ->  {sb}" + (f"  | missing: {mb} at {rb[3]},{rb[4]}" if mb else ""))
print()
print("=== labs")
for sid in (a, b):
    print(sid, db.execute("select count, status_json, missing_json from labs where snapshot_id=? and surface=?", (sid, surface)).fetchone())
print("=== power")
for sid in (a, b):
    print(sid, db.execute("select round(consumption_w/1e6,1), round(production_w/1e6,1), producers_json from power where snapshot_id=? and surface=?", (sid, surface)).fetchall())
print("=== surfaces")
for r in db.execute("select * from surfaces where snapshot_id=?", (b,)): print(r)
print("=== mining after")
for r in db.execute("select drill, resource, count, status_json from mining where snapshot_id=? and surface=? order by resource", (b, surface)): print(r)
print("=== entities changed")
def ents(sid): return {(r[0], named(r[1], r[2])): (r[3], r[4]) for r in db.execute("select type, name, quality, count, status_json from entities where snapshot_id=? and surface=?", (sid, surface))}
EA, EB = ents(a), ents(b)
for k in sorted(set(EA) | set(EB)):
    if EA.get(k) != EB.get(k): print(k, EA.get(k), "->", EB.get(k))
print("=== robot networks")
for sid in (a, b):
    print(sid, db.execute("select network_idx, roboports, logistic_total, logistic_idle, construction_total, construction_idle from robot_networks where snapshot_id=? and surface=?", (sid, surface)).fetchall())
print("=== network stock (main net) before -> after")
def stock(sid):
    idx = (db.execute("select network_idx from robot_networks where snapshot_id=? and surface=? order by roboports desc limit 1", (sid, surface)).fetchone() or [None])[0]
    return {r[0]: r[1] for r in db.execute("select item, count from robot_network_contents where snapshot_id=? and surface=? and network_idx=?", (sid, surface, idx))}
SA, SB = stock(a), stock(b)
for k in ["copper-plate","copper-cable","steel-plate","plastic-bar","low-density-structure","processing-unit","advanced-circuit","electronic-circuit","flying-robot-frame","speed-module","efficiency-module","productivity-module","utility-science-pack","space-science-pack","logistic-robot","construction-robot","coal","iron-plate"]:
    if k not in SA and k not in SB:
        continue
    print(f"{k:26s} {SA.get(k)} -> {SB.get(k)}")
print("=== storage (pad / hub) after")
for r in db.execute("select surface, entity, inventory, slots, empty_slots, item, count from storage_contents where snapshot_id=? and item in ('space-science-pack') or (snapshot_id=? and item is null)", (b, b)): print(r)

# The rest comes straight from the reports. Those from older versions of the script don't have all of it.
def report(sid):
    raw = json.loads(db.execute("select raw_json from snapshots where id=?", (sid,)).fetchone()[0])
    return raw, next((x for x in raw["surfaces"] if x["name"] == surface), {})
def part(x, key): return x.get(key) or {}  # the game writes an empty table as []
(RA, FA), (RB, FB) = report(a), report(b)
for sid, S in ((a, FA), (b, FB)):
    if "built" not in S:
        print(f"=== snapshot {sid} has no more on {surface}: it is from an older version of the script, or there was nothing there")
        sys.exit()
minutes = (RB["game"]["tick"] - RA["game"]["tick"]) / 3600
print(f"=== real use in the {minutes:.0f} minutes between the two: share of the most they could make. Machines that made nothing aren't listed")
def places(S): return {(c["recipe"], named(c["machine"], c["machine_quality"])): {(x["x"], x["y"], x["count"]): x["finished"] for x in c["places"]} for c in S.get("crafting") or [] if c.get("places")}
def finished(S): return {(c["recipe"], named(c["machine"], c["machine_quality"])): c for c in S.get("crafting") or [] if c.get("finished") is not None}
DA, DB, PA, PB = finished(FA), finished(FB), places(FA), places(FB)
def worked(k):
    """Crafts a group finished between the two, and how many of its machines that covers.

    A machine keeps its count for life, also when it gets another recipe or is upgraded. So only compare
    the ones that were there both times: by place, or the whole group if a report doesn't have places.
    """
    if k not in DA or k not in DB: return 0, 0
    if k in PA and k in PB: done = {at: n - PA[k][at] for at, n in PB[k].items() if at in PA[k]}
    else: done = {(0, 0, DB[k]["count"]): DB[k]["finished"] - DA[k]["finished"]} if DA[k]["count"] == DB[k]["count"] else {}
    done = {at: n for at, n in done.items() if n >= 0}  # less than before: another machine stands there now
    return sum(done.values()), sum(at[2] for at in done)
use = []
for k, c in DB.items():
    # Only where all the machines kept the recipe. Finished crafts include the extra ones from productivity.
    crafts, covered = worked(k)
    if covered < c["count"]: continue
    most = (c.get("crafts_per_min_max") or 0) * (1 + c["avg_productivity"]) * minutes
    if crafts > 0 and most > 0:
        use.append((crafts / most, k, c["count"]))
for share, k, n in sorted(use, reverse=True): print(f"{k[0]:28s} {k[1]:22s} n={n:<4d} {share:5.0%}")

if PA and PB:
    print("=== the same machines doing very different amounts of work: share of the crafts, by place")
    for k in sorted(PB):
        # Only where nothing was built or removed in between.
        if len(PB[k]) < 2 or set(PB[k]) != set(PA.get(k, {})): continue
        done = {at: n - PA[k][at] for at, n in PB[k].items()}
        total, machines = sum(done.values()), sum(at[2] for at in done)
        if total <= 0 or min(done.values()) < 0: continue
        # Compare each place's share of the work with its share of the machines.
        ratio = {at: n / total / (at[2] / machines) for at, n in done.items()}
        if max(ratio.values()) > 1.5 and min(ratio.values()) < 0.5:
            print(f"{k[0]:28s} {k[1]:22s} " + "  ".join(f"{at[0]},{at[1]} (n={at[2]}): {done[at] / total:.0%}" for at in sorted(done, key=done.get, reverse=True)))

# Where materials went. Finished crafts include free ones from productivity, which used nothing.
MADE = {}
for c in FB.get("crafting") or []:
    if c.get("crafts_per_min_max") and c["recipe"] in (c.get("out_per_min_max") or {}): MADE.setdefault(c["recipe"], c)
def needs(c): return {i: n / c["crafts_per_min_max"] for i, n in (c.get("in_per_min_max") or {}).items()} if c.get("crafts_per_min_max") else {}
def users(item):
    use = {}
    for k, c in DB.items():
        crafts = worked(k)[0]
        if crafts > 0 and needs(c).get(item): use[k[0]] = use.get(k[0], 0) + crafts / (1 + c["avg_productivity"]) * needs(c)[item] / minutes
    return use
def cost(item, raw, above=()):
    """How much of a raw material is in one item, through everything it's made from."""
    if item == raw: return 1
    if item not in MADE or item in above: return 0
    return sum(n * cost(i, raw, above + (item,)) for i, n in needs(MADE[item]).items()) / (MADE[item]["out_per_min_max"][item] / MADE[item]["crafts_per_min_max"])
def total(S, item, side, kind="items"): return part(part(part(S, "totals"), kind), item).get(side)
def between(item, side, kind="items"):
    x, y = total(FA, item, side, kind), total(FB, item, side, kind)
    return None if y is None or "totals" not in FA else (y - (x or 0)) / minutes
if "totals" in FA and "totals" in FB:
    print("=== exact average per minute between the two")
    for kind in ("items", "fluids"):
        for k in sorted(part(FB["totals"], kind)):
            made, used = between(k, "made", kind), between(k, "used", kind)
            if (k in keys or kind == "fluids") and (made or used): print(f"{k:26s} made {made:8.1f}   used {used:8.1f}")
if minutes > 0:
    print("=== who used it, per minute, worked out from finished crafts")
    RAW = ("iron-plate", "copper-plate", "steel-plate", "stone", "plastic-bar", "advanced-circuit", "tungsten-plate", "holmium-plate", "lithium-plate")
    for item in RAW:
        use = sorted(users(item).items(), key=lambda x: -x[1])
        if use:
            all_used = sum(n for _, n in use)
            print(f"{item:18s} {all_used:7.0f}  " + "  ".join(f"{k} {n:.0f} ({n / all_used:.0%})" for k, n in use[:8] if n / all_used >= 0.01))
    # Machines that were built, removed, upgraded or given another recipe. What they used isn't known.
    unsure = {}
    for k in set(DA) | set(DB):
        most = max(D[k]["count"] for D in (DA, DB) if k in D)
        if worked(k)[1] < most and set(needs(DB.get(k) or DA[k])) & set(RAW): unsure[k] = most - worked(k)[1]
    if unsure: print("not counted, because the machines changed: " + ", ".join(f"{k[0]} ({n} {k[1]})" for k, n in sorted(unsure.items())))
    print("=== what piled up in the robot networks, and the raw materials in it per minute")
    def stored(S):
        t = {}
        for n in S.get("logistics") or []:
            for i, c in (n.get("contents") or {}).items(): t[i] = t.get(i, 0) + c
        return t
    OA, OB, OUT = stored(FA), stored(FB), {x["item"]: x for x in FB.get("outputs") or []}
    pile = []
    for i in OB:
        gain = OB[i] - OA.get(i, 0)
        if gain > 0 and i in MADE:
            raws = {r: gain * cost(i, r) / minutes for r in ("iron-plate", "copper-plate", "stone", "plastic-bar") if r != i}
            if max(raws.values()) >= 5: pile.append((sum(raws.values()), i, gain, raws))
    for _, i, gain, raws in sorted(pile, reverse=True)[:20]:
        x = OUT.get(i)
        limit = "" if not x else f"  {x['capped']} of {x['machines']} machines have a condition"
        # Older reports only have the room in all the chests together.
        if x and x["capped"] < x["machines"] and ("room_uncapped" in x or not x["capped"]): limit += f", room in the chests of the others for {x.get('room_uncapped', x['room'])}"
        print(f"{i:26s} +{gain} to {OB[i]}: " + ", ".join(f"{r} {n:.0f}" for r, n in raws.items() if n >= 1) + limit)
print("=== tanks: share full")
TA, TB = ({x["fluid"]: x for x in S.get("tanks") or []} for S in (FA, FB))
def full(x): return f"{x['amount'] / x['capacity']:.0%} of {x['capacity']:.0f}" if x and x["capacity"] else "(none)"
for k in sorted(set(TA) | set(TB)): print(f"{k:26s} {full(TA.get(k))} -> {full(TB.get(k))}")
print("=== power now: asked for, most that can be made (MW), share of demand met, peak in the last hour")
for sid, S in ((a, FA), (b, FB)):
    for n in S.get("electric") or []:
        if "demand" in n:
            print(f"{sid} network {n['id']}: {n['demand'] / 1e6:.1f} of {n['max_production'] / 1e6:.1f}, {n['satisfaction']:.0%} met, peak {n.get('peak_1h', 0) / 1e6:.1f}")
print("=== labs: modules and most research units per minute")
for sid, S in ((a, FA), (b, FB)):
    L = part(S, "labs")
    if "module_slots" in L: print(sid, L["modules"] or "no modules", "in", L["module_slots"], "slots,", round(L.get("units_per_min_max", 0), 1), "units")
def since(title, key, sides):
    print(f"=== {title} between the two")
    for k in sorted(set(part(FA, key)) | set(part(FB, key))):
        ds = [part(part(FB, key), k).get(x, 0) - part(part(FA, key), k).get(x, 0) for x in sides]
        if any(ds): print(f"{k:28s} " + "  ".join(f"{x} {v:.0f}" for x, v in zip(sides, ds) if v))
since("buildings placed and removed", "built", ("built", "removed"))
since("enemies killed and buildings lost", "combat", ("killed", "lost"))
KA, KB = ({(x["x"], x["y"]): x["kills"] for x in part(S, "defense").get("turret_areas") or []} for S in (FA, FB))
if KA and KB:
    print("=== where turrets killed the most between the two (middle of each 64 x 64 area)")
    for at, n in sorted(((k, n - KA.get(k, 0)) for k, n in KB.items()), key=lambda x: -x[1])[:10]:
        if n > 0: print(f"{at[0]},{at[1]}: {n}")
print("=== made above normal quality between the two")
QA, QB = ({(x["item"], x["quality"]): x["made"] for x in S.get("quality") or []} for S in (FA, FB))
for k in sorted(QB):
    if QB[k] > QA.get(k, 0): print(f"{k[0]} ({k[1]}): {QB[k] - QA.get(k, 0):.0f}")
print("=== rockets launched", part(RA, "launches").get("rockets"), "->", part(RB, "launches").get("rockets"))
