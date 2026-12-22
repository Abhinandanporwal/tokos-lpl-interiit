"""Path generator: MONTHLY real return paths for every asset class (, yearly, is kept unchanged in the path_generator folder).

What it does
  generate_monthly(months, paths, seed)      -> a scenario set with class_return[path][month][class] (real, one value per calendar month), inflation[path][month], no yearly arrays
  generate_for_portfolio(portfolio, persona) -> the same for a portfolio and persona: the horizon runs from the MONTH AFTER THE VALUATION DATE to December of the year the primary person
                                                reaches last_age (default 100); per-holding monthly paths for single stocks come back separately
How (what is the same as: the daily models, the copula, the caps and the variance ceiling; what is new is marked)
  1. ALL classes are always simulated together, so a current and a proposed portfolio see identical paths (RE-16).
  2. Daily steps, 252 a year = 12 months of 21 trading days (: a month is the sum of its 21 daily shocks). Per-class volatility models (GJR-GARCH-t, corrected EGARCH-t, GARCH-t,
     config/calibration.json), one correlation matrix through a copula, daily shock cap, ceiling on the conditional variance (RE-131, RE-134).
  3.  monthly adjustment (config/monthly_adjustment.json, assumption RE-139): at the MONTHLY scale (a) the cross-class correlation moves half-way toward the real decade's 21-day
     correlation and the monthly swing of cash and crypto toward the real 21-day swing (a fixed linear map of each month's shocks); (b) for bonds, TIPS, cash and crypto a SLOW persistent
     component (AR(1) with a memory of about a year) is added, sized so that the YEARLY swing reaches the yearly targets of 's RE-132 without distorting the monthly swing.
  4.  caps: each month's shock at 1.5 times the largest real 21-day move of that class (data-based, like the daily cap; a uniform 5-standard-deviation cap was tried and removed
     6% of the swing of US shares because monthly sums of clustered daily shocks are very fat-tailed), each 12-month block at 5 yearly standard deviations.
  5. Monthly real return of a class = exp(month's zero-mean log shock + ln(1 + RE-36 average) / 12) - 1: twelve months compound to the yearly average of RE-36 (the RE-59 reading).
  6. One random stream per path, consumed in 12-month blocks: path p is the same whatever the number of paths, and a longer horizon extends a path without changing its early months.
     The slow components use their own streams, so they never move the daily draws.
  7. individual_stock follows us_large_cap, bank_deposit_cd follows cash (own averages); annuity is not generated. Single stocks held: Method B at monthly frequency:
     r_m = r_market,m + (beta - 1)(r_market,m - r_cash,m) + shock, shock = yearly shock size x widen (1.2) / sqrt(12), seeded per (seed, path, ticker).
  8. Inflation: a MONTHLY FORECAST of US CPI inflation, not the annual Path A cut into months (config/inflation_monthly_forecast.csv, built by tools/build_monthly_inflation_forecast.py,
     assumption RE-141): a slow mean-reverting trend plus a fast component fitted on our monthly CPI 1947 to September 2026, filtered to the last observation, settling at the long-run 2.40% of
     Path A, plus the seasonal pattern of the not-adjusted CPI (settings["inflation_seasonality"]). One path, the same in every simulated future (a prediction, not a random process), looked up
     by calendar month. settings["inflation_case"] = "path_a" gives the old equal monthly rates of the annual Path A instead.
The retirement engine reads YEARLY returns;  writes monthly only (the engine is to be changed by the project owner). Fund expense ratios are yearly: a monthly consumer subtracts ratio / 12
a month unless the set says fees_already_in_returns. Not a forecast; every number is a measurement of one decade."""
import csv
import datetime
import hashlib
import json
import math
import os
import pathlib
import threading
import zlib
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

import numpy as np
from scipy import stats

from . import price_models

ROOT = pathlib.Path(__file__).resolve().parent.parent
DAYS, BLOCK = 252, 12                       # trading days a year, months in a block (a year)
MODEL = "path_generator_v2"
DERIVED = {"individual_stock": "us_large_cap", "bank_deposit_cd": "cash_and_t_bills"}
MARKET_CLASS, CASH_CLASS = "us_total_mid_small", "cash_and_t_bills"
DEFAULTS = {"copula": "gaussian", "copula_df": 8.0, "volatility_scale": 1.0, "widen": 1.2, "return_table": "equilibrium", "inflation_case": "default", "stock_layer": True,
            "shock_cap": 10.0, "monthly_cap_factor": 1.5, "yearly_cap_sd": 5.0, "variance_ceiling": True, "monthly_adjustment": True, "slow_component": True, "dependence_weight": 0.5, "inflation_seasonality": True,
            "volatility_regime": True,
            "premium_uncertainty": True}       #: each path draws its own equity-premium shift (config/premium_uncertainty.json): long projections are not over-sure         #: classes of config/volatility_regime.json carry today's risk (recent / decade volatility), see tools/build_volatility_regime.py
XGRID = np.linspace(-7.0, 7.0, 8001)     # normal-score grid for the fast map to each class's Student-t shocks


def load_calibration(path=None):
    cal = json.loads(pathlib.Path(path or ROOT / "config" / "calibration.json").read_text(encoding="utf-8"))
    order, K = cal["classes_order"], len(cal["classes_order"])
    corr = np.array(cal["correlation"], dtype=float)
    if corr.shape != (K, K) or not np.allclose(corr, corr.T, atol=1e-9) or not np.allclose(np.diag(corr), 1.0, atol=1e-6) or np.linalg.eigvalsh(corr).min() <= 0:
        raise ValueError("calibration: the correlation matrix is not a valid correlation matrix for %d classes" % K)
    for c in order:
        spec = cal["classes"][c]
        if spec["kind"] not in ("garch", "gjr", "egarch_c") or spec["nu"] <= 2:
            raise ValueError("calibration: class %s has an unknown model kind or nu <= 2" % c)
    return cal


class _Joint:
    """The daily recursion of all classes at once, vectorised over paths. State is carried across blocks. Same as."""

    def __init__(self, cal, copula, copula_df, cap=None, ceiling=None):
        self.cal, self.order, self.cap = cal, cal["classes_order"], cap
        K = len(self.order)
        self.K, self.copula, self.copula_df = K, copula, float(copula_df)
        self.L = np.linalg.cholesky(np.array(cal["correlation"], dtype=float))
        sp = [cal["classes"][c] for c in self.order]
        self.nu = np.array([s["nu"] for s in sp])
        self.grp = {k: [j for j, s in enumerate(sp) if s["kind"] == k] for k in ("garch", "gjr", "egarch_c")}
        pr = lambda j, n: sp[j]["params"][n]
        g = self.grp
        self.garch = {"a": np.array([pr(j, "alpha") for j in g["garch"]]), "b": np.array([pr(j, "beta") for j in g["garch"]]),
                      "v": np.array([pr(j, "long_run_daily_variance") for j in g["garch"]])}
        self.gjr = {"a": np.array([pr(j, "alpha") for j in g["gjr"]]), "g": np.array([pr(j, "gamma") for j in g["gjr"]]), "b": np.array([pr(j, "beta") for j in g["gjr"]]),
                    "v": np.array([pr(j, "long_run_daily_variance") for j in g["gjr"]])}
        self.eg = {"a": np.array([pr(j, "alpha") for j in g["egarch_c"]]), "g": np.array([pr(j, "gamma") for j in g["egarch_c"]]),
                   "b": np.array([pr(j, "beta") for j in g["egarch_c"]]), "lv": np.array([pr(j, "long_run_log_variance") for j in g["egarch_c"]]),
                   "sh": np.array([sp[j]["shift"] for j in g["egarch_c"]])}
        ratio = np.full(K, np.inf) if ceiling is None else np.array(ceiling, dtype=float)       # ceiling on the conditional variance, as a multiple of the long-run level
        self.garch["c"], self.gjr["c"] = self.garch["v"] * ratio[g["garch"]], self.gjr["v"] * ratio[g["gjr"]]
        self.eg["hi"] = np.minimum(5.0, self.eg["lv"] + np.log(ratio[g["egarch_c"]]))
        nu_e = self.nu[g["egarch_c"]]
        self.eg["ez"] = 2 * np.sqrt(nu_e - 2) * np.exp(np.vectorize(math.lgamma)((nu_e + 1) / 2) - np.vectorize(math.lgamma)(nu_e / 2)) / ((nu_e - 1) * math.sqrt(math.pi))
        self.zgrid = np.array([stats.t.ppf(stats.norm.cdf(XGRID), n) * math.sqrt((n - 2) / n) for n in self.nu])

    def start(self, P):
        """Every path starts at each class's long-run variance (today's volatility is not used)."""
        return {"hg": np.tile(self.garch["v"], (P, 1)), "hj": np.tile(self.gjr["v"], (P, 1)), "lh": np.tile(self.eg["lv"], (P, 1))}

    def draw(self, rngs):
        P, K = len(rngs), self.K
        G = np.empty((P, DAYS, K))
        W = np.empty((P, DAYS)) if self.copula == "t" else None
        for p, rng in enumerate(rngs):
            G[p] = rng.standard_normal((DAYS, K))
            if W is not None:
                W[p] = rng.chisquare(self.copula_df, DAYS)
        X = G @ self.L.T
        if W is not None:     # Student-t copula: a common random scale per day gives joint tail dependence
            X = X * np.sqrt(self.copula_df / W)[:, :, None]
            X = stats.norm.ppf(stats.t.cdf(X, self.copula_df))
        X = np.clip(X, XGRID[0], XGRID[-1])
        z = np.empty_like(X)
        for j in range(K):
            z[:, :, j] = np.interp(X[:, :, j], XGRID, self.zgrid[j])
        if self.cap:
            np.clip(z, -self.cap, self.cap, out=z)
        return z

    def months(self, st, z):
        """One block of 252 daily steps. Returns the 12 monthly sums (21 days each) of the zero-mean log shocks, shape (12, P, K); updates st in place."""
        P = z.shape[0]
        blk = np.zeros((P, self.K, BLOCK))
        gg, gj, ge, ix = self.garch, self.gjr, self.eg, self.grp
        om_g = gg["v"] * (1 - gg["a"] - gg["b"])
        om_j = gj["v"] * (1 - gj["a"] - gj["g"] / 2 - gj["b"])
        hg, hj, lh = st["hg"], st["hj"], st["lh"]
        for d in range(DAYS):
            zd = z[:, d, :]
            m = d // 21
            if ix["garch"]:
                e = np.sqrt(hg) * zd[:, ix["garch"]]
                blk[:, ix["garch"], m] += e
                hg = np.minimum(om_g + gg["a"] * e * e + gg["b"] * hg, gg["c"])
            if ix["gjr"]:
                e = np.sqrt(hj) * zd[:, ix["gjr"]]
                blk[:, ix["gjr"], m] += e
                hj = np.minimum(om_j + (gj["a"] + gj["g"] * (e < 0)) * e * e + gj["b"] * hj, gj["c"])
            if ix["egarch_c"]:
                zz = zd[:, ix["egarch_c"]]
                e = np.exp(0.5 * lh) * zz
                blk[:, ix["egarch_c"], m] += e
                lh = np.clip((1 - ge["b"]) * ge["lv"] + ge["sh"] + ge["b"] * lh + ge["a"] * (np.abs(zz) - ge["ez"]) + ge["g"] * zz, -40.0, ge["hi"])
        st["hg"], st["hj"], st["lh"] = hg, hj, lh
        return blk.transpose(2, 0, 1)


FORECAST_CSV, FORECAST_META = "inflation_monthly_forecast.csv", "inflation_monthly_forecast_meta.json"     # the fitted model's forecast (provenance; seasonal factors)
PATH_CSV, PATH_META = "inflation_monthly_path.csv", "inflation_monthly_path_meta.json"                    # the FINAL monthly path the generator uses (RE-141)


def _read_checked(path, meta_path, default_name, default_meta, rebuild):
    """(rows as dicts, meta). The csv's sha256 is checked after CRLF -> LF, so a Windows checkout does not break it."""
    path = pathlib.Path(path or ROOT / "config" / default_name)
    meta = json.loads(pathlib.Path(meta_path or path.parent / default_meta).read_text(encoding="utf-8"))
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != meta["csv_sha256_after_crlf_to_lf"]:
        raise ValueError("%s differs from the version it was built as (expected sha256 %s...): rebuild it with %s or restore the file" % (path.name, meta["csv_sha256_after_crlf_to_lf"][:12], rebuild))
    return list(csv.DictReader(raw.decode("utf-8").splitlines())), meta


def _load_forecast(path=None, meta_path=None):
    """(table {'YYYY-MM': (seasonally adjusted annualised log percent, seasonal factor)}, meta) of the fitted model's forecast file."""
    rows, meta = _read_checked(path, meta_path, FORECAST_CSV, FORECAST_META, "tools/build_monthly_inflation_forecast.py")
    return {r["month"]: (float(r["sa_annualised_log_pct"]), float(r["seasonal_annualised_log_pct"])) for r in rows}, meta


def _load_path(path=None, meta_path=None):
    """(table {'YYYY-MM': (monthly rate with seasonality, monthly rate without)}, meta) of the final monthly inflation path."""
    rows, meta = _read_checked(path, meta_path, PATH_CSV, PATH_META, "tools/export_monthly_inflation_path.py")
    return {r["calendar_month"]: (float(r["monthly_inflation_rate"]), float(r["monthly_rate_no_seasonality"])) for r in rows}, meta


def monthly_inflation_forecast(first_month, months, seasonality=True, path=None, meta_path=None):
    """(monthly inflation rates as a numpy array of length `months`, notes) read from the final monthly path config/inflation_monthly_path.csv (December 2026 to December 2100).
    first_month = (year, month) of month 1; None = December 2026, the month after the project's valuation date (2026-11-07).
    The seasonal factors sum to zero over a year, so twelve months compound to about the same yearly rate with or without them."""
    table, meta = _load_path(path, meta_path)
    y, m = (2026, 12) if first_month is None else (int(first_month[0]), int(first_month[1]))
    out = np.empty(months)
    for i in range(months):
        k = "%04d-%02d" % (y + (m - 1 + i) // 12, (m - 1 + i) % 12 + 1)
        if k not in table:
            raise ValueError("the monthly inflation path covers %s to %s but this run needs %s: it is not invented here (use settings.inflation_case = 'path_a' or a client rate)" % (
                min(table), max(table), k))
        out[i] = table[k][0 if seasonality else 1]
    note = ("inflation: the final monthly inflation path (config/%s, sha256 %s...), a forecast of US CPI inflation from a slow mean-reverting trend plus a fast component fitted on monthly CPI-U %s to %s and "
            "filtered to the last observation, settling at %.2f%% a year (the long-run level of the team's Path A); %s; the same line in every path (a prediction, RE-141)" % (
                PATH_CSV, meta["csv_sha256_after_crlf_to_lf"][:12], meta["estimation_start"], meta["last_observation"], meta["long_run_pct_yearly_cpi_w"],
                "with the seasonal pattern of the not-adjusted CPI" if seasonality else "seasonally adjusted (no seasonal pattern)"))
    return out, [note]


def _settings(settings):
    s = dict(DEFAULTS)
    s.update(settings or {})
    unknown = sorted(set(s) - set(DEFAULTS))
    if unknown:
        raise ValueError("unknown setting(s) %s (known: %s)" % (unknown, sorted(DEFAULTS)))
    if s["copula"] not in ("gaussian", "t"):
        raise ValueError("settings.copula must be 'gaussian' or 't'")
    if s["return_table"] not in price_models.TABLES:
        raise ValueError("settings.return_table must be one of %s" % sorted(price_models.TABLES))
    for k, lo in (("copula_df", 2.0), ("volatility_scale", 0.0), ("widen", 0.0), ("dependence_weight", 0.0)):
        v = s[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < lo or (k == "copula_df" and v <= lo):
            raise ValueError("settings.%s must be a finite number %s %s" % (k, ">" if k == "copula_df" else ">=", lo))
    for k in ("variance_ceiling", "monthly_adjustment", "slow_component", "stock_layer", "inflation_seasonality", "volatility_regime", "premium_uncertainty"):
        if not isinstance(s[k], bool):
            raise ValueError("settings.%s must be True or False" % k)
    if s["dependence_weight"] > 1.0:
        raise ValueError("settings.dependence_weight must be between 0 and 1")
    for k in ("shock_cap", "yearly_cap_sd"):
        if s[k] is not None and (isinstance(s[k], bool) or not isinstance(s[k], (int, float)) or not s[k] >= 3.0):
            raise ValueError("settings.%s must be None (no cap) or a number of at least 3 standard deviations" % k)
    if s["monthly_cap_factor"] is not None and (isinstance(s["monthly_cap_factor"], bool) or not isinstance(s["monthly_cap_factor"], (int, float)) or not s["monthly_cap_factor"] >= 1.0):
        raise ValueError("settings.monthly_cap_factor must be None (no cap) or a multiple of at least 1 of the largest real 21-day move")
    return s


def _load_bound(cal, name, path=None):
    """(dict, None) when config/<name> exists and was built for this calibration, else (None, reason)."""
    path = pathlib.Path(path or ROOT / "config" / name)
    if not path.exists():
        return None, "%s not found" % path.name
    adj = json.loads(path.read_text(encoding="utf-8"))
    if adj["classes_order"] != cal["classes_order"] or adj["built_for_calibration_sha256"] != cal["meta"]["sha256"]:
        return None, "%s was built for another calibration (its numbers belong to the swings and correlations of config/calibration.json)" % path.name
    return adj, None


def _adjustment(cal, path=None):
    """The yearly file inherited from  (variance ceilings, yearly swing targets, real 21-day correlation)."""
    return _load_bound(cal, "yearly_adjustment.json", path)


def _monthly_adjustment(cal, path=None):
    return _load_bound(cal, "monthly_adjustment.json", path)


def recolour_map(C, sd, R21, weight):
    """The least-distortion linear map M with M C M^T = T, T = D R D, D = diag(sd), R = weight R21 + (1 - weight) the correlation of C (the Gaussian optimal-transport map);
    S_adj = S M^T has covariance T exactly. Returns None when C is not positive definite."""
    C = np.array(C, dtype=float)
    d = np.sqrt(np.diag(C))
    R = weight * np.array(R21, dtype=float) + (1.0 - weight) * (C / np.outer(d, d))
    sd = np.array(sd, dtype=float)
    T = np.outer(sd, sd) * R

    def psd_sqrt(A):
        w, V = np.linalg.eigh((A + A.T) / 2)
        return (V * np.sqrt(np.clip(w, 0.0, None))) @ V.T
    wc, Vc = np.linalg.eigh(C)
    if wc.min() <= 0:
        return None
    Ch = psd_sqrt(C)
    Chi = (Vc / np.sqrt(wc)) @ Vc.T
    return Chi @ psd_sqrt(Ch @ T @ Ch) @ Chi


class _Slow:
    """The slow persistent components of bonds, TIPS, cash and crypto: x_t = rho x_t-1 + innov_sd eps_t, innovations correlated by the calibration's daily correlation of those classes.
    One random stream per path (spawn key 3), drawn in 12-month blocks after one stationary starting draw, so the daily draws never move."""

    def __init__(self, cal, madj, seed, paths, first=0):
        sl = madj["slow"]
        self.idx = [cal["classes_order"].index(c) for c in sl["classes"]]
        self.rho, self.sd = np.array(sl["rho"]), np.array(sl["innov_sd"])
        corr = np.array(cal["correlation"], dtype=float)[np.ix_(self.idx, self.idx)]
        self.L = np.linalg.cholesky(corr)
        self.rngs = [np.random.Generator(np.random.PCG64(np.random.SeedSequence(entropy=seed, spawn_key=(3, p)))) for p in range(first, first + paths)]
        z0 = np.array([r.standard_normal(len(self.idx)) for r in self.rngs])
        self.x = (z0 @ self.L.T) * np.array(sl["stationary_sd"])

    def block(self):
        """12 months of the slow components, shape (12, P, n_slow)."""
        eps = np.array([r.standard_normal((BLOCK, len(self.idx))) for r in self.rngs]) @ self.L.T       # P x 12 x n
        out = np.empty((BLOCK, eps.shape[0], len(self.idx)))
        for m in range(BLOCK):
            self.x = self.rho * self.x + self.sd * eps[:, m, :]
            out[m] = self.x
        return out


def _means(table, override):
    cfg = price_models._load("fixed_rates.json")
    rr = price_models.table_values(table) if override is None else dict(override)
    rr = price_models.resolve_anchors(rr, cfg, table, () if override is None else tuple(override))       #  (path generator): crypto's expected return = cash's (arithmetic)
    return rr, cfg


# ----  (RE-36h): classes anchored on their ARITHMETIC expected return ---------------------------------------------------------------------------------------------------------------
# The generator's monthly return is exp(zero-mean log shock + offset) - 1. For an ordinary class the offset makes twelve months COMPOUND to the table's yearly rate (the RE-59 reading), so the
# yearly arithmetic mean sits above it by about half the yearly variance: little for shares, a lot for crypto. A class listed in fixed_rates.json "arithmetic_anchor" instead has its yearly
# ARITHMETIC mean (the expected value of its yearly return) set to the table's rate: the offset is ln(1 + rate) - ln E[exp(S)], S = the class's yearly sum of log shocks under THIS model.
# E[exp(S)] is a property of the model (its volatility, caps and ceilings), so it is measured on the model itself (derive_corrections), never typed in.
FINGERPRINT_KEYS = ("copula", "copula_df", "volatility_scale", "shock_cap", "monthly_cap_factor", "yearly_cap_sd", "variance_ceiling", "monthly_adjustment", "slow_component", "dependence_weight",
                    "volatility_regime")
REGIME_FILE = "volatility_regime.json"


def regime_scales(s):
    """{class: scale} of the volatility regime in force ({} when it is off or the file is missing)"""
    if not s.get("volatility_regime"):
        return {}
    f = ROOT / "config" / REGIME_FILE
    if not f.exists():
        return {}
    return {c: float(v["scale"]) for c, v in json.loads(f.read_text(encoding="utf-8"))["classes"].items()}
ANCHOR_FILE = "arithmetic_anchor.json"
PILOT = {"paths": 1500, "chunk": 500, "years": 5, "seed": 7}             # used only when no valid file exists for the settings in force: about 2 s (default copula) to 6 s (t copula), standard error about 1% of E[exp(S)], said in the notes
_ARITH_CACHE = {}


def settings_fingerprint(s):
    """sha256 of the settings that change the distribution of the log shocks (the only thing E[exp(S)] depends on)"""
    return hashlib.sha256(json.dumps(dict({k: s[k] for k in FINGERPRINT_KEYS}, regime=regime_scales(s)), sort_keys=True).encode()).hexdigest()


def derive_corrections(cal, s, classes, paths, years, seed, chunk=4000):
    """ln E[exp(S_year)] per class, S_year = the sum of 12 monthly log shocks, over years 1..`years` of `paths` paths made in chunks. Returns {class: {...}} with the standard error
    (the spread of the chunk means: chunks are independent paths, so it needs no assumption about the shocks' distribution)."""
    acc = {c: [] for c in classes}
    done = 0
    while done < paths:
        n = min(chunk, paths - done)
        o = generate_monthly(years * BLOCK, n, seed, s, cal, as_arrays="shocks", first_path=done)
        lg = o["class_return"]                                                    # (paths, months, classes of the model): zero-mean log shocks after every cap
        for c in classes:
            y = lg[:, :, o["classes"].index(c)].reshape(n, years, BLOCK).sum(axis=2)
            acc[c].append(float(np.exp(y).mean()))
        done += n
    out = {}
    for c, v in acc.items():
        v = np.array(v)
        m = float(v.mean())
        out[c] = {"log_mean_exp": math.log(m), "mean_exp": m, "se_mean_exp": float(v.std(ddof=1) / math.sqrt(len(v))) if len(v) > 1 else None, "chunks": len(v)}
    return out


def arithmetic_correction(cal, s, classes):
    """({class: ln E[exp(S_year)]}, notes) for the classes anchored on their arithmetic mean, under the settings in force."""
    classes = sorted(classes)
    if not classes:
        return {}, []
    if float(s["volatility_scale"]) == 0.0:
        return {c: 0.0 for c in classes}, ["arithmetic anchor: no volatility, so the arithmetic and the compound mean are the same (correction 0)"]
    fp, why = settings_fingerprint(s), None
    f = ROOT / "config" / ANCHOR_FILE
    if f.exists():
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("classes_order") != cal["classes_order"] or d.get("built_for_calibration_sha256") != cal["meta"]["sha256"]:
            why = "%s was built for another calibration" % ANCHOR_FILE
        elif d.get("settings_fingerprint") != fp:
            why = "%s was built for other settings (volatility, caps, copula or adjustments)" % ANCHOR_FILE
        elif any(c not in d["corrections"] for c in classes):
            why = "%s has no entry for %s" % (ANCHOR_FILE, ", ".join(c for c in classes if c not in d["corrections"]))
        else:
            r = d["corrections"]
            return {c: float(r[c]["log_mean_exp"]) for c in classes}, [
                "arithmetic anchor (RE-36h, SYNTHETIC): %s have their yearly ARITHMETIC mean set to the table rate; correction ln E[exp(yearly shock)] = %s from config/%s (%d paths x %d years, standard error of the mean %s)" % (
                    ", ".join(classes), ", ".join("%s %.4f" % (c, r[c]["log_mean_exp"]) for c in classes), ANCHOR_FILE, d["paths"], d["years"],
                    ", ".join("%s %.4f" % (c, r[c]["se_mean_exp"] or 0.0) for c in classes))]
    else:
        why = "config/%s does not exist" % ANCHOR_FILE
    key = (cal["meta"]["sha256"], fp, tuple(classes))
    if key not in _ARITH_CACHE:
        _ARITH_CACHE[key] = derive_corrections(cal, s, classes, PILOT["paths"], PILOT["years"], PILOT["seed"], PILOT["chunk"])
    r = _ARITH_CACHE[key]
    return {c: float(r[c]["log_mean_exp"]) for c in classes}, [
        "arithmetic anchor (RE-36h, SYNTHETIC): correction ln E[exp(yearly shock)] measured on the fly by a pilot of %d paths x %d years (%s); precision is lower than the stored file's: %s" % (
            PILOT["paths"], PILOT["years"], why, ", ".join("%s %.4f (standard error %.4f)" % (c, r[c]["log_mean_exp"], r[c]["se_mean_exp"] or 0.0) for c in classes))]


def premium_shifts(classes_out, s, seed, paths, first_path, cal, cfg, real_return=None):
    """: (array (paths, classes) of MONTHLY log-offset shifts, note) for the parameter uncertainty of the equity premium, or (None, None) when off.
    Path p draws z_p ~ N(0, 1) from its own stream (seed, path index), the market's yearly log premium moves by se x z_p, every class by its equilibrium beta
    times that. se = the market's yearly log swing (calibration) / sqrt(history_years)."""
    if not s.get("premium_uncertainty") or real_return is not None or float(s["volatility_scale"]) == 0.0:
        return None, None
    f = ROOT / "config" / "premium_uncertainty.json"
    if not f.exists():
        return None, "premium uncertainty OFF: config/premium_uncertainty.json missing"
    pu = json.loads(f.read_text(encoding="utf-8"))
    det = (cfg.get("_equilibrium") or {}).get("detail") or {}
    mkt = pu["market_class"]["value"]
    se = cal["classes"][mkt]["daily_sd"] * math.sqrt(DAYS) / math.sqrt(float(pu["history_years"]["value"]))
    excl = set(pu["exclude"]["value"])
    beta = []
    for c in classes_out:
        src = DERIVED.get(c, c) if c not in det else c
        beta.append(0.0 if (c in excl or src in excl or src not in det) else float(det[src]["beta"]))
    beta = np.array(beta)
    z = np.array([np.random.Generator(np.random.PCG64(np.random.SeedSequence(entropy=int(seed), spawn_key=(13, p)))).standard_normal() for p in range(first_path, first_path + paths)])
    note = ("premium uncertainty (V18): each path's equity premium shifted by N(0, %.2f%%) a year x the class beta (the precision of a %d-year average; config/premium_uncertainty.json)"
            % (100 * se, int(pu["history_years"]["value"])))
    return (z[:, None] * se * beta[None, :]) / BLOCK, note


def _anchor_offsets(classes_out, rr, cfg, s, cal):
    """({class: monthly offset added to the log shock}, notes). Compound classes: ln(1 + rate) / 12. Arithmetic classes: (ln(1 + rate) - ln E[exp(yearly shock)]) / 12."""
    spec = price_models.arithmetic_spec(cfg, s["return_table"])
    corr, notes = arithmetic_correction(cal, s, sorted(c for c in spec if c in classes_out))
    return {c: (math.log(1 + rr[c]) - corr.get(c, 0.0)) / BLOCK for c in classes_out}, notes


def _streams(seed, paths, first=0):
    """one random stream per path, keyed by the path's own index: paths first.. first + paths - 1 are the same whatever the chunking (the extension property)"""
    return [np.random.Generator(np.random.PCG64(np.random.SeedSequence(entropy=seed, spawn_key=(p,)))) for p in range(first, first + paths)]


def fast_shocks(months, paths, seed, settings=None, calibration=None):
    """Validation and calibration hook: the daily model's monthly zero-mean log shocks, shape (months, paths, classes), after the daily cap and the variance ceiling but BEFORE the monthly
    adjustment, the slow components and the monthly and yearly caps. Same random streams as generate_monthly."""
    s = _settings(settings)
    cal = calibration or load_calibration()
    adj, _ = _adjustment(cal)
    ceil = adj["variance_ceiling_ratio"] if (adj is not None and s["variance_ceiling"] and "variance_ceiling_ratio" in adj) else None
    jt = _Joint(cal, s["copula"], s["copula_df"], s["shock_cap"], ceil)
    rngs, st = _streams(int(seed), int(paths)), jt.start(int(paths))
    out = [jt.months(st, jt.draw(rngs)) for _ in range(-(-int(months) // BLOCK))]
    return np.concatenate(out)[:int(months)], jt.order


def _inflation_vector(s, months, inflation, first_month):
    """(monthly inflation rates as a numpy vector of length months, notes): the client's own rate, the monthly forecast (default) or Path A / a constant comparison case."""
    years_needed = -(-months // BLOCK)
    if inflation is not None:
        infl_m = np.repeat([(1.0 + float(inflation)) ** (1.0 / BLOCK) - 1.0] * years_needed, BLOCK)[:months]
        infl_notes = ["inflation: the client's own rate, a constant %.2f%% a year (RE-114), as equal monthly rates" % (100 * float(inflation))]
    elif s["inflation_case"] in ("default", "monthly_forecast"):
        infl_m, infl_notes = monthly_inflation_forecast(first_month, months, s["inflation_seasonality"])
    else:
        infl_y, infl_notes = price_models.inflation_series(s["inflation_case"], years_needed)
        infl_m = np.repeat([(1.0 + r) ** (1.0 / BLOCK) - 1.0 for r in infl_y], BLOCK)[:months]
        infl_notes = infl_notes + ["inflation: each year of Path A (or the constant comparison case) becomes 12 equal monthly rates; month 1 is the first month after the valuation date"]
    return infl_m, infl_notes


def generate_monthly(months, paths, seed, settings=None, calibration=None, real_return=None, inflation=None, first_month=None, first_path=0, as_arrays=False):
    """A MONTHLY scenario set for ALL classes (see the module header). months >= 1, paths >= 1, seed a non-negative whole number.
    inflation: None = the team's Path A (settings["inflation_case"]); a number = that constant yearly rate (the client's own rate, RE-114), turned into equal monthly rates.
    first_month: (year, month) of month 1, recorded in the set (None = not stated).
    first_path: the index of the first path made (path p of a run is the same whichever chunk it is made in, so chunks can be made in parallel and joined: see generate_parallel).
    as_arrays: True returns numpy arrays instead of lists of dicts (the list conversion is most of the time of a fast run): class_return (paths, months, classes) with the class names in "classes",
    and inflation as ONE vector (months,) because it is the same in every path."""
    s = _settings(settings)
    if int(months) < 1 or int(paths) < 1 or int(seed) < 0 or int(first_path) < 0:
        raise ValueError("months and paths must be at least 1 and seed and first_path non-negative whole numbers")
    first_path = int(first_path)
    months, paths, seed = int(months), int(paths), int(seed)
    cal = calibration or load_calibration()
    rr, cfg = _means(s["return_table"], real_return)
    years_needed = -(-months // BLOCK)
    infl_m, infl_notes = (np.zeros(months), []) if as_arrays == "shocks" else _inflation_vector(s, months, inflation, first_month)       # stored shocks carry no inflation
    adj, why = _adjustment(cal)
    ceil = adj["variance_ceiling_ratio"] if (adj is not None and s["variance_ceiling"] and "variance_ceiling_ratio" in adj) else None
    ceil_note = ("conditional variance of each class capped at 1.5 times the largest fitted variance of the real decade (RE-134)" if ceil is not None else
                 "no ceiling on the conditional variance (switched off or not available: %s)" % (why or "settings.variance_ceiling = False"))
    madj, mwhy = _monthly_adjustment(cal) if s["monthly_adjustment"] else (None, "settings.monthly_adjustment = False")
    jt = _Joint(cal, s["copula"], s["copula_df"], s["shock_cap"], ceil)
    order, K = jt.order, jt.K
    need = set(order) | set(DERIVED) | {cfg["excluded_wealth_class"]}
    missing = sorted(c for c in need if c not in rr)
    if missing:
        raise ValueError("no average return for class(es) %s" % missing)
    M = None
    if madj is not None:
        M = recolour_map(madj["sim_cov_monthly"], madj["target_sd_fast"], madj["real_corr_21"], float(s["dependence_weight"]))
        if M is None:
            madj, mwhy = None, "the monthly pilot covariance is not positive definite"
    slow = _Slow(cal, madj, seed, paths, first_path) if (madj is not None and s["slow_component"] and madj["slow"]["classes"]) else None
    tsd_m = np.array(madj["target_sd_monthly"]) if madj is not None else np.array([cal["classes"][c]["daily_sd"] * math.sqrt(21) for c in order])
    tsd_y = np.array([cal["classes"][c]["daily_sd"] * math.sqrt(DAYS) for c in order])
    if adj is not None and "target_sd" in adj:
        tsd_y = np.maximum(tsd_y, np.array(adj["target_sd"]))
    if s["monthly_cap_factor"] is None:
        lim_m = None
    elif madj is not None:
        lim_m = float(s["monthly_cap_factor"]) * np.array(madj["real_max_abs_21day"])
    else:
        lim_m = 5.0 * tsd_m                                               # no monthly file: a fixed 5 monthly standard deviations
    lim_y = None if s["yearly_cap_sd"] is None else float(s["yearly_cap_sd"]) * tsd_y
    rngs, st = _streams(seed, paths, first_path), jt.start(paths)
    logs = np.empty((years_needed * BLOCK, paths, K))
    _reg = regime_scales(s)
    reg_vec = np.array([_reg.get(c, 1.0) for c in order])
    for b in range(years_needed):
        x = jt.months(st, jt.draw(rngs))                                   # 12 x P x K, the daily model's monthly shocks
        if M is not None:
            x = x @ M.T
        if slow is not None:
            x[:, :, slow.idx] += slow.block()
        if lim_m is not None:
            x = np.clip(x, -lim_m, lim_m)
        if lim_y is not None:                                              # a 12-month block beyond the yearly bound is scaled back as a whole
            ys = x.sum(axis=0)
            x = x * np.minimum(1.0, lim_y / np.maximum(np.abs(ys), 1e-300))[None]
        logs[b * BLOCK:(b + 1) * BLOCK] = x * float(s["volatility_scale"]) * reg_vec          #: the regime scales a class's whole shock (after the caps)
    logs = logs[:months]
    classes_out = list(order) + list(DERIVED)
    off, anchor_notes = ({}, []) if as_arrays == "shocks" else _anchor_offsets(classes_out, rr, cfg, s, cal)       # a stored bank holds shocks only: its anchors are applied when it is served
    pshift, pnote = (None, None) if as_arrays == "shocks" else premium_shifts(classes_out, s, seed, paths, first_path, cal, cfg, real_return)
    if pnote:
        anchor_notes = list(anchor_notes) + [pnote]
    if as_arrays == "shocks":                                           # the bank's content: (paths, months, classes of the model) zero-mean log shocks after every cap, volatility_scale applied
        classes_out = list(order)
        class_return = np.ascontiguousarray(logs.transpose(1, 0, 2))
    elif as_arrays:
        src = [order.index(c) if c in order else order.index(DERIVED[c]) for c in classes_out]
        class_return = np.exp(logs[:, :, src].transpose(1, 0, 2) + np.array([off[c] for c in classes_out]) + (0.0 if pshift is None else pshift[:, None, :])) - 1.0      # (paths, months, classes)
    else:
        shock = {c: logs[:, :, order.index(c)] for c in order}
        shock.update({c: shock[DERIVED[c]] for c in DERIVED})
        ret = {c: np.exp(shock[c] + off[c] + (0.0 if pshift is None else pshift[:, j][None, :])) - 1 for j, c in enumerate(classes_out)}      # (months, paths)
        class_return = [[{c: float(ret[c][t, p]) for c in classes_out} for t in range(months)] for p in range(paths)]
    adj_note = ("monthly adjustment applied (config/monthly_adjustment.json sha256 %s..., dependence weight %.2f): monthly correlations and the monthly swing of cash and crypto moved toward the real "
                "21-day figures%s" % (madj["meta"]["sha256"][:12], s["dependence_weight"], "; slow components for %s give the yearly swing targets of RE-132" % ", ".join(madj["slow"]["classes"])
                                      if slow is not None else "; no slow components (switched off or none needed)")) if madj is not None else \
        "monthly adjustment not applied: " + mwhy
    notes = ["path generator V2 (monthly, price_model_lab): daily GJR-GARCH-t, corrected EGARCH-t (bonds) and GARCH-t (cash, crypto) per class summed into 21-day months, %s copula for the joint daily shocks; not a forecast" % s["copula"],
             "calibration: config/calibration.json sha256 %s... (one fund per class, daily data %s to %s)" % (cal["meta"]["sha256"][:12], cal["meta"]["window"][0], cal["meta"]["window"][1]),
             "averages: twelve months compound to the %s yearly average of each class (RE-59 reading); %s" % (
                 {"equilibrium": "equilibrium (RE-168)", "borrowed_long_run": "borrowed RE-36", "ten_year_window": "2016-2026 window"}[s["return_table"]], price_models.TABLE_NOTES[s["return_table"]])
             if real_return is None else "averages: given by the caller (real_return)",
             *([] if s["return_table"] != "equilibrium" or real_return is not None or (cfg.get("_equilibrium") or {}).get("calibration_sha256") == cal["meta"]["sha256"] else
               ["WARNING: the equilibrium table was built on another calibration (config/fixed_rates.json _equilibrium.calibration_sha256): run tools/build_equilibrium_returns.py"]),
             "all %d market classes are simulated together in every run; the portfolio only chooses the horizon and the holdings" % len(order),
             "individual_stock follows us_large_cap and bank_deposit_cd follows cash_and_t_bills unless a per-holding path is supplied (RE-64)",
             "paths start at each class's long-run volatility, not today's", adj_note, ceil_note,
             "caps (RE-131, V2): daily shocks at %s standard deviations, each month at %s times the largest real 21-day move of its class, each 12-month block at %s yearly standard deviations" % (
                 s["shock_cap"] or "no", s["monthly_cap_factor"] or "no", s["yearly_cap_sd"] or "no"),
             "monthly set: fund expense ratios are yearly, subtract ratio / 12 each month unless fees_already_in_returns; generated with return_table=%s and inflation_case=%s: use the same in the engine's settings" % (
                 s["return_table"], s["inflation_case"])] + anchor_notes + infl_notes
    return {"model": MODEL, "frequency": "monthly", "paths": paths, "months": months, "seed": seed,
            "first_month": None if first_month is None else {"year": int(first_month[0]), "month": int(first_month[1])},
            "class_return": class_return, "inflation": np.array(infl_m, dtype=float) if as_arrays else [[float(v) for v in infl_m] for _ in range(paths)],
            "first_path": first_path, **({"classes": classes_out} if as_arrays else {}),
            "income_yield": dict(cfg["income_yield"]), "excluded_wealth_class": cfg["excluded_wealth_class"], "fees_already_in_returns": s["return_table"] == "ten_year_window", "notes": notes,
            "settings": {k: s[k] for k in ("copula", "copula_df", "volatility_scale", "return_table", "inflation_case", "shock_cap", "monthly_cap_factor", "yearly_cap_sd", "variance_ceiling",
                                           "monthly_adjustment", "slow_component", "dependence_weight", "inflation_seasonality")}}


def _chunk(args):
    months, n, seed, kw, p0 = args
    return generate_monthly(months, n, seed, first_path=p0, as_arrays=True, **kw)


def generate_parallel(months, paths, seed, settings=None, calibration=None, real_return=None, inflation=None, first_month=None, workers=None, min_chunk=100):
    """The same set as generate_monthly(..., as_arrays=True) with the paths made in chunks by worker processes and joined (every path has its own stream, so the chunking changes nothing:
    bitwise equal for chunks of two or more paths, which is all this function makes; a one-path chunk would differ by about 2e-16 because the matrix routine takes another path).
    workers None = automatic: up to 8, one core free, and plain serial for small jobs (paths x months below 150,000: starting processes costs about a second); an explicit number is capped at the
    cores and at 61 (the Windows limit). Settings are checked here first, so a bad setting fails at once and not after the pool has started.
    On Windows a script that uses workers needs the `if __name__ == "__main__":` guard (Python's rule for starting processes): without it a clear RuntimeError is raised."""
    months, paths = int(months), int(paths)
    _settings(settings)
    cap = min(os.cpu_count() or 1, 61)
    auto = not workers
    workers = max(1, min(int(workers), cap)) if workers else max(1, min(8, cap - 1))
    n = 1 if (auto and paths * months < 150000) else max(1, min(workers, paths // max(int(min_chunk), 2)))
    kw = dict(settings=settings, calibration=calibration, real_return=real_return, inflation=inflation, first_month=first_month)
    if n == 1:
        return generate_monthly(months, paths, seed, as_arrays=True, **kw)
    edges = np.linspace(0, paths, n + 1).astype(int)
    try:
        with ProcessPoolExecutor(n) as pool:
            parts = list(pool.map(_chunk, [(months, int(edges[i + 1] - edges[i]), seed, kw, int(edges[i])) for i in range(n)]))
    except BrokenProcessPool:
        raise RuntimeError("the worker processes died at start-up: on Windows a script that uses workers must put its code under `if __name__ == " + chr(34) + "__main__" + chr(34) + ":` "
                           "(or use workers=1)") from None
    out = dict(parts[0])
    out["class_return"] = np.concatenate([q["class_return"] for q in parts], axis=0)
    out["paths"], out["first_path"] = paths, 0
    return out


# ---------------------------------------------------------------------------------------------------- calendar and portfolio side
def month_labels(first_month, months):
    """['YYYY-MM',...] for month 1.. months (first_month = (year, month) or the set's dict)."""
    y, m = (first_month["year"], first_month["month"]) if isinstance(first_month, dict) else first_month
    return ["%04d-%02d" % (y + (m - 1 + i) // 12, (m - 1 + i) % 12 + 1) for i in range(months)]


def to_arrays(scen):
    """The set as numpy arrays: ({'class_return': paths x months x classes, 'inflation': paths x months}, class order)."""
    if isinstance(scen["class_return"], np.ndarray):                   # already an array set (class order as in scen["classes"], inflation one vector)
        return {"class_return": scen["class_return"], "inflation": np.broadcast_to(scen["inflation"], (scen["paths"], scen["months"]))}, list(scen["classes"])
    classes = sorted(scen["class_return"][0][0])
    return {"class_return": np.array([[[row[c] for c in classes] for row in path] for path in scen["class_return"]]), "inflation": np.array(scen["inflation"])}, classes


def holdings(portfolio):
    """Every holding in a CI-shaped portfolio: [{id, cls, ticker, value}]."""
    out = []

    def walk(o):
        if isinstance(o, dict):
            if "exposure_class" in o and "holding_id" in o:
                out.append({"id": o["holding_id"], "cls": o["exposure_class"], "ticker": (o.get("product_ref") or {}).get("ticker"), "value": float(o.get("market_value") or 0.0)})
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(portfolio)
    return out


def horizon_months(persona=None, last_age=100, start_age=None, valuation_date=None, birth_year=None):
    """(months, first_month) of the simulation.
    With a valuation date and a birth year (from the persona, or given): month 1 is the month AFTER the valuation date and the last month is December of the year the primary person
    reaches last_age (the engine's last projection year is whole), so months = 12 (birth_year + last_age - valuation_year) + (12 - valuation_month).
    With only start_age (the age in the first projection year, as in): 12 (last_age - start_age + 1) months and first_month None (no calendar given)."""
    if valuation_date is None and birth_year is None and persona is not None and start_age is None:
        valuation_date = persona["valuation_date"]
        birth_year = int(str(persona["household"]["primary"]["date_of_birth"])[:4])
    if valuation_date is not None and birth_year is not None and start_age is None:
        vd = datetime.date.fromisoformat(str(valuation_date)[:10])
        months = 12 * (int(birth_year) + int(last_age) - vd.year) + (12 - vd.month)
        first = (vd.year + vd.month // 12, vd.month % 12 + 1)
    elif start_age is not None:
        months, first = 12 * (int(last_age) - int(start_age) + 1), None
    else:
        raise ValueError("give a persona (valuation date and birth date), a valuation date and birth year, or an explicit start_age")
    if months <= 0:
        raise ValueError("the primary person is already older than last_age (%s)" % last_age)
    return months, first


def stock_paths(scen, stock_holdings, seed, widen=1.2, calibration=None):
    """Method B per single-stock holding at monthly frequency: {holding_id: [path][month] real return}, plus notes. The company shock is yearly size x widen / sqrt(12) a month."""
    cal = calibration or load_calibration()
    tab, fb = cal["single_stock"]["table"], cal["single_stock"]["fallback"]
    P, N = scen["paths"], scen["months"]
    cr = scen["class_return"]
    if isinstance(cr, np.ndarray):                                     # an array set (as_arrays): classes named in scen["classes"]
        rm, rc = cr[:, :, scen["classes"].index(MARKET_CLASS)], cr[:, :, scen["classes"].index(CASH_CLASS)]
    else:
        rm = np.array([[cr[p][t][MARKET_CLASS] for t in range(N)] for p in range(P)])
        rc = np.array([[cr[p][t][CASH_CLASS] for t in range(N)] for p in range(P)])
    out, notes = {}, []
    for h in stock_holdings:
        tk = h["ticker"]
        beta, sig = tab.get(tk, [fb["beta"], fb["shock_vol_yearly"]]) if tk else (fb["beta"], fb["shock_vol_yearly"])
        if not tk or tk not in tab:
            notes.append("holding %s (%s): ticker not in the calibration table, all-stock medians used (beta %.2f, shock %.1f%%; open decision L-26)" % (h["id"], tk, fb["beta"], 100 * fb["shock_vol_yearly"]))
        key = zlib.crc32(str(tk if tk else "holding:" + str(h["id"])).encode())      # a stock without a ticker must not share one shock stream with every other such stock
        f0 = int(scen.get("first_path", 0))                                # the shock stream of a path follows the path's own index, whatever chunk it was made in
        shocks = np.array([np.random.Generator(np.random.PCG64(np.random.SeedSequence(entropy=int(seed), spawn_key=(2, p, key)))).standard_normal(N) for p in range(f0, f0 + P)])
        r = rm + (beta - 1.0) * (rm - rc) + sig * widen / math.sqrt(BLOCK) * shocks
        out[h["id"]] = np.maximum(r, -0.99) if isinstance(cr, np.ndarray) else np.maximum(r, -0.99).tolist()
    if out:
        notes.append("single stocks: Method B at monthly frequency (r = market + (beta - 1)(market - cash) + shock), market class %s, monthly shock = yearly size x %.1f (assumption L-33) / sqrt(12), "
                     "alpha 0, shock seeded per (seed, path, ticker)" % (MARKET_CLASS, widen))
    return out, notes


def check_scenario_set(scen, needed_classes=None):
    """The contract check of PRICE_MODEL_SPEC.md section 8, check 7, for a monthly set: raises ValueError if the set cannot be read."""
    P, N = scen["paths"], scen["months"]
    if scen.get("frequency") != "monthly":
        raise ValueError("the set is not a monthly set")
    if isinstance(scen["class_return"], np.ndarray):                   # an array set: shapes, classes and finiteness in a few vectorised calls
        cr, cl = scen["class_return"], scen["classes"]
        if cr.dtype != np.float64 or len(set(cl)) != len(cl):
            raise ValueError("array set: class_return must be float64 and the class names must be distinct")
        try:
            infl = np.asarray(scen["inflation"], dtype=float)
        except (TypeError, ValueError):
            raise ValueError("array set: inflation must be numbers")
        if cr.shape != (P, N, len(cl)) or infl.shape != (N,):
            raise ValueError("array set: class_return must be paths x months x classes and inflation one vector of months")
        miss = sorted((set(needed_classes or cl) | {scen["excluded_wealth_class"]}) - set(cl))
        if miss:
            raise ValueError("classes missing from the scenario set: %s" % miss)
        if not np.isfinite(cr).all() or (cr <= -1.0).any() or not np.isfinite(infl).all() or (infl <= -1.0).any():
            raise ValueError("class returns and inflation must be finite and above -100%")
        return True
    if len(scen["class_return"]) != P or any(len(r) != N for r in scen["class_return"]):
        raise ValueError("class_return must hold paths x months entries")
    if len(scen["inflation"]) != P or any(len(r) != N for r in scen["inflation"]):
        raise ValueError("inflation must hold paths x months entries")
    first = scen["class_return"][0][0]
    need = set(needed_classes or first) | {scen["excluded_wealth_class"]}
    miss = sorted(need - set(first))
    if miss:
        raise ValueError("classes missing from the scenario set: %s" % miss)
    try:
        arr = np.array([[[row[c] for c in sorted(first)] for row in path] for path in scen["class_return"]], dtype=float)
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("class_return rows must hold the same classes as the first one, as numbers (%s)" % exc)
    if not np.isfinite(arr).all() or (arr <= -1.0).any():
        raise ValueError("class returns must be finite and above -100%")
    if not np.isfinite(np.array(scen["inflation"], dtype=float)).all():
        raise ValueError("inflation must be finite")
    return True


_PATH_CACHE = {}
_CACHE_LOCK = threading.Lock()
_STATE_FILES = ("config/premium_uncertainty.json", "config/volatility_regime.json", "config/calibration.json", "config/monthly_adjustment.json", "config/yearly_adjustment.json", "config/fixed_rates.json", "config/arithmetic_anchor.json", "config/inflation.json",
                "config/inflation_monthly_path.csv", "config/inflation_monthly_path_meta.json", "inputs/INFLATION_PATH_2026-11-16/inflation_path_A_2027_2100.csv")


def _state_key():
    """sha256 of every file that feeds a generated set (line endings normalised): a changed file must never be answered from the cache."""
    out = []
    for rel in _STATE_FILES:
        f = ROOT / rel
        out.append(hashlib.sha256(f.read_bytes().replace(b"\r\n", b"\n")).hexdigest() if f.exists() else "")
    return tuple(out)


def clear_path_cache():
    with _CACHE_LOCK:
        _PATH_CACHE.clear()


def _share(scen):
    """What a cached set hands out: read-only VIEWS (a view of a read-only array cannot be made writable) and copies of the small mutable parts, so a consumer cannot corrupt the cache."""
    out = dict(scen)
    for k in ("class_return", "inflation"):
        out[k] = scen[k].view()
        out[k].setflags(write=False)
    for k in ("settings", "income_yield"):
        out[k] = dict(scen[k])
    out["first_month"] = None if scen["first_month"] is None else dict(scen["first_month"])
    out["notes"], out["classes"] = list(scen["notes"]), list(scen["classes"])
    return out


def generate_for_portfolio(portfolio, persona=None, last_age=100, start_age=None, paths=200, seed=1, settings=None, calibration=None, real_return=None, valuation_date=None, birth_year=None,
                           output="lists", workers=1, cache=False, bank=None):
    """Portfolio and last age in, monthly paths out. Returns {scenario_set, holding_paths, holdings, notes, horizon}.
    The class paths do not depend on the portfolio (only the horizon does), so two portfolios of the same client share identical paths.
    output "lists" (default, the engine's format: lists of dicts) or "arrays" (numpy: class_return paths x months x classes, inflation one vector, holding_paths arrays: far faster to make and to hold).
    workers: 1 = this process; more (or None = up to 8) make the paths in worker processes (arrays only; identical numbers). cache (arrays only): keep the last two class-path sets so that the
    current portfolio and every proposed portfolio of one client are generated once; the cached arrays are read-only.
    bank: a folder made by retirement/path_bank.py (arrays only): used when it can serve the request (see path_bank), otherwise live generation and a note giving the reason."""
    if output not in ("lists", "arrays"):
        raise ValueError("output must be 'lists' or 'arrays'")
    if output == "lists" and bank is not None:
        raise ValueError("the stored bank needs output='arrays'")
    if output == "lists" and (cache or workers != 1):
        raise ValueError("workers and cache need output='arrays' (lists of dicts are slow to pass between processes and too big to cache)")
    s = _settings(settings)
    months, first = horizon_months(persona, last_age, start_age, valuation_date, birth_year)
    client_rate = ((persona or {}).get("profile") or {}).get("client_inflation_rate")        # RE-114: the engine replaces the path with this constant
    crate = None if client_rate is None else float(client_rate)
    # the cache is bypassed for a custom calibration object; the key holds the sha256 of every input file and the bank, so an edited file or another bank never gets a stale or foreign set
    key = (months, int(paths), int(seed), json.dumps(s, sort_keys=True), repr(real_return), crate, repr(first), str(bank), _state_key()) if (cache and calibration is None) else None
    scen = None
    if key is not None:
        with _CACHE_LOCK:
            if key in _PATH_CACHE:
                _PATH_CACHE[key] = scen = _PATH_CACHE.pop(key)             # least recently used goes first
    if scen is not None:
        scen = _share(scen)
    else:
        bank_note = None
        if bank is not None:                                           # the stored bank when it can serve this request, else live generation with the reason in the notes
            from . import path_bank
            scen, why = path_bank.serve(bank, months, paths, seed, s, calibration, real_return, crate, first)
            if scen is None:
                bank_note = "stored bank not used (%s): the paths were generated live" % why
        if scen is None and output == "arrays":
            scen = generate_parallel(months, paths, seed, s, calibration, real_return, crate, first, workers=workers) if workers != 1 else generate_monthly(months, paths, seed, s, calibration, real_return, crate, first, as_arrays=True)
            if bank_note:
                scen["notes"] = list(scen["notes"]) + [bank_note]
        elif scen is None:
            scen = generate_monthly(months, paths, seed, s, calibration, real_return, crate, first)
        if output == "arrays":
            scen["class_return"].setflags(write=False)
            scen["inflation"].setflags(write=False)
            if key is not None:
                with _CACHE_LOCK:
                    while len(_PATH_CACHE) >= 2:
                        _PATH_CACHE.pop(next(iter(_PATH_CACHE)))
                    _PATH_CACHE[key] = scen
                scen = _share(scen)
    hs = holdings(portfolio)
    classes_needed = {h["cls"] for h in hs if h["cls"] != "annuity"}
    check_scenario_set(scen, classes_needed)
    stocks = [h for h in hs if h["cls"] == "individual_stock"]
    hp, notes = (stock_paths(scen, stocks, seed, s["widen"], calibration) if (stocks and s["stock_layer"]) else ({}, []))
    if stocks:      # the notes of a scenario set are the ones a consumer copies into a result's flags
        scen = dict(scen, notes=list(scen["notes"]))                   # a cached set is shared: never edit its notes in place
        scen["notes"].append("single stocks held (%s): the class return of us_large_cap is applied to them unless the per-stock monthly paths (holding_paths, a separate output) are used%s"
                             % (", ".join(sorted({str(h["ticker"]) for h in stocks})), "; " + "; ".join(notes) if notes else ""))
    return {"scenario_set": scen, "holding_paths": hp, "holdings": hs, "notes": notes,
            "horizon": {"months": months, "first_month": scen["first_month"], "last_age": last_age, "start_age": start_age}}
