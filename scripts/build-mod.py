"""Build the installable mod: dist/factory-report_<version>.zip

Usage:
    scripts/build-mod.py              build it
    scripts/build-mod.py --install    also put it in Factorio's mods folder

The mod is the files in mod/ plus factory-report.lua. Its version is in mod/info.json.
"""
import json
import pathlib
import sys
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import maps

MOD = maps.ROOT / "mod"


def report_lua():
    """factory-report.lua as a function. The mod passes in HOST, which spreads the work and saves the result."""
    return "return function(HOST)\n" + (maps.ROOT / "factory-report.lua").read_text(encoding="utf-8") + "\nend\n"


def build():
    info = json.loads((MOD / "info.json").read_text(encoding="utf-8"))
    folder = f"{info['name']}_{info['version']}"
    files = {p.relative_to(MOD).as_posix(): p.read_bytes() for p in sorted(MOD.rglob("*")) if p.is_file()}
    files["report.lua"] = report_lua().encode("utf-8")
    files["LICENSE"] = (maps.ROOT / "LICENSE").read_bytes()
    target = maps.ROOT / "dist" / f"{folder}.zip"
    target.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            # A fixed date, so building the same files gives the same zip.
            entry = zipfile.ZipInfo(f"{folder}/{name}", (2026, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o644 << 16
            # Git may check text files out with Windows line endings. A picture must stay as it is.
            z.writestr(entry, data if name.endswith(".png") else data.replace(b"\r\n", b"\n"))
    print(f"built {target.relative_to(maps.ROOT).as_posix()}")
    return target, info["name"]


def install(target, name):
    mods = maps.factorio_folder() / "mods"
    if not mods.is_dir():
        sys.exit(f"no mods folder at {mods}. Start Factorio once, or set FACTORIO_FOLDER")
    (mods / target.name).write_bytes(target.read_bytes())
    for old in mods.glob(f"{name}_*.zip"):
        if old.name != target.name:
            old.unlink()
            print(f"removed the older {old.name}")
    print(f"installed in {mods}. Restart Factorio to load it.")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args not in ([], ["--install"]):
        sys.exit(__doc__)
    result = build()
    if args:
        install(*result)
