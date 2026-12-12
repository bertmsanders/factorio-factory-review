"""Start tracking another map.

Usage: scripts/new-map.py "save name"      e.g. "my factory" for my factory.zip

Creates maps/<slug>/ with map.json, factory-notes.md and timeline.md. The snapshot
database is created by the first import.
"""
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import maps

if len(sys.argv) != 2 or sys.argv[1].startswith("-"):
    sys.exit(__doc__)
name = re.sub(r"\.zip$", "", sys.argv[1].strip(), flags=re.I)
slug = re.sub(r"[\W_]+", "-", name.lower()).strip("-")  # keeps letters and digits of any script
if not slug:
    sys.exit("the name needs at least one letter or digit")
folder = maps.MAPS / slug
if folder.exists():
    sys.exit(f"maps/{slug} already exists; nothing changed")

settings = {"name": name, "save": f"{name}.zip", "analysis_save": f"{name} - analysis.zip", "seed": None}
folder.mkdir(parents=True)
for template in sorted((maps.ROOT / "templates").glob("*.md")):
    text = template.read_text(encoding="utf-8").replace("{{name}}", name).replace("{{slug}}", slug)
    (folder / template.name).write_bytes(text.encode("utf-8"))
maps.save(slug, settings)

print(f"created maps/{slug}: " + ", ".join(sorted(p.name for p in folder.iterdir())))
saves = maps.factorio_folder() / "saves"
if not (saves / settings["save"]).exists():
    print(f"note: there is no {settings['save']} in {saves}. If the save has another name, fix it in maps/{slug}/map.json")
print(f"first report: scripts/report.py --map {slug}")
