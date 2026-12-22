"""Build config/volatility_regime.json: for the classes listed in config/volatility_regime_settings.json, the ratio of the class
representative's RECENT daily volatility to its volatility over the whole calibration window (retirement_engine_V18, 30 Nov 2026).

The generator multiplies that class's simulated log shocks by the ratio (path_generator: settings["volatility_regime"]), so the projection
uses the risk the asset carries today instead of the average of a decade in which its market changed. Measured on the asset data; nothing
is typed in. Run:  python -I tools/build_volatility_regime.py --asset-data <path to ASSET_DATA_V2>
"""
import argparse
import hashlib
import json
import math
import pathlib
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from retirement import price_data as pdm  # noqa: E402


def daily_log_returns(prices, first, last):
    ds = [d for d in sorted(prices) if first <= d <= last]
    v = np.array([prices[d] for d in ds], dtype=float)
    return ds[1:], np.diff(np.log(v))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--asset-data", required=True)
    ap.add_argument("--settings", default=str(ROOT / "config" / "volatility_regime_settings.json"))
    ap.add_argument("--out", default=str(ROOT / "config" / "volatility_regime.json"))
    a = ap.parse_args()
    st = json.loads(pathlib.Path(a.settings).read_text(encoding="utf-8"))
    cal = json.loads((ROOT / "config" / "calibration.json").read_text(encoding="utf-8"))
    first, last = cal["meta"]["window"]
    months = int(st["recent_months"]["value"])
    out = {}
    for cls in st["classes"]["value"]:
        tk = pdm.REPRESENTATIVES[cls]
        prices = pdm.load_products(a.asset_data, [tk])[tk]["prices"]
        ds, r = daily_log_returns(prices, first, last)
        y, m = int(last[:4]), int(last[5:7])
        k = y * 12 + (m - 1) - months + 1
        start = "%04d-%02d-01" % (k // 12, k % 12 + 1)
        recent = r[[i for i, d in enumerate(ds) if d >= start]]
        full_sd, recent_sd = float(r.std(ddof=1)), float(recent.std(ddof=1))
        scale = min(1.0, recent_sd / full_sd) if st["only_lower"]["value"] else recent_sd / full_sd
        out[cls] = {"scale": round(scale, 4), "representative": tk, "full_window": [first, last], "recent_from": start,
                    "full_daily_sd": round(full_sd, 6), "recent_daily_sd": round(recent_sd, 6), "days_full": int(len(r)), "days_recent": int(len(recent))}
    body = {"settings": st, "classes": out}
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    doc = {"_note": "Built by tools/build_volatility_regime.py from the asset data: the generator scales these classes' log shocks by 'scale' (recent / full-window volatility). Not a forecast.",
           "meta": {"calibration_sha256": cal["meta"]["sha256"], "sha256": digest}, **body}
    pathlib.Path(a.out).write_text(json.dumps(doc, indent=1), encoding="utf-8")
    for c, v in out.items():
        print("%s (%s): scale %.4f = recent %.2f%% / full %.2f%% a day (since %s)" % (c, v["representative"], v["scale"], 100 * v["recent_daily_sd"], 100 * v["full_daily_sd"], v["recent_from"]))


if __name__ == "__main__":
    main()
