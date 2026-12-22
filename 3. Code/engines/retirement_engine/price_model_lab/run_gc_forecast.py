"""Walk-forward one-step forecasts for GOLD and CRYPTO: the current model, its sibling and the candidates of gc_models.py (literature models, 19 Nov 2026).
Run from the folder root:  python -I price_model_lab/run_gc_forecast.py --window rolling|expanding [--data path/to/ASSET_DATA_V2] [--refit 20]
The test family is fixed BEFORE any out-of-sample result was looked at (an independent review advised this):
   gold:   bt_egarch, cgarch                                  (current: GJR-GARCH-t; sibling GARCH-t shown for context)
   crypto: bt_egarch, cgarch, msgarch, aparch, garch_gap      (current: GARCH-t; sibling GJR-GARCH-t shown for context)
   FIGARCH is implemented (gc_models.py) but dropped: its unconditional variance is undefined and the truncation sets the long-run level.
First fit on 1,500 days, forecasts for the last 1,004, refit every `refit` days; `rolling` re-estimates on the latest 1,500 days only (the Giacomini-White setting, valid for nested models),
`expanding` on all history. Every model sees the same residual e = x - (mean of the estimation window). Saves gc_forecasts_<window>.csv: per class and day e^2 and, per model, the
variance forecast, the log predictive density (the model's own) and its degrees of freedom; for msgarch also the regime weight and the two regime variances (so a forecast-level correction
can be applied to the mixture exactly). NaN marks a failed fit."""
import argparse
import csv
import datetime
import math
import os
import pathlib
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))
import daily_data as dd  # noqa: E402
import gc_models as M  # noqa: E402
import strategies as S  # noqa: E402
import strategies_ext as E  # noqa: E402

T0, WINDOW = 1500, 1500
FAMILY = {"gold_and_commodities": ["gjr", "garch", "bt_egarch", "cgarch"], "crypto": ["garch", "gjr", "bt_egarch", "cgarch", "msgarch", "aparch", "garch_gap"]}
ALL_MODELS = ["gjr", "garch", "bt_egarch", "cgarch", "msgarch", "aparch", "garch_gap"]
NAN = float("nan")


def cur_fit(kind, e):
    if kind == "gjr":
        a, g, b, nu, v = E.GjrGarchT().fit(e, 0.0)
        return {"kind": "gjr", "a": a, "g": g, "b": b, "nu": nu, "v": v}
    a, b, nu, v = S.GarchT().fit(e, 0.0)
    return {"kind": "garch", "a": a, "b": b, "nu": nu, "v": v}


def cur_var(e, p):
    el = np.asarray(e).tolist()
    if p["kind"] == "gjr":
        return np.array(E.GjrGarchT._h(el, p["a"], p["g"], p["b"], p["v"] * (1 - p["a"] - p["g"] / 2 - p["b"]), p["v"]))
    return np.array(S._garch_h(el, p["a"], p["b"], p["v"] * (1 - p["a"] - p["b"]), p["v"]))


def tdens(e, h, nu):
    C = M.tconst(nu)
    return np.array([M.tlog(v, hh, nu, C) for v, hh in zip(np.asarray(e).tolist(), np.asarray(h).tolist())])


def task(args):
    cls, x, g, t, blk, window = args
    lo = 0 if window == "expanding" else max(0, t - WINDOW)
    hist = x[lo:t]
    mu = float(hist.mean())
    e_all = x[lo:t + blk] - mu
    n_hist = t - lo
    e_hist = e_all[:n_hist]
    sl = slice(n_hist, n_hist + blk)
    g_all = list(g[lo:t + blk]) + [g[t + blk] if t + blk < len(g) else 1]
    out = {"e2": (e_all[sl] ** 2).tolist()}
    for m in FAMILY[cls]:
        try:
            if m in ("gjr", "garch"):
                p = cur_fit(m, e_hist)
                h = cur_var(e_all, p)
                out[m] = {"var": h[sl], "ld": tdens(e_all[sl], h[sl], p["nu"]), "nu": p["nu"]}
            elif m == "garch_gap":
                p = M.fit_garch_gap(e_hist, g_all[:n_hist])
                if p is None:
                    raise RuntimeError("no fit")
                h = M.var_garch_gap(e_all, g_all, p)
                out[m] = {"var": h[sl], "ld": tdens(e_all[sl], h[sl], p["nu"]), "nu": p["nu"]}
            else:
                p = M.FITS[m](e_hist)
                if p is None:
                    raise RuntimeError("no fit")
                out[m] = {"var": M.variances(e_all, p)[sl], "ld": M.logdens(e_all, p)[sl], "nu": p["nu"]}
                if m == "msgarch":
                    _, _, w, h1, h2 = M._ms(e_all, p)
                    c2 = p["c"] ** 2
                    out[m].update({"w": np.array(w)[sl], "h1": c2 * np.array(h1)[sl], "h2": c2 * np.array(h2)[sl]})
        except Exception:
            out[m] = {"var": np.full(blk, NAN), "ld": np.full(blk, NAN), "nu": NAN}
            if m == "msgarch":
                out[m].update({"w": np.full(blk, NAN), "h1": np.full(blk, NAN), "h2": np.full(blk, NAN)})
    return cls, t, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--window", choices=["rolling", "expanding"], required=True)
    ap.add_argument("--data", default=str(ROOT / "inputs" / "ASSET_DATA_V2"))
    ap.add_argument("--refit", type=int, default=20)
    a = ap.parse_args()
    dates, classes, Rr, rep = dd.class_daily_returns(pathlib.Path(a.data))
    X = np.log1p(Rr)
    d = [datetime.date.fromisoformat(str(v)[:10]) for v in dates]
    g = np.array([1.0] + [(d[i] - d[i - 1]).days for i in range(1, len(d))])
    tasks = []
    for cls in FAMILY:
        x = X[:, classes.index(cls)]
        t = T0
        while t < len(x):
            blk = min(a.refit, len(x) - t)
            tasks.append((cls, x, g, t, blk, a.window))
            t += blk
    with ProcessPoolExecutor(max_workers=max((os.cpu_count() or 2) - 1, 1)) as ex:
        res = list(ex.map(task, tasks, chunksize=1))
    cols = [f"{m}_{k}" for m in ALL_MODELS for k in ("var", "ld", "nu")] + ["ms_w", "ms_h1", "ms_h2"]
    with open(HERE / f"gc_forecasts_{a.window}.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["class", "t", "e2"] + cols)
        for cls, t, out in sorted(res, key=lambda r: (r[0], r[1])):
            for i in range(len(out["e2"])):
                row = [cls, t + i, out["e2"][i]]
                for m in ALL_MODELS:
                    o = out.get(m)
                    row += [o["var"][i], o["ld"][i], o["nu"]] if o else [NAN, NAN, NAN]
                ms = out.get("msgarch")
                row += [ms["w"][i], ms["h1"][i], ms["h2"][i]] if ms else [NAN, NAN, NAN]
                w.writerow(row)
    for cls, models in FAMILY.items():
        rs = [o for c, _, o in res if c == cls]
        print(cls, "refit tasks:", len(rs), "| failed fits:", {m: sum(1 for o in rs if o[m]["var"][0] != o[m]["var"][0]) for m in models})


if __name__ == "__main__":
    main()
