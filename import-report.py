"""Import a factory-report.json snapshot into the history database of its map.

Usage:
    import-report.py [report.json] [--map slug]

The report defaults to script-output/factory-report.json in Factorio's folder.
The map is found by the seed in the report. A map's first import needs --map,
which stores the seed in maps/<slug>/map.json; after that, a report from another
map is refused. Re-importing a report with the same game tick is a no-op, so it
is safe to run after every report.
"""
import json
import os
import sqlite3
import pathlib
import sys
from datetime import datetime, timezone

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "scripts"))
import maps

DEFAULT_REPORT = maps.factorio_folder() / "script-output" / "factory-report.json"

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (
  id INTEGER PRIMARY KEY,
  game_tick INTEGER NOT NULL UNIQUE,
  hours_played REAL,
  report_written_at TEXT,
  imported_at TEXT,
  game_version TEXT,
  research TEXT,
  research_progress REAL,
  research_queue TEXT,
  error_count INTEGER,
  raw_json TEXT
);
CREATE TABLE IF NOT EXISTS surfaces (
  snapshot_id INTEGER, surface TEXT, planet TEXT, platform_name TEXT, platform_state TEXT,
  pollution REAL, evolution REAL, accumulator_charge REAL,
  PRIMARY KEY (snapshot_id, surface)
);
CREATE TABLE IF NOT EXISTS item_rates (
  snapshot_id INTEGER, surface TEXT, kind TEXT, item TEXT,
  prod_10m REAL, cons_10m REAL, prod_1h REAL, cons_1h REAL,
  PRIMARY KEY (snapshot_id, surface, kind, item)
);
CREATE TABLE IF NOT EXISTS crafting (
  snapshot_id INTEGER, surface TEXT, recipe TEXT, machine TEXT, machine_quality TEXT,
  count INTEGER, working INTEGER, starved INTEGER, output_full INTEGER,
  status_json TEXT, missing_json TEXT, max_out_json TEXT, max_in_json TEXT, modules_json TEXT,
  avg_productivity REAL, avg_beacons REAL, crafts_per_min_max REAL, sample_x INTEGER, sample_y INTEGER
);
CREATE TABLE IF NOT EXISTS mining (
  snapshot_id INTEGER, surface TEXT, drill TEXT, resource TEXT, quality TEXT,
  count INTEGER, working INTEGER, status_json TEXT, avg_productivity REAL
);
CREATE TABLE IF NOT EXISTS entities (
  snapshot_id INTEGER, surface TEXT, type TEXT, name TEXT, quality TEXT, count INTEGER, status_json TEXT
);
CREATE TABLE IF NOT EXISTS labs (
  snapshot_id INTEGER, surface TEXT, count INTEGER, status_json TEXT, missing_json TEXT, research_needs TEXT,
  PRIMARY KEY (snapshot_id, surface)
);
CREATE TABLE IF NOT EXISTS power (
  snapshot_id INTEGER, surface TEXT, network_id INTEGER, consumption_w REAL, production_w REAL,
  consumers_json TEXT, producers_json TEXT
);
CREATE TABLE IF NOT EXISTS robot_networks (
  snapshot_id INTEGER, surface TEXT, network_idx INTEGER, roboports INTEGER,
  logistic_total INTEGER, logistic_idle INTEGER, construction_total INTEGER, construction_idle INTEGER
);
CREATE TABLE IF NOT EXISTS robot_network_contents (
  snapshot_id INTEGER, surface TEXT, network_idx INTEGER, item TEXT, count INTEGER
);
CREATE TABLE IF NOT EXISTS storage_contents (
  snapshot_id INTEGER, surface TEXT, entity TEXT, inventory TEXT, slots INTEGER, empty_slots INTEGER, item TEXT, count INTEGER
);
CREATE TABLE IF NOT EXISTS ore (
  snapshot_id INTEGER, surface TEXT, resource TEXT, tiles INTEGER, amount REAL, drills INTEGER,
  infinite INTEGER, avg_yield_pct REAL, buckets_json TEXT, lowest_json TEXT
);
CREATE TABLE IF NOT EXISTS defense (
  snapshot_id INTEGER, surface TEXT, data_json TEXT,
  PRIMARY KEY (snapshot_id, surface)
);
CREATE TABLE IF NOT EXISTS nuclear (
  snapshot_id INTEGER, surface TEXT, reactors INTEGER, min_neighbour_bonus REAL, min_reactor_temp REAL,
  heat_mw REAL, heat_exchanger_max_mw REAL, turbine_max_mw REAL, limit_mw REAL, data_json TEXT,
  PRIMARY KEY (snapshot_id, surface)
);
CREATE TABLE IF NOT EXISTS extras (
  snapshot_id INTEGER, key TEXT, data_json TEXT,
  PRIMARY KEY (snapshot_id, key)
);
CREATE TABLE IF NOT EXISTS unautomated (
  snapshot_id INTEGER, recipe TEXT, product TEXT, category TEXT
);
CREATE TABLE IF NOT EXISTS reserves (
  snapshot_id INTEGER, surface TEXT, item TEXT, count INTEGER
);
CREATE TABLE IF NOT EXISTS ships (
  snapshot_id INTEGER, surface TEXT, platform_name TEXT, foundation_tiles INTEGER, width INTEGER, height INTEGER,
  thrusters INTEGER, turrets INTEGER, low_ammo_turrets INTEGER, data_json TEXT,
  PRIMARY KEY (snapshot_id, surface)
);
CREATE TABLE IF NOT EXISTS drill_chunks (
  snapshot_id INTEGER, surface TEXT, resource TEXT, drill TEXT, x INTEGER, y INTEGER, count INTEGER
);
CREATE TABLE IF NOT EXISTS circuit_controlled (
  snapshot_id INTEGER, surface TEXT, name TEXT, type TEXT, recipe TEXT, status TEXT, mode TEXT, condition TEXT,
  x INTEGER, y INTEGER, pickup TEXT, drop_target TEXT
);
CREATE TABLE IF NOT EXISTS circuit_wires (
  snapshot_id INTEGER, surface TEXT, name TEXT, x INTEGER, y INTEGER, condition TEXT, status TEXT,
  wired INTEGER, signal_values_json TEXT, wires_json TEXT
);
CREATE TABLE IF NOT EXISTS circuit_roboports (
  snapshot_id INTEGER, surface TEXT, x INTEGER, y INTEGER, read_items TEXT, read_robot_stats INTEGER,
  available_logistic_signal TEXT, total_logistic_signal TEXT, available_construction_signal TEXT, total_construction_signal TEXT, wires_json TEXT
);
CREATE TABLE IF NOT EXISTS unmet_requests (
  snapshot_id INTEGER, surface TEXT, item TEXT, chests_short INTEGER, short INTEGER, network_stock INTEGER
);
CREATE TABLE IF NOT EXISTS research_queue (
  snapshot_id INTEGER, position INTEGER, name TEXT, level INTEGER, units INTEGER, unit_seconds REAL, progress REAL, packs_json TEXT
);
CREATE TABLE IF NOT EXISTS player_items (
  snapshot_id INTEGER, player INTEGER, surface TEXT, item TEXT, count INTEGER
);
CREATE TABLE IF NOT EXISTS production_history (
  snapshot_id INTEGER, surface TEXT, item TEXT, hours_per_point INTEGER, from_hour REAL, to_hour REAL, made_per_min REAL
);
CREATE TABLE IF NOT EXISTS quality_items (
  snapshot_id INTEGER, surface TEXT, item TEXT, quality TEXT, made REAL, used REAL, made_1h REAL, used_1h REAL
);
CREATE TABLE IF NOT EXISTS tanks (
  snapshot_id INTEGER, surface TEXT, fluid TEXT, tanks INTEGER, amount REAL, capacity REAL,
  systems INTEGER, system_amount REAL, system_capacity REAL
);
CREATE TABLE IF NOT EXISTS combat (
  snapshot_id INTEGER, surface TEXT, name TEXT, killed REAL, killed_1h REAL, lost REAL, lost_1h REAL
);
CREATE TABLE IF NOT EXISTS built (
  snapshot_id INTEGER, surface TEXT, name TEXT, built REAL, built_1h REAL, removed REAL, removed_1h REAL
);
CREATE TABLE IF NOT EXISTS pollution_sources (
  snapshot_id INTEGER, surface TEXT, name TEXT, made REAL, made_1h REAL, absorbed REAL, absorbed_1h REAL
);
CREATE TABLE IF NOT EXISTS ore_patches (
  snapshot_id INTEGER, surface TEXT, resource TEXT, x INTEGER, y INTEGER, distance INTEGER, amount REAL,
  tiles INTEGER, chunks INTEGER, mined_chunks INTEGER, yield_pct REAL
);
CREATE TABLE IF NOT EXISTS belts (
  snapshot_id INTEGER, surface TEXT, item TEXT, belt TEXT, lanes INTEGER, full_lanes INTEGER, count INTEGER
);
CREATE TABLE IF NOT EXISTS heating (
  snapshot_id INTEGER, surface TEXT, frozen INTEGER, frozen_json TEXT, hotspots_json TEXT,
  heat_pipes INTEGER, heat_pipes_under_30 INTEGER, min_temp REAL, max_temp REAL
);
CREATE TABLE IF NOT EXISTS spoilage (
  snapshot_id INTEGER, surface TEXT, item TEXT, count INTEGER, avg_pct REAL, worst_pct REAL,
  over_90_pct INTEGER, first_spoils_in_min REAL, where_json TEXT
);
CREATE TABLE IF NOT EXISTS silos (
  snapshot_id INTEGER, surface TEXT, x INTEGER, y INTEGER, status TEXT, parts INTEGER
);
CREATE TABLE IF NOT EXISTS trains (
  snapshot_id INTEGER, surface TEXT, train_id INTEGER, state TEXT, train_group TEXT, stop TEXT, locomotives INTEGER,
  cargo_wagons INTEGER, fluid_wagons INTEGER, x INTEGER, y INTEGER, route_json TEXT, cargo_json TEXT, fuel_json TEXT
);
CREATE TABLE IF NOT EXISTS train_stops (
  snapshot_id INTEGER, surface TEXT, name TEXT, stops INTEGER, trains INTEGER, trains_limit INTEGER, status_json TEXT
);
CREATE TABLE IF NOT EXISTS combinators (
  snapshot_id INTEGER, surface TEXT, type TEXT, x INTEGER, y INTEGER, does TEXT, description TEXT
);
CREATE TABLE IF NOT EXISTS item_totals (
  snapshot_id INTEGER, surface TEXT, kind TEXT, item TEXT, made REAL, used REAL
);
CREATE TABLE IF NOT EXISTS machine_places (
  snapshot_id INTEGER, surface TEXT, recipe TEXT, machine TEXT, machine_quality TEXT,
  x INTEGER, y INTEGER, count INTEGER, working INTEGER, finished INTEGER
);
CREATE TABLE IF NOT EXISTS output_chests (
  snapshot_id INTEGER, surface TEXT, recipe TEXT, item TEXT, machines INTEGER, capped INTEGER,
  held INTEGER, room INTEGER, chests_json TEXT
);
CREATE TABLE IF NOT EXISTS tank_groups (
  snapshot_id INTEGER, surface TEXT, fluid TEXT, tanks INTEGER, amount REAL, capacity REAL,
  x1 INTEGER, y1 INTEGER, x2 INTEGER, y2 INTEGER, feeds_json TEXT
);
CREATE TABLE IF NOT EXISTS turret_areas (
  snapshot_id INTEGER, surface TEXT, x INTEGER, y INTEGER, turrets INTEGER, kills INTEGER
);
CREATE TABLE IF NOT EXISTS available_research (
  snapshot_id INTEGER, name TEXT, level INTEGER, units INTEGER, unit_seconds REAL, trigger_type TEXT, packs_json TEXT
);
CREATE TABLE IF NOT EXISTS player_equipment (
  snapshot_id INTEGER, player INTEGER, armor TEXT, item TEXT, count INTEGER
);
CREATE VIEW IF NOT EXISTS v_science AS
  SELECT s.id AS snapshot_id, s.hours_played, r.item, r.prod_10m, r.cons_10m, r.prod_1h, r.cons_1h
  FROM item_rates r JOIN snapshots s ON s.id = r.snapshot_id
  WHERE r.kind = 'item' AND r.item LIKE '%science-pack';
CREATE VIEW IF NOT EXISTS v_starved AS
  SELECT s.id AS snapshot_id, s.hours_played, c.surface, c.recipe, c.machine, c.count, c.starved, c.missing_json, c.sample_x, c.sample_y
  FROM crafting c JOIN snapshots s ON s.id = c.snapshot_id
  WHERE c.starved > 0;
"""

# Columns added after the first version. A database made before that gets them here, at the end of the
# table, and older snapshots have no value in them.
ADDED = {
    "crafting": ["finished INTEGER"],
    "labs": ["modules_json TEXT", "module_slots INTEGER", "units_per_min_max REAL", "packs_per_min_max_json TEXT", "avg_productivity REAL"],
    "power": ["max_production_w REAL", "demand_w REAL", "satisfaction REAL", "peak_1h_w REAL", "average_1h_w REAL"],
    "robot_networks": ["charging INTEGER", "waiting_to_charge INTEGER", "longest_queue_json TEXT"],
    "unmet_requests": ["on_the_way INTEGER"],
    "nuclear": ["heat_full_mw REAL"],
    "output_chests": ["room_uncapped INTEGER"],
}

STARVED = ("item_ingredient_shortage", "no_ingredients", "fluid_ingredient_shortage")


def d(x):
    """Factorio's table_to_json writes empty tables as [], so normalise to dict."""
    return x if isinstance(x, dict) else {}


def lst(x):
    return x if isinstance(x, list) else ([] if not x else [x])


def js(x):
    return json.dumps(d(x) if not isinstance(x, list) else x, sort_keys=True)


def open_database(path):
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    for table, columns in ADDED.items():
        have = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
        for column in columns:
            if column.split()[0] not in have:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {column}")
    return db


def insert(db, table, *values):
    db.execute(f"INSERT INTO {table} VALUES ({','.join('?' * len(values))})", values)


def find_map(seed, wanted):
    """Which map a report belongs to. Stops rather than guess, because mixed histories are hard to untangle.

    Returns the map, and its settings if its seed still has to be stored.
    """
    known = maps.all_maps()
    if wanted is not None and wanted not in known:
        sys.exit(f"no map called {wanted!r}. Tracked maps: {', '.join(known) or 'none'}. Add one with scripts/new-map.py")
    if not seed:
        if wanted is None:
            sys.exit("this report has no map seed, so say which map it is with --map")
        return wanted, None
    same = [slug for slug, m in known.items() if m.get("seed") == seed]
    if wanted is None:
        if len(same) == 1:
            return same[0], None
        if same:
            sys.exit(f"several maps have seed {seed}. Say which one with --map: {', '.join(same)}")
        unseen = [slug for slug, m in known.items() if not m.get("seed")]
        sys.exit(f"no tracked map has seed {seed}. "
                 + (f"If this is the first seeded report from {' or '.join(unseen)}, use --map. " if unseen else "")
                 + "If it is a new map, add it with scripts/new-map.py first.")
    if not known[wanted].get("seed"):
        if same:
            sys.exit(f"seed {seed} already belongs to {', '.join(same)}, not {wanted}. Nothing imported.")
        return wanted, {**known[wanted], "seed": seed}
    if known[wanted]["seed"] != seed:
        sys.exit(f"this report is from another map: its seed is {seed}, but {wanted} has {known[wanted]['seed']}. Nothing imported.")
    return wanted, None


def main():
    args = sys.argv[1:]
    wanted = maps.take_option(args, "--map")
    if len(args) > 1 or (args and args[0].startswith("-")):
        sys.exit(__doc__)
    report = args[0] if args else DEFAULT_REPORT
    if not os.path.exists(report):
        sys.exit(f"no report at {report}. Run the command in the game first.")
    with open(report, encoding="utf-8") as f:
        raw = f.read()
    R = json.loads(raw)
    g = d(R.get("game"))
    tick = int(g.get("tick", 0))

    slug, new_settings = find_map(g.get("seed"), wanted)
    dbpath = maps.database(slug)
    db = open_database(dbpath)
    if db.execute("SELECT 1 FROM snapshots WHERE game_tick = ?", (tick,)).fetchone():
        print(f"{slug}: snapshot for tick {tick} already imported; nothing to do")
        return
    last = db.execute("SELECT MAX(game_tick) FROM snapshots").fetchone()[0]
    if last and tick < last:
        print(f"warning: this report is from {tick / 216000:.1f} h, earlier than the last snapshot ({last / 216000:.1f} h). Is it from an old save?")

    res = d(R.get("research"))
    written = datetime.fromtimestamp(os.path.getmtime(report), timezone.utc).astimezone().isoformat(timespec="seconds")
    cur = db.execute(
        "INSERT INTO snapshots (game_tick, hours_played, report_written_at, imported_at, game_version, research, research_progress, research_queue, error_count, raw_json) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (tick, round(int(g.get("ticks_played", tick)) / 216000, 2), written, datetime.now().astimezone().isoformat(timespec="seconds"),
         d(g.get("mods")).get("base"), res.get("current"), res.get("progress"), json.dumps(lst(res.get("queue"))), len(lst(R.get("errors"))), raw))
    sid = cur.lastrowid
    for key, val in (("research_tech", res.get("tech")), ("rocket", R.get("rocket")), ("launches", R.get("launches"))):
        if isinstance(val, dict):
            db.execute("INSERT INTO extras VALUES (?,?,?)", (sid, key, json.dumps(val, sort_keys=True)))
    for u in lst(R.get("unautomated")):
        if isinstance(u, dict):
            db.execute("INSERT INTO unautomated VALUES (?,?,?,?)", (sid, u.get("recipe"), u.get("product"), u.get("category")))
    for i, q in enumerate(lst(res.get("queue_cost")), 1):
        insert(db, "research_queue", sid, i, q.get("name"), q.get("level"), q.get("units"), q.get("unit_seconds"), q.get("progress"), js(q.get("packs")))
    for p in lst(R.get("players")):
        for item, cnt in d(p.get("inventory")).items():
            insert(db, "player_items", sid, p.get("index"), p.get("surface"), item, cnt)
        if p.get("armor"):
            for item, cnt in (d(p.get("equipment")) or {None: None}).items():
                insert(db, "player_equipment", sid, p.get("index"), p["armor"], item, cnt)
    for t in lst(d(res.get("tech")).get("available")):
        insert(db, "available_research", sid, t.get("name"), t.get("level"), t.get("units"), t.get("unit_seconds"), t.get("trigger"), js(t.get("packs")))

    for S in lst(R.get("surfaces")):
        sn = S.get("name")
        P = d(S.get("platform"))
        db.execute("INSERT INTO surfaces VALUES (?,?,?,?,?,?,?,?)",
                   (sid, sn, S.get("planet"), P.get("name"), P.get("state"), S.get("pollution"), S.get("evolution"), S.get("accumulator_charge")))
        for kind in ("items", "fluids"):
            for item, v in d(S.get(kind)).items():
                db.execute("INSERT INTO item_rates VALUES (?,?,?,?,?,?,?,?)",
                           (sid, sn, kind[:-1], item, v.get("prod_10m"), v.get("cons_10m"), v.get("prod_1h"), v.get("cons_1h")))
        for c in lst(S.get("crafting")):
            st = d(c.get("status"))
            sp = d(c.get("sample_starved"))
            db.execute("INSERT INTO crafting VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (sid, sn, c.get("recipe"), c.get("machine"), c.get("machine_quality"), c.get("count"),
                        st.get("working", 0), sum(st.get(k, 0) for k in STARVED), st.get("full_output", 0),
                        js(st), js(c.get("missing")), js(c.get("out_per_min_max")), js(c.get("in_per_min_max")), js(c.get("modules")),
                        c.get("avg_productivity"), c.get("avg_beacons"), c.get("crafts_per_min_max"), sp.get("x"), sp.get("y"), c.get("finished")))
            for x in lst(c.get("places")):
                insert(db, "machine_places", sid, sn, c.get("recipe"), c.get("machine"), c.get("machine_quality"),
                       x.get("x"), x.get("y"), x.get("count"), x.get("working"), x.get("finished"))
        for m in lst(S.get("mining")):
            st = d(m.get("status"))
            db.execute("INSERT INTO mining VALUES (?,?,?,?,?,?,?,?,?)",
                       (sid, sn, m.get("drill"), m.get("resource"), m.get("quality"), m.get("count"), st.get("working", 0), js(st), m.get("avg_productivity")))
            for ch in lst(m.get("chunks")):
                if isinstance(ch, dict):
                    db.execute("INSERT INTO drill_chunks VALUES (?,?,?,?,?,?,?)", (sid, sn, m.get("resource"), m.get("drill"), ch.get("x"), ch.get("y"), ch.get("count")))
        for o in lst(S.get("other")):
            db.execute("INSERT INTO entities VALUES (?,?,?,?,?,?,?)",
                       (sid, sn, o.get("type"), o.get("name"), o.get("quality"), o.get("count"), js(o.get("status"))))
        L = S.get("labs")
        if isinstance(L, dict):
            insert(db, "labs", sid, sn, L.get("count"), js(L.get("status")), js(L.get("missing")), json.dumps(lst(L.get("research_needs"))),
                   None if L.get("modules") is None else js(L["modules"]), L.get("module_slots"), L.get("units_per_min_max"),
                   js(L.get("packs_per_min_max")), L.get("avg_productivity"))
        for N in lst(S.get("electric")):
            db.execute("INSERT INTO power VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                       (sid, sn, N.get("id"), N.get("input_total") or 0, N.get("output_total") or 0,
                        js(N.get("input")), js(N.get("output")),
                        N.get("max_production"), N.get("demand"), N.get("satisfaction"), N.get("peak_1h"), N.get("average_1h")))
        for i, N in enumerate(lst(S.get("logistics")), 1):
            insert(db, "robot_networks", sid, sn, i, N.get("roboports"), N.get("logistic_total"), N.get("logistic_idle"),
                   N.get("construction_total"), N.get("construction_idle"), N.get("charging"), N.get("waiting_to_charge"),
                   json.dumps(N["longest_queue"]) if N.get("longest_queue") else None)
            for item, cnt in d(N.get("contents")).items():
                db.execute("INSERT INTO robot_network_contents VALUES (?,?,?,?,?)", (sid, sn, i, item, cnt))
        for E in lst(S.get("storage")):
            for inv in lst(E.get("inventories")):
                items = d(inv.get("contents")) or {None: None}
                for item, cnt in items.items():
                    db.execute("INSERT INTO storage_contents VALUES (?,?,?,?,?,?,?,?)",
                               (sid, sn, E.get("name"), inv.get("name"), inv.get("slots"), inv.get("empty_slots"), item, cnt))
        for O in lst(S.get("ore")):
            db.execute("INSERT INTO ore VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (sid, sn, O.get("resource"), O.get("tiles"), O.get("amount"), O.get("drills"), int(bool(O.get("infinite"))),
                        O.get("avg_yield_pct"), js(O.get("buckets")), json.dumps(lst(O.get("lowest")))))
        if isinstance(S.get("defense"), dict):
            db.execute("INSERT INTO defense VALUES (?,?,?)", (sid, sn, json.dumps(S["defense"], sort_keys=True)))
        def tgt(t):
            t = d(t)
            return (t.get("name") + (f" ({t['recipe']})" if t.get("recipe") else "")) if t.get("name") else None
        for c in lst(d(S.get("circuit_controlled")).get("entities")):
            if isinstance(c, dict):
                db.execute("INSERT INTO circuit_controlled VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                           (sid, sn, c.get("name"), c.get("type"), c.get("recipe"), c.get("status"), c.get("mode"), c.get("condition"),
                            c.get("x"), c.get("y"), tgt(c.get("pickup")), tgt(c.get("drop"))))
                if "wires" in c:
                    w = c.get("wires")
                    db.execute("INSERT INTO circuit_wires VALUES (?,?,?,?,?,?,?,?,?,?)",
                               (sid, sn, c.get("name"), c.get("x"), c.get("y"), c.get("condition"), c.get("status"),
                                0 if w == "none" else 1, json.dumps(c.get("signal_values")), None if w == "none" else json.dumps(w)))
        for r in lst(S.get("circuit_roboports")):
            if isinstance(r, dict):
                db.execute("INSERT INTO circuit_roboports VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                           (sid, sn, r.get("x"), r.get("y"), None if r.get("read_items") is None else str(r.get("read_items")),
                            None if r.get("read_robot_stats") is None else int(bool(r.get("read_robot_stats"))),
                            r.get("available_logistic_signal"), r.get("total_logistic_signal"),
                            r.get("available_construction_signal"), r.get("total_construction_signal"), json.dumps(r.get("wires"))))
        for u in lst(d(S.get("unmet_requests")).get("items")):
            if isinstance(u, dict):
                insert(db, "unmet_requests", sid, sn, u.get("item"), u.get("chests_short"), u.get("short"), u.get("network_stock"), u.get("on_the_way"))
        RS = S.get("reserves")
        if isinstance(RS, dict):
            for it in lst(RS.get("items")):
                if isinstance(it, dict):
                    db.execute("INSERT INTO reserves VALUES (?,?,?,?)", (sid, sn, it.get("item"), it.get("count")))
        SH = S.get("ship")
        if isinstance(SH, dict):
            th, tu = d(SH.get("thrusters")), d(SH.get("turrets"))
            db.execute("INSERT INTO ships VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (sid, sn, P.get("name"), SH.get("foundation_tiles"), SH.get("width"), SH.get("height"),
                        th.get("count"), tu.get("count"), tu.get("low_ammo"), json.dumps({"platform": P, "ship": SH}, sort_keys=True)))
        N = S.get("nuclear")
        if isinstance(N, dict):
            rs = lst(N.get("reactors"))
            bonuses = [r.get("neighbour_bonus") for r in rs if isinstance(r, dict) and r.get("neighbour_bonus") is not None]
            db.execute("INSERT INTO nuclear VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       (sid, sn, len(rs), min(bonuses) if bonuses else None, N.get("min_reactor_temp"), N.get("heat_mw"),
                        d(N.get("heat_exchangers")).get("max_mw"), N.get("turbine_max_mw"), N.get("limit_mw"), json.dumps(N, sort_keys=True), N.get("heat_mw_full")))

        # The sections below are missing from reports made by older versions of the script.
        for table, key, names in (("combat", "combat", ("killed", "lost")), ("built", "built", ("built", "removed")),
                                  ("pollution_sources", "pollution_sources", ("made", "absorbed"))):
            for name, v in d(S.get(key)).items():
                insert(db, table, sid, sn, name, *(v.get(f"{side}{window}", 0) for side in names for window in ("", "_1h")))
        for kind in ("items", "fluids"):
            for item, v in d(d(S.get("totals")).get(kind)).items():
                insert(db, "item_totals", sid, sn, kind[:-1], item, v.get("made"), v.get("used"))
        for x in lst(S.get("outputs")):
            insert(db, "output_chests", sid, sn, x.get("recipe"), x.get("item"), x.get("machines"), x.get("capped"), x.get("held"), x.get("room"), json.dumps(lst(x.get("chests"))), x.get("room_uncapped"))
        for x in lst(S.get("tank_groups")):
            insert(db, "tank_groups", sid, sn, x.get("fluid"), x.get("tanks"), x.get("amount"), x.get("capacity"), x.get("x1"), x.get("y1"), x.get("x2"), x.get("y2"), js(x.get("feeds")))
        for x in lst(d(S.get("defense")).get("turret_areas")):
            insert(db, "turret_areas", sid, sn, x.get("x"), x.get("y"), x.get("turrets"), x.get("kills"))
        hours = tick / 216000
        for item, lines in d(d(S.get("history")).get("items")).items():
            for size, points in d(lines).items():
                size = int(size.rstrip("h"))
                for i, v in enumerate(lst(points)):
                    insert(db, "production_history", sid, sn, item, size, round(max(hours - (i + 1) * size, 0), 2), round(hours - i * size, 2), v)
        for q in lst(S.get("quality")):
            insert(db, "quality_items", sid, sn, q.get("item"), q.get("quality"), q.get("made"), q.get("used"), q.get("made_1h"), q.get("used_1h"))
        for x in lst(S.get("tanks")):
            insert(db, "tanks", sid, sn, x.get("fluid"), x.get("tanks"), x.get("amount"), x.get("capacity"), x.get("systems"), x.get("system_amount"), x.get("system_capacity"))
        for x in lst(d(S.get("patches")).get("nearest")):
            insert(db, "ore_patches", sid, sn, x.get("resource"), x.get("x"), x.get("y"), x.get("distance"), x.get("amount"),
                   x.get("tiles"), x.get("chunks"), x.get("mined_chunks"), x.get("yield_pct"))
        for x in lst(d(S.get("belts")).get("items")):
            insert(db, "belts", sid, sn, x.get("item"), x.get("belt"), x.get("lanes"), x.get("full_lanes"), x.get("count"))
        H = S.get("heating")
        if isinstance(H, dict):
            hp = d(H.get("heat_pipes"))
            insert(db, "heating", sid, sn, H.get("frozen"), js(H.get("by_name")), json.dumps(lst(H.get("hotspots"))),
                   hp.get("count"), hp.get("under_30"), hp.get("min_temp"), hp.get("max_temp"))
        for item, x in d(S.get("spoilage")).items():
            insert(db, "spoilage", sid, sn, item, x.get("count"), x.get("avg_pct"), x.get("worst_pct"), x.get("over_90_pct"), x.get("first_spoils_in_min"), js(x.get("where")))
        for x in lst(S.get("silos")):
            insert(db, "silos", sid, sn, x.get("x"), x.get("y"), x.get("status"), x.get("parts"))
        T = d(S.get("trains"))
        for x in lst(T.get("trains")):
            insert(db, "trains", sid, sn, x.get("id"), x.get("state"), x.get("group"), x.get("stop"), x.get("locomotives"), x.get("cargo_wagons"),
                   x.get("fluid_wagons"), x.get("x"), x.get("y"), json.dumps(lst(x.get("route"))), js(x.get("cargo")), js(x.get("fuel")))
        for x in lst(T.get("stops")):
            insert(db, "train_stops", sid, sn, x.get("name"), x.get("stops"), x.get("trains"), x.get("limit"), js(x.get("status")))
        for x in lst(d(S.get("combinators")).get("list")):
            insert(db, "combinators", sid, sn, x.get("type"), x.get("x"), x.get("y"), x.get("does"), x.get("description"))

    db.commit()
    if new_settings:
        # Only now, so that a failed import doesn't tie the map to this seed.
        maps.save(slug, new_settings)
        print(f"{slug}: stored map seed {new_settings['seed']}")
    n = db.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]
    print(f"imported snapshot {sid} (tick {tick}, {round(tick / 216000, 1)} h) into maps/{slug}; {n} snapshot(s) total")


if __name__ == "__main__":
    main()
