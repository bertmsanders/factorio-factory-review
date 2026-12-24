# Report data

What each table in `maps/<slug>/factory-history.sqlite` holds, how to query it, and the traps. Contents: [Tables](#tables), [Queries](#queries), [Traps](#traps).

Every table has `snapshot_id`; most have `surface` (`nauvis`, `platform-1`, ...). Columns ending in `_json` hold JSON text. `snapshots.raw_json` keeps the whole report, so anything not in a table is still there. Tables and columns marked * are empty for reports made before they were added.

## Tables

| Table | Holds |
|---|---|
| `snapshots` | One row per report: game tick, hours played, research and its queue, error count, `raw_json` |
| `surfaces` | Pollution, evolution and accumulator charge (0 to 1) per planet; state of each platform |
| `item_rates` | Made and used per minute, over 10 minutes and 1 hour. `kind` is `item` or `fluid` |
| `crafting` | Machines grouped by recipe and type: working, starved, output full, every status, missing ingredients, modules, maximum rates, and where one starved example is. `finished`*: crafts those machines have ever finished |
| `machine_places`* | Where the machines of each `crafting` row are. Up to 6 machines: one row each. More: one row per chunk, with the middle of the chunk as its position |
| `output_chests`* | What assemblers put into chests, by recipe. `capped`: machines with a condition on them, or on every inserter that fills a chest from them. They may also feed belts or other machines. `held` and `room`: how many are in all the chests, and how many more fit. `room_uncapped`*: the same for the chests that a machine without a condition fills, so how many more those make. Empty for reports made before mod version 0.3.1 |
| `item_totals`* | Made and used since the start of the game. Subtract two snapshots for exact averages |
| `labs` | Lab statuses, missing packs, packs the current research needs. *Modules and slots, and the most units and packs a minute the labs could use |
| `research_queue`* | Units, time and packs for each research in the queue, and how far it is |
| `available_research`* | What can be researched now, with its cost. `trigger_type`: unlocked by doing something, not with packs |
| `mining`, `drill_chunks`, `ore` | Drills by resource, where they are, and ore left under them |
| `power` | Watts used and made per network, by type of building. *Most that could be made, share of demand met (`satisfaction`, 1 = all), peak and average of the last hour |
| `production_history`* | Made per minute over time, from the game's own graphs, for the main items. Goes back to before the first report. `hours_per_point` is 1, 5, 25 or 100 |
| `quality_items`* | Items made and used above normal quality |
| `tanks`* | Fluid in storage tanks, and in the whole pipe system they're part of. `(empty)` counts tanks with nothing in them |
| `tank_groups`* | Storage tanks that are joined, the corners of the area they cover, and the turrets, turbines and drills on the same pipes |
| `belts`* | What's on the belts, by item and type of belt. A lane is one side of one belt tile |
| `ore_patches`* | Every ore patch on the explored map (nearest 150), its distance from the base, and how many of its chunks have drills. `mined_chunks = 0`: nothing mines it |
| `built`*, `combat`* | Buildings placed and removed; enemies killed and buildings lost. Totals since the start, and the last hour |
| `pollution_sources`* | Pollution made by type of building, and what absorbed it |
| `entities` | Count and status of everything else: turbines, inserters, turrets, roboports, beacons |
| `nuclear` | Reactors, exchangers, turbines and the plant's limit. *`heat_full_mw`: heat with every reactor burning. Heating towers aren't in it: see `entities`. Detail in `data_json` |
| `robot_networks`, `robot_network_contents` | Robots total and idle, *charging and waiting to charge, and stock in each network |
| `storage_contents` | Landing pad and platform hubs |
| `reserves` | Plain chests, which robots can't see (e.g. silo reserves) |
| `unmet_requests` | Requester and buffer chests below their minimum, with network stock and *how much robots are already bringing |
| `circuit_controlled` | Every machine and inserter with a condition, the condition, and what an inserter takes from and drops into |
| `circuit_wires` | For wire conditions: the live signal values. `wired = 0` means no wire, so the game ignores the condition |
| `circuit_roboports` | What wired roboports send, and on which signals |
| `combinators`* | What each combinator does, as text, with its description |
| `trains`*, `train_stops`* | Every train with its state, route, cargo and fuel; stops by name with their limit |
| `spoilage`* | Items that can spoil: how far gone, how many are over 90%, when the first one goes, and where they are |
| `heating`* | Frozen buildings and the temperature of heat pipes, only on planets where things freeze |
| `silos`* | Rocket parts and status of each silo |
| `player_items`* | What each player carries. Players are numbered, not named |
| `player_equipment`* | The armor each player wears, and what is fitted in it |
| `defense` | Damage, ghosts, turret problems and nearby nests |
| `turret_areas`* | Turrets and their kills per area of 64 x 64 tiles, since they were built. Subtract two snapshots to see where attacks come now |
| `ships` | Platform size, thrusters, turrets, tanks |
| `unautomated` | Unlocked recipes no machine is set to |
| `extras` | `research_tech` (what's researched) `rocket` (items per rocket), and `launches`* (rockets launched and what they carried) |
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
-- share of time machines really worked between two reports (compare.py prints this)
SELECT b.recipe, b.machine, (b.finished - a.finished) / (b.crafts_per_min_max * (1 + b.avg_productivity) * (t.game_tick - s.game_tick) / 3600.0)
FROM crafting a JOIN crafting b USING (surface, recipe, machine, machine_quality, count)
JOIN snapshots s ON s.id = a.snapshot_id JOIN snapshots t ON t.id = b.snapshot_id
WHERE a.snapshot_id = 1 AND b.snapshot_id = 2 ORDER BY 3 DESC;
-- an item's growth since the start, from the latest report
SELECT from_hour, to_hour, made_per_min FROM production_history
WHERE snapshot_id = 2 AND surface = 'nauvis' AND item = 'plastic-bar' AND hours_per_point = 5 ORDER BY to_hour;
-- one item's history
SELECT snapshot_id, prod_10m, cons_10m, prod_1h, cons_1h FROM item_rates WHERE item = 'plastic-bar' AND surface = 'nauvis';
```

## Traps

- **10 minutes or 1 hour:** use 10-minute rates for "now" and 1-hour rates for anything that runs in bursts, such as fuel cells. If the two differ a lot, something changed recently.
- **Status is one moment.** A machine counted as starved may only be between deliveries. Check it against the rates, or against the real use that `compare.py` prints, before calling it a problem.
- **`crafts_per_min_max` counts crafts, not items, and leaves out productivity.** Use `max_out_json` for items. Chemical science, for example, makes 2 packs per craft.
- **Finished crafts include the extra ones from productivity,** so divide by the maximum with productivity in it, as the query above does. A machine that changed recipe takes its count with it, so `compare.py` skips groups where a machine was added, removed or moved. The query above only checks their number.
- **`avg_productivity` includes research** that makes a recipe more productive, such as steel. Reports made before mod version 0.2.1 leave it out: steel's `max_out_json` is too low there, and its real use too high.
- **A group can hide a split.** Two blocks with the same recipe and machine are one row in `crafting`. `machine_places` tells them apart, and `compare.py` lists groups where some machines do far more than others.
- **No condition doesn't mean no limit.** An assembler also stops when its output chest is full: see `room_uncapped` in `output_chests`. And a condition doesn't mean a low limit, so check its number.
- **Who used a material is worked out from finished crafts,** in `compare.py`. It leaves out machines that were built, removed, upgraded or given another recipe between the reports, and lists them under the table. A recipe with machines in that list used more than it says.
- **Reports made before mod version 0.3.1 miss a few things.** Requests ignore the multiplier of their group, the power peak leaves out buildings above normal quality, heating towers count as nuclear reactors, and an assembler counts as capped if just one of its inserters is.
- **Mined ore isn't all taken from the ground.** A big drill takes half, and a better one less. `drain` in the `mining` section of `raw_json` says how much, for hours of ore left. Older reports don't have it, so hours for big drills read too low there.
- **Networks can change places between reports,** so `network_idx` isn't a name. `oldest_roboport` in the `logistics` section of `raw_json` tells them apart.
- **`missing_json` is a count of machines** short of each ingredient, not an amount.
- **`heat_mw` is low between fuel cells,** because a reactor's neighbour bonus only counts while its neighbours burn. Use `heat_full_mw` for what the plant can do. `limit_mw` uses that too.
- **The oldest point of `production_history` is only partly covered** when the game is younger than the window, so it reads low. Points are averages, so a short stop shows as a dip.
- **A full belt lane may be moving or standing still.** Check whether what it feeds is short. On the inside of a bend a lane never counts as full, because fewer items fit.
- **`power` totals and `satisfaction` are for all networks joined by a power switch,** while the list of buildings is for one of them.
- **Not recorded:** what's on underground belts and splitters, signals inside combinators, and which pipe line a machine with a recipe or a pump is on.
- **Trains, spoilage, freezing and quality items were tested on ones a script made** in the real game, not in a factory that uses them. Check the first readings from one against the game.
- **Unmet requests include deliveries on their way.** Take `on_the_way` off `short` to see what's really missing. Zero `network_stock` is the sign of a real shortage.
- **Items built or picked up by hand** don't show in the production rates, so stock can jump without explanation.
- **A field the game no longer has goes missing without an error.** After a game update, check that readings such as missing fluids and thruster fuel still look right.
