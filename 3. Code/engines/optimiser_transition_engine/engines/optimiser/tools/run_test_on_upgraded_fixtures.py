"""D-032 (19 Nov 2026). The legacy fixtures in tests/fixtures_final are persona 0.9.0 and fail intake against the 0.12.0 schema of the final data. This runs one optimiser test module on a temporary copy of tests/fixtures_final whose personas are upgraded 0.9.0 -> 0.12.0 by DELETING the three removed fields (nothing is invented). Usage: python run_old_tests_upgraded.py test_contracts [tax_model]"""
import json
import runpy
import shutil
import sys
import tempfile
from pathlib import Path

OPT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(OPT), str(OPT / "tests")]
mod = sys.argv[1]
tm = sys.argv[2] if len(sys.argv) > 2 else "old"
tmp = Path(tempfile.mkdtemp())
dst = tmp / "fixtures_final"
shutil.copytree(OPT / "tests" / "fixtures_final", dst)
for pf in dst.glob("*/persona_*.json"):
    d = json.loads(pf.read_text(encoding="utf-8"))
    d.get("derived", {}).pop("funded_label", None)
    d.get("derived", {}).pop("funded_ratio", None)
    d.get("retirement", {}).pop("horizon_age", None)
    for who in ("primary", "spouse"):
        (d.get("household", {}).get(who) or {}).pop("life_expectancy_age", None)
    d["schema_version"] = "0.12.0"
    pf.write_text(json.dumps(d), encoding="utf-8")
import _paths
_paths.FINANCE = None
_paths.FINAL_INPUTS = dst
if tm == "transition":                       # force the new model through every Engine the test builds
    import optengine.config as C
    C.DEFAULT_CONFIG["tax"]["model"] = "transition"
runpy.run_path(str(OPT / "tests" / (mod + ".py")), run_name="__main__")
