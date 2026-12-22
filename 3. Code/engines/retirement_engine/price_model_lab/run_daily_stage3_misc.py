"""Stage 3, two small tests on DAILY data. Run from the project folder:   python -I price_model_lab/run_daily_stage3_misc.py
Writes RESULTS_DAILY_STAGE3_MISC.md.

A. Balanced fund (VBIAX) as a mix of US large shares (VOO) and bonds (BND): fixed 60/40, Sharpe-style constrained weight (0 to 1, shares + bonds = 1,
   estimated on past days) and each with the sample covariance or an EWMA (0.97) covariance, Student-t (5 df) shape, against VBIAX's own series under
   EGARCH-t, EWMA(0.97)-t and normal. Same running-mean location for all (L-5).
B. Cash (BIL): a bill-rate accrual model (the day's expected return = latest 13-week bill rate x days elapsed / 365), with normal, Student-t or EWMA
   variance of the leftover, against strategies that use only the running mean. The accrual models use their own location (the accrual is the information),
   so this part relaxes L-5 and says so (L-45)."""
import math
import pathlib
import sys

import numpy as np
from scipy import stats

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import daily_data as dd  # noqa: E402
import run_daily_stage3_rates as RT  # noqa: E402  (series)
import strategies as S  # noqa: E402
import strategies_ext as E  # noqa: E402

DATA = ROOT / "inputs" / "ASSET_DATA_V2"
T0, REFIT, HAC = 1260, 126, 21


def table(arrs, best, names=None):
    L = ["| Strategy | Mean log score | Gap to best | t vs best | Retained |", "|---|---|---|---|---|"]
    for k in sorted(arrs, key=lambda k: -arrs[k].mean()):
        d = arrs[best] - arrs[k]
        t_ = 0.0 if k == best else float(d.mean() / S.hac_se(d, HAC))
        L.append(f"| {k} | {arrs[k].mean():.4f} | {d.mean():.4f} | {t_:.2f} | {'yes' if t_ <= 2.0 else 'no'} |")
    return L


def t5(x, mu, v):
    return float(stats.t.logpdf(x, 5, mu, math.sqrt(v * 3 / 5)))


def main():
    dates, classes, R, rep = dd.class_daily_returns(DATA)
    X = np.log1p(R)
    ix = {c: i for i, c in enumerate(classes)}
    y, s_, b_ = X[:, ix["balanced_target_date"]], X[:, ix["us_large_cap"]], X[:, ix["bonds_nominal"]]
    n = len(y)
    L = ["# Stage 3 results (daily): balanced-fund composition and a cash accrual model", ""]

    # A. balanced
    wf = S.walk_forward(y, ["normal", "egarch_t", "ewma97_t"], T0, REFIT)
    sc = {f"direct_{k}": np.array(v["ls"]) for k, v in wf.items()}
    comp = {k: [] for k in ("fixed_60_40_sample_t5", "fixed_60_40_ewma_t5", "sharpe_sample_t5", "sharpe_ewma_t5")}
    wsave = []
    for t in range(T0, n):
        hy, hs, hb = y[:t], s_[:t], b_[:t]
        mu = hy.mean()
        A = np.column_stack([hs, hb])
        S2 = np.cov(A, rowvar=False)
        dA = A - A.mean(0)
        E2 = np.cov(A[:60], rowvar=False)
        for row in dA[60:]:
            E2 = 0.97 * E2 + 0.03 * np.outer(row, row)
        num, den = np.dot(hy - hb, hs - hb), np.dot(hs - hb, hs - hb)
        w = float(np.clip(num / den, 0.0, 1.0))
        wsave.append(w)
        for tag, wv in (("fixed_60_40", 0.6), ("sharpe", w)):
            vec = np.array([wv, 1 - wv])
            res = float(np.var(hy - (wv * hs + (1 - wv) * hb), ddof=1))
            comp[f"{tag}_sample_t5"].append(t5(y[t], mu, float(vec @ S2 @ vec) + res))
            comp[f"{tag}_ewma_t5"].append(t5(y[t], mu, float(vec @ E2 @ vec) + res))
    sc.update({k: np.array(v) for k, v in comp.items()})
    best = max(sc, key=lambda k: sc[k].mean())
    L += ["## A. Balanced fund (VBIAX) built from VOO and BND, or its own series", "",
          f"{len(sc[best])} scored days. Estimated shares weight on the last day: {wsave[-1]:.2f} (bonds {1 - wsave[-1]:.2f}); engine assumes 0.60/0.40. best = **{best}**", ""] + table(sc, best) + [""]
    print("balanced best", best, flush=True)

    # B. cash
    bill = RT.series("05_Cash_and_T-bills", "treasury_bill_rates:bill_13wk_coupon_equiv_pct")
    bd = sorted(bill)
    import bisect
    cal = np.array([np.datetime64(d) for d in dates])
    gaps = np.diff(np.concatenate([[np.datetime64("2016-11-10")], cal])).astype(float)
    prev = ["2016-11-10"] + dates[:-1]
    yb = np.array([bill[bd[max(bisect.bisect_right(bd, d) - 1, 0)]] for d in prev])
    acc = np.log1p(yb / 100 * gaps / 365)
    c = X[:, ix["cash_and_t_bills"]]
    wf2 = S.walk_forward(c, ["normal", "bootstrap_kde", "ewma97_t"], T0, REFIT)
    sc2 = {f"running_mean_{k}": np.array(v["ls"]) for k, v in wf2.items()}
    acc_sc = {k: [] for k in ("accrual_normal", "accrual_t5", "accrual_ewma_t5")}
    ve = float(np.var(c[:T0] - acc[:T0], ddof=1))
    for t in range(T0, len(c)):
        r = c[:t] - acc[:t]
        v_all = float(np.var(r, ddof=1))
        z = c[t] - acc[t]
        acc_sc["accrual_normal"].append(float(stats.norm.logpdf(z, 0, math.sqrt(v_all))))
        acc_sc["accrual_t5"].append(t5(z, 0.0, v_all))
        vh = v_all
        for q in r[-250:]:
            vh = 0.97 * vh + 0.03 * q * q
        acc_sc["accrual_ewma_t5"].append(t5(z, 0.0, vh))
    sc2.update({k: np.array(v) for k, v in acc_sc.items()})
    best2 = max(sc2, key=lambda k: sc2[k].mean())
    L += ["## B. Cash (BIL): bill-rate accrual or the running mean", "",
          f"{len(sc2[best2])} scored days. Accrual models use their own location (L-45); running-mean strategies use the shared location. best = **{best2}**", ""] + table(sc2, best2) + [""]
    print("cash best", best2, flush=True)
    (HERE / "RESULTS_DAILY_STAGE3_MISC.md").write_text("\n".join(L) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
