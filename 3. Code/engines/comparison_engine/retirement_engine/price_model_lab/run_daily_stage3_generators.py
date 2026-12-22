"""Stage 3, generators on DAILY data: combinations of the retained marginal models and the correlation step, with the team's checks, at a path
count large enough to settle check 5 (1,500 paths; 3,000 for the doubling). Run from the project folder:
    python -I price_model_lab/run_daily_stage3_generators.py       (writes RESULTS_DAILY_STAGE3_GENERATORS.md)

Generators (all fitted on the same 2,504 days, so this checks the fit of the shape, L-28):
  g3_ccc_garch_t          GARCH(1,1)-t per class, Gaussian copula on the standardised residuals' correlation  (stage 2d's retained generator)
  g4_stationary_bootstrap whole days resampled in blocks of mean 126 days
  g5_ccc_egarch_t         EGARCH-t per class, same copula
  g6_ccc_gjr_t            GJR-GARCH-t per class, same copula
  g7_fhs_garch            GARCH-t volatility per class, whole days of standardised residuals resampled jointly (multivariate filtered historical simulation)
  g8_mix_ccc              per-class best marginal from the one-class results: EGARCH-t for the six equity-like classes and gold, EWMA(0.97)-t for bonds
                          and TIPS, GARCH-t for cash and crypto; same copula
  g5b_ccc_egarch_corrected  EGARCH-t with its constant shifted until a pilot simulation's swing matches the sample's (EGARCH's average variance runs high, L-46)
  g9_mix_gjr              like g8 with GJR-t in place of EGARCH-t
  g10_mix_egarch_corrected  like g8 with the corrected EGARCH-t
  g11_mix_gjr_egc_bonds   GJR-t for equity-like classes and gold, corrected EGARCH-t for bonds and TIPS (EWMA is not stationary, L-46), GARCH-t for cash and crypto
Checks and pass marks are those of stage 2d (L-30, L-31); statistics and definitions are imported from run_daily_stage2d.py."""
import math
import pathlib
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from scipy import stats

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import daily_data as dd  # noqa: E402
import run_daily_stage2d as G  # noqa: E402  (stats_matrix, sim_bootstrap, SNAMES)
import strategies as S  # noqa: E402
import strategies_ext as E  # noqa: E402

DATA = ROOT / "inputs" / "ASSET_DATA_V2"
N_PATHS, CHUNK, SEED, LAM = 1500, 250, 20261118, 0.97


def fit_marginal(kind, x, mu):
    e = np.asarray(x) - mu
    el = e.tolist()
    if kind == "garch":
        a, b, nu, v = S.GarchT().fit(x, mu)
        h = np.array(S._garch_h(el, a, b, v * (1 - a - b), v)[:-1])
        return {"kind": kind, "p": (a, b, v), "nu": nu, "z": e / np.sqrt(h)}
    if kind == "gjr":
        a, g, b, nu, v = E.GjrGarchT().fit(x, mu)
        h = np.array(E.GjrGarchT._h(el, a, g, b, v * (1 - a - g / 2 - b), v)[:-1])
        return {"kind": kind, "p": (a, g, b, v), "nu": nu, "z": e / np.sqrt(h)}
    if kind in ("egarch", "egarch_c"):
        a, g, b, nu, lv = E.EgarchT().fit(x, mu)
        lh = np.array(E.EgarchT._lh(el, a, g, b, (1 - b) * lv, lv, nu)[:-1])
        return {"kind": kind, "p": (a, g, b, lv), "nu": nu, "z": e / np.exp(0.5 * lh), "shift": 0.0}
    nu, v = E.EwmaT(LAM).fit(x, mu)
    h, hs = v, []
    for t in el:
        hs.append(h)
        h = LAM * h + (1 - LAM) * t * t
    return {"kind": "ewma", "p": (v,), "nu": nu, "z": e / np.sqrt(np.array(hs))}


def run_marginal(m, mu, z):
    """z: n x T unit-variance shocks -> n x T simulated log returns."""
    n, T = z.shape
    out = np.empty((n, T))
    k, p = m["kind"], m["p"]
    if k == "garch":
        a, b, v = p
        h = np.full(n, v)
        for t in range(T):
            e = np.sqrt(h) * z[:, t]
            out[:, t] = mu + e
            h = v * (1 - a - b) + a * e * e + b * h
    elif k == "gjr":
        a, g, b, v = p
        h = np.full(n, v)
        for t in range(T):
            e = np.sqrt(h) * z[:, t]
            out[:, t] = mu + e
            h = v * (1 - a - g / 2 - b) + (a + g * (e < 0)) * e * e + b * h
    elif k in ("egarch", "egarch_c"):
        a, g, b, lv = p
        sh = m.get("shift", 0.0)
        ez = E._abs_z_mean(m["nu"])
        lh = np.full(n, lv)
        for t in range(T):
            out[:, t] = mu + np.exp(0.5 * lh) * z[:, t]
            lh = np.clip((1 - b) * lv + sh + b * lh + a * (np.abs(z[:, t]) - ez) + g * z[:, t], -40.0, 5.0)
    else:
        (v,) = p
        h = np.full(n, v)
        for t in range(T):
            e = np.sqrt(h) * z[:, t]
            out[:, t] = mu + e
            h = LAM * h + (1 - LAM) * e * e
    return out


def build_ccc(kinds):
    cache = {}

    def sim(X, n, rng):
        T, p = X.shape
        mu = X.mean(0)
        if "m" not in cache:
            cache["m"] = [fit_marginal(kinds[j], X[:, j], mu[j]) for j in range(p)]
            cache["R"] = np.corrcoef(np.column_stack([m["z"] for m in cache["m"]]), rowvar=False)
            prng = np.random.default_rng(SEED + 99)
            for j, m in enumerate(cache["m"]):
                if m["kind"] == "egarch_c":   # EGARCH's average variance runs above its target; shift the constant until the pilot swing matches the sample's
                    for _ in range(3):
                        nu = m["nu"]
                        z = prng.standard_t(nu, size=(600, T)) * math.sqrt((nu - 2) / nu)
                        v_sim = float(np.mean(run_marginal(m, mu[j], z) ** 2 - 0)) if False else float(np.mean((run_marginal(m, 0.0, z)) ** 2))
                        m["shift"] += (1 - m["p"][2]) * math.log(float(np.var(X[:, j])) / v_sim)
        ms = cache["m"]
        Gz = rng.multivariate_normal(np.zeros(p), cache["R"], size=(n, T))
        out = np.empty((n, T, p))
        for j in range(p):
            nu = ms[j]["nu"]
            z = stats.t.ppf(stats.norm.cdf(Gz[:, :, j]), nu) * math.sqrt((nu - 2) / nu)
            out[:, :, j] = run_marginal(ms[j], mu[j], z)
        return out
    return sim


def build_fhs(kind):
    cache = {}

    def sim(X, n, rng):
        T, p = X.shape
        mu = X.mean(0)
        if "m" not in cache:
            cache["m"] = [fit_marginal(kind, X[:, j], mu[j]) for j in range(p)]
            cache["Z"] = np.column_stack([m["z"] for m in cache["m"]])
        Z = cache["Z"]
        idx = rng.integers(0, T, size=(n, T))
        out = np.empty((n, T, p))
        for j in range(p):
            out[:, :, j] = run_marginal(cache["m"][j], mu[j], Z[:, j][idx])
        return out
    return sim


def stats_of(f, X, n, seed):
    rng = np.random.default_rng(seed)
    parts = [G.stats_matrix(f(X, min(CHUNK, n - i), rng)) for i in range(0, n, CHUNK)]
    return np.vstack(parts)


def evaluate(args):
    name, X, classes = args
    p = X.shape[1]
    f = {"g3_ccc_garch_t": build_ccc(["garch"] * p), "g4_stationary_bootstrap": G.sim_bootstrap, "g5_ccc_egarch_t": build_ccc(["egarch"] * p),
         "g6_ccc_gjr_t": build_ccc(["gjr"] * p), "g7_fhs_garch": build_fhs("garch"),
         "g8_mix_ccc": build_ccc([("egarch" if c in MIX_EGARCH else "ewma" if c in MIX_EWMA else "garch") for c in classes]),
         "g5b_ccc_egarch_corrected": build_ccc(["egarch_c"] * p),
         "g9_mix_gjr": build_ccc([("gjr" if c in MIX_EGARCH else "ewma" if c in MIX_EWMA else "garch") for c in classes]),
         "g10_mix_egarch_corrected": build_ccc([("egarch_c" if c in MIX_EGARCH else "ewma" if c in MIX_EWMA else "garch") for c in classes]),
         "g11_mix_gjr_egc_bonds": build_ccc([("gjr" if c in MIX_EGARCH else "egarch_c" if c in MIX_EWMA else "garch") for c in classes])}[name]
    sm = stats_of(f, X, N_PATHS, SEED)
    sm2 = stats_of(f, X, 2 * N_PATHS, SEED + 1)
    return name, sm, sm2


MIX_EGARCH = {"us_large_cap", "us_growth_nasdaq", "us_total_mid_small", "international_equity", "balanced_target_date", "real_estate_listed", "gold_and_commodities"}
MIX_EWMA = {"bonds_nominal", "tips"}


def main():
    dates, classes, R, rep = dd.class_daily_returns(DATA)
    X = np.log1p(R)
    p = len(classes)
    real = G.stats_matrix(X[None])[0]
    labels = [f"{s} {c}" for s in G.SNAMES for c in classes] + ["avg_pairwise_corr"]
    blk = lambda nm: slice(G.SNAMES.index(nm) * p, (G.SNAMES.index(nm) + 1) * p)
    names = ["g3_ccc_garch_t", "g4_stationary_bootstrap", "g5_ccc_egarch_t", "g6_ccc_gjr_t", "g7_fhs_garch", "g8_mix_ccc",
             "g5b_ccc_egarch_corrected", "g9_mix_gjr", "g10_mix_egarch_corrected", "g11_mix_gjr_egc_bonds"]
    with ProcessPoolExecutor(max_workers=len(names)) as ex:
        results = list(ex.map(evaluate, [(n, X, classes) for n in names]))
    L = ["# Stage 3 results (daily): generators and the team's checks at a larger path count", "",
         f"Real data: {len(dates)} days, 11 classes. {N_PATHS} simulated 10-year daily histories per generator (3,000 for the doubling), seed {SEED}. "
         "Fitted on the same days (L-28). Pass marks: check 2 at 15% or fewer of the 89 statistics outside the simulated 2.5%-97.5% range; "
         "check 5 when every median swing and worst-252-day shifts by under 0.1 of its spread when paths double (L-30, L-31).", ""]
    summary = ["| Generator | Check 1: swings (largest miss; 21-day swing) | Check 2: real stats outside range | Check 3: real worst day makeable | Check 5: stable at 2N |", "|---|---|---|---|---|"]
    detail = []
    for name, sm, sm2 in results:
        miss = np.abs(sm[:, blk("vol")].mean(axis=0) / real[blk("vol")] - 1)
        miss21 = np.abs(sm[:, blk("vol_21d")].mean(axis=0) / real[blk("vol_21d")] - 1)
        pct = (sm < real[None, :]).mean(axis=0) + 0.5 * (sm == real[None, :]).mean(axis=0)
        out = np.where((pct < 0.025) | (pct > 0.975))[0]
        share = len(out) / len(real)
        below = int((np.percentile(sm[:, blk("worst_day")], 1, axis=0) <= real[blk("worst_day")]).sum())
        shift = lambda nm: (np.abs(np.median(sm2[:, blk(nm)], axis=0) - np.median(sm[:, blk(nm)], axis=0)) / sm[:, blk(nm)].std(axis=0)).max()
        dv, dw = shift("vol"), shift("worst_252d")
        c1, c2, c5 = miss.max() <= 0.10, share <= 0.15, (dv < 0.10 and dw < 0.10)
        summary.append(f"| {name} | {'pass' if c1 else 'FAIL'} ({miss.max():.0%}; {miss21.max():.0%}) | {'pass' if c2 else 'FAIL'} ({len(out)} of {len(real)} = {share:.0%}) | {below} of {p} classes | "
                       f"{'pass' if c5 else 'FAIL'} (swing {dv:.2f}, worst-252d {dw:.2f}) |")
        detail += [f"### {name}: statistics where the real decade falls outside the simulated 95% range", ""] + (
            [f"- {labels[i]}: real {real[i]:+.3f}, simulated median {np.median(sm[:, i]):+.3f}, real at the {pct[i]:.1%} point" for i in out] or ["- none"]) + [""]
        print(name, "c1", c1, "c2", c2, len(out), "c5", c5, f"{dv:.2f}/{dw:.2f}", flush=True)
    L += summary + [""] + detail
    (HERE / "RESULTS_DAILY_STAGE3_GENERATORS.md").write_text("\n".join(L) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
