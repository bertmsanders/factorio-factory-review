"""Run a copy of your factory ahead in time, without opening the game, and tell what happens.

Usage:
    scripts/simulate.py                      the tracked map's save (not an autosave), one hour ahead
    scripts/simulate.py --minutes 120        longer. A big factory runs at about 10 times normal speed
    scripts/simulate.py --every 10           minutes between measurements (normally 5)
    scripts/simulate.py --map slug           the same, when several maps are tracked
    scripts/simulate.py --save "name"        one save: a name from Factorio's saves folder, or a path
    scripts/simulate.py --change file.lua    also run it with a change, and compare the two
    scripts/simulate.py --out file.json      keep the measurements
    scripts/simulate.py --read file.json     tell the story of measurements kept earlier
    scripts/simulate.py --page file.html     also make a page with charts
    scripts/simulate.py --page file.html --open      and open it

It runs a temporary copy of the save in a second Factorio that has no window, as report.py does.
Your save and achievements are never touched, and nothing is added to the map's history.

It is the real game, so belts, robots, biters and asteroids all behave as they would. But nobody is
playing: no one repairs, builds or reacts. Asteroids and attacks also depend on the moment, so a ship
that just makes it here may not in your game.
"""
import concurrent.futures
import json
import pathlib
import sys
import threading
import time
import webbrowser

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import maps
import report

# A machine in one of these has stopped because it isn't needed, or because somebody wants it to.
BY_CHOICE = {"full_output", "disabled_by_control_behavior", "disabled_by_script", "marked_for_deconstruction", "waiting_for_space_in_destination",
             "waiting_to_launch_rocket", "recipe_not_researched", "no_research_in_progress"}
NO_POWER = {"no_power", "low_power"}
FLYING = {"on_the_path"}


# ---------------------------------------------------------------- running

def recorder(minutes, every, change):
    """The files of the mod that runs in the copy."""
    text = (maps.ROOT / "simulate.lua").read_text(encoding="utf-8")
    for name, value in (("MINUTES", minutes), ("EVERY", every), ("CHANGE", "true" if change else "false")):
        text = text.replace(f"@{name}@", str(value))
    files = {"control.lua": text}
    if change:
        files["change.lua"] = f"return function()\n{change}\nend\n"
    return files


def run(save, game, minutes, every, change=None, still_running=None):
    """(what simulate.lua recorded, when the save was made)"""
    def watch(folder):
        try:
            problem = (folder / "change-failed.txt").read_text(encoding="utf-8")
        except OSError:
            problem = None  # no such file, so all is well
        if problem:
            raise report.Failed(f"the change didn't work, so nothing was simulated: {problem}")
        if still_running:
            still_running(folder)

    # 3 seconds more, because it starts on a tick divisible by 60. No game should be slower than half speed.
    text, saved = report.run_game(save, game, recorder(minutes, every, change), "simulation.json", minutes * 3600 + 180,
                                  timeout=600 + minutes * 120, still_running=watch)
    result = json.loads(text)
    if not result.get("done"):
        raise report.Failed("the game stopped before the end of the simulation")
    return {**result, "minutes": minutes, "save": save.stem, "saved": time.strftime("%Y-%m-%d %H:%M", time.localtime(saved / 1e9))}


def run_all(save, minutes, every, change):
    """Run the save as it is and, if there is a change, with it too, at the same time. Returns [results]."""
    game = report.installation()
    stop, at = threading.Event(), {}

    def watch(name):
        def still_running(folder):
            if stop.is_set():
                raise report.Failed("stopped")
            try:
                at[name] = float((folder / "progress.txt").read_text())
            except (OSError, ValueError):
                pass  # not there yet, or being written
        return still_running

    began, said = time.monotonic(), 0
    with concurrent.futures.ThreadPoolExecutor() as pool:
        jobs = [pool.submit(run, save, game, minutes, every, c, watch(i)) for i, c in enumerate([None, change] if change else [None])]
        try:
            while concurrent.futures.wait(jobs, timeout=1, return_when=concurrent.futures.FIRST_EXCEPTION).not_done:
                for j in jobs:
                    if j.done():
                        j.result()  # raises what went wrong. The other run is then stopped, and would only say that
                if time.monotonic() - began > said + 30:
                    said += 30
                    print(f"  {min(at.values(), default=0):.0f} of {minutes} minutes simulated", flush=True)
        finally:
            stop.set()  # also after Ctrl+C: the games have no window to close
        return [j.result() for j in jobs]


# ---------------------------------------------------------------- reading the measurements
# Lua writes an empty list and an empty table the same way, so both can arrive as {}.

def plain(name):
    return name.replace("-", " ")


def number(x):
    return f"{x:,.0f}" if abs(x) >= 10 else f"{x:.1f}"


def span(minutes):
    if minutes < 60:
        return f"{minutes} minutes"
    return "hour" if minutes == 60 else f"{minutes / 60:.3g} hours"


def hours(x):
    return "less than an hour" if x < 1 else f"about {x:.0f} hour{'s' if x >= 1.5 else ''}"


def some(what, n):
    """Names like "stone wall" and "copper ore" don't all take an s, so put the number behind."""
    return f"{plain(what)} x{n:,}"


def gps(x, y, surface):
    return f"[gps={x:g},{y:g},{surface}]"


def surfaces(result):
    return sorted({name for s in result["samples"] for name in s["surfaces"] or {}})


def series(result, surface, *path):
    """[(minute, value)] of one measurement. What a sample doesn't have counts as 0."""
    points = []
    for s in result["samples"]:
        value = (s["surfaces"] or {}).get(surface)
        if value is None:
            continue  # not there yet, or gone
        for key in path:
            value = value.get(key) if isinstance(value, dict) else None
        points.append((s["minute"], value or 0))
    return points


def names(result, surface, kind):
    return sorted({name for s in result["samples"] for name in ((s["surfaces"] or {}).get(surface) or {}).get(kind) or {}})


def rates(points):
    """[(minute, made a minute since the point before)] from a total that only grows."""
    return [(b[0], (b[1] - a[1]) / (b[0] - a[0])) for a, b in zip(points, points[1:]) if b[0] > a[0]]


def average(points, start, end):
    """Average rate between two minutes, from the total."""
    inside = [p for p in points if start <= p[0] <= end]
    if len(inside) < 2 or inside[-1][0] == inside[0][0]:
        return None
    return (inside[-1][1] - inside[0][1]) / (inside[-1][0] - inside[0][0])


def statuses(result, surface, makes, sample=-1):
    """{status: machines} for everything that makes this, in one sample."""
    found = {}
    for key, n in ((result["samples"][sample]["surfaces"].get(surface) or {}).get("machines") or {}).items():
        _, what, status = key.split("|")
        if what == makes:
            found[status] = found.get(status, 0) + n
    return found


# ---------------------------------------------------------------- the story

def slowed(result):
    """What is made much slower at the end: [(surface, kind, name, before, after, why)], biggest first.

    Left out: what stopped because the machines are full or switched off.
    """
    found, end = [], result["minutes"]
    for surface in surfaces(result):
        for kind in ("made", "fluids_made"):
            for name in names(result, surface, kind):
                points = series(result, surface, kind, name)
                before, after = average(points, 0, end / 4), average(points, end * 3 / 4, end)
                if before is None or after is None or before < 1 or after > before / 2:
                    continue
                now = statuses(result, surface, name)
                waiting = {s: n for s, n in now.items() if s not in BY_CHOICE and s != "working"}
                if now and not waiting:
                    continue
                why = max(waiting, key=waiting.get) if waiting else None
                found.append((surface, kind, name, before, after, f"{waiting[why]} of {sum(now.values())} {why}" if why else ""))
    return sorted(found, key=lambda f: f[4] - f[3])


def running_out(result):
    """Stock that is used faster than made: [(surface, name, start, end, minute it was gone, hours left)]."""
    found, simulated = [], result["minutes"] / 60
    for surface in surfaces(result):
        for name in names(result, surface, "stored"):
            points = series(result, surface, "stored", name)
            first, last = points[0][1], points[-1][1]
            used, made = series(result, surface, "used", name), series(result, surface, "made", name)
            # Robots and ships move things too. That isn't running out.
            if first < 50 or last > first * 0.8 or used[-1][1] - used[0][1] <= made[-1][1] - made[0][1]:
                continue
            gone = next((m for m, n in points if n < first * 0.02), None) if last < first * 0.02 else None
            left = None if gone is not None else last / ((first - last) / simulated)
            if left is None or left < 24:
                found.append((surface, name, first, last, gone, left))
    return sorted(found, key=lambda f: f[4] if f[4] is not None else 1e6 + f[5])


def ore_left(result):
    """[(surface, ore, start, end, hours left at this rate)], the first to run out first"""
    found = []
    first, last = result["samples"][0]["surfaces"], result["samples"][-1]["surfaces"]
    for surface, s in last.items():
        begin, end = (first.get(surface) or {}).get("ore") or {}, s.get("ore") or {}
        for name, amount in begin.items():
            left = end.get(name, 0)
            if left < amount:
                found.append((surface, name, amount, left, left / ((amount - left) / result["minutes"]) / 60))
    return sorted(found, key=lambda f: f[4])


def new_finished_drills(result):
    """Drills that ran out of ore during the simulation: [(minute it was first seen, surface, x, y)]"""
    found, known = [], set()
    for i, s in enumerate(result["samples"]):
        for surface, now in s["surfaces"].items():
            for x, y, _ in now.get("finished_drills") or []:
                if (surface, x, y) not in known:
                    known.add((surface, x, y))
                    if i:  # the ones from before are old news
                        found.append((s["minute"], surface, x, y))
    return found


def power_trouble(result):
    """[(minute, surface, text)]: when accumulators run empty, and when machines first lack power."""
    found = []
    for surface in surfaces(result):
        empty = next((m for m, c in charge(result, surface) if c < 0.05), None)
        if empty is not None:
            found.append((empty, surface, "the accumulators are empty"))
        for s in result["samples"][1:]:  # at the very start a power network may not have settled
            short = sum(n for key, n in ((s["surfaces"].get(surface) or {}).get("machines") or {}).items() if key.split("|")[2] in NO_POWER)
            if short:
                found.append((s["minute"], surface, f"machines with too little or none: {short}"))
                break
    return found


def charge(result, surface):
    return [(s["minute"], s["surfaces"][surface]["accumulators"]["charge"]) for s in result["samples"]
            if ((s["surfaces"] or {}).get(surface) or {}).get("accumulators")]


def ships(result):
    """{key: (name to show, measurements)} for each platform. Platforms with the same name get their number as well."""
    found = result["ships"] or {}
    # Files made before platforms had a key hold {name: measurements}.
    found = {key: {"name": key, "log": s} if isinstance(s, list) else s for key, s in found.items()}
    names_ = [s["name"] for s in found.values()]
    return {key: (s["name"] if names_.count(s["name"]) == 1 else f"{s['name']} ({key})", s["log"]) for key, s in found.items()}


def ship_lost(result, log):
    """Is the platform gone before the end? The last measurement of ships is up to half a minute earlier."""
    return log[-1]["minute"] < result["minutes"] - 1


def timeline(result):
    """[(minute, text)] of everything worth telling, in order. Losses are put together for each 5 minutes."""
    lines, groups = [], {}
    lost, rebuilt, platforms_ = result["lost"] or {}, result["rebuilt"] or {}, ships(result)
    for e in result["events"] or []:
        minute, what = e["minute"], e["what"]
        ship, log = platforms_.get(e.get("ship", e.get("name")), (e.get("name"), None)) if what == "ship" else (None, None)
        if log and ship_lost(result, log) and minute > log[-1]["minute"]:
            continue  # the game also changes the state of a ship that has just been destroyed
        if what == "lost" and rebuilt.get(f"{e['surface']}|{e['name']}", 0) >= 0.9 * lost[f"{e['surface']}|{e['name']}"]:
            continue  # robots keep up, such as with land mines. "Lost" still counts them
        slot = int(minute // 5)
        if what == "lost":
            groups.setdefault((slot, e["surface"]), []).append(e)
        elif what == "research finished":
            lines.append((minute, f"Research finished: {plain(e['name'])}"))
        elif what == "player died":
            lines.append((minute, "Your character died"))
        elif what == "ship" and e["to"] in FLYING and e["from"] not in FLYING:
            lines.append((minute, f"{ship} leaves"))
        elif what == "ship" and e.get("at") and e["from"] in FLYING:
            lines.append((minute, f"{ship} arrives at {plain(e['at'])}"))
    platforms = {name: s["platform"] for sample in result["samples"] for name, s in (sample["surfaces"] or {}).items() if s.get("platform")}
    for (_, surface), events in groups.items():
        kinds = {}
        for e in events:
            kinds[e["name"]] = kinds.get(e["name"], 0) + 1
        text = "Lost: " + ", ".join(some(n, k) for n, k in sorted(kinds.items(), key=lambda i: -i[1])[:4]) + (" and more" if len(kinds) > 4 else "")
        where = f"on {platforms[surface]}" if surface in platforms else "near"
        lines.append((events[0]["minute"], f"{text}, {where} {gps(events[0]['x'], events[0]['y'], surface)}"))
    dry = {}
    for minute, surface, x, y in new_finished_drills(result):
        dry.setdefault((minute, surface), []).append(gps(x, y, surface))
    lines += [(minute, f"Drills out of ore: {len(at)}, at {' '.join(at[:3])}" + (" and more" if len(at) > 3 else "")) for (minute, _), at in dry.items()]
    for surface, name, _, _, gone, _ in running_out(result):
        if gone is not None:
            lines.append((gone, f"No {plain(name)} left in storage on {surface}"))
    lines += [(m, f"Power on {surface}: {text}") for m, surface, text in power_trouble(result)]
    for name, log in platforms_.values():
        if ship_lost(result, log):
            lines.append((log[-1]["minute"], f"{name} is destroyed"))
        empty = next((s["minute"] for s in log if s["turrets"] and s["empty"] == s["turrets"]), None)
        if empty:  # not at minute 0: that isn't something that happens
            lines.append((empty, f"{name} has no ammo left in its turrets"))
    idle = next((s["minute"] for s in result["samples"] if not s["research"].get("current")), None)
    if idle:
        lines.append((idle, "Nothing left to research: the queue is empty"))
    return sorted(lines)


def longest_stay(log):
    """(minutes, where) of the longest time a platform waited somewhere, between two flights or until the end."""
    best, since = (0, None), None
    for s in log:
        if s.get("at") and (since is None or since[1] != s["at"]):
            since = (s["minute"], s["at"])
        elif not s.get("at"):
            since = None
        if since and s["minute"] - since[0] > best[0]:
            best = (s["minute"] - since[0], since[1])
    return best


def research(result):
    """What became of the research, when it stands still for half of the simulation or more."""
    samples = [s for s in result["samples"] if s["research"].get("current")]
    still = sum(b["minute"] - a["minute"] for a, b in zip(samples, samples[1:])
                if (a["research"]["current"], a["research"]["progress"]) == (b["research"]["current"], b["research"]["progress"]))
    if still < result["minutes"] / 2:
        return []
    labs = {}
    for surface in surfaces(result):
        for key, n in ((result["samples"][-1]["surfaces"].get(surface) or {}).get("machines") or {}).items():
            if key.split("|")[0] in ("lab", "biolab"):
                labs[key.split("|")[2]] = labs.get(key.split("|")[2], 0) + n
    now = ", ".join(f"{status} x{n}" for status, n in sorted(labs.items(), key=lambda i: -i[1]))
    return [f"No progress for {still:.0f} of {result['minutes']} minutes. At the end: {plain(samples[-1]['research']['current'])} at {100 * samples[-1]['research']['progress']:.0f}%, labs {now or 'none'}"]


def story(result):
    """[(title, [line])] of the whole simulation. Parts with nothing to tell are left out."""
    parts = []

    def part(title, lines):
        if lines:
            parts.append((title, lines))

    def more(lines, most):
        return lines[:most] + ([f"and {len(lines) - most} more"] if len(lines) > most else [])

    part("What happens", [f"{minute:>5.0f} min  {text}" for minute, text in timeline(result)] or ["Nothing breaks, runs out or stops"])
    part("Research", research(result))
    part("Made much slower at the end (a minute)", more([
        f"{plain(name)} on {surface}: {number(before)} -> {number(after)}" + (f" ({why})" if why else "")
        for surface, _, name, before, after, why in slowed(result)], 15))
    part("Stock that runs out", more([
        f"{plain(name)} on {surface}: {first:,.0f} -> {last:,.0f}, " + (f"gone after {gone:.0f} minutes" if gone is not None else f"gone in {hours(left)}")
        for surface, name, first, last, gone, left in running_out(result)], 15))
    drills = new_finished_drills(result)
    part("Ore the drills can reach", [
        f"{plain(name)} on {surface}: {left:,.0f} of {amount:,.0f} left, " + (f"enough for {hours(more)}" if left else "all gone")
        for surface, name, amount, left, more in ore_left(result) if more < 24]
        + ([f"drills that finished: {len(drills)}, at " + " ".join(gps(x, y, s) for _, s, x, y in drills[:6]) + (" and more" if len(drills) > 6 else "")] if drills else []))
    rebuilt = result["rebuilt"] or {}
    part("Lost", more([f"{some(name, n)} on {surface}" + (f", {rebuilt[key]:,} built there" if key in rebuilt else "")
                       for key, n in sorted((result["lost"] or {}).items(), key=lambda i: -i[1]) for surface, name in [key.split("|")]], 12))
    fleet = []
    for name, log in ships(result).values():
        first, last = log[0], log[-1]
        where = "destroyed" if ship_lost(result, log) else f"at {plain(last['at'])}" if last.get("at") else "still flying"
        guns = f", least ammo in turrets {min(s['rounds'] for s in log):,} (now {last['rounds']:,})" if first["turrets"] else ", no gun turrets"
        stay, place = longest_stay(log)
        if any(not s.get("at") for s in log) and stay >= 20:
            where += f", waited {stay:.0f} minutes at {plain(place)}"
        fleet.append(f"{name}: {where}, floor tiles {first['tiles']:,} -> {last['tiles']:,}, buildings {first['buildings']:,} -> {last['buildings']:,}{guns}")
    part("Platforms", fleet)
    launches = {}
    for e in result["events"] or []:
        if e["what"] == "rocket launched":
            launches[e["surface"]] = launches.get(e["surface"], 0) + 1
    part("Rockets launched", [f"{surface}: {n:,}" for surface, n in sorted(launches.items())])
    problems = [f"{where}: {problem}" for where, problem in (result["errors"] or {}).items()]
    part("Not measured, because of an error", problems)
    return parts


def differences(before, after):
    """What the change did to production in the second half: [(surface, name, before, after)], science first, then the biggest effect."""
    found, half, end = [], before["minutes"] / 2, before["minutes"]
    for surface in surfaces(after):
        for kind in ("made", "fluids_made"):
            for name in sorted(set(names(before, surface, kind)) | set(names(after, surface, kind))):
                a, b = (average(series(r, surface, kind, name), half, end) or 0 for r in (before, after))
                if abs(b - a) >= max(1, 0.1 * max(a, b)):
                    found.append((surface, name, a, b))
    # What starts or stops changes by 100%, so the amount decides between those.
    return sorted(found, key=lambda f: (not f[1].endswith("science-pack"), -abs(f[3] - f[2]) / max(f[2], f[3]), -abs(f[3] - f[2])))


def charts(result, changed=None):
    """Charts for templates/page.html: what slowed down or ran out, then power and ships. Points are (hour, value)."""
    def chart(title, unit, points):
        return {"title": title, "unit": unit, "points": [[round(m / 60, 3), round(v, 2)] for m, v in points]}

    def group(title, about, list_of_charts):
        # A line at zero says nothing, and has no scale.
        return {"title": title, "about": about, "closed": False, "charts": [c for c in list_of_charts if any(p[1] > 0 for p in c["points"])]}

    groups = []
    if changed:
        both = [(s, n) for s, n, _, _ in differences(result, changed)[:6]]
        groups.append(group("What the change does", "The same item before and after the change, made a minute.", [
            chart(f"{plain(n)} on {s}, {label}", "a minute", rates(series(r, s, "fluids_made" if n in names(r, s, "fluids_made") else "made", n)))
            for s, n in both for r, label in ((result, "as saved"), (changed, "changed"))]))
    groups.append(group("Slows down", "Made a minute.", [chart(f"{plain(n)} on {s}", "a minute", rates(series(result, s, kind, n))) for s, kind, n, *_ in slowed(result)[:8]]))
    groups.append(group("Runs out", "In chests, landing pads and platform hubs.", [chart(f"{plain(n)} on {s}", "in storage", series(result, s, "stored", n)) for s, n, *_ in running_out(result)[:8]]))
    science = [(s, n) for s in surfaces(result) for n in names(result, s, "made") if n.endswith("science-pack")]
    groups.append(group("Science", "Packs made a minute.", [chart(f"{plain(n)} on {s}", "a minute", rates(series(result, s, "made", n))) for s, n in science]))
    groups.append(group("Accumulators", "Charge. At 0 the power fails.", [chart(s, "%", [(m, 100 * c) for m, c in charge(result, s)]) for s in surfaces(result) if charge(result, s)]))
    fleet = []
    for name, log in ships(result).values():
        fleet += [chart(f"{name}: floor tiles", "tiles", [(s["minute"], s["tiles"]) for s in log])]
        if any(s["turrets"] for s in log):
            fleet += [chart(f"{name}: ammo in turrets", "magazines", [(s["minute"], s["rounds"]) for s in log])]
    groups.append(group("Platforms", "", fleet))
    return [g for g in groups if g["charts"]]


def compared(result, changed):
    """The part of the story about the change."""
    lines = [f"{plain(name)} on {surface}: {number(a)} -> {number(b)}" for surface, name, a, b in differences(result, changed)]
    lines = lines[:20] + ([f"and {len(lines) - 20} more"] if len(lines) > 20 else [])
    lost = [sum((r["lost"] or {}).values()) for r in (result, changed)]
    if lost[0] != lost[1]:
        lines.append(f"buildings lost: {lost[0]:,} -> {lost[1]:,}")
    return ("What the change does (a minute, over the second half)", lines or ["Nothing that shows in production"])


def page_data(result, changed):
    """What templates/page.html needs to show a simulation."""
    last = result["samples"][-1]
    fleet = ships(result)
    tiles = [
        {"label": "Simulated", "value": f"{result['minutes'] / 60:g} h", "note": f"from the save of {result['saved']}"},
        {"label": "Buildings lost", "value": f"{sum((result['lost'] or {}).values()):,}", "note": ""},
        {"label": "Stock that runs out", "value": str(len(running_out(result))), "note": "within a day"},
        {"label": "Made much slower", "value": str(len(slowed(result))), "note": "at the end"},
        {"label": "Research", "value": plain(last["research"].get("current") or "none"), "note": f"{last['research']['queue']} in the queue"}]
    if fleet:
        tiles.append({"label": "Platforms destroyed", "value": str(sum(ship_lost(result, log) for _, log in fleet.values())), "note": f"of {len(fleet)}"})

    def told(r):
        # The timeline as [minute, text], so that the page can line them up.
        when = [[f"{minute:.0f} min", text] for minute, text in timeline(r)]
        return [{"title": title, "lines": when if when and title == "What happens" else lines} for title, lines in story(r)]

    data = {"name": result["save"], "subtitle": f"What happens in the next {span(result['minutes'])} if nobody plays · simulated from a copy of the save",
            "hours": result["minutes"] / 60, "tiles": tiles, "story": told(result), "charts": charts(result, changed)}
    if changed:
        title, lines = compared(result, changed)
        data["change"] = {"title": title, "lines": lines, "story": told(changed)}
    return data


def tell(results):
    result, changed = results[0], results[1] if len(results) > 1 else None
    print(f"\n{result['save']}, saved {result['saved']}, {result['minutes']} minutes ahead")
    parts = story(result)
    if changed:
        parts = [*parts, compared(result, changed), *[(f"With the change: {title[0].lower()}{title[1:]}", lines) for title, lines in story(changed)]]
    for title, lines in parts:
        print(f"\n=== {title}")
        for line in lines:
            print(line)


def whole(text, name, least, most):
    if not text.isdigit() or not least <= int(text) <= most:
        sys.exit(f"{name} needs a whole number from {least} to {most}")
    return int(text)


def main():
    args = sys.argv[1:]
    slug, name, minutes, every, change, out, read, page_file = (
        maps.take_option(args, o) for o in ("--map", "--save", "--minutes", "--every", "--change", "--out", "--read", "--page"))
    show = "--open" in args
    if [a for a in args if a != "--open"] or (show and not page_file) or (read and (slug or name or minutes or every or change or out)):
        sys.exit(__doc__)
    if read:
        try:
            results = json.loads(pathlib.Path(read).read_text(encoding="utf-8"))["simulations"]
        except (OSError, ValueError, KeyError, TypeError):
            sys.exit(f"{read} isn't a file made with --out")
    else:
        minutes = whole(minutes or "60", "--minutes", 1, 1440)
        every = whole(every or "5", "--every", 1, 60)
        if minutes < 4 * every:
            every = max(1, minutes // 4)  # the story compares the first quarter with the last
        try:
            change = pathlib.Path(change).read_text(encoding="utf-8") if change else None
        except OSError as e:
            sys.exit(f"can't read {change}: {e.strerror}")
        try:
            # Not an autosave: those don't say which map they are from, and this takes too long to find out afterwards.
            save = report.find_save(name or maps.all_maps()[report.choose_map(slug)]["save"])
            print(f"simulating {minutes} minutes from {save.name}, saved {report.when(save)}" + (", with and without the change" if change else ""), flush=True)
            results = run_all(save, minutes, every, change)
        except report.Failed as e:
            sys.exit(f"FAILED: {e}")
        if out:
            pathlib.Path(out).write_text(json.dumps({"simulations": results}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tell(results)
    if page_file:
        import page  # only here, because it needs the checks as well
        file = pathlib.Path(page_file).resolve()
        file.write_bytes(page.render(page_data(results[0], results[1] if len(results) > 1 else None)).encode("utf-8"))
        print(f"\nwrote {file}")
        if show:
            webbrowser.open(file.as_uri())


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("stopped")
