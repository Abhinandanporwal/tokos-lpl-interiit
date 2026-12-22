"""Save results for generated clients (and every rebalance rule) so a refactor can be checked against them.
python tools/freeze.py OUT_DIR [FIRST_SEED N]   -> OUT_DIR/<seed>_<rule>.json   (the internal paths are dropped)"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "transition_engine" / "tests"))
import gen_v2  # noqa: E402
from btengine.api import Backtester  # noqa: E402
from btengine.report import strip_internal  # noqa: E402


def main(out, first=300, n=12):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    bt = Backtester()
    for seed in range(first, first + n):
        case = gen_v2.make(seed)
        for rule in ("shared", "annual", "none", "quarterly", "threshold"):
            res = bt.run(case["ci"], persona=case["persona"], settings={"upgrade_legacy_ci": True, "rebalance": rule})
            res.pop("runtime_ms", None)
            (out / f"{seed}_{rule}.json").write_text(json.dumps(strip_internal(res), sort_keys=True))
        print(seed, res["status"], flush=True)


if __name__ == "__main__":
    a = sys.argv[1:]
    main(a[0], *(int(x) for x in a[1:3]))
