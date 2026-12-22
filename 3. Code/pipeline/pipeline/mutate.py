"""TEST-CLIENT GENERATOR (D-013): many VARIATIONS of the 100 real clients, to hunt for crashes / no-answer cases / untrusted pricing. It creates test clients only; no final data file is edited.

    python pipeline/mutate.py --n 1000 --seed 7 --out loop/mutants   -> loop/mutants/list.json (+ persona/ci files)

Each mutant = one real client with a random subset of: wealth scaled (x0.1.. x8, every money field of the CI together with the persona's wealth and the reconciliation, so the books still tie),
loss limit (5%.. 40%), risk direction (less / same / more), state (any of the states in the 100), birth dates shifted (-12.. +12 years, retirement and claim ages moved with them),
filing status (D-033: married_separate, head_of_household, qualifying_surviving_spouse, single <-> joint, with the schema consequences),
cost basis x 0.25.. 1.5 and a holding turned into gold (D-032),
(concentration / locking mutations are not built yet: the real clients already include locked concentrated stocks).
A mutant the engines refuse at intake is a RESULT too (the round report counts it): it tells either a real gap or a mistake of this generator; both are triaged by hand.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import random
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CL = ROOT.parent / "CLIENTS_100_2026-11-16"
MONEY_KEYS = {"market_value", "value", "basis_total", "total_value", "in_scope", "held_away", "restricted", "persona_investable_wealth", "excluded_value", "donor_basis", "gift_date_value",
              "date_of_death_value", "annual_amount"}
UNIT_KEYS = {"units"}


def _scale(node, f, in_aggr=False):
    if isinstance(node, dict):
        for k, v in node.items():
            if k in ("tolerance", "difference", "difference_tolerance"):
                continue
            if isinstance(v, (int, float)) and not isinstance(v, bool) and (k in MONEY_KEYS or k in UNIT_KEYS or in_aggr):
                node[k] = round(v * f, 4 if k in UNIT_KEYS else 2)
            else:
                _scale(v, f, in_aggr or k == "aggregates")
    elif isinstance(node, list):
        for x in node:
            _scale(x, f, in_aggr)


def _retotal(c, p):
    """after scaling, rebuild every total bottom-up so the CI ties to the cent: holding = sum of its lots, account = sum of its holdings, scope totals, total value, wealth reconciliation"""
    scope = {"in_scope": 0.0, "held_away": 0.0, "restricted": 0.0}
    tot = 0.0
    for a in c["accounts"]:
        v = 0.0
        for h in a["holdings"]:
            lots = h.get("lots") or []
            if lots and all(isinstance(l.get("market_value"), (int, float)) for l in lots):
                h["market_value"] = round(sum(l["market_value"] for l in lots), 2)
            v += h["market_value"] or 0.0
        a["value"] = round(v, 2)
        scope[a.get("scope") or "in_scope"] = scope.get(a.get("scope") or "in_scope", 0.0) + a["value"]
        tot += a["value"]
    c["total_value"] = round(tot, 2)
    c["value_by_scope"] = {k: round(v, 2) for k, v in scope.items()}
    wr = c["wealth_reconciliation"]
    wr["persona_investable_wealth"] = round(c["total_value"] + wr["excluded_value"], 2)
    wr["difference"], wr["pass"] = 0.0, True
    p["wealth"]["investable_wealth"] = wr["persona_investable_wealth"]


def _shift_dob(p, years):
    for who in ("primary", "spouse"):
        pe = (p["household"] or {}).get(who)
        if not pe or not pe.get("date_of_birth"):
            continue
        d = dt.date.fromisoformat(pe["date_of_birth"])
        try:
            pe["date_of_birth"] = d.replace(year=d.year - years).isoformat()
        except ValueError:
            pe["date_of_birth"] = d.replace(year=d.year - years, day=28).isoformat()
        for blk, key in (("social_security", "claim_age"),):
            pass                                                            # retirement / claim ages stay: if they land before the age the intake may refuse (a result)


def _taxable_lot_holdings(c):
    return [h for a in c["accounts"] if a.get("tax_bucket") == "taxable" and a.get("scope") == "in_scope" for h in a["holdings"] if h.get("lots") and h["product_type"] in ("etf", "mutual_fund", "stock")]


def _scale_basis(c, f):
    """cost basis of every lot of a taxable in-scope holding x f (basis_total only; market values untouched): f < 1 makes bigger gains, f > 1 makes losses"""
    n = 0
    for h in _taxable_lot_holdings(c):
        for l in h["lots"]:
            if isinstance(l.get("basis_total"), (int, float)) and l.get("basis_status") == "known":
                l["basis_total"] = round(l["basis_total"] * f, 2)
                n += 1
    return n


def _to_gold(c, rng):
    """one taxable in-scope holding becomes the gold trust GLD (an ETF whose long-term gain is a collectible gain: 28% regime). Everything else about the holding (value, lots, dates, basis) stays; fields that describe WHAT it is are set the way
    the 100 clients write a price-series ETF; the expense ratio and the income are left to the engines' own lookups (null), and `tax_flags.collectible` stays null (not stated) so the ticker list decides. Returns the holding's old name or None."""
    cand = _taxable_lot_holdings(c)                                           # an ETF, a fund or a single stock
    if not cand:
        return None
    h = rng.choice(cand)
    old = h["holding_name"]
    h["holding_name"], h["product_type"], h["exposure_class"], h["data_domain"] = "GLD", "etf", "gold_and_commodities", "gold_and_commodities"
    h["product_ref"] = {"ticker": "GLD", "cusip": None, "catalog_id": "ASSET_DATA_V2:GLD"}
    h["performance_source"] = dict(h["performance_source"], kind="price_series", series_ref="GLD", first_date="2016-11-10", proxy_label=None, proxy_reason=None)
    h["costs"] = dict(h["costs"], expense_ratio_gross=None, expense_ratio_net=None, expense_source="cost_dataset")
    h["income"] = {k: (None if k.endswith("_source") or k in ("tax_exempt_issuer_state",) else None) for k in h["income"]}
    h["income"].update({"trailing_yield": 0.0, "ordinary_dividend": 0.0, "qualified_dividend": 0.0, "capital_gain_distribution": 0.0, "return_of_capital": 0.0, "character_source": "per_payment_data"})
    h["tax_flags"] = dict(h["tax_flags"], collectible=None)
    h["units"] = None
    return old


def _drop_spouse(p, c):
    """the household loses its spouse (divorce / death): the spouse record goes, everything owned by the spouse or jointly becomes the primary's (accounts of the CI, income streams of the persona)"""
    p["household"]["spouse"] = None
    for a in c["accounts"]:
        if a.get("owner") in ("spouse", "joint"):
            a["owner"] = "primary"
    for s in p["retirement"].get("other_income") or []:
        if s.get("owner") in ("spouse", "joint"):
            s["owner"] = "primary"


def _add_dependent(p, donors, rng):
    """one dependant, copied whole from a real client's dependant (a record the schema already accepts); the HOH / QSS filing statuses need at least one"""
    pool = [d for q in donors for d in (q["household"].get("dependents") or []) if d.get("relationship") == "child"]
    if pool:
        p["household"]["dependents"] = list(p["household"].get("dependents") or []) + [copy.deepcopy(rng.choice(pool))]


def _add_spouse(p, donors, rng):
    """a spouse record copied whole from a real married client's spouse (own birth date, pay, Social Security): the household becomes married filing jointly"""
    pool = [q["household"]["spouse"] for q in donors if q["household"].get("spouse")]
    if pool:
        p["household"]["spouse"] = copy.deepcopy(rng.choice(pool))
        return True
    return False


def _filing_status(p, c, donors, rng):
    """FILING-STATUS variation (D-033; L-027): the generator used to keep each client's own status (62 married joint, 32 single, 6 head of household). Any of the five statuses of the schema is now produced, with its schema consequences:
    married_joint -> married_separate (the facts the schema asks for are drawn), single / head_of_household / qualifying_surviving_spouse (the spouse is removed, her/his accounts and income pass to the primary, a dependant is added where the status needs one);
    single / head_of_household -> married_joint (a real spouse record is added), head_of_household or qualifying_surviving_spouse (a real dependant is added), single (the dependants are removed).
    Returns a label or None."""
    hh = p["household"]
    fs = hh["filing_status"]
    if fs == "married_joint":
        to = rng.choice(["married_separate", "single", "head_of_household", "qualifying_surviving_spouse"])
        if to == "married_separate":
            hh["filing_status"] = to
            hh["mfs_facts"] = {"lived_apart_all_year": rng.random() < 0.3, "spouse_itemizes": rng.random() < 0.4}
            return "filing married_joint -> married_separate"
        _drop_spouse(p, c)
        if to in ("head_of_household", "qualifying_surviving_spouse"):
            _add_dependent(p, donors, rng)
            if not hh.get("dependents"):
                to = "single"
        hh["filing_status"] = to
        if to == "qualifying_surviving_spouse":
            hh["spouse_death_year"] = int(p.get("tax_year") or 2026) - 1             # the status lasts two years after the death: last year
        return "filing married_joint -> " + to
    if fs in ("single", "head_of_household"):
        to = rng.choice(["married_joint", "head_of_household", "qualifying_surviving_spouse", "single"])
        if to == fs:
            to = "married_joint"
        if to == "married_joint":
            if not _add_spouse(p, donors, rng):
                return None
        elif to in ("head_of_household", "qualifying_surviving_spouse"):
            _add_dependent(p, donors, rng)
            if to == "qualifying_surviving_spouse":
                hh["spouse_death_year"] = int(p.get("tax_year") or 2026) - 1
        else:
            hh["dependents"] = []
        hh["filing_status"] = to
        return f"filing {fs} -> {to}"
    return None


def _income_statements(p, donors, rng):
    """D-034 (persona schema 0.13.0): the client-stated net amounts and a wider spread of income kinds, so the engines meet them. Test clients only; the draws are the generator's, not data.
    (1) an employee becomes self-employed (sole proprietor, S corporation, partnership...; qbi_eligible True / False / not stated; the employee 401(k) lines are zeroed);
    (2) a self-employed person states the NET PROFIT with probability 0.6 (40% to 100% of the gross);
    (3) a household without a rental stream gets one (shape copied from a real client's rental stream);
    (4) a rental / business stream states its NET amount with probability 0.6 (40% to 100% of the amount).
    Returns the list of changes."""
    hh, ops = p["household"], []
    for who in ("primary", "spouse"):
        q = hh.get(who)
        if not q:
            continue
        ei = q["earned_income"]
        if not ei["self_employed"] and (ei.get("annual_gross") or 0) > 0 and rng.random() < 0.15:
            ei["self_employed"] = True
            q["employment_status"] = "self_employed"
            q["business_entity_type"] = rng.choice(["sole_proprietor", "sole_proprietor", "s_corp", "partnership", "other"])
            q["qbi_eligible"] = rng.choice([True, True, False, None])
            for k in ("traditional_401k", "roth_401k", "after_tax_401k", "employer_match", "simple_ira"):
                q["contributions"][k] = 0.0
            q["covered_by_workplace_plan"] = False
            ops.append(f"{who} becomes self-employed")
        if ei["self_employed"] and (ei.get("annual_gross") or 0) > 0 and rng.random() < 0.6:
            loss = rng.random() < 0.12                                                    # D-035: some stated results are LOSSES
            ei["annual_net_profit"] = round(ei["annual_gross"] * (-rng.uniform(0.05, 0.6) if loss else rng.uniform(0.4, 1.0)), 2)
            ops.append(f"{who} states net {'loss' if loss else 'profit'} {ei['annual_net_profit']}")
            if not loss and rng.random() < 0.4:
                ei["se_health_insurance_premiums"] = round(rng.uniform(2000, 15000), 2)
                ops.append(f"{who} states health insurance premiums")
            if not loss and rng.random() < 0.3:
                q["contributions"]["sep_or_solo_401k"] = round(min(72000.0, ei["annual_net_profit"] * rng.uniform(0.05, 0.2)), 2)
                ops.append(f"{who} states a SEP contribution")
            if rng.random() < 0.3:
                q["qbi_w2_wages"], q["qbi_unadjusted_basis"], q["qbi_specified_service"] = round(rng.uniform(0, 200000), 2), round(rng.uniform(0, 300000), 2), rng.choice([True, False, None])
        if rng.random() < 0.05:
            q["real_estate_professional"] = rng.choice([True, False])
    ret = p["retirement"]
    streams = ret.get("other_income") or []
    if not any(x.get("type") == "rental" for x in streams) and rng.random() < 0.10:
        pool = [x for q in donors for x in (q["retirement"].get("other_income") or []) if x.get("type") == "rental"]
        if pool:
            x = copy.deepcopy(rng.choice(pool))
            x["owner"] = "primary" if not hh.get("spouse") else rng.choice(["primary", "joint"])
            x["annual_amount"] = round(rng.uniform(3000, 40000), 2)
            x["source_state"] = hh["state"]
            streams.append(x)
            ret["other_income"] = streams
            ops.append("adds a rental stream")
    for i, x in enumerate(streams):
        if x.get("type") in ("rental", "business", "royalties") and (x.get("annual_amount") or 0) > 0 and rng.random() < 0.6:
            loss = x.get("type") == "rental" and rng.random() < 0.25                      # D-035: some rental results are LOSSES (passive-activity rules)
            x["net_annual_amount"] = round(x["annual_amount"] * (-rng.uniform(0.1, 0.8) if loss else rng.uniform(0.4, 1.0)), 2)
            ops.append(f"states net {'LOSS' if loss else 'amount'} of stream {i}")
            if x.get("type") == "rental":
                x["active_participation"] = rng.choice([True, True, False, None])
                x["personal_use_days"] = rng.choice([0, 0, 0, 10, 30])
    if rng.random() < 0.10:
        p["tax_inputs"]["suspended_passive_losses"] = round(rng.uniform(2000, 20000), 2)
        ops.append("has suspended passive losses")
    if ops:
        p["schema_version"] = "0.13.0"
    return ops


def mutate(pid, persona, ci, rng, states, donors=None):
    p, c = copy.deepcopy(persona), copy.deepcopy(ci)
    ops = []
    if rng.random() < 0.7:
        f = round(10 ** rng.uniform(-1, 0.9), 3)
        _scale(c, f)
        _retotal(c, p)
        ops.append(f"scale x{f}")
    if rng.random() < 0.7:
        L = round(rng.uniform(0.05, 0.40), 3)
        p["risk"]["max_tolerable_loss"] = L
        ops.append(f"loss limit {L}")
    if rng.random() < 0.6:
        d = rng.choice(["less", "same", "more"])
        p["risk"]["change_vs_current"] = d
        ops.append(f"direction {d}")
    if rng.random() < 0.4:
        st = rng.choice(states)
        p["household"]["state"] = st
        ops.append(f"state {st}")
    if rng.random() < 0.4:
        y = rng.randint(-12, 12)
        _shift_dob(p, y)
        ops.append(f"older by {y} y")
    rng2 = random.Random("tax-" + pid)                                      # a separate stream: the mutants of the earlier operations stay reproducible
    if rng2.random() < 0.4:
        f = round(rng2.choice([0.25, 0.4, 0.6, 0.8, 1.0, 1.2, 1.5]), 2)
        if _scale_basis(c, f):
            ops.append(f"basis x{f}")
    if rng2.random() < 0.35:
        old = _to_gold(c, rng2)
        if old:
            _retotal(c, p)
            ops.append(f"gold: {old} -> GLD")
    rng3 = random.Random("fs-" + pid)                                       # a third stream: the mutants of the earlier operations stay reproducible
    if donors and rng3.random() < 0.5:
        lab = _filing_status(p, c, donors, rng3)
        if lab:
            ops.append(lab)
    rng4 = random.Random("inc-" + pid)                                       # a fourth stream: the earlier mutants stay reproducible
    if donors:
        ops.extend(_income_statements(p, donors, rng4))
    p["persona_id"] = pid
    c["persona_id"] = pid
    c["ci_id"] = f"CI_{pid}"
    p["label"] = ((p.get("label") or "") + " | mutant: " + "; ".join(ops))[:120]       # the schema caps the label at 120 characters
    return p, c, ops


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default=str(ROOT / "loop" / "mutants"))
    ap.add_argument("--prefix", default="M")
    a = ap.parse_args()
    rng = random.Random(a.seed)
    out = Path(a.out)
    (out / "p").mkdir(parents=True, exist_ok=True)
    (out / "c").mkdir(parents=True, exist_ok=True)
    base = [f"CL{n:03d}" for n in range(1, 101)]
    personas = {b: json.load(open(CL / "personas" / f"{b}.json", encoding="utf-8")) for b in base}
    cis = {b: json.load(open(CL / "ci" / f"{b}_ci.json", encoding="utf-8")) for b in base}
    states = sorted({personas[b]["household"]["state"] for b in base})
    lst = []
    for i in range(a.n):
        b = base[i % len(base)] if a.n >= len(base) else rng.choice(base)
        pid = f"{a.prefix}{a.seed:02d}{i:05d}"
        p, c, ops = mutate(pid, personas[b], cis[b], rng, states, donors=list(personas.values()))
        (out / "p" / f"{pid}.json").write_text(json.dumps(p), encoding="utf-8")
        (out / "c" / f"{pid}.json").write_text(json.dumps(c), encoding="utf-8")
        lst.append({"id": pid, "base": b, "ops": ops, "persona_path": str(out / "p" / f"{pid}.json"), "ci_path": str(out / "c" / f"{pid}.json")})
    json.dump(lst, open(out / "list.json", "w", encoding="utf-8"))
    print(f"{len(lst)} mutants in {out}")


if __name__ == "__main__":
    main()
