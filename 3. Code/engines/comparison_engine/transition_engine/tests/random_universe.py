"""RANDOM CLIENTS FROM NOTHING: a client, a household and a proposal drawn at random from the engine's universe (the cost table's tradable products, every state of the tax data,
every filing status, any age and income), with NO persona record, no persona id and no hand-picked case. This is what the portfolio optimiser will send: any CI, any PI.

    case = make(seed)  ->  {"seed", "request" (a gateway request: ci, tax_profile, pi, moves, annuity), "about" (what was drawn)}

Only the RECORD-BUILDING helpers of tests/gen.py are used (an account, a holding, a lot, the CI envelope); the values are all random. The tax household goes in as a `tax_profile`
(gateway.profile_persona), never as one of the 54 reference personas. Used by tests/test_random_universe.py (a sample in the unit suite) and tools/fuzz_universe.py (thousands)."""
import datetime as dt
import math
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (os.path.join(HERE, "..", "src"), HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import gen  # noqa: E402  (record builders only)
from transition import gateway as G  # noqa: E402
from transition.taxmodel import FS_MAP, ORD_TYPES  # noqa: E402

VAL = "2026-11-07"                       # the valuation date of the data (tax year 2026)
_U = {}


def universe():
    """the tradable products of the cost table, by kind (read from the data)"""
    if not _U:
        for d in (gen.PTYPE, gen.EXPOSURE, gen.DOMAIN):                       # the record builder knows four kinds; the cost table has two more holdable ones
            d.setdefault("reit_stock", d["us_stock"])
            d.setdefault("duplicate_listing_of_IVV", d["etf"])
        cb = G._tables().cost
        by = {}
        for t, row in cb.prod.items():
            if cb.tradable_in_sam(t):
                by.setdefault(row["instrument_kind"], []).append(t)
        _U["by_kind"] = {k: sorted(v) for k, v in by.items()}
        _U["all"] = sorted(t for v in by.values() for t in v)
    return _U


def ago(days):
    return (dt.date.fromisoformat(VAL) - dt.timedelta(days=int(days))).isoformat()


def money(rng, lo, hi):
    """log-uniform dollars"""
    return round(math.exp(rng.uniform(math.log(lo), math.log(hi))), 2)


def ticker(rng):
    u = universe()
    kinds = [k for k in u["by_kind"] if k not in ("crypto_spot", "price_series_not_tradable")]
    return rng.choice(u["by_kind"][rng.choice(kinds)])


def taxable_account(rng, aid, other_firm=False):
    hs = []
    for i, t in enumerate(rng.sample(universe()["all"], rng.randint(1, 5))):
        hid = "%sH%d" % (aid, i)
        lots = []
        for k in range(rng.randint(1, 4)):
            mv = money(rng, 500, 250000)
            r = rng.random()
            if r < 0.07:
                lots.append(gen.mk_lot("%sL%d" % (hid, k), mv, None, None, "unknown", "other"))          # unknown basis: a legal null
            else:
                br = rng.choice([rng.uniform(0.05, 0.95), rng.uniform(0.95, 1.05), rng.uniform(1.05, 1.8)])
                lots.append(gen.mk_lot("%sL%d" % (hid, k), mv, round(mv * br, 2), ago(rng.choice([rng.randint(5, 364), rng.randint(366, 9000), 365, 366]))))
        hs.append(gen.mk_holding(hid, t, round(sum(l["market_value"] for l in lots), 2), lots))
    return gen.mk_account(aid, "taxable_brokerage", "taxable", hs, gen.blocks(), other_firm=other_firm, adv=rng.choice([None, None, round(rng.uniform(0.002, 0.015), 4)]))


def single_lot(aid, rng, n):
    hs = []
    for i, t in enumerate(rng.sample(universe()["all"], n)):
        hid = "%sH%d" % (aid, i)
        v = money(rng, 1000, 400000)
        hs.append(gen.mk_holding(hid, t, v, [gen.mk_lot(hid + "L0", v, None, None, "not_applicable", "other")]))
    return hs


def ira_account(rng, aid):
    rb = gen.retirement_block()
    rb["after_tax_basis"] = rng.choice([0.0, 0.0, round(rng.uniform(0, 20000), 2)])
    return gen.mk_account(aid, rng.choice(["traditional_ira", "rollover_ira"]), "tax_deferred", single_lot(aid, rng, rng.randint(1, 3)), gen.blocks(retirement=rb), other_firm=rng.random() < 0.2)


def roth_account(rng, aid):
    return gen.mk_account(aid, "roth_ira", "tax_free", single_lot(aid, rng, rng.randint(1, 3)),
                          gen.blocks(roth={"first_contribution_year": rng.randint(1999, 2024), "conversions": [], "distributions_this_year": {"amount": None, "taxable_part": None}}))


def plan_account(rng, aid):
    rb = gen.retirement_block()
    rb["separation_date"] = ago(rng.randint(30, 3000)) if rng.random() < 0.7 else None
    return gen.mk_account(aid, "plan_401k_traditional", "tax_deferred", single_lot(aid, rng, rng.randint(1, 2)), gen.blocks(retirement=rb), transferable=rng.random() < 0.7, other_firm=True)


def bank_account(rng, aid):
    v = money(rng, 1000, 150000)
    h = gen.mk_holding(aid + "H0", "SPAXX", v, [gen.mk_lot(aid + "H0L0", v, v, ago(300))])
    h["product_type"], h["product_ref"]["ticker"] = "bank_deposit", None
    h["performance_source"] = {"kind": "deposit_rate", "series_ref": "FDIC national rate", "first_date": None, "proxy_label": None, "proxy_reason": None, "distribution_data_tier": None, "data_tier_label": None}
    return gen.mk_account(aid, "bank_deposit", "taxable", [h], gen.blocks(bank={"rate": 0.02, "maturity_date": None, "early_withdrawal_penalty_months": None, "fdic_insured": True}), transferable=False)


def annuity_account(rng, aid, age):
    v = money(rng, 20000, 500000)
    a = gen.hand_annuity_account(aid, v, ago(rng.randint(100, 4000)), qualified=rng.random() < 0.3, inv=round(v * rng.uniform(0.4, 1.0), 2), free=rng.choice([0.0, 0.1, None]))
    return a


def tax_profile(rng):
    fs = rng.choice(sorted(FS_MAP))
    age = rng.randint(19, 95)
    tp = {"state": rng.choice(G.state_codes()), "filing_status": fs, "age": age, "earned_income": 0.0 if (age > 70 and rng.random() < 0.7) or rng.random() < 0.1 else money(rng, 5000, 1500000),
          "dependents": rng.choice([0, 0, 0, 1, 2, 3]) if fs in ("married_joint", "head_of_household", "qualifying_surviving_spouse") else 0}
    if fs in ("married_joint", "married_separate") and rng.random() < 0.9 or fs == "married_joint":
        tp["spouse"] = {"age": max(18, min(100, age + rng.randint(-12, 12))), "earned_income": 0.0 if rng.random() < 0.35 else money(rng, 5000, 600000)}
    if age >= 62 and rng.random() < 0.7:
        tp["social_security"] = {"annual_benefit": money(rng, 8000, 55000), "claim_age": rng.randint(62, 70)}
    if rng.random() < 0.25:
        tp["other_income"] = [{"type": rng.choice(sorted(ORD_TYPES | {"qualified_dividends"})), "annual_amount": money(rng, 500, 200000)}]
    if rng.random() < 0.2:
        tp["itemized_deduction"] = money(rng, 10000, 120000)
    return tp


def proposal(rng, held):
    """weights over the held products and new ones: keep-most, swap-some, all-new, a few products or many; percent, fractions or dollars"""
    style = rng.choice(["keep_most", "swap_some", "all_new", "concentrated", "wide"])
    keep = [t for t in held if rng.random() < {"keep_most": 0.9, "swap_some": 0.5, "all_new": 0.0, "concentrated": 0.2, "wide": 0.6}[style]]
    n_new = {"keep_most": rng.randint(0, 2), "swap_some": rng.randint(1, 4), "all_new": rng.randint(1, 6), "concentrated": 1, "wide": rng.randint(8, 25)}[style]
    names = list(dict.fromkeys(keep + [ticker(rng) for _ in range(n_new)]))[: 40] or [ticker(rng)]
    w = {t: rng.random() ** 2 + 0.01 for t in names}
    scale = rng.choice([1.0, 1.0, 100.0, 250000.0])
    pi = {"weights": {t: round(v * scale / sum(w.values()), 8) for t, v in w.items()}}
    if rng.random() < 0.15:
        pi["cash_weight"] = round(rng.uniform(0.01, 0.2) * scale, 6)
    return pi, style


def make(seed):
    rng = random.Random(seed)
    tp = tax_profile(rng)
    accts = [taxable_account(rng, "A1", other_firm=rng.random() < 0.15)]
    kinds = rng.sample(["taxable", "ira", "roth", "plan", "bank", "annuity", "taxable2"], rng.randint(0, 4))
    for k, kind in enumerate(kinds):
        aid = "A%d" % (k + 2)
        accts.append({"taxable": lambda: taxable_account(rng, aid), "taxable2": lambda: taxable_account(rng, aid, other_firm=True), "ira": lambda: ira_account(rng, aid), "roth": lambda: roth_account(rng, aid),
                      "plan": lambda: plan_account(rng, aid), "bank": lambda: bank_account(rng, aid), "annuity": lambda: annuity_account(rng, aid, tp["age"])}[kind]())
    stub = {"persona_id": "RANDOM-%d" % seed, "schema_version": "0.9.0", "valuation_date": VAL, "wealth": {}}               # the CI envelope's ids only; the household is the tax_profile
    ci = gen.assemble_ci(stub, accts, ci_id="CI-RANDOM-%d" % seed)
    held = sorted({h["product_ref"]["ticker"] for a in accts if a["account_type"] in ("taxable_brokerage", "traditional_ira", "rollover_ira", "roth_ira") for h in a["holdings"] if h["product_ref"].get("ticker")})
    pi, style = proposal(rng, held)
    moves = []
    iras = [a["account_id"] for a in accts if a["account_type"] in ("traditional_ira", "rollover_ira")]
    plans = [a["account_id"] for a in accts if a["account_type"].startswith("plan_")]
    if iras and rng.random() < 0.25:
        moves.append({"type": "roth_conversion", "account_id": iras[0], "fraction": round(rng.uniform(0.05, 1.0), 3)})
    if plans and rng.random() < 0.35:
        moves.append({"type": "rollover", "account_id": plans[0]})
    annuity = rng.choice(["keep", "keep", "surrender_all"]) if any(a["account_type"].startswith("annuity_") for a in accts) else None
    req = {"request_id": "random-%d" % seed, "ci": ci, "tax_profile": tp, "pi": pi, "moves": moves}
    if annuity:
        req["annuity"] = annuity
    return {"seed": seed, "request": req, "about": {"state": tp["state"], "filing_status": tp["filing_status"], "age": tp["age"], "accounts": [a["account_type"] for a in accts], "pi_style": style,
                                                    "n_products": len(pi["weights"]), "moves": [m["type"] for m in moves], "annuity": annuity}}
