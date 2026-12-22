"""Builds, checks or describes the stored path bank (RE-144).
  python -I tools/build_path_bank.py build  --folder bank [--paths 10000] [--months 900] [--seed 1] [--workers 8]
  python -I tools/build_path_bank.py verify --folder bank        # full sha256 of the data file, configuration hashes, live spot check
  python -I tools/build_path_bank.py info   --folder bank
The bank (792 MB for 10,000 paths x 900 months) is NOT shipped: build it where it is used; rebuild it after any change of config/calibration.json, monthly_adjustment.json or yearly_adjustment.json."""
import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from retirement import path_bank as B  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["build", "verify", "info"])
    ap.add_argument("--folder", default=str(ROOT / "bank"))
    ap.add_argument("--paths", type=int, default=10000)
    ap.add_argument("--months", type=int, default=900)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--workers", type=int, default=0)
    a = ap.parse_args()
    if a.cmd == "build":
        m = B.build_bank(a.folder, a.paths, a.months, a.seed, a.workers or None)
        print("built %d paths x %d months, seed %d, %.0f MB, %.1f s, data sha256 %s..." % (m["paths"], m["months"], m["seed"], m["data_bytes"] / 1e6, m["build_seconds"], m["data_sha256"][:12]))
    elif a.cmd == "verify":
        problems = B.verify(a.folder)
        print("OK" if not problems else "\n".join(problems))
        sys.exit(1 if problems else 0)
    else:
        print(json.dumps(B.info(a.folder), indent=1))


if __name__ == "__main__":
    main()
