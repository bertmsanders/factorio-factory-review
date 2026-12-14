"""Make a web page of a map's reports: what limits the factory, what to look at, what changed, and charts.

Usage:
    scripts/page.py               write maps/<slug>/report.html for the latest report
    scripts/page.py --open        and open it in the browser
    scripts/page.py --serve       open a live page instead, where Accept and Ignore save with a click. Ctrl+C stops it
    scripts/page.py 9 14          compare snapshot 9 with 14, instead of the latest with the one before
    scripts/page.py 12            the page for snapshot 12

Add --map slug when several maps are tracked. The page is one file that needs no internet. It holds
your map's data, so share it only if you mean to.
"""
import http.server
import json
import pathlib
import secrets
import socketserver
import sys
import threading
import time
import webbrowser

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import analysis
import checks
import maps

TEMPLATE = maps.ROOT / "templates" / "page.html"

# Shown first in the charts. The other items are one click away.
MATERIALS = ["iron-plate", "copper-plate", "steel-plate", "plastic-bar", "electronic-circuit", "advanced-circuit", "processing-unit", "low-density-structure"]


def facts(slug, sid=None, earlier=None):
    """Everything the page shows, as plain data."""
    report, before = analysis.load(slug, sid, earlier)
    limit = analysis.limits(report)
    surface = report.surfaces[limit["surface"]] if limit else next(iter(report.surfaces.values()), None)
    found = checks.sort_out(checks.run(report, before), checks.decisions(slug))
    data = {
        "name": maps.all_maps()[slug].get("name") or slug,
        "slug": slug,
        "snapshot": report.id,
        "before": before.id if before else None,
        "hours": round(report.hours, 1),
        "made": time.strftime("%Y-%m-%d %H:%M"),
        "limit": limit,
        "checks": found,
        "rules": {name: about for name, (about, _) in checks.RULES.items()},
        "changes": None,
        "tiles": [],
        "charts": [],
        # Typed by the user when the page is only a file, which can't save anything.
        "command": ("py" if sys.platform == "win32" else "python3") + f' -I scripts/checks.py --map "{slug}"',
    }
    if not surface:
        return data
    if before:
        data["changes"] = analysis.changes(before, report, surface.name)
    if limit:
        data["tiles"].append({"label": "Labs working", "value": f"{limit['working']} of {limit['labs']}"})
        made = [c["used"] or c["made"] for c in limit["chains"]]
        if made:
            data["tiles"].append({"label": "Science used a minute", "value": analysis.number(min(made)), "note": "of each pack the research needs"})
    grids = [n for n in analysis.rows(surface.data, "electric") if "demand" in n]
    if grids:
        n = max(grids, key=lambda n: n["demand"])
        data["tiles"].append({"label": "Power", "value": f"{analysis.number(n['demand'] / 1e6)} MW", "note": f"{n['satisfaction']:.0%} of the demand met"})
    open_ = found["open"]
    data["tiles"].append({"label": "To look at", "value": str(len(open_)),
                          "note": ", ".join(analysis.several(n, level) for level in checks.LEVELS if (n := sum(f["level"] == level for f in open_)))})

    lines = analysis.history(report, surface)
    packs = [i for i in lines if i.endswith("-science-pack")]
    main_ = [i for i in MATERIALS if i in lines]
    rest = [i for i in lines if i not in packs and i not in main_]

    def charts(items):
        return [{"title": analysis.words(i).capitalize(), "unit": "a minute", "points": lines[i]} for i in items]
    needed = analysis.rows(surface.labs, "research_needs")
    once = [{"title": t, "unit": u, "points": p} for t, (u, p) in analysis.over_reports(slug, surface.name, report.id, needed).items() if any(v for _, v in p)]
    data["charts"] = [g for g in (
        {"title": "Science made", "about": "From the game's own graphs, so they go back to the start of the game.", "charts": charts(packs)},
        {"title": "Materials made", "about": "", "charts": charts(main_)},
        {"title": "From your reports", "about": "One point for each report.", "charts": [c for c in once if len(c["points"]) > 1]},
        {"title": "Everything else", "about": "", "charts": charts(rest), "closed": True},
    ) if g["charts"]]
    return data


def render(data, token=None):
    """The page as text. With a token its buttons talk to serve()."""
    # "<" could end the script early: names of platforms and train stops can hold anything.
    text = json.dumps({**data, "token": token}, ensure_ascii=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return TEMPLATE.read_text(encoding="utf-8").replace("/*DATA*/null", text, 1)


def live(slug, sid=None, earlier=None):
    """A web server for a page only this computer can reach, whose buttons save to the map's checks.json."""
    token = secrets.token_urlsafe(16)
    saving = threading.Lock()  # each decision reads the file and writes it back

    class Handler(http.server.BaseHTTPRequestHandler):
        def answer(self, code, kind, text):
            body = text.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(body)

        def allowed(self):
            # A website open in the same browser must not be able to read the page or press its buttons.
            port = self.server.server_address[1]
            if self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}"):
                return True
            self.answer(403, "text/plain", "not allowed")
            return False

        def do_GET(self):
            if not self.allowed():
                return
            if self.path != "/":
                return self.answer(404, "text/plain", "not found")
            try:
                self.answer(200, "text/html", render(facts(slug, sid, earlier), token))
            except (checks.Refused, SystemExit) as e:
                self.answer(500, "text/plain", str(e))

        def do_POST(self):
            if not self.allowed():
                return
            size = self.headers.get("Content-Length", "")
            if not secrets.compare_digest(self.headers.get("X-Token", "").encode(), token.encode()) or not size.isdigit() or int(size) > 10000:
                return self.answer(403, "text/plain", "not allowed")
            try:
                ask = json.loads(self.rfile.read(int(size)))
                action, wanted, why = ask["action"], ask["id"], ask.get("why", "")
                if action not in ("accept", "ignore", "undo") or not isinstance(wanted, str) or not isinstance(why, str):
                    raise ValueError
            except (ValueError, KeyError, TypeError, AttributeError):
                return self.answer(400, "text/plain", "bad request")
            try:
                report, before = analysis.load(slug, sid, earlier)
                with saving:
                    done = checks.decide(slug, action, wanted, why.strip()[:500], report, checks.run(report, before))
                self.answer(200, "text/plain", done)
            except (checks.Refused, SystemExit) as e:
                self.answer(409, "text/plain", str(e))

        def log_message(self, *_):
            pass

    # Not http.server.HTTPServer: that looks up this computer's name first, which can take long on a Mac.
    # Threads, because browsers open spare connections that would keep the others waiting.
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    return server


def serve(slug, sid, earlier, show=True):
    with live(slug, sid, earlier) as server:
        address = f"http://127.0.0.1:{server.server_address[1]}/"
        print(f"{address}  Ctrl+C stops it. Reload the page after a new report.", flush=True)
        if show:
            webbrowser.open(address)
        server.serve_forever()


def main():
    args = sys.argv[1:]
    slug = maps.take_option(args, "--map")
    options = {a for a in args if a.startswith("--")}
    numbers = [a for a in args if not a.startswith("--")]
    if options - {"--open", "--serve", "--no-browser"} or len(numbers) > 2 or not all(n.isdigit() for n in numbers):
        sys.exit(__doc__)
    slug = maps.choose(slug)
    earlier, sid = (None, *map(int, numbers))[-2:] if numbers else (None, None)
    if "--serve" in options:
        facts(slug, sid, earlier)  # so that a wrong number is an error here, and not in the browser
        return serve(slug, sid, earlier, "--no-browser" not in options)
    file = maps.MAPS / slug / "report.html"
    file.write_bytes(render(facts(slug, sid, earlier)).encode("utf-8"))
    print(f"wrote {file}")
    if "--open" in options:
        webbrowser.open(file.as_uri())


if __name__ == "__main__":
    try:
        main()
    except checks.Refused as e:
        sys.exit(str(e))
    except KeyboardInterrupt:
        print("stopped")
