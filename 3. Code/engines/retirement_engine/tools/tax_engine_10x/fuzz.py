"""Layer 2: fuzz. Random household-years across filing statuses, price levels, years (ages), states and every threshold of the federal calculation; the whole adapter
result of the fast path must equal the reference engine's (==), including the exception when the reference refuses, and the notes of the call.
    python fuzz.py <tax_engine_10x_dir> <case_dir_with_template> <n_per_cell> <out.json> [break]
`break` changes one rate in the fast path's parameters on purpose: the fuzz must then report mismatches (proof that the check can fail)."""
import copy
from decimal import Decimal
import json
import random
import sys
import time
from pathlib import Path

rdir, template_case, per_cell, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
do_break = len(sys.argv) > 5 and sys.argv[5] == "break"
sys.path.insert(0, str(rdir))
import retirement
from retirement import fast_federal as FF, path_generator as G, tax_real as TR

TEMPLATES = {}
_orig = TR.RealTax._compute
FIRST = []


def hook(self, f):
    FIRST.append((self, dict(f, early_events=list(f.get("early_events") or []))))
    return _orig(self, f)


TR.RealTax._compute = hook
persona0, ci = retirement.load_json(template_case / "persona.json"), retirement.load_json(template_case / "ci.json")
scen = G.generate_for_portfolio(ci, persona0, last_age=100, paths=2, seed=20261120)["scenario_set"]
retirement.project(persona0, ci, {"last_age": 100, "rebalancing": {"enabled": True}}, scenario_set=scen)
TR.RealTax._compute = _orig
base_rt, template = FIRST[0]
states = sorted(base_rt.engine.state_rules().rules)
rng = random.Random(20261201)


def amt(scale, p_zero=0.3, neg=False):
    if rng.random() < p_zero:
        return 0.0
    v = 10 ** rng.uniform(2, scale)
    return -v if neg and rng.random() < 0.5 else v


def household_year(year, level):
    f = dict(template)
    f.update(year=year, price_level=level)
    wages = amt(5.6, 0.4)
    f.update(wages=wages, pre_tax_contributions=min(wages, amt(4.4, 0.6)), interest=amt(4.7), ordinary_dividends=amt(4.5), qualified_dividends=0.0,
             other_income_taxable=amt(4.8, 0.6), tax_deferred_withdrawals_taxable=amt(5.5, 0.4), roth_withdrawals_taxable=amt(4.7, 0.9),
             annuity_income_taxable=amt(5.0, 0.7), excluded_wealth_withdrawals=amt(4.3, 0.8),
             short_term_gain=amt(4.8, 0.5, True), long_term_gain=amt(5.7, 0.4, True), capital_gain_distributions=amt(4.4, 0.6),
             carry_short_loss=amt(4.8, 0.6), carry_long_loss=amt(5.0, 0.6), social_security=amt(4.8, 0.5), tax_exempt_interest=amt(4.2, 0.7),
             self_employment_profit=rng.choice([0.0] * 8 + [300.0, 25000.0]), early_events=[] if rng.random() < 0.9 else [{"kind": "ira", "birth_date": "1980-01-01", "amount": 5000.0}])
    # qualified dividends are a part of the non-capital income: usually respect it, sometimes break it (the reference refuses; so must the fast path)
    noncap = (f["wages"] - f["pre_tax_contributions"] + f["interest"] + f["ordinary_dividends"] + f["other_income_taxable"] + f["tax_deferred_withdrawals_taxable"]
              + f["roth_withdrawals_taxable"] + f["annuity_income_taxable"] + f["excluded_wealth_withdrawals"])
    f["qualified_dividends"] = min(f["ordinary_dividends"] * rng.random(), max(0.0, noncap)) if rng.random() < 0.95 else amt(4.5)
    f["ordinary_dividends"] = max(f["ordinary_dividends"], f["qualified_dividends"])
    return f


def run(rt, f, fast):
    TR.USE_FAST = fast
    rt.notes.clear()
    try:
        r = rt._compute(f)
        e = None
    except Exception as ex:  # noqa: BLE001
        r, e = None, (type(ex).__name__, str(ex))
    return r, e, set(rt.notes)


if do_break:
    from retirement.fast_federal import _params as _p0

    def broken(rt, policy_id, filing):
        p = _p0(rt, policy_id, filing)
        if p and not p.get("_b"):
            p = dict(p, niit_rate=p["niit_rate"] * Decimal("1.01"), _b=True)
            FF._P[(policy_id, filing)] = p
        return p
    FF._params = broken

cells = bad = 0
fast_n = fall_n = 0
first_bad = None
t0 = time.time()
for filing_code in ("single", "mfj", "hoh", "qss", "mfs"):
    for level in (1.0, 1.3, 2.0, 3.7):
        rt = copy.copy(base_rt)
        rt.persona = copy.deepcopy(base_rt.persona)
        rt.persona["household"]["filing_status"] = {"single": "single", "mfj": "married_joint", "hoh": "head_of_household", "qss": "qualifying_surviving_spouse",
                                                    "mfs": "married_separate"}[filing_code]
        rt.filing = filing_code
        rt.cache, rt.notes, rt._ded_cache = {}, set(), {}
        rt.__dict__.pop("_ded_info", None)
        for i in range(per_cell):
            rt.persona["household"]["state"] = rng.choice(states)
            f = household_year(rng.randint(2027, 2095), level)
            FF.STATS.update(fast=0, fallback=0)
            a = run(rt, f, True)
            s = dict(FF.STATS)
            b = run(rt, f, False)
            fast_n += s["fast"]
            fall_n += s["fallback"]
            cells += 1
            if a != b:
                bad += 1
                if first_bad is None:
                    first_bad = {"filing": filing_code, "level": level, "year": f["year"], "state": rt.persona["household"]["state"],
                                 "fast": [a[0] and {k: a[0][k] for k in ("total", "federal_income_tax", "state_tax") if k in a[0]}, a[1]],
                                 "reference": [b[0] and {k: b[0][k] for k in ("total", "federal_income_tax", "state_tax") if k in b[0]}, b[1]]}
TR.USE_FAST = True
rec = {"template": template_case.name, "calls_compared": cells, "fast_path": fast_n, "fallback_to_reference": fall_n, "unequal": bad, "first_difference": first_bad,
       "broken_on_purpose": do_break, "seconds": round(time.time() - t0, 1)}
json.dump(rec, open(out, "w"), indent=1, default=str)
print(json.dumps(rec, default=str), flush=True)
