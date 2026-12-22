"""Build the equilibrium averages (RE-168) from the path generator's own paths and write them into config/fixed_rates.json
(key "equilibrium_real_return", with the betas, arithmetic averages and build facts under "_equilibrium").

    python -B tools/build_equilibrium_returns.py

Re-run it whenever config/calibration.json, monthly_adjustment.json or yearly_adjustment.json change: the generator flags a
table built on another calibration, and tests/test_equilibrium.py fails until it is rebuilt.
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from retirement import equilibrium  # noqa: E402


def main():
    path = ROOT / "config" / "fixed_rates.json"
    cfg = json.loads(path.read_text(encoding="utf-8"))
    rr = cfg["real_return"]
    res = equilibrium.build(market_real=rr[equilibrium.MARKET], cash_real=rr[equilibrium.CASH])
    bad = equilibrium.check(res["real_return"], res["detail"], res["meta"])
    if bad:
        raise SystemExit("the table does not obey its own rule: %s" % bad)
    cfg["equilibrium_real_return"] = res["real_return"]
    cfg["_equilibrium"] = dict(res["meta"], detail=res["detail"],
                               note="RE-168: the DEFAULT table. Yearly compound real averages from the capital asset pricing model on the generator's own paths "
                                    "(retirement/equilibrium.py); anchors = the US market and cash figures of RE-36. Built by tools/build_equilibrium_returns.py; "
                                    "rebuild when the calibration changes.")
    path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(res["detail"], indent=1))


if __name__ == "__main__":
    main()
