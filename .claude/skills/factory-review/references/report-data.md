# Report data

What each table in `maps/<slug>/factory-history.sqlite` holds, how to query it, and the traps. Contents: [Tables](#tables), [Queries](#queries), [Traps](#traps).

Every table has `snapshot_id`; most have `surface` (`nauvis`, `platform-1`, ...). Columns ending in `_json` hold JSON text. `snapshots.raw_json` keeps the whole report, so anything not in a table is still there.

## Tables

| Table | Holds |
|---|---|
| `snapshots` | One row per report: game tick, hours played, research and its queue, error count, `raw_json` |
| `surfaces` | Pollution, evolution and accumulator charge (0 to 1) per planet; state of each platform |
| `item_rates` | Made and used per minute, over 10 minutes and 1 hour. `kind` is `item` or `fluid` |
| `crafting` | Machines grouped by recipe and type: working, starved, output full, every status, missing ingredients, modules, maximum rates, and where one starved example is |
| `labs` | Lab statuses, missing packs, packs the current research needs |
| `mining`, `drill_chunks`, `ore` | Drills by resource, where they are, and ore left under them |
| `power` | Watts used and made per network, by type of building |
| `entities` | Count and status of everything else: turbines, inserters, turrets, roboports, beacons |
| `nuclear` | Reactors, exchangers, turbines and the plant's limit. Detail in `data_json` |
| `robot_networks`, `robot_network_contents` | Robots total and idle, and stock in each network |
| `storage_contents` | Landing pad and platform hubs |
| `reserves` | Plain chests, which robots can't see (e.g. silo reserves) |
| `unmet_requests` | Requester and buffer chests below their minimum, with network stock |
| `circuit_controlled` | Every machine and inserter with a condition, the condition, and what an inserter takes from and drops into |
| `circuit_wires` | For wire conditions: the live signal values. `wired = 0` means no wire, so the game ignores the condition |
| `circuit_roboports` | What wired roboports send, and on which signals |
| `defense` | Damage, ghosts, turret problems and nearby nests |
| `ships` | Platform size, thrusters, turrets, tanks |
| `unautomated` | Unlocked recipes no machine is set to |
| `extras` | `research_tech` (what's researched) and `rocket` (items per rocket) |
| `v_science`, `v_starved` | Views: science rates, and starved machines, with hours played |

## Queries

Change the map folder as needed. This is for a Bash shell; on a Mac or Linux use `python3` instead of `py`:

```bash
py -I - <<'EOS'
import sqlite3
db = sqlite3.connect("maps/my-factory/factory-history.sqlite")
latest = db.execute("select max(id) from snapshots").fetchone()[0]
for row in db.execute("""select recipe, machine, count, starved, missing_json, sample_x, sample_y
                         from v_starved where snapshot_id = ? order by starved desc""", (latest,)):
    print(row)
EOS
```

```sql
-- science used per minute, across all snapshots
SELECT hours_played, item, round(cons_10m, 1) FROM v_science ORDER BY hours_played, item;
-- stock in robot networks
SELECT item, sum(count) FROM robot_network_contents WHERE snapshot_id = 2 GROUP BY item ORDER BY 2 DESC;
-- one item's history
SELECT snapshot_id, prod_10m, cons_10m, prod_1h, cons_1h FROM item_rates WHERE item = 'plastic-bar' AND surface = 'nauvis';
```

## Traps

- **10 minutes or 1 hour:** use 10-minute rates for "now" and 1-hour rates for anything that runs in bursts, such as fuel cells. If the two differ a lot, something changed recently.
- **Status is one moment.** A machine counted as starved may only be between deliveries. Check it against the rates before calling it a problem.
- **`crafts_per_min_max` counts crafts, not items, and leaves out productivity.** Use `max_out_json` for items. Chemical science, for example, makes 2 packs per craft.
- **A group can hide a split.** Two blocks with the same recipe and machine are one row, with one example position.
- **`missing_json` is a count of machines** short of each ingredient, not an amount.
- **Reactors read 40 MW each between fuel cells,** because the neighbour bonus only counts while they burn. `heat_mw` and `limit_mw` are then far too low.
- **Not recorded:** oil and gas tanks (only steam tanks are, and the tanks on a platform), modules in labs, combinator settings, belts and their contents, anything in the player's inventory or armor, and whether two pipe lines are connected.
- **Unmet requests include deliveries on their way.** Zero `network_stock` is the sign of a real shortage.
- **Items built or picked up by hand** don't show in the production rates, so stock can jump without explanation.
- **A field the game no longer has goes missing without an error.** After a game update, check that readings such as missing fluids and thruster fuel still look right.
