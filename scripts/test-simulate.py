"""Test simulate.py.

Usage:
    scripts/test-simulate.py              the story, with an invented simulation. Needs only Python
    scripts/test-simulate.py --game       also in the real game, on small maps made for it. Takes about a minute
    scripts/test-simulate.py --game ore   only that map

The maps come from test/benchmarks.lua. They are made new in a temporary folder every time, so your own
saves are never used. What happens on each can be worked out by hand, and that is what is checked.
"""
import concurrent.futures
import copy
import json
import pathlib
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import maps
import page
import report
import simulate

MINUTES = 20


def fail(text):
    sys.exit(f"FAILED: {text}")


def same(what, got, expected):
    if got != expected:
        fail(f"{what}: expected {expected!r}, got {got!r}")


def near(what, got, expected, off=0.05):
    if got is None or abs(got - expected) > off * expected:
        raise AssertionError(f"{what}: expected about {expected}, got {got}")


def has(what, result, *texts):
    """Every text is in the story."""
    told = "\n".join(f"{title}\n" + "\n".join(lines) for title, lines in simulate.story(result))
    for text in texts:
        if text not in told:
            raise AssertionError(f"{what}: the story doesn't say {text!r}:\n{told}")


# ---------------------------------------------------------------- without the game

def invented():
    """An hour in which a drill runs dry, gears run out and a ship is lost. What a healthy factory does is in it too."""
    samples = []
    for minute in range(0, 61, 5):
        late = minute >= 30
        samples.append({
            "minute": minute, "research": {"current": "automation", "progress": 0.5, "queue": 1} if minute < 45 else {"progress": 0, "queue": 0},
            "surfaces": {"nauvis": {
                "made": {"iron-ore": 30 * min(minute, 30), "copper-ore": 30 * minute, "stone": 60 * min(minute, 20)}, "used": {"iron-gear-wheel": 10 * minute}, "fluids_made": {}, "fluids_used": {},
                "stored": {"iron-gear-wheel": max(0, 400 - 10 * minute), "wood": 100, "coal": 1000 - 2 * minute},
                "machines": {f"electric-mining-drill|iron-ore|{'no_minable_resources' if late else 'working'}": 1, "electric-mining-drill|copper-ore|working": 1,
                             f"electric-mining-drill|stone|{'waiting_for_space_in_destination' if late else 'working'}": 2, "lab||working": 1},
                "tanks": {}, "accumulators": {"count": 2, "charge": max(0, 1 - minute / 50)}}}})
        samples[-1]["surfaces"]["nauvis"]["finished_drills"] = [[1.5, 2.5, "electric-mining-drill"]] + ([[10.5, -20.5, "electric-mining-drill"]] if late else [])
    for s, amount in ((samples[0], 900), (samples[-1], 0)):
        s["surfaces"]["nauvis"]["ore"] = {"iron-ore": amount, "copper-ore": 10 ** 7 - 60 * s["minute"]}
    ship = [{"minute": m / 2, "state": "on_the_path", "tiles": 100 - m, "buildings": 20, "turrets": 2, "rounds": max(0, 50 - m), "empty": 2 if m >= 50 else 0} for m in range(60)]
    return {"minutes": 60, "save": "invented", "saved": "2026-01-01 12:00", "done": True, "samples": samples, "ships": {"platform-1": {"name": "Lost ship <b>", "log": ship}}, "errors": {}, "killed": {},
            "lost": {"nauvis|stone-wall": 2, "nauvis|land-mine": 5}, "rebuilt": {"nauvis|land-mine": 5},
            "events": [{"minute": 12, "what": "lost", "name": "stone-wall", "surface": "nauvis", "x": 5, "y": 6.5}, {"minute": 13, "what": "lost", "name": "stone-wall", "surface": "nauvis", "x": 6, "y": 6.5},
                       *[{"minute": 14, "what": "lost", "name": "land-mine", "surface": "nauvis", "x": 1, "y": 1}] * 5,
                       *[{"minute": m, "what": "rocket launched", "surface": "nauvis"} for m in (3, 4, 50)],
                       {"minute": 1, "what": "ship", "ship": "platform-1", "name": "Lost ship <b>", "from": "waiting_at_station", "to": "on_the_path"}]}


def without_game():
    result = invented()
    told = simulate.timeline(result)
    same("timeline", told, [
        (1, "Lost ship <b> leaves"), (12, "Lost: stone wall x2, near [gps=5,6.5,nauvis]"), (25.0, "Lost ship <b> has no ammo left in its turrets"), (29.5, "Lost ship <b> is destroyed"),
        (30, "Drills out of ore: 1, at [gps=10.5,-20.5,nauvis]"),
        (40, "No iron gear wheel left in storage on nauvis"), (45, "Nothing left to research: the queue is empty"), (50, "Power on nauvis: the accumulators are empty")])
    # The stone drills stopped because their chests are full, which is no problem. Copper is steady.
    same("slowed", [(s[2], s[3], s[4], s[5]) for s in simulate.slowed(result)], [("iron-ore", 30, 0, "1 of 1 no_minable_resources")])
    same("running out", [s[1:] for s in simulate.running_out(result)], [("iron-gear-wheel", 400, 0, 40, None)])
    has("invented", result, "iron ore on nauvis: 0 of 900 left, all gone", "[gps=10.5,-20.5,nauvis]", "land mine x5 on nauvis, 5 built there", "destroyed, floor tiles 100 -> 41", "Rockets launched\nnauvis: 3")

    # Two ships with one name, of which one makes it to the end.
    twins = copy.deepcopy(result)
    first = twins["ships"]["platform-1"]
    twins["ships"]["platform-2"] = {"name": first["name"], "log": [{**s, "minute": 2 * s["minute"], "tiles": 100, "rounds": 50, "empty": 0} for s in first["log"]] + [{**first["log"][0], "minute": 60}]}
    twins["events"].append({**twins["events"][-1], "ship": "platform-2", "minute": 40})
    same("twin ships", [t for t in simulate.timeline(twins) if "ship" in t[1]], [
        (1, "Lost ship <b> (platform-1) leaves"), (25.0, "Lost ship <b> (platform-1) has no ammo left in its turrets"), (29.5, "Lost ship <b> (platform-1) is destroyed"),
        (40, "Lost ship <b> (platform-2) leaves")])
    older = copy.deepcopy(result)  # a file from before platforms had a key
    older["ships"] = {first["name"]: first["log"]}
    del older["events"][-1]["ship"]
    same("an older file", simulate.timeline(older), told)

    quiet = copy.deepcopy(result)
    for s in quiet["samples"]:
        s["research"] = {"current": "automation", "progress": s["minute"] / 100, "queue": 1}
        s["surfaces"]["nauvis"] = {**quiet["samples"][0]["surfaces"]["nauvis"], "made": {"copper-ore": 30 * s["minute"]}, "used": {}}
    quiet.update(events={}, ships={}, lost={}, rebuilt={})  # an empty list arrives as {}
    same("a quiet hour", simulate.story(quiet), [("What happens", ["Nothing breaks, runs out or stops"])])
    for s in quiet["samples"]:
        s["research"]["progress"] = 0.99
    has("stuck research", quiet, "No progress for 60 of 60 minutes", "automation at 99%", "working x1")

    faster = copy.deepcopy(quiet)
    for s in faster["samples"]:
        s["surfaces"]["nauvis"]["made"]["copper-ore"] *= 2
    same("what a change does", simulate.differences(quiet, faster), [("nauvis", "copper-ore", 30, 60)])
    science = copy.deepcopy(faster)
    for s in science["samples"]:
        s["surfaces"]["nauvis"]["made"].update({"chemical-science-pack": 2 * s["minute"], "wood": 500 * s["minute"], "coal": 5 * s["minute"]})
    same("science first, then what matters most", [d[1] for d in simulate.differences(quiet, science)], ["chemical-science-pack", "wood", "coal", "copper-ore"])
    same("no change", simulate.compared(quiet, quiet)[1], ["Nothing that shows in production"])

    shown = page.render(simulate.page_data(result, None))
    if "Lost ship <b>" in shown or "Lost ship \\u003cb>" not in shown or "No iron gear wheel left" not in shown:
        fail("the page must hold the story, with names that can't become HTML")
    both = simulate.page_data(quiet, faster)
    same("the page of a change", (both["change"]["lines"], both["change"]["story"][0]["title"], both["story"][0]["lines"]),
         (["copper ore on nauvis: 30 -> 60"], "What happens", ["Nothing breaks, runs out or stops"]))
    same("time in words", [simulate.span(m) for m in (45, 60, 90)], ["45 minutes", "hour", "1.5 hours"])
    files = simulate.recorder(60, 5, "game.speed = 1")
    if "@" in files["control.lua"].replace("\n", " ").split("filled in")[0] or files["change.lua"] != "return function()\ngame.speed = 1\nend\n":
        fail("the recorder isn't filled in")
    print("PASS: the story of an invented simulation")


# ---------------------------------------------------------------- in the game

def game_steady(r):
    near("iron ore a minute", simulate.average(simulate.series(r, "nauvis", "made", "iron-ore"), 0, MINUTES), 60)
    same("steady story", simulate.story(r)[0], ("What happens", ["Nothing breaks, runs out or stops"]))


def game_ore(r):
    same("ore mined", simulate.series(r, "nauvis", "made", "iron-ore")[-1][1], 300)
    (minute, *where), = simulate.new_finished_drills(r)
    near("minute the ore is gone", minute, 10, 0.1)
    same("the drill that finished", where, ["nauvis", 0.5, 0.5])
    has("ore", r, "iron ore on nauvis: 0 of 300 left, all gone", "Drills out of ore: 1, at [gps=0.5,0.5,nauvis]", "iron ore on nauvis: 30 -> 0.0")


def game_stock(r):
    same("gears made", simulate.series(r, "nauvis", "made", "iron-gear-wheel")[-1][1], 500)
    same("gears in the chest", simulate.series(r, "nauvis", "stored", "iron-gear-wheel")[-1][1], 500)
    same("plates left", simulate.series(r, "nauvis", "stored", "iron-plate")[-1][1], 0)
    has("stock", r, "No iron plate left in storage on nauvis", "iron plate on nauvis: 1,000 -> 0, gone after", "iron gear wheel on nauvis:", "item_ingredient_shortage")


def game_power(r):
    empty = next(m for m, _, text in simulate.power_trouble(r) if "accumulators" in text)
    if not 11 <= empty <= 12:  # the first measurement after 11.1 minutes
        raise AssertionError(f"the accumulators should be empty after 11 minutes, not {empty}")
    near("ore mined before the power fails", simulate.series(r, "nauvis", "made", "iron-ore")[-1][1], 333)
    has("power", r, "Power on nauvis: the accumulators are empty", "machines with too little or none: 1")


def game_research(r):
    same("research finished", [e["name"] for e in r["events"] if e["what"] == "research finished"], ["automation"])
    has("research", r, "Research finished: automation", "Nothing left to research")


def game_attack(r):
    same("chests lost", r["lost"], {"nauvis|wooden-chest": 4})
    has("attack", r, "Lost: wooden chest", "wooden chest x4 on nauvis")


def game_ship(r):
    (name, log), = simulate.ships(r).values()
    same("the ship's name", name, "Test ship")
    if not any(s["state"] == "on_the_path" for s in log):
        raise AssertionError(f"the ship never left: {log[:3]}")
    if not (simulate.ship_lost(r, log) or log[-1]["tiles"] < log[0]["tiles"]):
        raise AssertionError("asteroids didn't damage a ship without turrets")
    has("ship", r, "Test ship leaves", "no gun turrets")


BENCHMARKS = {"steady": game_steady, "ore": game_ore, "stock": game_stock, "power": game_power, "research": game_research, "attack": game_attack, "ship": game_ship}
# A third drill next to the two of "steady": half as much ore again.
CHANGE = """
local s = game.surfaces.nauvis
for x = -1, 1 do for y = -1, 1 do s.create_entity{name = "iron-ore", position = {8.5 + x, 8.5 + y}, amount = 100000} end end
s.create_entity{name = "electric-mining-drill", position = {8.5, 8.5}, direction = defines.direction.north, force = "player"}
s.create_entity{name = "steel-chest", position = {8.5, 6.5}, force = "player"}
"""


def has_space_age(game):
    return (pathlib.Path(game[1]) / "space-age").is_dir()


def make_map(name, game, folder):
    """A new save with one factory from test/benchmarks.lua on it."""
    exe, data, version = game
    home = folder / name
    mod = home / "mods" / "factory-benchmark_0.0.1"
    mod.mkdir(parents=True)
    (mod / "control.lua").write_text((maps.ROOT / "test" / "benchmarks.lua").read_text(encoding="utf-8").replace("@BENCHMARK@", name), encoding="utf-8")
    (mod / "info.json").write_text(json.dumps({"name": "factory-benchmark", "version": "0.0.1", "title": "Benchmark", "author": "-", "factorio_version": version, "dependencies": ["base"]}), encoding="utf-8")
    extra = ["space-age", "quality", "elevated-rails"]
    (home / "mods" / "mod-list.json").write_text(json.dumps({"mods": [{"name": m, "enabled": True} for m in ["base", "factory-benchmark"] + (extra if has_space_age(game) else [])]}), encoding="utf-8")
    (home / "config.ini").write_text(f"[path]\nread-data={data}\nwrite-data={(home / 'data').as_posix()}\n", encoding="utf-8")
    (home / "data").mkdir()
    save = folder / f"{name}.zip"
    done = subprocess.run([exe, "--config", str(home / "config.ini"), "--mod-directory", str(home / "mods"), "--create", str(save), "--map-gen-seed", "1", "--disable-audio"],
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300, encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if done.returncode or not save.exists():
        raise AssertionError("the map couldn't be made:\n" + "\n".join(done.stdout.splitlines()[-8:]))
    return save


def in_game(wanted):
    game = report.installation()
    chosen = [n for n in wanted or BENCHMARKS if n != "ship" or has_space_age(game)]
    with tempfile.TemporaryDirectory(prefix="factory-benchmark-") as temp:
        folder = pathlib.Path(temp)

        def one(name):
            try:
                save = make_map(name, game, folder)
                result = simulate.run(save, game, MINUTES, 1)
                if result["errors"]:
                    raise AssertionError(f"not measured: {result['errors']}")
                BENCHMARKS[name](result)
                if name == "steady":
                    if simulate.run(save, game, MINUTES, 1)["samples"] != result["samples"]:
                        raise AssertionError("two simulations of one save differ")
                    changed = simulate.run(save, game, MINUTES, 1, CHANGE)
                    (_, item, before, after), = simulate.differences(result, changed)
                    same("changed item", item, "iron-ore")
                    near("ore before the change", before, 60)
                    near("ore after the change", after, 90)
                    for minutes in (600, 1):  # one that has to be stopped, and one that ends by itself before that
                        try:
                            simulate.run_all(save, minutes, 1, "error('on purpose')")
                            raise AssertionError("a change that fails must not be simulated")
                        except report.Failed as e:
                            if "on purpose" not in str(e):
                                raise AssertionError(f"the reason is missing: {e}") from None
                return None
            except (Exception, SystemExit) as e:  # same() exits. The other maps still get their turn
                return f"{name}: {type(e).__name__}: {e}"

        with concurrent.futures.ThreadPoolExecutor(4) as pool:  # each is a whole game, so not all at once
            problems = [p for p in pool.map(one, chosen) if p]
    if problems:
        fail("\n".join(problems))
    print(f"PASS: {len(chosen)} benchmark maps in the game: {', '.join(chosen)}" + ("" if wanted or "ship" in chosen else ". The ship needs Space Age, so it was left out"))


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and (args[0] != "--game" or set(args[1:]) - set(BENCHMARKS)):
        sys.exit(__doc__)
    without_game()
    if args:
        in_game(args[1:])
