"""EDGE-CASE CLIENTS FOR THE STRESS TEST (17 Nov 2026): every family below is a deliberate way to push the engine somewhere unusual, drawn from the
engine's own universe (tests/random_universe.py helpers; no persona record, no hand-picked client).

    case = make(seed)  ->  {"seed", "family", "request" (a gateway request), "about"}

`family` is chosen from the seed (seed % number of families), so a seed range covers every family evenly and a failure replays from the seed alone.
Families: state x filing-status grid (all 51 jurisdictions and 5 statuses), required-distribution ages, early-withdrawal ages around 59.5, huge and tiny
positions, hundreds of lots, legal nulls everywhere, loss-heavy books (wash-sale), Social Security and NIIT / capital-gain thresholds, move combinations, odd
proposal shapes, outside-firm and non-transferable accounts, the states changed by the 17 Nov 2026 data update (age additions, federal-taxable-income starting
points, corrected schedules) and invalid twins (damaged requests that must be refused cleanly, never raise).
"""
import copy
import math
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (os.path.join(HERE, "..", "src"), HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import gen  # noqa: E402
import random_universe as RU  # noqa: E402
from transition import gateway as G  # noqa: E402
from transition.taxmodel import FS_MAP  # noqa: E402

FS = sorted(FS_MAP)
VAL = RU.VAL
CHANGED_STATES = ["DC", "DE", "ID", "MN", "MO", "NE", "OR", "VT", "MS", "OK", "VA", "WI", "IL", "IN", "KS", "CO", "IA", "ND", "SC", "MT", "AZ", "WV", "NY", "CA", "HI", "MD", "NM", "OH", "AL", "AR", "MA", "NJ", "PA", "MI", "UT", "NC"]


def _lot(rng, lid, mv, mode):
    if mode == "unknown":
        return gen.mk_lot(lid, mv, None, None, "unknown", "other")
    if mode == "loss":
        return gen.mk_lot(lid, mv, round(mv * rng.uniform(1.05, 3.0), 2), RU.ago(rng.choice([30, 200, 364, 366, 2000])))
    if mode == "gain":
        return gen.mk_lot(lid, mv, round(mv * rng.uniform(0.02, 0.6), 2), RU.ago(rng.choice([30, 200, 364, 366, 2000, 9000])))
    if mode == "nodate":
        return gen.mk_lot(lid, mv, round(mv * rng.uniform(0.3, 1.2), 2), None)
    return gen.mk_lot(lid, mv, round(mv * rng.uniform(0.3, 1.4), 2), RU.ago(rng.choice([5, 90, 364, 365, 366, 800, 4000])))


def taxable(rng, aid, n_hold, n_lots, size, mode, other_firm=False):
    hs = []
    for i, t in enumerate(rng.sample(RU.universe()["all"], min(n_hold, len(RU.universe()["all"])))):
        hid = "%sH%d" % (aid, i)
        lots = [_lot(rng, "%sL%d" % (hid, k), max(0.01, size * rng.uniform(0.2, 1.8) / max(1, n_lots)), mode) for k in range(n_lots)]
        hs.append(gen.mk_holding(hid, t, round(sum(l["market_value"] for l in lots), 2), lots))
    return gen.mk_account(aid, "taxable_brokerage", "taxable", hs, gen.blocks(), other_firm=other_firm)


def profile(rng, fs, state, age, income, spouse_age=None, ss=None, dependents=0):
    tp = {"state": state, "filing_status": fs, "age": age, "earned_income": income, "dependents": dependents}
    if fs in ("married_joint", "married_separate"):
        tp["spouse"] = {"age": spouse_age if spouse_age is not None else max(18, min(100, age + rng.randint(-8, 8))), "earned_income": rng.choice([0.0, RU.money(rng, 5000, 400000)])}
    if ss:
        tp["social_security"] = {"annual_benefit": ss, "claim_age": max(62, min(70, int(age)))}
    return tp


def request(seed, family, tp, accts, pi, moves=None, annuity=None):
    stub = {"persona_id": "EDGE-%d" % seed, "schema_version": "0.12.0", "valuation_date": VAL, "wealth": {}}
    ci = gen.assemble_ci(stub, accts, ci_id="CI-EDGE-%d" % seed)
    req = {"request_id": "edge-%s-%d" % (family, seed), "ci": ci, "tax_profile": tp, "pi": pi}
    if moves:
        req["moves"] = moves
    if annuity:
        req["annuity"] = annuity
    return req


def pi_from(rng, accts, style):
    held = sorted({h["product_ref"]["ticker"] for a in accts for h in a["holdings"] if h["product_ref"].get("ticker")})
    if style == "same":                       # the PI is the CI itself: a no-op must cost (almost) nothing
        w = {}
        for a in accts:
            if a["account_type"] in ("taxable_brokerage", "traditional_ira", "rollover_ira", "roth_ira"):
                for h in a["holdings"]:
                    t = h["product_ref"].get("ticker")
                    if t:
                        w[t] = w.get(t, 0.0) + h["market_value"]
        s = sum(w.values()) or 1.0
        return {"weights": {t: round(v / s, 8) for t, v in w.items()}} if w else {"weights": {RU.ticker(rng): 1.0}}
    if style == "one":
        return {"weights": {RU.ticker(rng): 1.0}}
    if style == "cash_only":
        return {"weights": {}, "cash_weight": 1.0}
    if style == "short_sum":                  # sums to 0.6 with no cash weight: the engine reads it as proportions and says so
        w = {RU.ticker(rng): 0.3, RU.ticker(rng): 0.3}
        return {"weights": w}
    if style == "dollars":
        return {"weights": {RU.ticker(rng): round(RU.money(rng, 1000, 900000), 2) for _ in range(rng.randint(2, 6))}}
    if style == "tiny_weight":
        w = {RU.ticker(rng): 1.0, RU.ticker(rng): 1e-9}
        return {"weights": w}
    pi, _ = RU.proposal(rng, held)
    return pi


# ---------------------------------------------------------------------------------------------------------------- families
def f_grid(seed, rng):
    states = G.state_codes()
    state, fs = states[seed % len(states)], FS[(seed // len(states)) % len(FS)]
    age = rng.choice([30, 45, 58, 64, 66, 73, 80])
    tp = profile(rng, fs, state, age, rng.choice([0.0, 40000.0, 120000.0, 400000.0]), ss=rng.choice([None, 24000.0]) if age >= 62 else None, dependents=rng.choice([0, 2]) if fs != "single" else 0)
    accts = [taxable(rng, "A1", rng.randint(1, 4), rng.randint(1, 3), RU.money(rng, 20000, 800000), rng.choice(["gain", "mixed", "loss"]))]
    return request(seed, "grid", tp, accts, pi_from(rng, accts, rng.choice(["swap", "one", "same"])))


def f_rmd(seed, rng):
    age = rng.choice([71, 72, 73, 74, 75, 76, 80, 90, 100, 101])
    fs = rng.choice(["single", "married_joint"])
    tp = profile(rng, fs, rng.choice(G.state_codes()), age, 0.0, spouse_age=rng.choice([age - 15, age, age + 3]), ss=rng.choice([18000.0, 36000.0]))
    accts = [taxable(rng, "A1", 2, 2, RU.money(rng, 30000, 300000), "mixed"), RU.ira_account(rng, "A2")]
    if rng.random() < 0.5:
        accts.append(RU.plan_account(rng, "A3"))
    if rng.random() < 0.3:
        accts.append(RU.roth_account(rng, "A4"))
    moves = [{"type": "roth_conversion", "account_id": "A2", "fraction": rng.choice([0.0, 0.1, 1.0])}] if rng.random() < 0.4 else None
    return request(seed, "rmd", tp, accts, pi_from(rng, accts, rng.choice(["swap", "same"])), moves)


def f_early(seed, rng):
    age = rng.choice([55, 58, 59, 60, 62])
    tp = profile(rng, "single", rng.choice(G.state_codes()), age, RU.money(rng, 20000, 200000))
    accts = [taxable(rng, "A1", 2, 2, RU.money(rng, 20000, 200000), "mixed"), RU.ira_account(rng, "A2")]
    moves = [{"type": "roth_conversion", "account_id": "A2", "fraction": rng.choice([0.05, 0.5, 1.0])}]
    return request(seed, "early", tp, accts, pi_from(rng, accts, "swap"), moves)


def f_big(seed, rng):
    tp = profile(rng, rng.choice(FS), rng.choice(G.state_codes()), rng.choice([45, 70]), rng.choice([0.0, 2.5e6, 5e7]))
    accts = [taxable(rng, "A1", rng.randint(1, 6), rng.randint(1, 4), rng.choice([2e6, 5e7, 5e8, 3e9]), rng.choice(["gain", "mixed"]))]
    return request(seed, "big", tp, accts, pi_from(rng, accts, rng.choice(["swap", "one", "dollars"])))


def f_tiny(seed, rng):
    tp = profile(rng, "single", rng.choice(G.state_codes()), 40, 30000.0)
    accts = [taxable(rng, "A1", rng.randint(2, 8), rng.randint(1, 3), rng.choice([0.5, 5.0, 40.0, 900.0]), "mixed")]
    return request(seed, "tiny", tp, accts, pi_from(rng, accts, rng.choice(["swap", "tiny_weight", "same"])))


def f_many_lots(seed, rng):
    tp = profile(rng, rng.choice(FS), rng.choice(G.state_codes()), 50, RU.money(rng, 30000, 500000))
    accts = [taxable(rng, "A1", rng.randint(1, 3), rng.choice([60, 120, 250]), RU.money(rng, 100000, 3e6), rng.choice(["mixed", "gain", "loss"])),
             taxable(rng, "A2", rng.randint(6, 25), rng.randint(1, 4), RU.money(rng, 100000, 2e6), "mixed", other_firm=rng.random() < 0.3)]
    return request(seed, "many_lots", tp, accts, pi_from(rng, accts, rng.choice(["swap", "wide"])))


def f_unknowns(seed, rng):
    tp = profile(rng, rng.choice(FS), rng.choice(G.state_codes()), rng.choice([40, 66]), RU.money(rng, 20000, 300000))
    accts = [taxable(rng, "A1", rng.randint(2, 5), rng.randint(1, 4), RU.money(rng, 20000, 500000), rng.choice(["unknown", "nodate", "unknown"])), RU.ira_account(rng, "A2")]
    if rng.random() < 0.5:
        accts.append(RU.annuity_account(rng, "A3", 66))
    return request(seed, "unknowns", tp, accts, pi_from(rng, accts, "swap"), annuity=rng.choice(["keep", "surrender_all"]) if len(accts) == 3 else None)


def f_loss(seed, rng):
    tp = profile(rng, rng.choice(FS), rng.choice(G.state_codes()), 55, RU.money(rng, 40000, 400000))
    accts = [taxable(rng, "A1", rng.randint(2, 5), rng.randint(1, 3), RU.money(rng, 50000, 900000), "loss"), taxable(rng, "A2", 2, 2, RU.money(rng, 20000, 300000), "gain")]
    return request(seed, "loss", tp, accts, pi_from(rng, accts, rng.choice(["same", "swap", "one"])))


def f_thresholds(seed, rng):
    fs = rng.choice(FS)
    tp = profile(rng, fs, rng.choice(["TX", "CA", "NY", "FL", "PA", "IL"]), rng.choice([66, 70]), rng.choice([0.0, 25000.0, 80000.0]), ss=rng.choice([20000.0, 40000.0, 55000.0]))
    tp["other_income"] = [{"type": rng.choice(["pension", "interest", "qualified_dividends", "rental"]), "annual_amount": rng.choice([5000.0, 30000.0, 90000.0, 180000.0, 250000.0])}]
    accts = [taxable(rng, "A1", 3, 2, rng.choice([60000.0, 200000.0, 700000.0]), "gain")]
    return request(seed, "thresholds", tp, accts, pi_from(rng, accts, "swap"))


def f_moves(seed, rng):
    tp = profile(rng, rng.choice(["single", "married_joint", "head_of_household"]), rng.choice(G.state_codes()), rng.choice([45, 62, 66]), RU.money(rng, 20000, 300000))
    accts = [taxable(rng, "A1", 2, 2, RU.money(rng, 30000, 400000), "mixed"), RU.ira_account(rng, "A2"), RU.plan_account(rng, "A3"), RU.roth_account(rng, "A4"), RU.annuity_account(rng, "A5", 60), RU.bank_account(rng, "A6")]
    moves = []
    if rng.random() < 0.7:
        moves.append({"type": "roth_conversion", "account_id": "A2", "fraction": rng.choice([1e-6, 0.3, 1.0])})
    if rng.random() < 0.7:
        moves.append({"type": "rollover", "account_id": "A3"})
    if rng.random() < 0.3:
        moves.append({"type": "cash_transfer", "from_account_id": "A6", "to_account_id": "A1", "fraction": rng.choice([0.1, 1.0])})
    return request(seed, "moves", tp, accts, pi_from(rng, accts, "swap"), moves, annuity=rng.choice(["keep", "surrender_all"]))


def f_pi_shapes(seed, rng):
    tp = profile(rng, rng.choice(FS), rng.choice(G.state_codes()), 52, RU.money(rng, 30000, 300000))
    accts = [taxable(rng, "A1", rng.randint(2, 6), rng.randint(1, 3), RU.money(rng, 40000, 600000), "mixed")]
    style = rng.choice(["same", "one", "cash_only", "short_sum", "dollars", "tiny_weight"])
    return request(seed, "pi_shapes:" + style, tp, accts, pi_from(rng, accts, style))


def f_firms(seed, rng):
    tp = profile(rng, rng.choice(FS), rng.choice(G.state_codes()), 58, RU.money(rng, 40000, 250000))
    accts = [taxable(rng, "A1", 2, 2, RU.money(rng, 50000, 400000), "mixed", other_firm=True), taxable(rng, "A2", 2, 2, RU.money(rng, 50000, 400000), "mixed"),
             RU.bank_account(rng, "A3"), RU.plan_account(rng, "A4")]
    return request(seed, "firms", tp, accts, pi_from(rng, accts, "swap"), [{"type": "rollover", "account_id": "A4"}] if rng.random() < 0.5 else None)


def f_state_update(seed, rng):
    """the states and statuses whose parameters changed on 17 Nov 2026, with ages at and over 65 (the new deduction-side additions)"""
    state = CHANGED_STATES[seed % len(CHANGED_STATES)]
    fs = FS[(seed // len(CHANGED_STATES)) % len(FS)]
    age = rng.choice([64, 65, 66, 75, 90])
    tp = profile(rng, fs, state, age, rng.choice([0.0, 30000.0, 90000.0, 250000.0]), spouse_age=rng.choice([60, 66, 80]), ss=rng.choice([None, 26000.0]), dependents=rng.choice([0, 1, 3]) if fs != "single" else 0)
    accts = [taxable(rng, "A1", 3, 2, rng.choice([80000.0, 300000.0, 900000.0]), "gain")]
    return request(seed, "state_update", tp, accts, pi_from(rng, accts, "swap"))


FAMILIES = [("grid", f_grid), ("rmd", f_rmd), ("early", f_early), ("big", f_big), ("tiny", f_tiny), ("many_lots", f_many_lots), ("unknowns", f_unknowns), ("loss", f_loss),
            ("thresholds", f_thresholds), ("moves", f_moves), ("pi_shapes", f_pi_shapes), ("firms", f_firms), ("state_update", f_state_update)]


# ---------------------------------------------------------------------------------------------------------------- round 2 families (added after the round-1 pilot)
ALLOW_INPUT_REFUSALS = {"ci_invalid", "tax_profile_invalid", "ci_legacy_schema", "persona_invalid", "pi_invalid", "pi_unknown_product", "move_refused", "infeasible", "bad_request"}


def f_persona(seed, rng):
    """the 54 reference personas (schema 0.12.0) with randomly built CIs, through the PERSONA path (not a tax_profile): the persona record is validated against the reference schema"""
    for attempt in range(60):
        r2 = random.Random(seed * 7919 + attempt)
        persona = copy.deepcopy(gen.PERSONAS[seed % len(gen.PERSONAS)])
        persona["persona_id"] = persona["persona_id"] + "-e%d" % seed
        persona["liquidity"]["cash_available_for_taxes"] = r2.choice([0.0, 2000.0, 10000.0, 50000.0])
        ci = gen.random_ci(r2, persona)
        if ci is None or gen.validate(ci, persona):
            continue
        req = {"request_id": "edge-persona-%d" % seed, "ci": ci, "persona": persona, "pi": gen.random_pi(r2, ci)}
        req["_persona_case"] = True
        return req
    return None


def f_ladder(seed, rng):
    """one client structure at ten sizes, $1 thousand to $10 billion: where does the price stop being trustworthy"""
    k = 3 + (seed // 13) % 8
    fs = FS[(seed // 7) % len(FS)]
    tp = profile(rng, fs, rng.choice(G.state_codes()), rng.choice([45, 66]), 10.0 ** k * 0.02, dependents=0)
    accts = [taxable(rng, "A1", 4, 3, 10.0 ** k, "mixed")]
    req = request(seed, "ladder", tp, accts, pi_from(rng, accts, "swap"))
    req["_ladder_exponent"] = k
    return req


def f_account_types(seed, rng):
    """every account type of the CI schema: the retirement and Roth kinds swapped in on a valid account; types that need their own block are sent without it (a clean refusal is right)"""
    types = ["rollover_ira", "sep_ira", "simple_ira", "plan_403b", "plan_457b_governmental", "plan_457b_nongovernmental", "plan_401k_roth", "inherited_ira", "inherited_roth_ira",
             "hsa", "education_529", "able", "utma_ugma", "equity_compensation", "annuity_qualified", "annuity_nonqualified", "bank_deposit"]
    t = types[seed % len(types)]
    tp = profile(rng, rng.choice(FS), rng.choice(G.state_codes()), rng.choice([40, 58, 66, 75]), RU.money(rng, 20000, 200000))
    base = RU.ira_account(rng, "A2") if "ira" in t or t.startswith("plan") or t == "sep_ira" else RU.roth_account(rng, "A2") if "roth" in t else RU.taxable_account(rng, "A2")
    base["account_type"] = t
    if t in ("plan_401k_roth", "inherited_roth_ira"):
        base["tax_bucket"] = "tax_free"
    elif t in ("hsa", "education_529", "able", "utma_ugma", "equity_compensation", "annuity_qualified", "annuity_nonqualified", "bank_deposit"):
        base["tax_bucket"] = "taxable" if t in ("utma_ugma", "bank_deposit", "annuity_nonqualified", "equity_compensation") else "tax_free"
    accts = [taxable(rng, "A1", 2, 2, RU.money(rng, 30000, 300000), "mixed"), base]
    req = request(seed, "account_types:" + t, tp, accts, pi_from(rng, accts, "swap"))
    req["_allow_refusals"] = True
    return req


def f_wash(seed, rng):
    """loss lots sold while the same product was bought within 30 days (in another account) and the proposal buys it back"""
    tp = profile(rng, rng.choice(FS), rng.choice(G.state_codes()), 50, RU.money(rng, 40000, 300000))
    tick = RU.ticker(rng)
    h1 = "A1H0"
    lots = [gen.mk_lot(h1 + "L%d" % i, 40000.0, 40000.0 * rng.uniform(1.2, 2.0), RU.ago(rng.choice([100, 400, 2000]))) for i in range(rng.randint(1, 3))]
    a1 = gen.mk_account("A1", "taxable_brokerage", "taxable", [gen.mk_holding(h1, tick, round(sum(l["market_value"] for l in lots), 2), lots)], gen.blocks())
    recent = [gen.mk_lot("A2H0L0", 15000.0, 15000.0, RU.ago(rng.choice([1, 5, 20, 29, 30, 31, 45])))]
    a2 = gen.mk_account("A2", "taxable_brokerage", "taxable", [gen.mk_holding("A2H0", tick, 15000.0, recent)], gen.blocks())
    accts = [a1, a2, taxable(rng, "A3", 2, 2, RU.money(rng, 20000, 200000), "mixed")]
    pi = {"weights": {tick: rng.choice([0.0, 0.1, 0.5]) + 0.2, RU.ticker(rng): 0.3, RU.ticker(rng): 0.3}}
    return request(seed, "wash", tp, accts, pi)


def f_options(seed, rng):
    """option combinations and batches: pis of 1-5 proposals, bands, record, detail summary, verify off, tiny max_seconds, case_fold off with lower-case tickers, config overrides"""
    tp = profile(rng, rng.choice(FS), rng.choice(G.state_codes()), rng.choice([45, 66]), RU.money(rng, 30000, 300000))
    accts = [taxable(rng, "A1", rng.randint(2, 4), rng.randint(1, 3), RU.money(rng, 40000, 500000), "mixed")]
    req = request(seed, "options", tp, accts, pi_from(rng, accts, "swap"))
    pis = [pi_from(rng, accts, rng.choice(["swap", "same", "one"])) for _ in range(rng.randint(1, 5))]
    del req["pi"]
    req["pis"] = pis
    o = {}
    for k in ("bands", "record"):
        if rng.random() < 0.5:
            o[k] = True
    if rng.random() < 0.3:
        o["detail"] = "summary"
    if rng.random() < 0.2:
        o["verify"] = False
    if rng.random() < 0.15:
        o["max_seconds"] = rng.choice([0.001, 0.5, 120.0])
    if rng.random() < 0.2:
        o["config"] = {rng.choice(["time_limit", "time_budget"]): rng.choice([0.5, 2.0, 30.0]), "min_trade": rng.choice([1.0, 100.0, 5000.0])}
    if rng.random() < 0.2:
        o["case_fold"] = False
        for pi in pis:
            pi["weights"] = {t.lower(): v for t, v in pi["weights"].items()}
    req["options"] = o
    req["_options_case"] = True
    return req


def f_duplicates(seed, rng):
    """the same product in several accounts and holdings, mixed-case tickers, a held product the proposal drops entirely, a proposal naming only held products"""
    tp = profile(rng, rng.choice(FS), rng.choice(G.state_codes()), 55, RU.money(rng, 30000, 250000))
    tick = RU.ticker(rng)
    accts = []
    for i in range(rng.randint(2, 4)):
        aid = "A%d" % (i + 1)
        lots = [gen.mk_lot("%sH0L%d" % (aid, k), RU.money(rng, 2000, 90000), None, None, "unknown", "other") if rng.random() < 0.2 else _lot(rng, "%sH0L%d" % (aid, k), RU.money(rng, 2000, 90000), "mixed") for k in range(rng.randint(1, 3))]
        hs = [gen.mk_holding(aid + "H0", tick, round(sum(l["market_value"] for l in lots), 2), lots)]
        accts.append(gen.mk_account(aid, "taxable_brokerage", "taxable", hs, gen.blocks(), other_firm=rng.random() < 0.3))
    held = sorted({h["product_ref"]["ticker"] for a in accts for h in a["holdings"]})
    pi = {"weights": {t: 1.0 for t in held}} if rng.random() < 0.5 else {"weights": {RU.ticker(rng): 1.0}}
    return request(seed, "duplicates", tp, accts, pi)


def f_tp_edges(seed, rng):
    """boundary household values: ages 18 and 100+, zero and negative income, huge income, qss and hoh without dependents, spouse missing or present, social security claim ages: priced or refused with the documented code, never an error"""
    fs = rng.choice(FS)
    tp = profile(rng, fs, rng.choice(G.state_codes()), rng.choice([18, 19, 24, 59, 62, 64, 65, 70, 72, 100, 101, 110]), rng.choice([0.0, -5000.0, 1.0, 1e6, 5e8, 1e11]), dependents=rng.choice([0, 0, 1, 8]))
    if rng.random() < 0.4:
        tp["social_security"] = {"annual_benefit": rng.choice([0.0, 1.0, 40000.0, 1e7]), "claim_age": rng.choice([55, 62, 70, 75])}
    if rng.random() < 0.3:
        tp.pop("spouse", None)
    if rng.random() < 0.3:
        tp["other_income"] = [{"type": rng.choice(["pension", "interest", "rental", "qualified_dividends"]), "annual_amount": rng.choice([-1000.0, 0.0, 1e9])}]
    accts = [taxable(rng, "A1", 2, 2, RU.money(rng, 20000, 400000), "mixed")]
    req = request(seed, "tp_edges", tp, accts, pi_from(rng, accts, "swap"))
    req["_allow_refusals"] = True
    return req


def f_annuity_variants(seed, rng):
    """annuities of every shape the generator can draw: qualified or not, annuitised or not, free-withdrawal share none / 0 / 10% / 100%, premium above or below the value; the annuity option keep / surrender_all / per holding"""
    tp = profile(rng, rng.choice(FS), rng.choice(G.state_codes()), rng.choice([55, 62, 66, 75]), RU.money(rng, 20000, 250000))
    accts = [taxable(rng, "A1", 2, 2, RU.money(rng, 30000, 300000), "mixed")]
    holds = []
    for k in range(rng.randint(1, 2)):
        aid = "AN%d" % (k + 1)
        v = RU.money(rng, 20000, 600000)
        accts.append(gen.hand_annuity_account(aid, v, RU.ago(rng.randint(30, 5000)), qualified=rng.random() < 0.4, annuitised=rng.random() < 0.15, inv=round(v * rng.choice([0.3, 0.8, 1.0, 1.4]), 2),
                                              free=rng.choice([None, 0.0, 0.1, 1.0]), state_end_years=rng.choice([1, 7, 12])))
        holds.append(aid + "H0")
    ann = rng.choice(["keep", "surrender_all", {h: rng.random() < 0.5 for h in holds}])
    req = request(seed, "annuity_variants", tp, accts, pi_from(rng, accts, "swap"), annuity=ann)
    req["_allow_refusals"] = True
    return req


def f_moves_invalid(seed, rng):
    """moves that are not legal: fractions 0, negative, above 1, NaN, text; an account that is not an IRA or a plan; the same account twice; unknown types; a missing field. A clean refusal is right; being priced is a bug for the ones that must be refused"""
    tp = profile(rng, rng.choice(FS), rng.choice(G.state_codes()), rng.choice([45, 62, 66]), RU.money(rng, 20000, 250000))
    accts = [taxable(rng, "A1", 2, 2, RU.money(rng, 30000, 300000), "mixed"), RU.ira_account(rng, "A2"), RU.plan_account(rng, "A3")]
    kind = rng.choice(["frac_neg", "frac_big", "frac_nan", "frac_text", "frac_zero", "not_ira", "twice", "unknown_type", "no_account", "rollover_ira", "convert_plan", "no_fraction"])
    m = {"frac_neg": [{"type": "roth_conversion", "account_id": "A2", "fraction": -0.5}], "frac_big": [{"type": "roth_conversion", "account_id": "A2", "fraction": 1.5}],
         "frac_nan": [{"type": "roth_conversion", "account_id": "A2", "fraction": float("nan")}], "frac_text": [{"type": "roth_conversion", "account_id": "A2", "fraction": "half"}],
         "frac_zero": [{"type": "roth_conversion", "account_id": "A2", "fraction": 0.0}], "not_ira": [{"type": "roth_conversion", "account_id": "A1", "fraction": 0.5}],
         "twice": [{"type": "roth_conversion", "account_id": "A2", "fraction": 0.3}, {"type": "roth_conversion", "account_id": "A2", "fraction": 0.3}],
         "unknown_type": [{"type": "teleport", "account_id": "A2"}], "no_account": [{"type": "rollover"}], "rollover_ira": [{"type": "rollover", "account_id": "A2"}],
         "convert_plan": [{"type": "roth_conversion", "account_id": "A3", "fraction": 0.5}], "no_fraction": [{"type": "roth_conversion", "account_id": "A2"}]}[kind]
    req = request(seed, "moves_invalid:" + kind, tp, accts, pi_from(rng, accts, "swap"), m)
    req["_allow_refusals"] = True
    if kind in ("frac_neg", "frac_big", "frac_nan", "frac_text", "not_ira", "unknown_type", "no_account", "rollover_ira", "convert_plan"):
        req["_must_refuse"] = True
    return req


def f_rmd_precise(seed, rng):
    """required distributions at the exact ages, with and without the prior year-end balance, with the RMD already taken, over-taken, or other distributions already taken this year"""
    age = rng.choice([72, 73, 74, 75, 76, 80])
    fs = rng.choice(["single", "married_joint"])
    tp = profile(rng, fs, rng.choice(G.state_codes()), age, 0.0, spouse_age=rng.choice([age - 20, age, age + 5]), ss=rng.choice([None, 24000.0]))
    ira = RU.ira_account(rng, "A2")
    rb = ira["account_facts"]["retirement"]
    rb["prior_year_end_balance"] = rng.choice([None, round(ira["value"] * rng.uniform(0.8, 1.3), 2)])
    rb["rmd_taken_this_year"] = rng.choice([None, 0.0, round(ira["value"] * 0.02, 2), round(ira["value"] * 0.5, 2)])
    rb["distributions_taken_this_year"] = rng.choice([0.0, 5000.0, round(ira["value"] * 0.9, 2)])
    accts = [taxable(rng, "A1", 2, 2, RU.money(rng, 30000, 300000), "mixed"), ira]
    if rng.random() < 0.4:
        accts.append(RU.plan_account(rng, "A3"))
    moves = [{"type": "roth_conversion", "account_id": "A2", "fraction": rng.choice([0.1, 0.5, 1.0])}] if rng.random() < 0.5 else None
    req = request(seed, "rmd_precise", tp, accts, pi_from(rng, accts, "swap"), moves)
    req["_allow_refusals"] = True
    return req


def f_odd_values(seed, rng):
    """lots at cent size and below, zero basis, basis a hundred times the value, units given, acquisition dates today, tomorrow, in 1950, a lot of one cent next to a lot of millions"""
    tp = profile(rng, rng.choice(FS), rng.choice(G.state_codes()), 50, RU.money(rng, 20000, 200000))
    hs = []
    for i, t in enumerate(rng.sample(RU.universe()["all"], rng.randint(1, 3))):
        hid = "A1H%d" % i
        lots = []
        for k in range(rng.randint(1, 4)):
            mv = rng.choice([0.01, 0.5, 100.0, 5000.0, 2.0e6])
            basis = rng.choice([0.0, mv * 100, mv, mv * 0.5, None])
            acq = rng.choice([RU.ago(0), "2026-11-08", "1950-01-02", RU.ago(400), None])
            lots.append(gen.mk_lot("%sL%d" % (hid, k), mv, basis, acq, "unknown" if basis is None else "known", "other" if basis is None else "purchase"))
        hs.append(gen.mk_holding(hid, t, round(sum(l["market_value"] for l in lots), 2), lots))
    accts = [gen.mk_account("A1", "taxable_brokerage", "taxable", hs, gen.blocks())]
    req = request(seed, "odd_values", tp, accts, pi_from(rng, accts, "swap"))
    req["_allow_refusals"] = True
    return req


def f_wide(seed, rng):
    """10 to 24 accounts of mixed kinds with up to 6 holdings each and a proposal of 20 to 40 products, with moves: latency and memory at the top of the size range"""
    tp = profile(rng, rng.choice(FS), rng.choice(G.state_codes()), rng.choice([50, 66]), RU.money(rng, 30000, 400000))
    accts = []
    makers = [lambda a: taxable(rng, a, rng.randint(1, 6), rng.randint(1, 3), RU.money(rng, 20000, 300000), "mixed", other_firm=rng.random() < 0.2), lambda a: RU.ira_account(rng, a),
              lambda a: RU.roth_account(rng, a), lambda a: RU.plan_account(rng, a), lambda a: RU.bank_account(rng, a)]
    for i in range(rng.randint(10, 24)):
        accts.append(rng.choice(makers)("A%d" % (i + 1)))
    pi = {"weights": {t: rng.random() + 0.05 for t in rng.sample(RU.universe()["all"], rng.randint(20, 40))}}
    iras = [a["account_id"] for a in accts if a["account_type"] in ("traditional_ira", "rollover_ira")]
    plans = [a["account_id"] for a in accts if a["account_type"].startswith("plan_")]
    moves = ([{"type": "roth_conversion", "account_id": iras[0], "fraction": 0.3}] if iras and rng.random() < 0.4 else []) + ([{"type": "rollover", "account_id": plans[0]}] if plans and rng.random() < 0.4 else [])
    return request(seed, "wide", tp, accts, pi, moves or None)


def f_batch(seed, rng):
    """one client, 3 to 8 proposals in one request: every answer must equal the single-proposal answer (the prepared client is reused across them)"""
    tp = profile(rng, rng.choice(FS), rng.choice(G.state_codes()), rng.choice([45, 66]), RU.money(rng, 30000, 300000))
    accts = [taxable(rng, "A1", rng.randint(2, 4), rng.randint(1, 3), RU.money(rng, 40000, 500000), "mixed")]
    if rng.random() < 0.5:
        accts.append(RU.ira_account(rng, "A2"))
    req = request(seed, "batch", tp, accts, None)
    del req["pi"]
    req["pis"] = [pi_from(rng, accts, rng.choice(["swap", "same", "one", "wide"])) for _ in range(rng.randint(3, 8))]
    req["_batch_check"] = True
    req["_options_case"] = True
    return req


def f_cash(seed, rng):
    """clients holding cash only (bank deposits, money-market funds), non-transferable accounts and nothing movable: the proposal asks for risk assets"""
    tp = profile(rng, rng.choice(FS), rng.choice(G.state_codes()), rng.choice([30, 70]), RU.money(rng, 5000, 100000) if rng.random() < 0.5 else 0.0)
    accts = [RU.bank_account(rng, "A1")]
    if rng.random() < 0.6:
        accts.append(gen.mk_account("A2", "taxable_brokerage", "taxable", [gen.mk_holding("A2H0", "SPAXX", 50000.0, [gen.mk_lot("A2H0L0", 50000.0, 50000.0, RU.ago(100))])], gen.blocks()))
    req = request(seed, "cash", tp, accts, pi_from(rng, accts, rng.choice(["swap", "one", "cash_only"])))
    req["_allow_refusals"] = True
    return req


def f_pi_record(seed, rng):
    """the proposal as a PORTFOLIO RECORD (CI schema), the way the optimiser's own PI files come: the taxable and IRA accounts re-invested in other products, an employer plan with swapped funds
    (a fund swap inside a kept plan, D134), a bank account whose cash is deployed (the PI then does not match the CI base: `pi_not_faithful`), a new account the PI opens"""
    tp = profile(rng, rng.choice(FS), rng.choice(G.state_codes()), rng.choice([45, 62]), RU.money(rng, 20000, 250000))
    accts = [taxable(rng, "A1", 2, 2, RU.money(rng, 30000, 300000), "mixed")]
    for maker, aid in rng.sample([(RU.ira_account, "A2"), (RU.plan_account, "A3"), (RU.bank_account, "A4"), (RU.roth_account, "A5")], rng.randint(0, 3)):
        accts.append(maker(rng, aid))
    req = request(seed, "pi_record", tp, accts, None)
    pi = copy.deepcopy(req["ci"])
    pi["ci_id"] = "PI-EDGE-%d" % seed
    for a in pi["accounts"]:
        if a["account_type"] in ("taxable_brokerage", "traditional_ira", "rollover_ira", "roth_ira") or a["account_type"].startswith("plan_") or (a["account_type"] == "bank_deposit" and rng.random() < 0.5):
            total = a["value"]
            names = rng.sample(RU.universe()["all"], rng.randint(1, 4))
            sh = [rng.random() + 0.1 for _ in names]
            s = sum(sh)
            hs = []
            for i, (t, x) in enumerate(zip(names, sh)):
                v = round(total * x / s, 2)
                hid = "%sP%d" % (a["account_id"], i)
                hs.append(gen.mk_holding(hid, t, v, [gen.mk_lot(hid + "L0", v, v, RU.ago(30))]))
            a["holdings"] = hs
            a["value"] = round(sum(h["market_value"] for h in hs), 2)
    if rng.random() < 0.3:
        v = RU.money(rng, 1000, 50000)
        pi["accounts"].append(gen.mk_account("A9", "taxable_brokerage", "taxable", [gen.mk_holding("A9H0", RU.ticker(rng), v, [gen.mk_lot("A9H0L0", v, v, RU.ago(10))])], gen.blocks()))
    req["pi"] = pi
    req["_allow_refusals"] = True
    return req


def f_nontradable(seed, rng):
    """holdings the engine cannot trade: crypto, gold, CDs, Treasuries held individually, tickers without a price series, unknown tickers, a holding without a ticker; the proposal names some of them"""
    tp = profile(rng, rng.choice(FS), rng.choice(G.state_codes()), 50, RU.money(rng, 20000, 200000))
    by = RU.universe()["by_kind"]
    odd = [t for k in ("crypto_spot", "price_series_not_tradable") for t in by.get(k, [])]
    hs = []
    for i in range(rng.randint(1, 4)):
        hid = "A1H%d" % i
        v = RU.money(rng, 2000, 90000)
        t = rng.choice(odd + [None, "ZZZZ", "zz9"]) if odd else rng.choice([None, "ZZZZ"])
        pt = "crypto_spot" if t in odd else ("stock" if t in ("ZZZZ", "zz9") else rng.choice(["cd", "individual_treasury", "gold_spot", "crypto_spot"]) if t is None else rng.choice(["stock", "etf"]))          # consistent with the ticker: a CD with an equity ticker is a contradictory record that the independent check rightly refuses to certify (round 4 pilot)
        h = gen.mk_holding(hid, t or RU.ticker(rng), v, [gen.mk_lot(hid + "L0", v, v * 0.8, RU.ago(500))], ptype=pt)
        if t is None:
            h["product_ref"] = {"ticker": None, "cusip": None, "catalog_id": None}
        else:
            h["product_ref"]["ticker"] = t
        hs.append(h)
    accts = [gen.mk_account("A1", "taxable_brokerage", "taxable", hs, gen.blocks()), taxable(rng, "A2", 2, 2, RU.money(rng, 20000, 200000), "mixed")]
    pi = pi_from(rng, accts, "swap")
    if odd and rng.random() < 0.5:
        pi["weights"][rng.choice(odd)] = 0.2
    req = request(seed, "nontradable", tp, accts, pi)
    req["_allow_refusals"] = True
    return req


def f_scopes(seed, rng):
    """held-away and restricted accounts, spouse / joint / trust owners, trust and community-property registrations, accounts at another firm, accounts that cannot move in kind"""
    tp = profile(rng, rng.choice(FS), rng.choice(G.state_codes()), rng.choice([50, 66]), RU.money(rng, 30000, 300000))
    accts = [taxable(rng, "A1", 2, 2, RU.money(rng, 30000, 300000), "mixed")]
    for i in range(rng.randint(1, 3)):
        a = taxable(rng, "A%d" % (i + 2), rng.randint(1, 3), rng.randint(1, 2), RU.money(rng, 20000, 400000), "mixed", other_firm=rng.random() < 0.5)
        a["scope"] = rng.choice(["in_scope", "held_away"])                                   # `restricted` is only legal for 529, ABLE, UTMA, inherited IRAs and equity compensation (round 4 pilot: 6 of 18 refused for it)
        a["owner"] = rng.choice(["primary", "spouse", "joint", "trust"])
        a["registration"] = rng.choice(["individual", "joint", "community_property", "trust"])
        a["transferable_in_kind"] = rng.random() < 0.6
        accts.append(a)
    req = request(seed, "scopes", tp, accts, pi_from(rng, accts, "swap"))
    req["_allow_refusals"] = True
    return req


def f_fees(seed, rng):
    """advisory fee rates from 0 to 5%, a fixed plan fee, an account fee larger than the account, many tiny accounts each paying its fixed fee"""
    tp = profile(rng, rng.choice(FS), rng.choice(G.state_codes()), 50, RU.money(rng, 20000, 200000))
    accts = []
    for i in range(rng.randint(1, 6)):
        if i == 1:                                                                           # a plan fee only belongs to an employer-plan account (the CI rule; round 4 pilot: 28 of 29 refused for it)
            a = RU.plan_account(rng, "A2")
            a["plan_fee"] = {"annual_amount": rng.choice([None, 0.0, 25.0, 5000.0]), "rate": rng.choice([None, 0.001])}
        else:
            a = taxable(rng, "A%d" % (i + 1), rng.randint(1, 3), rng.randint(1, 2), rng.choice([50.0, 500.0, 5000.0, 80000.0, 400000.0]), "mixed", other_firm=rng.random() < 0.2)
        a["advisory_fee"] = {"rate": rng.choice([None, 0.0, 0.0025, 0.01, 0.05]), "paid_from_account_id": rng.choice([None, "A1"])}
        accts.append(a)
    req = request(seed, "fees", tp, accts, pi_from(rng, accts, "swap"))
    req["_allow_refusals"] = True
    return req


def f_dates(seed, rng):
    """valuation dates other than the data's 7 Nov 2026: year start, year end, next year (the 2027 tax year has no parameters), a year before, a 29 February that does not exist; lots acquired on the valuation date and the day after"""
    tp = profile(rng, rng.choice(FS), rng.choice(G.state_codes()), rng.choice([66, 74]), RU.money(rng, 20000, 200000))
    accts = [taxable(rng, "A1", 2, 2, RU.money(rng, 30000, 300000), "mixed"), RU.ira_account(rng, "A2")]
    req = request(seed, "dates", tp, accts, pi_from(rng, accts, "swap"), [{"type": "roth_conversion", "account_id": "A2", "fraction": 0.3}] if rng.random() < 0.4 else None)
    vd = rng.choice(["2026-01-02", "2026-12-31", "2027-03-01", "2025-06-15", "2024-12-31", "2026-02-29", "2026-11-07"])
    req["ci"]["valuation_date"] = vd
    if rng.random() < 0.85:                                                              # lots acquired after the valuation date are illegal (round 4 pilot): move them to just before it, or ON it
        import datetime as _dt
        try:
            vday = _dt.date.fromisoformat(vd)
            for a in req["ci"]["accounts"]:
                for h in a["holdings"]:
                    for lot in h["lots"]:
                        if lot.get("acquisition_date") and lot["acquisition_date"] > vd:
                            lot["acquisition_date"] = (vday - _dt.timedelta(days=rng.choice([0, 1, 30]))).isoformat()
        except ValueError:
            pass                                                                         # 2026-02-29 does not exist: the refusal is the test
    req["_allow_refusals"] = True
    return req


FAMILIES4 = [("pi_record", f_pi_record), ("nontradable", f_nontradable), ("scopes", f_scopes), ("fees", f_fees), ("dates", f_dates)]


# ---------------------------------------------------------------------------------------------------------------- round 5: the inputs added on 17 Nov (D146 to D151), as RANDOM dimensions
_LOCAL_IDS = None


def _local_ids():
    global _LOCAL_IDS
    if _LOCAL_IDS is None:
        import csv
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "reference", "local_tax_2026.csv")
        _LOCAL_IDS = sorted({r["locality"] for r in csv.DictReader(open(p, encoding="utf-8"))})
    return _LOCAL_IDS


def overlay_new_facts(rng, tp):
    """mutates a tax_profile with the optional facts of D146 to D151, each drawn at random (absent, true, false, a valid locality, a locality of another state, a nonsense name): the stress must reach them from EVERY family, not from one"""
    fs = tp.get("filing_status")
    if fs == "married_separate" and rng.random() < 0.6:
        tp["mfs_lived_with_spouse"] = rng.random() < 0.5
    if tp.get("spouse") and rng.random() < 0.35:
        tp["spouse_is_sole_beneficiary"] = rng.random() < 0.6
    r = rng.random()
    if r < 0.25:                                                              # a valid locality, and half the time the household's state is made to match
        loc = rng.choice(_local_ids())
        tp["locality"] = loc
        if rng.random() < 0.5:
            tp["state"] = loc.split(":")[0]
    elif r < 0.33:
        tp["locality"] = rng.choice(["US-NY-NYC", "us-in-adams", "IN:adams", "Adams", "NY:Yonkers", "MD:Anne Arundel", "OH:Columbus", "PA:Philadelphia", "MI:Detroit", "OR:Multnomah", "ZZ:Nowhere", "x"])
    return tp


def f_new_facts(seed, rng):
    """a household built around the new facts: married separate with Social Security (lived together / apart / not said), a spouse more than 10 years younger with an IRA, a locality; ages around 63 and 73"""
    fs = rng.choice(["married_separate", "married_joint", "single", "married_separate"])
    age = rng.choice([57, 62, 63, 64, 66, 72, 73, 74, 80])
    ss = rng.choice([None, 14000.0, 28000.0, 46000.0]) if age >= 62 else None
    tp = profile(rng, fs, rng.choice(["IN", "MD", "NY", "OH", "PA", "TX", "CA"]), age, rng.choice([0.0, 20000.0, 90000.0]), spouse_age=max(18, age - rng.choice([2, 9, 11, 14, 20])), ss=ss)
    overlay_new_facts(rng, tp)
    accts = [taxable(rng, "A1", rng.randint(1, 3), rng.randint(1, 3), RU.money(rng, 20000, 600000), rng.choice(["gain", "mixed", "loss"])), RU.ira_account(rng, "A2")]
    moves = [{"type": "roth_conversion", "account_id": "A2", "fraction": rng.choice([0.1, 0.5, 1.0])}] if rng.random() < 0.4 else None
    return request(seed, "new_facts", tp, accts, pi_from(rng, accts, rng.choice(["swap", "same"])), moves)


def f_inherited(seed, rng):
    """an inherited IRA or Roth IRA beside a taxable account: owner died 2014 to 2027, any beneficiary relationship, required-beginning-date fact true / false / unknown, the block present or absent"""
    t = rng.choice(["inherited_ira", "inherited_ira", "inherited_roth_ira"])
    age = rng.choice([30, 45, 58, 66, 75])
    tp = profile(rng, rng.choice(["single", "married_joint"]), rng.choice(G.state_codes()), age, rng.choice([0.0, 60000.0, 200000.0]))
    overlay_new_facts(rng, tp)
    base = RU.roth_account(rng, "A2") if t == "inherited_roth_ira" else RU.ira_account(rng, "A2")
    base["account_type"] = t
    base["tax_bucket"] = "tax_free" if t == "inherited_roth_ira" else "tax_deferred"
    if rng.random() < 0.85:
        blk = {"owner_death_date": rng.choice([None, "%d-%02d-%02d" % (rng.randint(2014, 2027), rng.randint(1, 12), rng.randint(1, 28))]), "beneficiary_relationship": rng.choice(["spouse", "child", "other_individual", "estate", "charity", "trust", "none_designated", None]),
               "owner_reached_required_beginning_date": rng.choice([True, False, None])}
        base.setdefault("account_facts", {})["inherited_ira"] = blk
    accts = [taxable(rng, "A1", 2, 2, RU.money(rng, 30000, 300000), "mixed"), base]
    req = request(seed, "inherited_ira", tp, accts, pi_from(rng, accts, "swap"))
    req["_allow_refusals"] = True
    return req


FAMILIES5 = [("new_facts", f_new_facts), ("inherited_ira", f_inherited)]

FAMILIES3 = [("annuity_variants", f_annuity_variants), ("moves_invalid", f_moves_invalid), ("rmd_precise", f_rmd_precise), ("odd_values", f_odd_values), ("wide", f_wide), ("batch", f_batch), ("cash", f_cash)]

FAMILIES2 = [("persona", f_persona), ("ladder", f_ladder), ("account_types", f_account_types), ("wash", f_wash), ("options", f_options), ("duplicates", f_duplicates), ("tp_edges", f_tp_edges)]


# ---------------------------------------------------------------------------------------------------------------- invalid twins
def damage(rng, req):
    """one damaging change; the gateway must answer with a documented error code, never raise, and answer strict JSON"""
    r = copy.deepcopy(req)
    if "tax_profile" not in r and "persona" in r:                         # a persona request: the state and status damage goes into the persona's household
        r["tax_profile"] = {"state": "TX", "filing_status": "single", "age": 50, "earned_income": 0.0}
        r.pop("persona")
    if "pi" not in r and r.get("pis"):
        r["pi"] = r.pop("pis")[0]
    kind = rng.choice(["no_ci", "no_pi", "bad_weight_nan", "negative_weight", "unknown_ticker", "bool_weight", "bad_state", "bad_status", "negative_lot", "string_lot", "empty_accounts",
                       "duplicate_lot_id", "huge_weight", "bad_move", "unknown_option", "wrong_type_ci", "none_request_fields", "empty_weights"])
    if kind == "no_ci":
        del r["ci"]
    elif kind == "no_pi":
        del r["pi"]
    elif kind == "bad_weight_nan":
        r["pi"] = {"weights": {RU.ticker(rng): float("nan")}}
    elif kind == "negative_weight":
        t1 = RU.ticker(rng)
        t2 = next(t for t in (RU.ticker(rng) for _ in range(50)) if t != t1)            # two DIFFERENT products: with one key the dict would be a plain positive weight (a harness false alarm in the round-2 pilot)
        r["pi"] = {"weights": {t1: -0.5, t2: 1.5}}
    elif kind == "unknown_ticker":
        r["pi"] = {"weights": {"NOT_A_TICKER_%d" % rng.randint(0, 99): 1.0}}
    elif kind == "bool_weight":
        r["pi"] = {"weights": {RU.ticker(rng): True}}
    elif kind == "bad_state":
        r["tax_profile"]["state"] = rng.choice(["XX", "", None, 7])
    elif kind == "bad_status":
        r["tax_profile"]["filing_status"] = rng.choice(["married", "", None, 3])
    elif kind == "negative_lot":
        r["ci"]["accounts"][0]["holdings"][0]["lots"][0]["market_value"] = -100.0
    elif kind == "string_lot":
        r["ci"]["accounts"][0]["holdings"][0]["lots"][0]["market_value"] = "a lot"
    elif kind == "empty_accounts":
        r["ci"]["accounts"] = []
    elif kind == "duplicate_lot_id":
        h = r["ci"]["accounts"][0]["holdings"][0]
        h["lots"] = h["lots"] + [copy.deepcopy(h["lots"][0])]
    elif kind == "huge_weight":
        r["pi"] = {"weights": {RU.ticker(rng): 1e300}}
    elif kind == "bad_move":
        r["moves"] = [{"type": rng.choice(["nonsense", "roth_conversion", "rollover"]), "account_id": "NOPE"}]
    elif kind == "unknown_option":
        r["options"] = {"surprise": True}
    elif kind == "wrong_type_ci":
        r["ci"] = rng.choice([[], "ci", 5, None])
    elif kind == "none_request_fields":
        r = {k: None for k in r}
    elif kind == "empty_weights":
        r["pi"] = {"weights": {}}
    return r, kind


def make(seed, rnd=1):
    """round 1: the 13 original families; round 2 and later: those plus the round-2 families (persona path, size ladder, account types, wash-sale windows, option combinations, duplicates, boundary households)"""
    rng = random.Random(seed * 1000003 + 17)
    fams = FAMILIES + (FAMILIES2 if rnd >= 2 else []) + (FAMILIES3 if rnd >= 3 else []) + (FAMILIES4 if rnd >= 4 else []) + (FAMILIES5 if rnd >= 5 else [])
    name, fn = fams[seed % len(fams)]
    req = fn(seed, rng)
    if req is None:                                                     # the persona generator found no valid CI for this seed: fall back to the grid
        req = f_grid(seed, rng)
    if rnd >= 5 and isinstance(req.get("tax_profile"), dict) and not req["tax_profile"].get("locality") and "mfs_lived_with_spouse" not in req["tax_profile"]:
        overlay_new_facts(random.Random(seed * 7919 + 101), req["tax_profile"])          # its own random stream: the draws of the families above stay as they were, so earlier seeds are comparable
    fam = req["request_id"].split("-")[1]
    flags = {k: req.pop(k) for k in [k for k in list(req) if k.startswith("_")]}
    if "tax_profile" in req:
        tp = req["tax_profile"]
    else:                                                               # a persona request: the household sits in the record
        hh = (req.get("persona") or {}).get("household") or {}
        tp = {"state": hh.get("state"), "filing_status": hh.get("filing_status"), "age": hh.get("age")}
    pis = req.get("pis") or ([req["pi"]] if req.get("pi") else [])
    return {"seed": seed, "family": fam, "request": req, "flags": flags,
            "about": {"family": fam, "state": tp.get("state"), "filing_status": tp.get("filing_status"), "age": tp.get("age"), "accounts": [a["account_type"] for a in req["ci"]["accounts"]],
                      "n_products": len((pis[0] if pis else {}).get("weights") or {}), "n_pis": len(pis), "moves": [m["type"] for m in req.get("moves") or []], "annuity": req.get("annuity"),
                      "ladder_exponent": flags.get("_ladder_exponent")}}
