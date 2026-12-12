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
CREATE VIEW IF NOT EXISTS v_science AS
  SELECT s.id AS snapshot_id, s.hours_played, r.item, r.prod_10m, r.cons_10m, r.prod_1h, r.cons_1h
  FROM item_rates r JOIN snapshots s ON s.id = r.snapshot_id
  WHERE r.kind = 'item' AND r.item LIKE '%science-pack';
CREATE VIEW IF NOT EXISTS v_starved AS
  SELECT s.id AS snapshot_id, s.hours_played, c.surface, c.recipe, c.machine, c.count, c.starved, c.missing_json, c.sample_x, c.sample_y
  FROM crafting c JOIN snapshots s ON s.id = c.snapshot_id
  WHERE c.starved > 0;
"""

STARVED = ("item_ingredient_shortage", "no_ingredients", "fluid_ingredient_shortage")


def d(x):
    """Factorio's table_to_json writes empty tables as [], so normalise to dict."""
    return x if isinstance(x, dict) else {}


def lst(x):
    return x if isinstance(x, list) else ([] if not x else [x])


def js(x):
    return json.dumps(d(x) if not isinstance(x, list) else x, sort_keys=True)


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
    db = sqlite3.connect(dbpath)
    db.executescript(SCHEMA)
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
    for key, val in (("research_tech", res.get("tech")), ("rocket", R.get("rocket"))):
        if isinstance(val, dict):
            db.execute("INSERT INTO extras VALUES (?,?,?)", (sid, key, json.dumps(val, sort_keys=True)))
    for u in lst(R.get("unautomated")):
        if isinstance(u, dict):
            db.execute("INSERT INTO unautomated VALUES (?,?,?,?)", (sid, u.get("recipe"), u.get("product"), u.get("category")))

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
            db.execute("INSERT INTO crafting VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (sid, sn, c.get("recipe"), c.get("machine"), c.get("machine_quality"), c.get("count"),
                        st.get("working", 0), sum(st.get(k, 0) for k in STARVED), st.get("full_output", 0),
                        js(st), js(c.get("missing")), js(c.get("out_per_min_max")), js(c.get("in_per_min_max")), js(c.get("modules")),
                        c.get("avg_productivity"), c.get("avg_beacons"), c.get("crafts_per_min_max"), sp.get("x"), sp.get("y")))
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
            db.execute("INSERT INTO labs VALUES (?,?,?,?,?,?)",
                       (sid, sn, L.get("count"), js(L.get("status")), js(L.get("missing")), json.dumps(lst(L.get("research_needs")))))
        for N in lst(S.get("electric")):
            db.execute("INSERT INTO power VALUES (?,?,?,?,?,?,?)",
                       (sid, sn, N.get("id"), N.get("input_total") or 0, N.get("output_total") or 0,
                        js(N.get("input")), js(N.get("output"))))
        for i, N in enumerate(lst(S.get("logistics")), 1):
            db.execute("INSERT INTO robot_networks VALUES (?,?,?,?,?,?,?,?)",
                       (sid, sn, i, N.get("roboports"), N.get("logistic_total"), N.get("logistic_idle"), N.get("construction_total"), N.get("construction_idle")))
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
                db.execute("INSERT INTO unmet_requests VALUES (?,?,?,?,?,?)",
                           (sid, sn, u.get("item"), u.get("chests_short"), u.get("short"), u.get("network_stock")))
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
            db.execute("INSERT INTO nuclear VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (sid, sn, len(rs), min(bonuses) if bonuses else None, N.get("min_reactor_temp"), N.get("heat_mw"),
                        d(N.get("heat_exchangers")).get("max_mw"), N.get("turbine_max_mw"), N.get("limit_mw"), json.dumps(N, sort_keys=True)))

    db.commit()
    if new_settings:
        # Only now, so that a failed import doesn't tie the map to this seed.
        maps.save(slug, new_settings)
        print(f"{slug}: stored map seed {new_settings['seed']}")
    n = db.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]
    print(f"imported snapshot {sid} (tick {tick}, {round(tick / 216000, 1)} h) into maps/{slug}; {n} snapshot(s) total")


if __name__ == "__main__":
    main()
