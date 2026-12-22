"""The DOMINANCE decider (comparison engine, 23 Nov 2026, round M-072; the user's decision of 23 Nov: dominance decides, the needs-before-wants ladder only breaks ties).

WHY.  The weighted modes add numbers of different kinds (a Sharpe point, a tax-drag point, a probability) with weights and scales that nobody measured (docs/DECISION_DESIGN.md step 2-3).  Here NOTHING is weighted or scaled.
Every criterion is a plain quantity compared between two portfolios on the SAME paths (projection) or the SAME months (back-test); the only tolerance is the measured noise of that very difference.

THE RULE.  For one criterion, d = (PI minus CI, signed so that positive = better for the client) and se = the standard error of d:
    projection criteria   paired by path:  d = mean over paths of the difference, se = sd / sqrt(paths); for the yes/no criteria (funded, the curve at each age, legacy) se = sqrt(b + c) / n
                          with b, c the paths where only one portfolio has it (McNemar's null form, as in pipeline/gates.py), so one discordant path can never decide (the same paths for every candidate, RE-16)
    back-test criteria    paired by month: d = difference of the statistic on the real months, se = sd over resampled histories of the same difference, the resamples
                          being the back-test's own paired stationary block bootstrap (mean block 6 months, 4,000 resamples, btengine/compare.py B39), the SAME index paths for every candidate.
    status:  'better' if d > k*se, 'worse' if d < -k*se, else 'same' (the data cannot tell).   k = ONE standard error = the smallest difference the simulation can see: the convention of pipeline/gates.py
    (D-045, 19 Nov: "relative to the CI, no hard-coded bar"); it is returned with every result and the verdict is repeated at 2 standard errors.
A PI DOMINATES the CI when it is worse on NO criterion and better on at least one.  A PI is DOMINATED when it is better on none and worse on at least one.  EQUIVALENT: neither.  TRADE-OFF: better on some, worse on others.
VERDICT.  switch_to the PI that dominates; keep the CI when no PI dominates and none offers a trade-off; no_single_answer when some PI offers a trade-off and none dominates (the report presents the trade-off, never one answer);
several dominating PIs that do not dominate each other are separated by the needs-before-wants LADDER (income security, legacy if a goal, downside, wealth, then the lowest Day-0 cost), each rung with the same paired-noise tolerance
and no other margin.  The suitability gates (G1 to G4) come first; G1 is the paired form on the back-test's simulated histories (see g1: a proposal may not breach the client's stated limit on more resampled histories than the current portfolio, beyond one paired standard error; no fixed 25 percent grace).
THE CRITERIA (all from the engines, none invented): funded to the last age; the chance the money lasts at EVERY age from the withdrawal start to the last age (curve dominance, D2); unfunded share of spending; MEDIAN real wealth at the last age;
legacy goal met (only with a goal); lifetime tax plus costs; and, from the back-test, the worst fall, the average of the worst 5 percent of months, and the net-of-fee growth rate.  The Day-0 cost is inside every outcome (a PI starts from the
post-transition record) and is used only as the last tie-break.  KNOWN LIMIT: the curve is tested at every age, so by chance alone one age can look 'worse' at k = 1 (a multiple-comparison effect); the 2-standard-error repeat shows it."""
from __future__ import annotations

import math

import numpy as np

K_SE = 1.0
BOOT = {"resamples": 4000, "mean_block_months": 6, "seed": 20261117}          # the back-test's own B39 setting (btengine/compare.py RISK_TEST)
TOL = 1e-12
BINARY = ("funded", "curve", "legacy")
MEDIAN = ("wealth", "tax_costs")          # V19/V20: money outcomes are compared by the MEDIAN of the paired path differences, not the mean: a fat-tailed asset (crypto: 67% a year
                                          # volatility) gives a few paths with absurd end wealth that move a mean by more than everything else; the
                                          # median is what a typical client experiences and cannot be moved by a handful of paths
MEDIAN_BOOT = {"resamples": 2000, "seed": 20261130}   # paired bootstrap of the paths for the standard error of a difference of medians

CRITERIA = [   # id, plain name, group, higher_is_better
    ("funded", "Plan funded to the last age", "retirement", True),
    ("curve", "Chance the money lasts, at every age", "retirement", True),
    ("unfunded", "Share of spending left unfunded", "retirement", False),
    ("wealth", "Real wealth at the last age (median, after embedded tax)", "retirement", True),
    ("legacy", "Legacy goal met", "retirement", True),
    ("tax_costs", "Lifetime tax plus costs (median)", "retirement", False),
    ("maxdd", "Worst back-tested fall", "back-test", False),
    ("cvar5", "Average of the worst 5% of months", "back-test", False),
    ("growth", "Growth rate after fees (back-test)", "back-test", True),
]
NAME = {c[0]: c[1] for c in CRITERIA}
GROUP = {c[0]: c[2] for c in CRITERIA}
HIGHER = {c[0]: c[3] for c in CRITERIA}


# ------------------------------------------------------------------------------------------------ back-test statistics on monthly returns
def _boot_index(T, n, block, rng):
    """stationary bootstrap (Politis and Romano 1994), the same construction as btengine/compare.py: a new block starts with probability 1/block"""
    idx = np.empty((n, T), dtype=int)
    idx[:, 0] = rng.integers(0, T, n)
    jump = rng.random((n, T)) < 1.0 / block
    fresh = rng.integers(0, T, (n, T))
    for t in range(1, T):
        idx[:, t] = np.where(jump[:, t], fresh[:, t], (idx[:, t - 1] + 1) % T)
    return idx


def _maxdd(r):
    w = np.cumprod(1.0 + r, axis=-1)
    w = np.concatenate([np.ones(w.shape[:-1] + (1,)), w], axis=-1)
    return (1.0 - w / np.maximum.accumulate(w, axis=-1)).max(axis=-1)


def _cvar5(r):
    k = max(1, int(round(0.05 * r.shape[-1])))
    return -np.sort(r, axis=-1)[..., :k].mean(axis=-1)


def _growth(r):
    T = r.shape[-1]
    return np.prod(1.0 + r, axis=-1) ** (12.0 / T) - 1.0


STATS = {"maxdd": _maxdd, "cvar5": _cvar5, "growth": _growth}


def backtest_noise(returns: dict, boot: dict | None = None) -> dict:
    """returns = {label: monthly return array on the SAME months} -> {"months", "stats": {label: {crit: (value on the real months, array over the resamples)}}}.  One index matrix for every candidate."""
    b = dict(BOOT, **(boot or {}))
    labels = [k for k, v in returns.items() if v is not None and len(v) >= 24]
    if not labels:
        return {"months": 0, "stats": {}}
    T = min(len(np.asarray(returns[k])) for k in labels)
    rng = np.random.default_rng(b["seed"])
    idx = _boot_index(T, b["resamples"], b["mean_block_months"], rng)
    out = {}
    for k in labels:
        r = np.asarray(returns[k], float)[:T]
        out[k] = {c: (float(fn(r)), fn(r[idx])) for c, fn in STATS.items()}
    return {"months": T, "stats": out, "boot": b}


def mdd_se(noise: dict, label: str):
    """the standard error of one candidate's back-tested worst fall (sd over the resampled histories), None when it cannot be computed (reported only; the gate uses g1 below)"""
    s = (noise.get("stats") or {}).get(label)
    return None if not s else float(np.std(s["maxdd"][1], ddof=1))


def g1(noise: dict, label: str, ci_label: str, limit: float, k: float = K_SE):
    """Gate G1 on the back-test's simulated histories (the user's choice of 23 Nov 2026: the paired form, relative to the CI, no fixed grace).
    breach_share = the share of resampled histories (the paired stationary block bootstrap, the same index paths for every candidate) in which the candidate's worst fall exceeds the client's stated limit.
    A PROPOSAL fails (, 24 Nov 2026) only when BOTH hold: (1) it breaches the limit on MORE resampled histories than the current portfolio, by more than k standard errors of the paired difference
    (McNemar's null form over the histories: d = (b - c) / R, se = sqrt(b + c) / R, b = histories where only the proposal breaches, c = only the current portfolio) and (2) its real worst fall is deeper than the current portfolio's by more than
    k bootstrap standard errors of that difference (the same test as the 'worst fall' criterion of dominance; condition (1) alone is only Monte-Carlo-sized noise).
    The CURRENT portfolio is judged against the limit alone: it fails only when its fall exceeds the limit in a MAJORITY of resampled histories.
    absolute_ok = the candidate does not fail that majority test (used when the current portfolio fails and a proposal must actually respect the limit)."""
    st = noise.get("stats") or {}
    me = st.get(label)
    if not me:
        return None
    a = me["maxdd"][1] > limit
    out = {"limit": limit, "breach_share": float(a.mean()), "absolute_ok": bool(a.mean() <= 0.5), "resamples": int(a.size)}
    if label != ci_label and st.get(ci_label):
        c0 = st[ci_label]["maxdd"][1] > limit
        b, c = int((a & ~c0).sum()), int((~a & c0).sum())
        out["ci_breach_share"] = float(c0.mean())
        sa, sb = st[label]["maxdd"], st[ci_label]["maxdd"]                       #: the real worst fall of the proposal against the current portfolio, with the paired bootstrap error of that difference
        fd, fse = float(sa[0] - sb[0]), float(np.std(sa[1] - sb[1], ddof=1))
        out["paired"] = {"d": (b - c) / a.size, "se": math.sqrt(b + c) / a.size, "only_proposal": b, "only_ci": c,
                         "fall": {"d": fd, "se": fse, "deeper_beyond_noise": bool(fd > k * fse + TOL)}}
    return out


# ------------------------------------------------------------------------------------------------ evidence per candidate
def _arrays(c: dict, ids: list, f: dict, last_age: float):
    pp = c["rt"]["_per_path"]
    g = lambda key, fn=float: np.array([fn(pp[i][key]) for i in ids])      # noqa: E731
    out = {"funded": g("funded"), "unfunded": g("unfunded_share"), "wealth": np.array([pp[i].get("terminal_after_tax", pp[i]["terminal"]) for i in ids]),   # LOOP D-026: after the tax embedded in tax-deferred money
           "tax_costs": np.array([pp[i]["lifetime_tax"] + pp[i]["lifetime_costs"] for i in ids])}
    goal = f.get("legacy_goal") or 0.0
    if goal > 0 and f.get("legacy_importance") in ("nice_to_have", "essential"):
        out["legacy"] = np.array([1.0 if pp[i]["terminal"] >= goal else 0.0 for i in ids])
    a0 = int(math.ceil(float(f.get("withdrawal_start_age") or 0.0)))
    ages = list(range(a0, int(math.floor(last_age)) + 1))
    dep = np.array([np.inf if pp[i]["depletion_age"] is None else float(pp[i]["depletion_age"]) for i in ids])   #: the first year with unpaid spending (metrics._per_path)
    out["curve"] = np.stack([(dep > a).astype(float) for a in ages], axis=1) if ages else np.ones((len(ids), 1))
    out["_ages"] = ages
    return out


def _status(d, se, k):
    if d is None or se is None or not (math.isfinite(d) and math.isfinite(se)):
        return "unknown"
    if se <= TOL:
        return "better" if d > TOL else ("worse" if d < -TOL else "same")
    return "better" if d > k * se + TOL else ("worse" if d < -k * se - TOL else "same")


class Evidence:
    """the paired evidence of all candidates; pair(a, b, crit, k) compares ANY two candidates (CI vs PI, or PI vs PI for the tie-break)"""

    def __init__(self, cands, f, noise, last_age):
        self.f, self.noise = f, noise
        self.ok = {c["label"]: c for c in cands if (c.get("rt") or {}).get("status") == "ok" and c["rt"].get("_per_path")}
        ids = None
        for c in self.ok.values():
            s = set(c["rt"]["_per_path"])
            ids = s if ids is None else ids & s
        self.ids = sorted(ids or [])
        self.arr = {k: _arrays(c, self.ids, f, last_age) for k, c in self.ok.items()} if len(self.ids) >= 2 else {}
        self.stats = noise.get("stats") or {}

    def has(self, label):
        return label in self.arr

    def pair(self, a: str, b: str, crit: str, k: float = K_SE) -> dict | None:
        """candidate a versus candidate b on one criterion: d > 0 means a is better.  None when the criterion does not apply"""
        sign = 1.0 if HIGHER[crit] else -1.0
        if GROUP[crit] == "retirement":
            if a not in self.arr or b not in self.arr or crit not in self.arr[a]:
                return None
            x, y = self.arr[a][crit], self.arr[b][crit]
            n = len(self.ids)
            dif = sign * (x - y)
            if crit in BINARY:                                 # yes/no per path: McNemar's null form as in pipeline/gates.py (D-045): se = sqrt(b + c) / n, so ONE discordant path can never decide
                bb, cc = (x * (1 - y)).sum(axis=0), ((1 - x) * y).sum(axis=0)
                d, se = sign * (bb - cc) / n, np.sqrt(bb + cc) / n
            if crit == "curve":
                if crit not in BINARY:
                    d, se = dif.mean(axis=0), dif.std(axis=0, ddof=1) / math.sqrt(n)
                st = [_status(float(di), float(si), k) for di, si in zip(d, se)]
                status = "worse" if "worse" in st else ("better" if "better" in st else ("unknown" if st and all(s == "unknown" for s in st) else "same"))
                ages = self.arr[a]["_ages"]
                z = [(float(di) / float(si) if si > TOL else (math.inf if di > TOL else (-math.inf if di < -TOL else 0.0))) for di, si in zip(d, se)]
                iw, ib = int(np.argmin(z)), int(np.argmax(z))
                return {"crit": crit, "d": float(d[iw]) if status == "worse" else float(d[ib]), "se": float(se[iw] if status == "worse" else se[ib]), "status": status,
                        "worst_age": ages[iw], "best_age": ages[ib], "ages_worse": sum(1 for s in st if s == "worse"), "ages_better": sum(1 for s in st if s == "better"), "n": n, "paired_by": "path"}
            if crit in BINARY:
                d, se = float(d), float(se)
            elif crit in MEDIAN:                               #: the MEDIAN OF THE PAIRED DIFFERENCES (on the typical path, how much more the proposal ends with);
                dd = sign * (x - y)                            # robust to a few extreme paths AND paired (a difference of two separate medians ignores the pairing
                d = float(np.median(dd))                       # and is far noisier); standard error from a bootstrap of the paths
                rng = np.random.default_rng(MEDIAN_BOOT["seed"])
                idx = rng.integers(0, n, size=(MEDIAN_BOOT["resamples"], n))
                se = float(np.std(np.median(dd[idx], axis=1), ddof=1))
                return {"crit": crit, "d": d, "se": se, "status": _status(d, se, k), "n": n, "paired_by": "path (median of paired differences, bootstrap)", "a": float(np.median(x)), "b": float(np.median(y))}
            else:
                d, se = float(dif.mean()), float(dif.std(ddof=1) / math.sqrt(n))
            return {"crit": crit, "d": d, "se": se, "status": _status(d, se, k), "n": n, "paired_by": "path", "a": float(x.mean()), "b": float(y.mean())}
        sa, sb = self.stats.get(a), self.stats.get(b)
        if not sa or not sb:
            return None
        pa, ra = sa[crit]
        pb, rb = sb[crit]
        d = sign * (pa - pb)
        se = float(np.std(sign * (ra - rb), ddof=1))
        return {"crit": crit, "d": d, "se": se, "status": _status(d, se, k), "n": self.noise.get("months"), "paired_by": "month (block bootstrap)", "a": pa, "b": pb}

    def rows(self, a, b, k=K_SE):
        return [r for r in (self.pair(a, b, c[0], k) for c in CRITERIA) if r is not None]


SUITABILITY_NOT_WORSE = ("funded", "curve", "unfunded", "wealth", "legacy", "maxdd", "cvar5")   #: what a proposal may not be worse on to replace a portfolio that breaks the loss limit
REPORT_ONLY = ("tax_costs",)     # LOOP D-026: shown with every proposal, but neither a veto nor a gain: end wealth is the one money outcome (after tax paid, costs and the embedded tax above)


def classify(rows: list) -> str:
    rows = [r for r in rows if r["crit"] not in REPORT_ONLY]
    better = sum(1 for r in rows if r["status"] == "better")
    worse = sum(1 for r in rows if r["status"] == "worse")
    if not rows:
        return "unknown"
    if worse == 0 and better >= 1:
        return "dominates"
    if better == 0 and worse >= 1:
        return "dominated"
    if better == 0 and worse == 0:
        return "equivalent"
    return "trade_off"


# ------------------------------------------------------------------------------------------------ the needs-before-wants ladder, only as the tie-break
def ladder(ev: Evidence, tied: list, cands_by: dict, f: dict, k: float):
    """rungs of docs/DECISION_DESIGN.md step 3 (GOALS-PRIORITY) with ONE tolerance: a candidate is dropped at a rung only if the best survivor leads it by more than k paired standard errors"""
    alive = list(tied)
    steps = []

    def rung(name, crit):
        nonlocal alive
        if len(alive) < 2:
            return
        best = alive[0]
        for c in alive[1:]:
            p = ev.pair(c, best, crit, k)
            if p is not None and p["d"] > 0:
                best = c
        keep = []
        for c in alive:
            p = None if c == best else ev.pair(best, c, crit, k)
            if p is None or p["status"] != "better":
                keep.append(c)
        steps.append({"rung": name, "best": best, "kept": keep, "dropped": [c for c in alive if c not in keep]})
        alive = keep

    rung("Income security: plan funded to the last age", "funded")
    rung("Income security: the money lasts at every age", "curve")
    if "legacy" in ev.arr.get(alive[0], {}) and f.get("legacy_goal"):
        rung("Legacy goal", "legacy")
    rung("Downside: worst back-tested fall", "maxdd")
    rung("Efficiency: real wealth at the last age", "wealth")
    cost = lambda c: ((cands_by[c].get("day0_cost") or {}).get("amount") or 0.0)      # noqa: E731
    win = min(alive, key=lambda c: (cost(c), c))
    steps.append({"rung": "Lowest Day-0 cost", "best": win, "kept": [win], "dropped": [c for c in alive if c != win]})
    return win, steps


# ------------------------------------------------------------------------------------------------ the decision
MATERIAL_SHARE = 0.01     # LOOP D-019 (25 Nov 2026): a proposal replaces the current portfolio only if its money gain (end wealth, or lifetime wealth net of tax and costs) is at least 1% of the client's investable wealth: about one year of a typical adviser fee, the least that is worth acting on and the least that is distinguishable from model error. A stated convention, not fitted.

MATERIAL_FUNDED = 0.01    # LOOP D-019: or the probability that the plan is funded to the last age rises by at least one percentage point
RISK_ROUTE_MIN = 0.01   # LOOP D-043 (28 Nov 2026, r10): the risk-only route for a client who asked for LESS risk needs a worst fall or tail loss that is lower by at least one percentage point as well as by 2 standard errors: the same size convention as the 1% money floor and the 1-point income rule. A risk change under a point is inside the error of a 10-year back-test and is not worth a move; with many paths a tiny difference has a tiny standard error and would otherwise pass. It can only REMOVE switches.


THEME = {"funded": "income security", "curve": "income security", "unfunded": "income security", "wealth": "end wealth", "legacy": "your legacy goal",
         "tax_costs": "lifetime tax and costs", "maxdd": "downside risk", "cvar5": "downside risk", "growth": "growth after fees"}


def _themes(rows, status):
    out = []
    for r in rows:
        if r["status"] == status and THEME[r["crit"]] not in out:
            out.append(THEME[r["crit"]])
    return out


def _join(xs):
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def flip_sentence(label, better, worse):
    """what would flip a default keep, in plain words """
    if better and worse:
        return "The %s is clearly better on %s but clearly worse on %s. If %s %s more to you than %s, the %s is the alternative." % (
            label, _join(better), _join(worse), _join(better), "matters" if len(better) == 1 else "matter", _join(worse), label)
    if better:
        return "The %s is clearly better on %s and clearly worse on nothing, but not on enough to earn the move on its own." % (label, _join(better))
    return "The %s is clearly worse on %s." % (label, _join(worse))


def _decide_at(cands, ev, f, k):
    ci = cands[0]
    cb = {c["label"]: c for c in cands}
    per = {}
    for c in cands[1:]:
        if not ev.has(c["label"]) or not ev.has(ci["label"]):
            per[c["label"]] = {"class": "unknown", "rows": [], "gate_pass": c["gate"]["pass"]}
            continue
        rows = ev.rows(c["label"], ci["label"], k)
        per[c["label"]] = {"class": classify(rows), "rows": rows, "gate_pass": c["gate"]["pass"]}
    g1ci = ci["gate"]["gates"].get("G1_loss_tolerance")
    ci_exceeds = bool(g1ci) and not g1ci["pass"]
    respecting = [c["label"] for c in cands[1:] if (c["gate"]["gates"].get("G1_loss_tolerance") or {}).get("absolute_ok", True) and ev.has(c["label"])]
    flag = {"ci_exceeds_limit": ci_exceeds, "ci_breach_share": (g1ci or {}).get("breach_share"), "limit": (g1ci or {}).get("limit"),
            "every_portfolio_exceeds": ci_exceeds and not respecting, "proposals_respecting": respecting if ci_exceeds else [],
            "breach_shares": {c["label"]: (c["gate"]["gates"].get("G1_loss_tolerance") or {}).get("breach_share") for c in cands}}
    out = {"k": k, "per_pi": per, "tie_break": None, "limit_flag": flag}
    g4 = ci["gate"]["gates"].get("G4_evidence", {"pass": True})
    if not ev.has(ci["label"]) or not g4["pass"]:        # the current portfolio cannot be assessed: no recommendation can rest on it
        return dict(out, verdict="no_suitable_candidate", winner=ci["label"], reference=ci["label"], keep_basis=None, flips=[],
                    reason="the evidence for the current portfolio is missing (%s): no recommendation can be made" % g4.get("text", "no result"))
    pis = [c for c in cands[1:] if c["gate"]["pass"] and ev.has(c["label"])]
    dom = [c["label"] for c in pis if per[c["label"]]["class"] == "dominates"]
    base_reason = "no worse than the current portfolio on any measured criterion beyond the noise, and better on at least one"
    immaterial = []
    w0 = float(f.get("investable_wealth") or 0.0)
    if dom and w0 > 0:                                   # LOOP D-019: a dominating proposal must also be worth the move
        def _gain(label):                                # LOOP D-026: the one money outcome is after-tax end wealth (tax_costs is report-only)
            rr = {r["crit"]: r for r in per[label]["rows"]}
            return max([rr[c]["d"] for c in ("wealth",) if c in rr and rr[c]["status"] == "better"] or [0.0])

        def _risk_only(label):                           # LOOP D-026 rule 3: a client who asked for LESS risk is served by a clearly lower worst fall or tail loss (2 standard errors); no new number
            if f.get("risk_direction") != "less":
                return False
            rr = {r["crit"]: r for r in per[label]["rows"]}
            return any(c in rr and rr[c]["status"] == "better" and rr[c]["d"] > 2.0 * k * rr[c]["se"] + TOL and rr[c]["d"] >= RISK_ROUTE_MIN - TOL for c in ("maxdd", "cvar5"))   # LOOP D-043 (r10):...and by at least one percentage point

        def _secure(label):                              # income security counts on its own: the plan is funded on at least one more path in a hundred (a stated convention, as the 1% above)
            rr = {r["crit"]: r for r in per[label]["rows"]}
            return "funded" in rr and rr["funded"]["status"] == "better" and rr["funded"]["d"] >= MATERIAL_FUNDED
        def _base(label):                                # LOOP D-031 (r6): the 1% is measured against the LARGER of today's investable wealth and the current portfolio's projected after-tax wealth at the last age (the same units as the gain: a lifetime, end-of-plan gain); it can only rise, never fall
            wr = {r["crit"]: r for r in per[label]["rows"]}.get("wealth")
            b = float((wr or {}).get("b") or 0.0)
            return max(w0, b) if math.isfinite(b) else w0
        immaterial = [x for x in dom if _gain(x) < MATERIAL_SHARE * _base(x) and not _secure(x) and not _risk_only(x)]
        dom = [x for x in dom if x not in immaterial]
        for x in immaterial:
            per[x]["class"] = "immaterial"
            per[x]["material_gain"] = round(_gain(x), 2)
    if dom:
        if len(dom) > 1:                                 # a dominator that another dominator dominates is out
            keep = [x for x in dom if not any(y != x and classify(ev.rows(y, x, k)) == "dominates" for y in dom)]
            dom = keep or dom
        if len(dom) == 1:
            return dict(out, verdict="switch", winner=dom[0], reference=ci["label"], keep_basis=None, flips=[], reason="%s is %s" % (dom[0], base_reason))
        win, steps = ladder(ev, dom, cb, f, k)
        return dict(out, verdict="switch", winner=win, reference=ci["label"], keep_basis=None, flips=[], tie_break={"among": dom, "steps": steps},
                    reason="%s and %s are both %s and neither dominates the other; the needs-before-wants ladder (tolerance: one paired standard error) separates them: %s" % (dom[0], dom[1], base_reason, win))
    if ci_exceeds:                                       #: the SUITABILITY route. The current portfolio breaks the client's own loss limit; a proposal that passes every gate,
        suit = [c["label"] for c in pis                  # respects the limit and is NOT WORSE on any forward-looking or risk criterion is recommended. Only the back-test's growth
                if c["label"] in respecting              # may be worse: taking less risk earned less in a rising decade, which is not a reason to stay above the client's limit
                and per[c["label"]]["rows"]
                and not any(r["status"] in ("worse", "unknown") for r in per[c["label"]]["rows"] if r["crit"] in SUITABILITY_NOT_WORSE)]
        if suit:
            win = suit[0] if len(suit) == 1 else ladder(ev, suit, cb, f, k)[0]
            return dict(out, verdict="switch", winner=win, reference=ci["label"], keep_basis=None, switch_basis="suitability", flips=[],
                        reason="the current portfolio exceeds your stated loss limit (in %.0f%% of resampled histories); %s respects it and is no worse on income security, "
                               "wealth, legacy or risk beyond the noise (only the back-tested growth of a rising decade may be lower)" % (100 * float(flag["ci_breach_share"] or 0.0), win))
    flips = []                                           #  (user, 24 Nov 2026): nothing dominates, so keep by default; the trade-offs are shown with what would flip it
    for c in pis:
        info = per[c["label"]]
        if info["class"] == "trade_off":
            better, worse = _themes(info["rows"], "better"), _themes(info["rows"], "worse")
            flips.append({"label": c["label"], "better": better, "worse": worse, "sentence": flip_sentence(c["label"], better, worse)})
    excluded = [c["label"] for c in cands[1:] if not c["gate"]["pass"] and ev.has(c["label"])]
    trade_offs = bool(flips)
    for x in immaterial:
        better = _themes(per[x]["rows"], "better")
        flips.append({"label": x, "better": better, "worse": [], "immaterial": True,
                      "sentence": "The %s is no worse than your current portfolio on anything measured and better on %s, but by less than 1%% of your investments (their value today or, if larger, their projected value at the end of the plan): not enough to earn the move." % (x, _join(better))})
    if flips:
        return dict(out, verdict="keep", winner=ci["label"], reference=ci["label"], keep_basis="default" if trade_offs else "immaterial", flips=flips, excluded=excluded,
                    reason=("no proposal dominates the current portfolio and the proposals trade one thing for another: keeping the current portfolio is the default (a proposal must earn the move)" if trade_offs else
                            "the best proposals are no worse on anything measured but better by less than 1% of the investments (their value today or, if larger, their projected value at the end of the plan): not worth the move, the current portfolio stays"))
    if not pis:
        return dict(out, verdict="keep", winner=ci["label"], reference=ci["label"], keep_basis="only_ci_suitable" if ci["gate"]["pass"] else "no_proposal_eligible", flips=[], excluded=excluded,
                    reason="no proposal passes every suitability gate: the current portfolio stays" + ("" if ci["gate"]["pass"] else " (it fails a gate itself: see the red flag)"))
    return dict(out, verdict="keep", winner=ci["label"], reference=ci["label"], keep_basis="proven", flips=[], excluded=excluded,
                reason="no proposal is better than the current portfolio on any measured criterion beyond the noise (each is equivalent or worse): switching is not worth its cost")


def decide(cands: list, f: dict, noise: dict, last_age: float, k: float = K_SE) -> dict:
    ev = Evidence(cands, f, noise, last_age)
    d1 = _decide_at(cands, ev, f, k)
    d2 = _decide_at(cands, ev, f, 2 * k)
    d1["at_2k"] = {"verdict": d2["verdict"], "winner": d2["winner"]}
    d1["robust"] = (d1["verdict"], d1["winner"]) == (d2["verdict"], d2["winner"])
    d1["mode"] = "dominance"
    d1["paths"] = len(ev.ids)
    d1["months"] = noise.get("months")
    d1["rule"] = ("a proposal replaces the current portfolio only if it is worse on no criterion and better on at least one, each compared on the same paths / months with ONE standard error of "
                  "the difference as the only tolerance; ties between such proposals go to the needs-before-wants ladder; when no proposal dominates, the current portfolio is kept by default and the trade-off is shown")
    d1["ranking"], d1["margin"] = [], None
    return d1


def confidence(dom: dict) -> dict:
    v, basis = dom["verdict"], dom.get("keep_basis")
    if v == "switch":
        grade, meaning = ("HIGH", "the same answer at one and at two standard errors: present it as the recommendation") if dom["robust"] else ("MEDIUM", "the answer changes when the tolerance is doubled: present it with that caveat")
    elif v == "keep" and basis == "proven":
        grade, meaning = ("HIGH", "no proposal is better anywhere, at one and at two standard errors") if dom["robust"] else ("MEDIUM", "the answer changes when the tolerance is doubled: present it with that caveat")
    elif v == "keep" and basis == "immaterial":
        grade, meaning = "MEDIUM", "a proposal is better but by less than about a year of an adviser fee: keeping is reasonable, the gain is too small to act on"
    elif v == "keep" and basis == "only_ci_suitable":
        grade, meaning = "MEDIUM", "only the current portfolio passes the suitability gates"
    elif v == "keep" and basis == "no_proposal_eligible":
        grade, meaning = "LOW", "no proposal passes the suitability gates and the current portfolio fails one too: present the limit flag and talk to the advisor"
    elif v == "keep":
        grade, meaning = ("MEDIUM", "keeping is the default: the proposals trade one thing for another; present the trade-off and what would change the answer") if dom["robust"] else \
                         ("LOW", "keeping is the default and the answer changes when the tolerance is doubled: present the trade-off to the client")
    else:
        grade, meaning = "LOW", "no recommendation can be made: the evidence for the current portfolio is missing"
    return {"grade": grade, "meaning": meaning}


def conventions() -> list[dict]:
    """: every threshold the decision uses, its value and why. None is fitted to a client; each is a stated, standard choice."""
    return [
        {"name": "Noise tolerance (k)", "value": "%g standard error" % K_SE,
         "reason": "A difference counts only if it is larger than its own measured noise (paired over the same simulated paths, or the same resampled "
                   "back-test months). One standard error is the usual 'more likely than not real' line; the verdict is ALSO computed at two standard "
                   "errors and the grade is HIGH only if both agree."},
        {"name": "Money materiality", "value": "%.0f%% of max(today's wealth, current portfolio's after-tax end wealth)" % (100 * MATERIAL_SHARE),
         "reason": "About one year of a typical advisory fee (1%): a gain smaller than that is not worth a move and is inside model error."},
        {"name": "Income-security materiality", "value": "%.0f percentage point of plans funded" % (100 * MATERIAL_FUNDED),
         "reason": "One more funded plan in a hundred: the smallest change in the chance of running out that is worth acting on; the same size as the money rule."},
        {"name": "Less-risk route", "value": "%.0f point lower worst fall or tail loss, and beyond 2 standard errors" % (100 * RISK_ROUTE_MIN),
         "reason": "A client who asked for less risk may be moved for lower risk alone, but a change under one point is inside the error of a 10-year back-test."},
        {"name": "Money outcome statistic", "value": "median of the paired differences over the shared paths",
         "reason": "On the typical path, how much more the proposal ends with. Fat-tailed assets (crypto) give a few paths with extreme end wealth; a median cannot be moved by a handful of paths, and pairing the paths removes the market noise both portfolios share."},
        {"name": "Back-test resampling", "value": "%d block-bootstrap resamples, mean block %d months" % (BOOT["resamples"], BOOT["mean_block_months"]),
         "reason": "Keeps the month-to-month dependence of returns (stationary bootstrap, Politis and Romano 1994); 6 months is about the persistence of volatility in the data."},
        {"name": "Suitability route", "value": "switch if the current portfolio breaks the loss limit and a gate-passing proposal is not worse on any forward-looking or risk criterion",
         "reason": "A portfolio above the client's own loss limit is unsuitable (Reg BI). A proposal that respects the limit and loses nothing on income security, wealth, legacy or risk is recommended; only back-tested growth may be lower, because taking less risk earned less in a rising decade."},
        {"name": "Default when nothing dominates", "value": "keep the current portfolio",
         "reason": "Moving costs tax and fees today and has its own risk; a proposal must be at least as good on every criterion and better on one that matters."},
        {"name": "Reproducibility", "value": "the same proposal must win on three independent simulation seeds",
         "reason": "A switch that depends on the random seed is noise, not a recommendation (end-to-end pipeline rule)."},
    ]


# ------------------------------------------------------------------------------------------------ words
def _fmt(r):
    if r["crit"] in ("funded", "legacy", "unfunded"):
        return "%+.1f points (se %.1f)" % (100 * r["d"], 100 * r["se"])
    if r["crit"] in ("wealth", "tax_costs"):
        return "{:+,.0f} dollars (se {:,.0f})".format(r["d"], r["se"])
    if r["crit"] == "curve":
        return "at age %s %+.1f points (se %.1f); %d ages worse, %d better" % (r["worst_age"] if r["status"] == "worse" else r["best_age"], 100 * r["d"], 100 * r["se"], r["ages_worse"], r["ages_better"])
    return "%+.2f points (se %.2f)" % (100 * r["d"], 100 * r["se"])


def limit_text(sel, ci_label):
    """the red flag of the stated loss limit """
    fl = sel.get("limit_flag") or {}
    if not fl.get("ci_exceeds_limit"):
        return None
    lim = fl.get("limit")
    sh = fl.get("breach_shares") or {}
    if fl.get("every_portfolio_exceeds"):
        return ("Your stated maximum loss of %.0f%% is exceeded by every portfolio, including your current one, in most historical replays (current portfolio %.0f%%). The limit and the holdings do not fit together; talk to your advisor."
                % (100 * (lim or 0.0), 100 * (fl.get("ci_breach_share") or 0.0)))
    res = fl.get("proposals_respecting") or []
    return ("Your current portfolio exceeds your stated maximum loss of %.0f%% in %.0f%% of historical replays; %s respect%s it (%s)."
            % (100 * (lim or 0.0), 100 * (fl.get("ci_breach_share") or 0.0), " and ".join(res), "s" if len(res) == 1 else "", ", ".join("%s %.0f%%" % (x, 100 * (sh.get(x) or 0.0)) for x in res)))


def narrative(out: dict) -> dict:
    dec = out["decision"]
    sel = dec["selected"]
    ci = out["candidates"][0]
    why, gives, watch = [], [], []
    basis = sel.get("keep_basis")
    head = {"switch": "Recommend moving to %s" % sel["winner"],
            "keep": "Keep the current portfolio by default" if basis == "default" else "Recommend keeping the current portfolio",
            "no_single_answer": "No single answer: the proposals trade one thing for another",
            "no_suitable_candidate": "No recommendation can be made: %s" % sel["reason"]}[sel["verdict"]]
    why.append(sel["reason"] + " (decided by dominance: nothing is weighted or scaled).")
    flag = limit_text(sel, ci["label"])
    if flag:
        watch.append("RED FLAG: " + flag)
    for fl in sel.get("flips") or []:
        why.append(fl["sentence"])
        if fl["better"]:
            gives.append("Keeping gives up what the %s offers: clearly better on %s." % (fl["label"], _join(fl["better"])))
    shown = sel["winner"] if sel["verdict"] == "switch" else None
    for label, info in sel["per_pi"].items():
        if shown is not None and label != shown:
            continue
        better = [NAME[r["crit"]] + ": " + _fmt(r) for r in info["rows"] if r["status"] == "better"]
        worse = [NAME[r["crit"]] + ": " + _fmt(r) for r in info["rows"] if r["status"] == "worse"]
        if shown is None and not (better or worse):
            continue
        if better:
            why.append("%s is clearly better on: %s." % (label, "; ".join(better)))
        if shown is not None:
            for w in worse:
                gives.append("%s is clearly worse on %s." % (label, w))
            if not worse:
                gives.append("Nothing measured is clearly worse than for the current portfolio (tolerance: one paired standard error).")
        elif worse:
            why.append("%s is clearly worse on: %s." % (label, "; ".join(worse)))
    if sel.get("tie_break"):
        why.append("Tie-break (needs-before-wants ladder): " + "; ".join("%s: kept %s" % (s["rung"], ", ".join(s["kept"])) for s in sel["tie_break"]["steps"]) + ".")
    win = next(c for c in out["candidates"] if c["label"] == sel["winner"])
    d0 = win.get("day0_cost") or {}
    if win is not ci and d0.get("amount"):
        watch.append("Day-0 cost of the move: $%s (%.2f%% of the portfolio), already deducted in every figure." % (format(round(d0["amount"]), ","), 100 * (d0.get("share_of_value") or 0.0)))
    for c in out["candidates"]:
        for w in c["gate"]["warnings"]:
            watch.append("%s: %s." % (c["label"], w))
        for g in c["gate"]["gates"].values():
            if not g["pass"] and not (g is c["gate"]["gates"].get("G1_loss_tolerance") and c is ci and flag):
                watch.append("%s fails a suitability gate: %s." % (c["label"], g["text"]))
    conf = dec["confidence"]
    watch.append("Confidence %s: %s." % (conf["grade"], conf["meaning"]))
    watch.append("Evidence: %s shared simulated paths for the projection criteria; %s common months for the back-test criteria (one decade, mostly a rising market)." % (sel.get("paths"), sel.get("months")))
    watch.append("The curve of 'money lasts' is tested at every age, so one age can look worse by chance alone at one standard error; the verdict is repeated at two.")
    return {"headline": head, "why": why, "gives_up": gives, "watch": watch}
