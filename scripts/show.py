"""Print the details of one snapshot. Usage: scripts/show.py [snapshot] [--map slug] [--surface name]   (default: the latest, nauvis)"""
import sqlite3, sys, json, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import maps
args = sys.argv[1:]
slug = maps.choose(maps.take_option(args, "--map"))
surface = maps.take_option(args, "--surface") or "nauvis"
db = sqlite3.connect(maps.database(slug))
ids = [r[0] for r in db.execute("select id from snapshots order by id")]
sid = int(args[0]) if args else ids[-1]
if sid not in ids:
    sys.exit(f"{slug} has snapshots {ids}")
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
