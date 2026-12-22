"""Stage 3, single US stock on DAILY data: variants of Method B. Run from the project folder:
    python -I price_model_lab/run_daily_stage3_stocks.py       (writes RESULTS_DAILY_STAGE3_STOCKS.md)

All variants use the stock's running-mean location (L-5) and per-stock beta and company-shock size measured on all earlier days (refit every 21 days):
  class_only            the stock moves like the market (today's engine rule)
  method_b_normal       beta^2 * market variance + shock variance, normal shape
  b_t4, b_t5, b_t6, b_t8   same variance, Student-t shape with 4, 5, 6 or 8 degrees of freedom
  b_t5_ewma_idio        company-shock variance follows an EWMA (decay 0.97) of the stock's past residuals instead of a constant
  b_t5_garch_mkt        market variance follows a GARCH(1,1)-t fitted to the market (instead of a constant)
  b_t5_garch_mkt_ewma_idio   both
  b_t5_widen_1_2        constant shock variance with the shock widened by 1.2 (your default assumption, L-33)
Market and risk-free: French daily factors. Newey-West errors with 21 lags (L-35). No sector table (L-26)."""
import math
import pathlib
import sys

import numpy as np
from scipy import stats

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_daily_stage2c as K  # noqa: E402  (load, block_params, constants)
import strategies as S  # noqa: E402

LAM = 0.97
NAMES = ["class_only", "method_b_normal", "b_t4", "b_t5", "b_t6", "b_t8", "b_t5_ewma_idio", "b_t5_garch_mkt", "b_t5_garch_mkt_ewma_idio", "b_t5_widen_1_2"]


def tpdf(x, mu, v, nu):
    sc = np.sqrt(v * (nu - 2) / nu)
    return stats.t.logpdf(x, nu, mu, sc), stats.t.cdf(x, nu, mu, sc)


def main():
    days, tick, X, M = K.load()
    nd, ns = X.shape
    ls = {n: [] for n in NAMES}
    tail = {n: [] for n in NAMES}
    ve = None
    for t0 in range(K.T0, nd, K.REFIT):
        beta, se, sd_i, mu, n = K.block_params(X, M, t0)
        el = (n >= K.MIN_TRAIN) & ~np.isnan(beta)
        sm2 = float(np.var(M[:t0], ddof=1))
        mbar = float(M[:t0].mean())
        em = M[:t0] - mbar
        a, b, nu_m, v = S.GarchT().fit(M[:t0], mbar)
        h = S._garch_h(em.tolist(), a, b, v * (1 - a - b), v)[-1]
        om = v * (1 - a - b)
        if ve is None:
            ve = np.where(el, se ** 2, np.nan)
        else:
            ve = np.where(np.isnan(ve) & el, se ** 2, ve)
        for s in range(t0, min(t0 + K.REFIT, nd)):
            x = X[s]
            use = el & ~np.isnan(x)
            if use.sum() < 50:
                h = om + a * (M[s] - mbar) ** 2 + b * h
                continue
            xu, mu_u, bu, seu, veu = x[use], mu[use], beta[use], se[use], ve[use]
            var = {"class_only": np.full(use.sum(), sm2), "method_b_normal": bu ** 2 * sm2 + seu ** 2,
                   "b_t5_ewma_idio": bu ** 2 * sm2 + veu, "b_t5_garch_mkt": bu ** 2 * h + seu ** 2,
                   "b_t5_garch_mkt_ewma_idio": bu ** 2 * h + veu, "b_t5_widen_1_2": bu ** 2 * sm2 + (K.WIDEN * seu) ** 2}
            var["b_t4"] = var["b_t5"] = var["b_t6"] = var["b_t8"] = var["method_b_normal"]
            shape = {"class_only": None, "method_b_normal": None, "b_t4": 4, "b_t5": 5, "b_t6": 6, "b_t8": 8, "b_t5_ewma_idio": 5,
                     "b_t5_garch_mkt": 5, "b_t5_garch_mkt_ewma_idio": 5, "b_t5_widen_1_2": 5}
            for nm in NAMES:
                v_ = var[nm]
                if shape[nm]:
                    lp, p = tpdf(xu, mu_u, v_, shape[nm])
                else:
                    lp, p = -0.5 * (np.log(2 * np.pi * v_) + (xu - mu_u) ** 2 / v_), stats.norm.cdf(xu, mu_u, np.sqrt(v_))
                ls[nm].append(float(np.mean(lp)))
                tail[nm].append(float(np.mean((p < 0.05) | (p > 0.95))))
            res = (x - mu) - beta * (M[s] - mbar)
            upd = use & ~np.isnan(res)
            ve = np.where(upd, LAM * ve + (1 - LAM) * res ** 2, ve)
            h = om + a * (M[s] - mbar) ** 2 + b * h
    arr = {k: np.array(v) for k, v in ls.items()}
    best = max(arr, key=lambda k: arr[k].mean())
    m = len(arr[best])
    L = ["# Stage 3 results (daily): single US stock variants", "",
         f"{ns} stocks, {len(days)} trading days ({days[0]} to {days[-1]}), {m} scored days after a {K.T0}-day warm-up; stocks need {K.MIN_TRAIN}+ past days; parameters refit every {K.REFIT} days. "
         "Score = mean over stocks of the log density of the next day's excess return; same location for all (L-5); Newey-West errors, 21 lags (L-35). "
         "**Survivor list** (context file section 7): scores are optimistic. Variants are described in the script header.", "",
         "| Strategy | Mean log score | Gap to best | t vs best | Retained | Stock-days outside 5%-95% band (10% expected) |", "|---|---|---|---|---|---|"]
    for k in sorted(NAMES, key=lambda k: -arr[k].mean()):
        d = arr[best] - arr[k]
        t_ = 0.0 if k == best else float(d.mean() / S.hac_se(d, K.HAC))
        L.append(f"| {k} | {arr[k].mean():.4f} | {d.mean():.4f} | {t_:.2f} | {'yes' if t_ <= 2.0 else 'no'} | {np.mean(tail[k]):.1%} |")
    (HERE / "RESULTS_DAILY_STAGE3_STOCKS.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("best", best, flush=True)


if __name__ == "__main__":
    main()
