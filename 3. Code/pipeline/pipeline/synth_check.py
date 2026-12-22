""" (30 Nov 2026): FAIL FAST when the synthetic annuity and longevity package is not usable, and say which package was used.

Every engine of the end-to-end chain is inert without the package: a Param job that misses the environment variables or the data root would silently give the old end ages (95 / 100) and the old annuity
terms. Run this at the start of a job (`LPL_REQUIRE_SYNTH=1 bash pipeline/run_stage_b.sh...` does it) and write its output next to the results.

    python pipeline/synth_check.py [--out FILE.json]       exit 0 = usable (prints the package hash and the horizon-rule hash); exit 2 = NOT usable (prints why)

Environment: LPL_ANNUITY_SYNTH_PKG = the folder SYNTHETIC_ANNUITY_LONGEVITY; LPL_ANNUITY_SYNTH_DATA_ROOT = a data root that holds ASSET_DATA_FINAL (the folder ASSET_DATA_V2 is INSIDE it:
unzip ASSET_DATA_FINAL.zip into a folder named ASSET_DATA_FINAL), and the package's other inputs (CI_FINAL, PERSONAS_FINAL, COSTS_FINAL for its checks)."""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import horizon_rule as hr  # noqa: E402
import synth_link  # noqa: E402


def package_hash(pkg):
    h = hashlib.sha256()
    for f in sorted(Path(pkg).rglob("*")):
        if f.is_file() and "__pycache__" not in f.parts and f.suffix != ".pyc":
            h.update(f.relative_to(pkg).as_posix().encode())
            h.update(f.read_bytes())
    return h.hexdigest()


def check():
    pkg, root = os.environ.get("LPL_ANNUITY_SYNTH_PKG"), os.environ.get("LPL_ANNUITY_SYNTH_DATA_ROOT")
    out = {"label": hr.LABEL, "package": pkg is not None, "data_root": root is not None}
    if not pkg or not root:
        out["ok"], out["why"] = False, "LPL_ANNUITY_SYNTH_PKG and LPL_ANNUITY_SYNTH_DATA_ROOT must both be set"
        return out
    if not (Path(root) / "ASSET_DATA_FINAL" / "ASSET_DATA_V2").is_dir():
        out["ok"], out["why"] = False, "the data root has no ASSET_DATA_FINAL/ASSET_DATA_V2 (unzip ASSET_DATA_FINAL.zip into a folder named ASSET_DATA_FINAL)"
        return out
    sch = Path(root) / "CI_FINAL" / "CI_FINAL" / "schema" / "ci.schema.json"                    #: which CI schema versions the data root knows (stage A reads its CI schema from there: a CI that carries the insurer's quote is 0.1.2)
    try:
        out["ci_schema_versions"] = json.loads(sch.read_text(encoding="utf-8-sig"))["properties"]["schema_version"]["enum"]
    except Exception as e:                                                                          # noqa: BLE001  never stops the check: it only reports
        out["ci_schema_versions"] = None
        out["ci_schema_note"] = "could not read %s: %s" % ("CI_FINAL/CI_FINAL/schema/ci.schema.json", type(e).__name__)
    out["ci_schema_knows_0_1_2"] = bool(out["ci_schema_versions"] and "0.1.2" in out["ci_schema_versions"])
    synth_link.reset()
    s = synth_link.synth()
    if s is None:
        out["ok"], out["why"] = False, "the package did not load: %s" % synth_link.last_error()
        return out
    out.update({"ok": True, "package_sha256": package_hash(pkg), "horizon_rule_sha256": hashlib.sha256(Path(hr.__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest()})   #: LF bytes, so a Windows checkout (CRLF) records the same hash as Linux
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    r = check()
    print(json.dumps(r, indent=1))
    if r.get("ok") and not r.get("ci_schema_knows_0_1_2"):
        print("WARNING: the CI_FINAL package of the data root does not know CI schema 0.1.2: a client whose CI carries the insurer's quoted surrender value will be refused in stage A (use data/schemas_2026-12-01/CI_FINAL_0.1.2.zip of the main branch)")
    if a.out:
        Path(a.out).write_text(json.dumps(r, indent=1), encoding="utf-8")
    return 0 if r["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
