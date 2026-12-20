"""Make simulation.json, the sample for scripts/simulate.py --read.

Usage: example/make-simulation.py        needs Factorio with Space Age

Everything in it is invented. test/benchmarks.lua builds seven small factories on an empty map, and this
simulates an hour of it, as it is and with change.lua. Only needed after changing one of those.
"""
import importlib
import json
import pathlib
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import report
import simulate

make_map = importlib.import_module("test-simulate").make_map

if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="factory-benchmark-") as temp:
        save = make_map("example", report.installation(), pathlib.Path(temp))
        results = simulate.run_all(save, 60, 2, (HERE / "change.lua").read_text(encoding="utf-8"))
    for r in results:
        r["saved"] = "2026-01-01 12:00"
    text = json.dumps({"simulations": results}, separators=(",", ":"))
    (HERE / "simulation.json").write_bytes(text.encode("utf-8"))
    print(f"wrote {HERE / 'simulation.json'}, {len(text) // 1024} KB")
