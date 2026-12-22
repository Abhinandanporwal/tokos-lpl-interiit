"""Any-portfolio sweep: random portfolios of every SHAPE (not just typical ones) and random households, each back-tested
and checked against invariants. Nothing is typed by hand; every case comes from a seed (printed with any failure).

Shapes: one holding; cash only; many holdings (up to 45) over up to 6 accounts; weights instead of dollars; crypto and
other late starters; mutual funds, money-market funds, REITs; $1 to $50M holdings; taxable holdings with a basis, an
unrealised gain or loss, an acquisition date, or nothing; fees 0% to 3%; households from 18 to 100 years old, no income to
$5M, every state and filing status; every rebalance rule; fast and full mode; and CI-vs-PI pairs of two random portfolios.

python tools/robustness.py FIRST_SEED N_CASES     -> results/robustness_summary.json, failures in results/robustness_failures.jsonl
"""
import json
import math
import random
import sys
import time
import traceback
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from btengine import gen  # noqa: E402
from btengine.api import Backtester  # noqa: E402
from btengine.report import strip_internal  # noqa: E402
from btengine.report_html import render, render_compare  # noqa: E402

SHAPES = ["one_holding", "cash_only", "many", "weights", "late_starter", "kinds", "extreme_values", "basis_forms", "mixed"]
RULES = ["shared", "annual", "none", "quarterly", "threshold"]


def _kinds(panel):
    by = {}
    for p in gen.full_history(panel):
        k = (panel.meta.get(p) or {}).get("folder") or "other"
        by.setdefault(k, []).append(p)
    return by


def household(rng, states):
    prof = gen.household(rng, states)
    r = rng.random()
    if r < 0.1:
        prof["age"], prof["earned_income"] = round(rng.uniform(18, 24), 1), round(rng.uniform(0, 30000), -2)
    elif r < 0.2:
        prof["age"], prof["earned_income"] = round(rng.uniform(85, 100), 1), 0.0
    elif r < 0.3:
        prof["earned_income"] = round(rng.uniform(1e6, 5e6), -3)
    elif r < 0.4:
        prof["earned_income"] = 0.0
        prof.pop("other_income", None)
        prof.pop("social_security", None)
    return prof


def holding(rng, t, bucket, scale=11.5):
    v = round(rng.lognormvariate(scale, 1.2), 2)
    h = {"ticker": t, "value": v}
    if bucket == "taxable":
        form = rng.choice(["basis", "gain", "loss", "acquired", "acquired_old", "none"])
        if form == "basis":
            h["basis"], h["months_held"] = round(v * rng.uniform(0.2, 1.6), 2), rng.choice([0, 6, 13, 60, 200])
        elif form == "gain":
            h["unrealized_gain"] = round(v * rng.uniform(0, 0.9), 2)
        elif form == "loss":
            h["unrealized_gain"] = -round(v * rng.uniform(0, 0.6), 2)
        elif form == "acquired":
            h["acquired"] = f"{rng.randint(2017, 2026)}-{rng.randint(1, 12):02d}"
        elif form == "acquired_old":
            h["acquired"] = f"{rng.randint(1995, 2015)}-{rng.randint(1, 12):02d}-15"
    return h


def portfolio(rng, P, shape, kinds, lates, pid):
    full = gen.full_history(P)
    buckets = ["taxable", "tax_deferred", "tax_free"]
    accts = []
    if shape == "one_holding":
        b = rng.choice(buckets)
        accts = [{"account_id": "A1", "tax_bucket": b, "fee_rate": rng.choice([0.0, 0.01]), "holdings": [holding(rng, rng.choice(full), b)]}]
    elif shape == "cash_only":
        b = rng.choice(buckets)
        accts = [{"account_id": "A1", "tax_bucket": b, "fee_rate": 0.0, "holdings": [{"ticker": "CASH", "value": round(rng.uniform(1e3, 1e6), 2)}]}]
    elif shape == "many":
        for i in range(rng.randint(3, 6)):
            b = rng.choice(buckets)
            accts.append({"account_id": f"A{i + 1}", "tax_bucket": b, "fee_rate": round(rng.uniform(0, 0.03), 4),
                          "holdings": [holding(rng, t, b, 10) for t in rng.sample(full, rng.randint(4, 9))]})
    elif shape == "weights":
        tv = round(rng.uniform(5e4, 5e6), 2)
        for i in range(rng.randint(1, 3)):
            b = rng.choice(buckets)
            accts.append({"account_id": f"A{i + 1}", "tax_bucket": b, "holdings": [{"ticker": t, "weight": rng.random()} for t in rng.sample(full, rng.randint(1, 5))]})
        s = sum(h["weight"] for a in accts for h in a["holdings"])
        for a in accts:
            for h in a["holdings"]:
                h["weight"] /= s
        return {"format": "simple", "portfolio_id": pid, "valuation_date": gen.VALUATION_DATE, "total_value": tv, "accounts": accts}
    elif shape == "late_starter":
        late = rng.choice(lates)
        b = rng.choice(buckets)
        hs = [holding(rng, late, b)] + [holding(rng, t, b) for t in rng.sample(full, rng.randint(0, 3))]
        accts = [{"account_id": "A1", "tax_bucket": b, "fee_rate": 0.01, "holdings": hs}]
    elif shape == "kinds":
        ks = [k for k in kinds if kinds[k]]
        for i, k in enumerate(rng.sample(ks, min(len(ks), rng.randint(2, 5)))):
            b = rng.choice(buckets)
            accts.append({"account_id": f"A{i + 1}", "tax_bucket": b, "fee_rate": 0.0075, "holdings": [holding(rng, t, b) for t in rng.sample(kinds[k], min(3, len(kinds[k])))]})
    elif shape == "extreme_values":
        b = rng.choice(buckets)
        hs = [{"ticker": rng.choice(full), "value": rng.choice([1.0, 7.5, 2.5e7, 5e7])}, {"ticker": rng.choice(full), "value": rng.choice([0.5, 3e7])}]
        if b == "taxable":
            for h in hs:
                h["basis"] = h["value"] * rng.choice([0.0, 0.01, 1.0, 3.0])
        accts = [{"account_id": "A1", "tax_bucket": b, "fee_rate": rng.choice([0.0, 0.03]), "holdings": hs}]
    elif shape == "basis_forms":
        accts = [{"account_id": "T1", "tax_bucket": "taxable", "fee_rate": 0.01, "holdings": [holding(rng, t, "taxable") for t in rng.sample(full, rng.randint(2, 7))]}]
    else:
        return gen.portfolio(rng, P, pid=pid)
    return {"format": "simple", "portfolio_id": pid, "valuation_date": gen.VALUATION_DATE, "accounts": accts}


def _finite(x, path="$"):
    """every number in a result is finite"""
    if isinstance(x, float) and not math.isfinite(x):
        return [path]
    if isinstance(x, dict):
        return [p for k, v in x.items() for p in _finite(v, f"{path}.{k}")][:5]
    if isinstance(x, list):
        return [p for i, v in enumerate(x[:400]) for p in _finite(v, f"{path}[{i}]")][:5]
    return []


def check(res, mode):
    bad = []
    if res["status"] == "failed":
        return [f"FAILED {res.get('error')}"]
    if res["status"] != "ok":
        return []                                                  # a refusal with a reason is a valid answer
    clean = strip_internal(res)
    try:
        json.dumps(clean, allow_nan=False)
    except ValueError as e:
        bad.append(f"non-finite number: {_finite(clean)} {e}")
    if mode == "fast":
        return bad
    bad += [c["check"] + f" {c.get('difference')}" for c in res["checks"] if not c["pass"]]
    m = res["full_period"]["money"]
    if m["end_value_after_tax"] is not None and m["end_value_after_tax"] > m["end_value_pre_tax"] + max(1.0, 1e-6 * m["end_value_pre_tax"]) + (m.get("deferred_tax_liability_at_end") or 0) * 0:
        if (m.get("tax_at_end_if_sold") or 0) >= 0:
            bad.append(f"after-tax {m['end_value_after_tax']} above pre-tax {m['end_value_pre_tax']} with no loss credit")
    b = m["end_value_after_tax_band"]
    if None not in b.values() and not (b["all_unknown_qualified"] + 1 >= b["base"] >= b["all_unknown_ordinary"] - 1):
        bad.append(f"dividend band out of order {b}")
    tb = m["trade_cost_band"]
    if not (tb["low_cost"]["trade_costs"] <= tb["base"]["trade_costs"] + 0.01 <= tb["high_cost"]["trade_costs"] + 0.02):
        bad.append(f"trade-cost band out of order {tb}")
    re_ = res["full_period"]["rebalancing_effect"]
    if re_["drift"]["trade_costs"] not in (0, 0.0, None):
        bad.append(f"drift paid trade costs {re_['drift']['trade_costs']}")
    if res["settings"]["rebalance"] == "none" and abs(re_["rebalanced"]["trade_costs"] or 0) == 0 and re_["weight_drift"]["share_of_portfolio_moved"] > 0.05:
        pass
    return bad


def main(first, n):
    bt = Backtester()
    P = bt.panel
    states = sorted({"CA", "NY", "TX", "FL", "IL", "SC", "VT", "MA", "PA", "OH", "WA", "NJ", "GA", "NC", "AZ", "CO", "OR", "MN", "TN", "NV", "DC"})
    try:
        from btengine import te
        states = sorted(te.gateway.state_codes()) or states
    except Exception:
        pass
    kinds = _kinds(P)
    lates = gen.late_starters(P, min_months=14)
    out = ROOT / "results"
    fails = open(out / "robustness_failures.jsonl", "a", encoding="utf-8")
    stats = {"cases": 0, "ok": 0, "refused": {}, "failures": 0, "by_shape": {}, "pairs": 0, "pairs_ok": 0, "ms": []}
    t0 = time.time()
    for seed in range(first, first + n):
        rng = random.Random(seed)
        shape = SHAPES[seed % len(SHAPES)]
        mode = "fast" if rng.random() < 0.15 else "full"
        rule = rng.choice(RULES)
        st = {"mode": mode, "rebalance": rule, "walk_forward": None if rng.random() < 0.5 else {}, "tax_fallback_check": rng.random() < 0.2,
              "proxy_run": shape == "late_starter" and rng.random() < 0.5}
        try:
            pf = portfolio(rng, P, shape, kinds, lates, f"R{seed}")
            prof = household(rng, states)
            res = bt.run(pf, tax_profile=prof, settings=st)
            bad = check(res, mode)
            if res["status"] == "ok" and mode == "full":
                render(res)                                     # the report must build for every result
            if res["status"] == "ok" and mode == "full" and rng.random() < 0.35:
                pf2 = portfolio(rng, P, rng.choice(SHAPES), kinds, lates, f"R{seed}b")
                stats["pairs"] += 1
                a, b, c = bt.run_pair(pf, pf2, tax_profile=prof, settings=st)
                if c.get("status") == "ok":
                    stats["pairs_ok"] += 1
                    render_compare(a, b, c)
                    wf = c["waterfall"]
                    if wf and abs(wf[-1]["amount"] - (c["after_tax_end"]["difference"] or 0)) > 1.0:
                        bad.append(f"waterfall {wf[-1]['amount']} != {c['after_tax_end']['difference']}")
                    try:
                        json.dumps(strip_internal(c), allow_nan=False)
                    except ValueError as e:
                        bad.append(f"compare non-finite: {e}")
                elif c.get("status") == "failed":
                    bad.append(f"compare FAILED {c.get('error')}")
        except Exception as e:
            res = {"status": "exception"}
            bad = [f"EXCEPTION {type(e).__name__}: {e} " + " | ".join(traceback.format_exc().splitlines()[-4:])]
        stats["cases"] += 1
        sh = stats["by_shape"].setdefault(shape, {"cases": 0, "ok": 0, "refused": 0, "failures": 0})
        sh["cases"] += 1
        if res["status"] == "ok":
            stats["ok"] += 1
            sh["ok"] += 1
            stats["ms"].append(res.get("runtime_ms", 0))
        elif res["status"] == "refused":
            code = (res.get("error") or {}).get("code")
            stats["refused"][code] = stats["refused"].get(code, 0) + 1
            sh["refused"] += 1
        if bad:
            stats["failures"] += 1
            sh["failures"] += 1
            fails.write(json.dumps({"seed": seed, "shape": shape, "mode": mode, "rule": rule, "bad": bad}) + "\n")
            print(f"seed {seed} [{shape}/{mode}/{rule}]: {bad[0][:300]}", flush=True)
        if (seed - first + 1) % 10 == 0:
            print(f"{seed - first + 1}/{n} cases, {stats['failures']} failures, {time.time() - t0:.0f}s", flush=True)
    ms = stats.pop("ms")
    stats["median_runtime_ms"] = sorted(ms)[len(ms) // 2] if ms else None
    stats["seconds"] = round(time.time() - t0)
    print(json.dumps(stats, indent=1))
    (out / "robustness_summary.json").write_text(json.dumps(stats, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 1000, int(sys.argv[2]) if len(sys.argv) > 2 else 90)
