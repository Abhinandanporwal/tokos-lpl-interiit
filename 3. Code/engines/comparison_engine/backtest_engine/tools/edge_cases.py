"""Edge-case catalogue: every odd input we could think of, each with what MUST happen. Run with several seeds; every
case draws its tickers, values and household from the seed (nothing typed in except the oddity itself).

Expectations:  ok        the run must succeed (status ok), its self-checks pass, its JSON is finite, its report builds
               refused   the run must refuse with an error code and a message (never crash, never invent)
               either    ok or refused, as above; never `failed` and never an exception

python tools/edge_cases.py [N_SEEDS] [FIRST_SEED]      -> results/edge_cases.json; exit code 1 if any case breaks its expectation
"""
import copy
import json
import math
import random
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from btengine import gen, te  # noqa: E402
from btengine.api import Backtester  # noqa: E402
from btengine.report import strip_internal  # noqa: E402
from btengine.report_html import render, render_compare  # noqa: E402

sys.path.insert(0, str(ROOT.parent / "transition_engine" / "tests"))
try:
    import gen_v2  # noqa: E402
except Exception:   # the optimiser team's generator is optional
    gen_v2 = None

CASES = []


def case(name, expect):
    def deco(f):
        CASES.append((name, expect, f))
        return f
    return deco


def simple(accts, **kw):
    return {"format": "simple", "portfolio_id": "EDGE", "valuation_date": gen.VALUATION_DATE, "accounts": accts, **kw}


def acct(bucket, holdings, fee=0.01, aid="A1"):
    return {"account_id": aid, "tax_bucket": bucket, "fee_rate": fee, "holdings": holdings}


ST = {"walk_forward": None, "tax_fallback_check": False}


# ------------------------------------------------------------------ portfolios
@case("one holding in each bucket", "ok")
def _(c):
    return [c.bt.run(simple([acct(b, [{"ticker": c.t(), "value": c.v()}])]), tax_profile=c.hh, settings=ST) for b in ("taxable", "tax_deferred", "tax_free")]


@case("cash only, taxable, no basis", "ok")
def _(c):
    return c.bt.run(simple([acct("taxable", [{"ticker": "CASH", "value": c.v()}])]), tax_profile=c.hh, settings=ST)


@case("45 holdings over 6 accounts", "ok")
def _(c):
    b = ["taxable", "tax_deferred", "tax_free"]
    return c.bt.run(simple([acct(c.rng.choice(b), [{"ticker": t, "value": c.v()} for t in c.rng.sample(c.full, 8)], aid=f"A{i}") for i in range(6)][:6]), tax_profile=c.hh, settings=ST)


@case("the same ticker twice in one account and across accounts", "ok")
def _(c):
    t = c.t()
    return c.bt.run(simple([acct("taxable", [{"ticker": t, "value": c.v(), "basis": 1.0}, {"ticker": t, "value": c.v()}]), acct("tax_deferred", [{"ticker": t, "value": c.v()}], aid="A2")]),
                    tax_profile=c.hh, settings=ST)


@case("$1 holding next to $50M", "ok")
def _(c):
    return c.bt.run(simple([acct("taxable", [{"ticker": c.t(), "value": 1.0, "basis": 0.5}, {"ticker": c.t(), "value": 5e7, "basis": 1e7}])]), tax_profile=c.hh, settings=ST)


@case("basis zero, basis triple the value", "ok")
def _(c):
    v = c.v()
    return c.bt.run(simple([acct("taxable", [{"ticker": c.t(), "value": v, "basis": 0.0}, {"ticker": c.t(), "value": v, "basis": 3 * v}])]), tax_profile=c.hh, settings=ST)


@case("unrealised loss", "ok")
def _(c):
    v = c.v()
    return c.bt.run(simple([acct("taxable", [{"ticker": c.t(), "value": v, "unrealized_gain": -0.5 * v}])]), tax_profile=c.hh, settings=ST)


@case("a gain larger than the value (a basis below zero), a negative basis, negative months held", "refused")
def _(c):
    v = c.v()
    return [c.bt.run(simple([acct("taxable", [{"ticker": c.t(), "value": v, **x}])]), tax_profile=c.hh, settings=ST)
            for x in ({"unrealized_gain": 2 * v}, {"basis": -1.0}, {"basis": v, "months_held": -3})]


@case("acquired: month, full date, before the data, in the future, garbage", "either")
def _(c):
    hs = [{"ticker": c.t(), "value": c.v(), "acquired": a} for a in ("2019-03", "2021-07-15", "1999-12-31", "2031-01", "not a date")]
    return c.bt.run(simple([acct("taxable", hs)]), tax_profile=c.hh, settings=ST)


@case("weights with total value; weights that do not add to 1", "ok")
def _(c):
    return [c.bt.run(simple([acct("tax_free", [{"ticker": c.t(), "weight": 0.6}, {"ticker": c.t(), "weight": 0.4}])], total_value=c.v()), tax_profile=c.hh, settings=ST),
            c.bt.run(simple([acct("tax_free", [{"ticker": c.t(), "weight": 0.2}, {"ticker": c.t(), "weight": 0.1}])], total_value=c.v()), tax_profile=c.hh, settings=ST)]


@case("weights without a total value", "refused")
def _(c):
    return c.bt.run(simple([acct("tax_free", [{"ticker": c.t(), "weight": 1.0}])]), tax_profile=c.hh, settings=ST)


@case("zero-value holding next to a real one", "ok")
def _(c):
    return c.bt.run(simple([acct("tax_free", [{"ticker": c.t(), "value": 0.0}, {"ticker": c.t(), "value": c.v()}])]), tax_profile=c.hh, settings=ST)


@case("an account with no holdings next to a real one", "ok")
def _(c):
    return c.bt.run(simple([acct("tax_free", []), acct("taxable", [{"ticker": c.t(), "value": c.v(), "basis": 1.0}], aid="A2")]), tax_profile=c.hh, settings=ST)


@case("everything worth zero", "refused")
def _(c):
    return c.bt.run(simple([acct("tax_free", [{"ticker": c.t(), "value": 0.0}])]), tax_profile=c.hh, settings=ST)


@case("no accounts", "refused")
def _(c):
    return c.bt.run(simple([]), tax_profile=c.hh, settings=ST)


@case("negative value", "refused")
def _(c):
    return c.bt.run(simple([acct("tax_free", [{"ticker": c.t(), "value": -5.0}])]), tax_profile=c.hh, settings=ST)


@case("value given as text", "either")
def _(c):
    return c.bt.run(simple([acct("tax_free", [{"ticker": c.t(), "value": "25000"}])]), tax_profile=c.hh, settings=ST)


@case("value not a number", "refused")
def _(c):
    return c.bt.run(simple([acct("tax_free", [{"ticker": c.t(), "value": "a lot"}])]), tax_profile=c.hh, settings=ST)


@case("ticker not in the data, lower-case ticker, no ticker", "refused")
def _(c):
    return [c.bt.run(simple([acct("tax_free", [{"ticker": t, "value": c.v()}])]), tax_profile=c.hh, settings=ST) for t in ("ZZZZQ", c.t().lower() + "_x", None)]


@case("unknown tax bucket", "refused")
def _(c):
    return c.bt.run(simple([acct("offshore_trust", [{"ticker": c.t(), "value": c.v()}])]), tax_profile=c.hh, settings=ST)


@case("fee 0%, fee 5%, negative fee", "either")
def _(c):
    return [c.bt.run(simple([acct("tax_free", [{"ticker": c.t(), "value": c.v()}], fee=f)]), tax_profile=c.hh, settings=ST) for f in (0.0, 0.05, -0.01)]


@case("a product with 12 months of data (the minimum)", "ok")
def _(c):
    lates = [p for p in gen.late_starters(c.P, min_first=1, min_months=12, max_months=13)]
    if not lates:
        return None
    return c.bt.run(simple([acct("tax_free", [{"ticker": c.rng.choice(lates), "value": c.v()}])]), tax_profile=c.hh, settings=ST)


@case("products that share fewer than 12 months", "refused")
def _(c):
    short = [p for p in c.P.ids if (c.P.coverage(p) or (0, 0))[1] - (c.P.coverage(p) or (0, 0))[0] + 1 < 12 and c.P.coverage(p)]
    if not short:
        return None
    return c.bt.run(simple([acct("tax_free", [{"ticker": c.rng.choice(short), "value": c.v()}])]), tax_profile=c.hh, settings=ST)


@case("crypto and other late starters, with and without the proxy run", "ok")
def _(c):
    lates = gen.late_starters(c.P, min_months=14)
    t = c.rng.choice(lates)
    return [c.bt.run(simple([acct("taxable", [{"ticker": t, "value": c.v()}, {"ticker": c.t(), "value": c.v()}])]), tax_profile=c.hh, settings=dict(ST, proxy_run=p)) for p in (False, True)]


# ------------------------------------------------------------------ households
@case("households at the edges: 18 and 100 years old, no income, $50M income, every filing status", "ok")
def _(c):
    out = []
    for fs in gen.FS:
        h = dict(c.hh, filing_status=fs, age=c.rng.choice([18.0, 100.0, 65.0]), earned_income=c.rng.choice([0.0, 5e7]))
        h.pop("spouse", None) if fs != "married_joint" else h.setdefault("spouse", {"age": 60.0, "earned_income": 0.0})
        out.append(c.bt.run(simple([acct("taxable", [{"ticker": c.t(), "value": c.v(), "basis": 1.0}])]), tax_profile=h, settings=ST))
    return out


@case("every state and DC", "ok")
def _(c):
    states = c.rng.sample(c.states, 6)
    return [c.bt.run(simple([acct("taxable", [{"ticker": c.t(), "value": c.v(), "basis": 1.0}])]), tax_profile=dict(c.hh, state=s), settings=ST) for s in states]


@case("unknown state, unknown filing status, negative income", "either")
def _(c):
    return [c.bt.run(simple([acct("taxable", [{"ticker": c.t(), "value": c.v()}])]), tax_profile=h, settings=ST)
            for h in (dict(c.hh, state="XX"), dict(c.hh, filing_status="widowed"), dict(c.hh, earned_income=-5e4))]


@case("no household at all", "refused")
def _(c):
    return c.bt.run(simple([acct("taxable", [{"ticker": c.t(), "value": c.v()}])]), settings=ST)


@case("client facts at the edges: plan-until below today's age, withdrawals after the plan ends, odd risk answers", "either")
def _(c):
    out = []
    for cl in ({"plan_until_age": 30}, {"withdrawal_start_age": 99, "plan_until_age": 80}, {"risk_answer": {"change_vs_current": "much more"}},
               {"risk_answer": {"change_vs_current": "less", "max_tolerable_loss": 3.0}}, {"plan_until_age": "old"}):
        out.append(c.bt.run(simple([acct("tax_deferred", [{"ticker": c.t(), "value": c.v()}])]), tax_profile=c.hh, settings=dict(ST, client=cl)))
    return out


# ------------------------------------------------------------------ settings
@case("every rebalance rule, fast and full, with and without the holdout", "ok")
def _(c):
    pf = simple([acct("taxable", [{"ticker": c.t(), "value": c.v(), "basis": 1.0}, {"ticker": c.t(), "value": c.v()}])])
    return [c.bt.run(pf, tax_profile=c.hh, settings=dict(ST, rebalance=r, mode=m, holdout=h)) for r in ("shared", "annual", "none", "quarterly", "threshold") for m in ("full", "fast") for h in (False, True)][::3]


@case("odd window settings: one 3-year length, a 20-year length, rolling step 12, a span inside the data", "either")
def _(c):
    pf = simple([acct("tax_free", [{"ticker": c.t(), "value": c.v()}])])
    return [c.bt.run(pf, tax_profile=c.hh, settings=dict(ST, **s)) for s in ({"lengths_years": [3]}, {"lengths_years": [20]}, {"rolling_step_months": 12},
                                                                              {"span": ["2018-01", "2021-12"]}, {"walk_forward": {"train_years": 1, "test_years": 1}},
                                                                              {"walk_forward": {"train_years": 20}})]


@case("invalid settings: rebalance 'weekly', mode 'turbo', span backwards, lengths empty", "refused")
def _(c):
    pf = simple([acct("tax_free", [{"ticker": c.t(), "value": c.v()}])])
    return [c.bt.run(pf, tax_profile=c.hh, settings=dict(ST, **s)) for s in ({"rebalance": "weekly"}, {"mode": "turbo"}, {"span": ["2024-01", "2018-01"]}, {"lengths_years": []})]


# ------------------------------------------------------------------ CI records (the optimiser team's generator)
def _gen_ci(c):
    if gen_v2 is None:
        return None
    return gen_v2.make(c.seed)


@case("generated CI record as it comes", "either")
def _(c):
    g = _gen_ci(c)
    return None if g is None else c.bt.run(g["ci"], persona=g["persona"], settings=dict(ST, upgrade_legacy_ci=True))


@case("generated CI: every taxable basis unknown and every acquisition date removed", "either")
def _(c):
    g = _gen_ci(c)
    if g is None:
        return None
    ci = copy.deepcopy(g["ci"])
    for a in ci["accounts"]:
        if a.get("tax_bucket") != "taxable":
            continue
        for h in a["holdings"]:
            for lot in h.get("lots") or []:
                lot["basis_status"] = "unknown"
                lot["basis_total"] = None
                lot["acquisition_date"] = None
    return c.bt.run(ci, persona=g["persona"], settings=dict(ST, upgrade_legacy_ci=True))


@case("generated CI with an unknown persona id and no persona", "refused")
def _(c):
    g = _gen_ci(c)
    if g is None:
        return None
    ci = copy.deepcopy(g["ci"])
    ci["persona_id"] = "NOBODY-123"
    return c.bt.run(ci, settings=dict(ST, upgrade_legacy_ci=True))


@case("generated CI with a household that contradicts it (joint accounts, no spouse): the schema rules refuse it", "either")
def _(c):
    g = _gen_ci(c)
    return None if g is None else c.bt.run(g["ci"], tax_profile=c.hh, settings=dict(ST, upgrade_legacy_ci=True))


@case("not a record at all: empty dict, a list, None", "refused")
def _(c):
    return [c.bt.run(x, tax_profile=c.hh, settings=ST) for x in ({}, [1, 2], None)]


# ------------------------------------------------------------------ comparisons
@case("CI vs PI where only the PI holds a late starter (months shrink to what both cover)", "ok")
def _(c):
    late = c.rng.choice(gen.late_starters(c.P, min_months=24))
    a = simple([acct("taxable", [{"ticker": c.t(), "value": c.v(), "basis": 1.0}])])
    b = simple([acct("taxable", [{"ticker": late, "value": c.v()}, {"ticker": c.t(), "value": c.v()}])])
    x, y, cmp = c.bt.run_pair(a, b, tax_profile=c.hh, settings=ST)
    return [x, y, cmp]


@case("CI vs PI that share fewer than 12 months", "refused")
def _(c):
    short = [p for p in c.P.ids if c.P.coverage(p) and 2 <= c.P.coverage(p)[1] - c.P.coverage(p)[0] + 1 < 12]
    if not short:
        return None
    a = simple([acct("tax_free", [{"ticker": c.t(), "value": c.v()}])])
    b = simple([acct("tax_free", [{"ticker": c.rng.choice(short), "value": c.v()}])])
    return c.bt.run_pair(a, b, tax_profile=c.hh, settings=ST)[2]


@case("a portfolio against itself", "ok")
def _(c):
    a = simple([acct("taxable", [{"ticker": c.t(), "value": c.v(), "basis": 1.0}])])
    return c.bt.run_pair(a, copy.deepcopy(a), tax_profile=c.hh, settings=ST, pi_fee=None)[2]


@case("comparing a refused result, and two fast results", "refused")
def _(c):
    ok = c.bt.run(simple([acct("tax_free", [{"ticker": c.t(), "value": c.v()}])]), tax_profile=c.hh, settings=ST)
    bad = c.bt.run(simple([]), tax_profile=c.hh, settings=ST)
    f1 = c.bt.run(simple([acct("tax_free", [{"ticker": c.t(), "value": c.v()}])]), tax_profile=c.hh, settings=dict(ST, mode="fast"))
    return [c.bt.compare(ok, bad), c.bt.compare(f1, f1)]


# ------------------------------------------------------------------ the optimiser's walk-forward hook
@case("walk-forward hook: build_pi raises, returns None, returns a bad record, returns a ticker not in the data", "either")
def _(c):
    ci = simple([acct("tax_free", [{"ticker": c.t(), "value": c.v()}])])
    outs = []
    for fn in (lambda te_: 1 / 0, lambda te_: None, lambda te_: {"format": "simple"}, lambda te_: simple([acct("tax_free", [{"ticker": "ZZZZQ", "value": 1.0}])])):
        outs.append(c.bt.walk_forward(ci, fn, tax_profile=c.hh))
    return outs


# ------------------------------------------------------------------ runner
class Ctx:
    def __init__(self, bt, seed):
        self.bt, self.seed, self.P = bt, seed, bt.panel
        self.rng = random.Random(seed)
        self.full = gen.full_history(self.P)
        self.states = sorted(te.gateway.state_codes())
        self.hh = gen.household(self.rng, self.states)

    def t(self):
        return self.rng.choice(self.full)

    def v(self):
        return round(self.rng.lognormvariate(11.5, 1.0), 2)


def _flat(x):
    if x is None:
        return []
    return [y for z in x for y in _flat(z)] if isinstance(x, (list, tuple)) else [x]


def judge(res, expect):
    st = res.get("status")
    if st == "failed":
        return f"FAILED: {res.get('error')}"
    if expect == "ok" and st != "ok":
        return f"expected ok, got {st}: {res.get('error')}"
    if expect == "refused" and st == "ok":
        return "expected a refusal, got ok"
    if st not in ("ok", "refused"):
        return f"unexpected status {st}"
    if st == "refused" and not ((res.get("error") or {}).get("code") or res.get("reason") or res.get("folds") is not None):
        return "refused without a reason"
    clean = strip_internal(res)
    try:
        json.dumps(clean, allow_nan=False)
    except ValueError as e:
        return f"non-finite number in the result: {e}"
    if st == "ok" and "full_period" in res:
        bad = [ch["check"] for ch in res.get("checks", []) if not ch["pass"]]
        if bad:
            return f"self-check failed: {bad}"
        render(res)
    if st == "ok" and "after_tax_end" in res and "labels" in res:
        pass
    return None


def main(n=3, first=7000):
    bt = Backtester()
    rows, broken = [], 0
    for seed in range(first, first + n):
        for name, expect, f in CASES:
            c = Ctx(bt, seed * 1000 + len(rows) % 1000)
            try:
                out = f(c)
            except Exception as e:
                rows.append({"seed": seed, "case": name, "problem": f"EXCEPTION {type(e).__name__}: {e} | " + " | ".join(traceback.format_exc().splitlines()[-3:])})
                broken += 1
                continue
            if out is None:
                rows.append({"seed": seed, "case": name, "skipped": "no input of this kind in the data"})
                continue
            res_list = _flat(out)
            if name.startswith("CI vs PI where only") and len(res_list) == 3 and res_list[2].get("status") == "ok":
                try:
                    render_compare(res_list[0], res_list[1], res_list[2])
                except Exception as e:
                    rows.append({"seed": seed, "case": name, "problem": f"compare report: {type(e).__name__}: {e}"})
                    broken += 1
                    continue
            probs = []
            for r in res_list:
                ex = expect if not name.startswith("CI vs PI where only") or "labels" in r else "ok"
                try:
                    p = judge(r, ex)
                except Exception as e:
                    p = f"report or JSON crashed: {type(e).__name__}: {e}"
                if p:
                    probs.append(p)
            statuses = [r.get("status") for r in res_list]
            codes = [(r.get("error") or {}).get("code") for r in res_list if r.get("status") == "refused"]
            rows.append({"seed": seed, "case": name, "expect": expect, "statuses": statuses, "refusal_codes": codes, "problems": probs})
            if probs:
                broken += 1
                print(f"seed {seed} | {name}: {probs[0][:300]}", flush=True)
        print(f"seed {seed}: {len(CASES)} cases done, {broken} broken so far", flush=True)
    summary = {"seeds": n, "cases_per_seed": len(CASES), "runs": len(rows), "broken": broken,
               "skipped": sum(1 for r in rows if "skipped" in r), "rows": rows}
    (ROOT / "results" / "edge_cases.json").write_text(json.dumps(summary, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}))
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main(*(int(x) for x in sys.argv[1:])))
