"""Compare two snapshots. Usage: scripts/compare.py [before after] [--map slug] [--surface name]   (default: the last two, nauvis)"""
import sqlite3, sys, json, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import maps
args = sys.argv[1:]
slug = maps.choose(maps.take_option(args, "--map"))
surface = maps.take_option(args, "--surface") or "nauvis"
db = sqlite3.connect(maps.database(slug))
ids = [r[0] for r in db.execute("select id from snapshots order by id")]
if not args and len(ids) < 2:
    sys.exit(f"{slug} has only one snapshot, so there is nothing to compare. Use scripts/show.py")
if len(args) not in (0, 2) or not all(x.isdigit() for x in args):
    sys.exit(__doc__)
a, b = (int(args[0]), int(args[1])) if args else ids[-2:]
if a not in ids or b not in ids:
    sys.exit(f"{slug} has snapshots {ids}")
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

