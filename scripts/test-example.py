"""Run the example from README.md in a copy of this folder, and check what the scripts say.

Usage: scripts/test-example.py        needs only Python
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent


def main():
    # Work in a copy, so your own maps/ folder is never touched.
    with tempfile.TemporaryDirectory() as temp:
        copy = pathlib.Path(temp) / "copy"
        shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns(".git", "maps", "out", "__pycache__"))
        game = pathlib.Path(temp) / "game"
        (game / "script-output").mkdir(parents=True)
        (game / "saves").mkdir()

        def run(script, *args, expect, fails=False):
            done = subprocess.run([sys.executable, "-I", str(copy / script), *args], cwd=copy, capture_output=True, text=True,
                                  env={**os.environ, "FACTORIO_FOLDER": str(game)})
            text = done.stdout + done.stderr
            wanted = [expect] if isinstance(expect, str) else expect
            # Columns are padded with spaces, so compare with single spaces.
            missing = [w for w in wanted if w not in " ".join(text.split())]
            if missing or fails != bool(done.returncode):
                sys.exit(f"FAILED: {script} {' '.join(args)}\nexit code {done.returncode}, missing {missing}\n{text}")

        before = {p.name: p.read_text(encoding="utf-8") for p in (copy / "example").glob("*.json")}
        run("example/make-example.py", expect="report-2.json")
        after = {p.name: p.read_text(encoding="utf-8") for p in (copy / "example").glob("*.json")}
        if before != after:
            sys.exit("FAILED: the example reports don't match example/make-example.py. Run it again")

        run("scripts/compare.py", expect="no map is tracked yet", fails=True)
        run("scripts/new-map.py", "example", expect="created maps/example")
        run("import-report.py", "example/report-1.json", expect="no tracked map has seed", fails=True)
        run("import-report.py", "example/report-1.json", "--map", "example", expect="imported snapshot 1")
        run("scripts/compare.py", expect="only one snapshot", fails=True)

        # The second report comes from where the game would write it.
        shutil.copy(copy / "example" / "report-2.json", game / "script-output" / "factory-report.json")
        run("import-report.py", expect="imported snapshot 2")
        run("import-report.py", expect="already imported")
        run("scripts/compare.py", expect=[
            "chemical-science-pack prod 9.0 -> 15.0",
            "n=4 item_ingredient_shortage=2 working=2 -> n=4 working=4",
            "engine-unit assembling-machine-2 | n=2 working=2 -> n=4 working=4",
        ])
        run("scripts/compare.py", "1", "2", "--map", "example", "--surface", "vulcanus", expect="on vulcanus")
        run("scripts/show.py", expect=["example snapshot 2", '"chemical-science-pack": 15.0'])
        run("scripts/show.py", "1", "--map", "example", expect="example snapshot 1")

        # A report from another map must not get into this one.
        other = copy / "example" / "other.json"
        other.write_text(before["report-1.json"].replace("1234567890", "42"), encoding="utf-8")
        run("import-report.py", "example/other.json", "--map", "example", expect="Nothing imported", fails=True)
    print("PASS: the example imports and compares as described")


if __name__ == "__main__":
    main()
