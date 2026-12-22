"""THE SCENARIO CATALOGUE: every generalised kind of case the engine has to get right, hand-built and deterministic, each with the outcome stated IN ADVANCE (the `expect` list).

Not random: every case has an id, a family, a plain-English title, what it tests, why it could go wrong and what must be true of the answer. `tools/run_catalogue.py` prices them all, runs the calculation verification
(src/transition/verify.py), the alternative-plan audit and (in the maximum-accuracy pass) the deep layer, and writes `results/dashboard/catalogue.json` for the dashboard's Testing tab.
`tests/test_catalogue.py` runs a fast sample of it in the unit suite. Everything is synthetic; clients are the 54 persona records of the final persona package.

A case is a function that returns a `Setup`; `@case(...)` registers it. Families (the page groups by them):
  basics     the smallest and strangest portfolios and proposals
  lots       tax lots: gains, losses, short and long term, unknown basis, the one-year boundary, wash sales, thin 0% brackets, the 3.8% tax
  clients    every one of the 54 personas with a standard portfolio and three proposals (every state, filing status, age and income in the data)
  accounts   every account type and every way an account can be out of reach
  moves      rollover, Roth conversion, annuity exchange, annuity purchase, cash transfer: each alone, in pairs, and refused
  annuities  surrender schedules by contract year, free share, bonus, variable with exit terms none, indexed, annuitised, unknown, young owner
  costs      fund kinds (ETF, mutual fund, stock, money market), outside-firm fee, the advisory-fee clone, tiny trades
  structure  120 seeded random-structure clients that hunt for solver misses (the same product in several accounts, fixed charges)
  stress     many lots, many accounts, many products, extreme concentration, big tax bills, a portfolio that cannot pay its tax
  refusals   records and requests the engine must REFUSE, with a reason
"""
import copy
import datetime as dt
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import gen  # noqa: E402

REGISTRY = []
PERSONAS = {p["persona_id"]: p for p in gen.PERSONAS}
VAL = "2026-11-07"


class Setup:
    def __init__(self, persona, ci, weights, moves=None, annuity=None, cfg=None, branches=None, note=None):
        self.persona, self.ci, self.weights, self.moves, self.annuity, self.cfg, self.note = persona, ci, weights, list(moves or []), annuity, dict(cfg or {}), note
        self.branches = branches                                             # extra annuity branches to price and verify too (e.g. ["surrender_all"])


class Case:
    def __init__(self, cid, family, title, what, why, expect, build, tags=()):
        self.id, self.family, self.title, self.what, self.why, self.expect, self.build, self.tags = cid, family, title, what, why, expect, build, tuple(tags)


def case(family, title, what, why, expect=(), tags=()):
    def deco(fn):
        n = sum(1 for c in REGISTRY if c.family == family) + 1
        REGISTRY.append(Case("%s-%03d" % (family[:3].upper(), n), family, title, what, why, tuple(expect), fn, tags))
        return fn
    return deco


def many(family, items, title, what, why, expect=(), tags=()):
    """register one case per item: title / what contain {} filled from the item's label"""
    def deco(fn):
        for label, arg in items:
            def build(a=arg):
                return fn(a)
            n = sum(1 for c in REGISTRY if c.family == family) + 1
            ex = expect(arg) if callable(expect) else expect                 # an expectation can depend on the item (an exact dollar figure per case)
            REGISTRY.append(Case("%s-%03d" % (family[:3].upper(), n), family, title.format(label), what.format(label), why, tuple(ex), build, tags))
        return fn
    return deco


# ------------------------------------------------------------------------------------------------ builders
def persona(pid="P17", **ov):
    p = copy.deepcopy(PERSONAS[pid])
    p["liquidity"]["cash_available_for_taxes"] = ov.get("cash", 0.0)
    p["liquidity"]["needs"] = []
    h = p["household"]
    if "state" in ov:
        h["state"] = ov["state"]
    if "age" in ov:
        h["primary"]["date_of_birth"] = (dt.date.fromisoformat(VAL) - dt.timedelta(days=int(ov["age"] * 365.25))).isoformat()
    if "income" in ov:
        h["primary"]["earned_income"]["annual_gross"] = float(ov["income"])
    return p


def ago(days):
    return (dt.date.fromisoformat(VAL) - dt.timedelta(days=days)).isoformat()


def lots_from(aid, hid, spec):
    """spec = [(market value, basis as a share of value or None for unknown, days held)]"""
    out = []
    for i, (mv, br, days) in enumerate(spec):
        if br is None:
            out.append(gen.mk_lot("%sL%d" % (hid, i), mv, None, None, "unknown", "other"))
        else:
            out.append(gen.mk_lot("%sL%d" % (hid, i), mv, mv * br, ago(days)))
    return out


def holding(aid, i, ticker, spec):
    hid = "%sH%d" % (aid, i)
    return gen.mk_holding(hid, ticker, round(sum(s[0] for s in spec), 2), lots_from(aid, hid, spec))


def taxable(aid="A1", spec=None, other_firm=False, adv=None, scope="in_scope", transferable=True, owner="primary"):
    hs = [holding(aid, i, t, s) for i, (t, s) in enumerate(spec)]
    return gen.mk_account(aid, "taxable_brokerage", "taxable", hs, gen.blocks(), scope=scope, transferable=transferable, other_firm=other_firm, adv=adv, owner=owner)


def single_lot_holdings(aid, spec):
    hs = []
    for i, (t, v) in enumerate(spec):
        hid = "%sH%d" % (aid, i)
        hs.append(gen.mk_holding(hid, t, v, [gen.mk_lot(hid + "L0", v, None, None, "not_applicable", "other")]))
    return hs


def ira(aid="A2", spec=None, other_firm=False, basis=0.0):
    rb = gen.retirement_block()
    rb["after_tax_basis"] = basis
    return gen.mk_account(aid, "traditional_ira", "tax_deferred", single_lot_holdings(aid, spec), gen.blocks(retirement=rb), other_firm=other_firm)


def roth(aid="A3", spec=None):
    return gen.mk_account(aid, "roth_ira", "tax_free", single_lot_holdings(aid, spec), gen.blocks(roth={"first_contribution_year": 2012, "conversions": [], "distributions_this_year": {"amount": None, "taxable_part": None}}))


def plan(aid="A4", spec=None, separated=True, in_kind=True, roth_plan=False):
    rb = gen.retirement_block()
    rb["separation_date"] = ago(900) if separated else None
    return gen.mk_account(aid, "plan_401k_roth" if roth_plan else "plan_401k_traditional", "tax_free" if roth_plan else "tax_deferred", single_lot_holdings(aid, spec), gen.blocks(retirement=rb), transferable=in_kind, other_firm=True)


def bank(aid="A5", value=50000.0, cd=False):
    h = gen.mk_holding(aid + "H0", "SPAXX", value, [gen.mk_lot(aid + "H0L0", value, value, ago(300))])
    h["product_type"], h["product_ref"]["ticker"] = ("cd" if cd else "bank_deposit"), None
    h["performance_source"] = {"kind": "deposit_rate", "series_ref": "FDIC national rate", "first_date": None, "proxy_label": None, "proxy_reason": None, "distribution_data_tier": None, "data_tier_label": None}
    return gen.mk_account(aid, "bank_deposit", "taxable", [h], gen.blocks(bank={"rate": 0.02, "maturity_date": None, "early_withdrawal_penalty_months": None, "fdic_insured": True}), transferable=False)


def annuity(aid="AN1", value=100000.0, issue_days=900, inv_ratio=0.7, qualified=False, annuitised=False, free=0.10, sched=None, kind="surrender_charge", variable=False, indexed=False, mva=False, bonus=None, recapture=None):
    issue = ago(issue_days)
    a = gen.hand_annuity_account(aid, value, issue, qualified=qualified, annuitised=annuitised, inv=round(value * inv_ratio, 2), free=free)
    h = a["holdings"][0]
    if sched is not None:
        h["exit_terms"]["schedule"] = [{"from_year": i + 1, "rate": r} for i, r in enumerate(sched)]
    h["exit_terms"]["market_value_adjustment"] = mva
    if kind == "none":
        h["exit_terms"] = gen.exit_none()
    fa = a["account_facts"]["annuity"]
    if variable:
        h["product_type"] = "variable_annuity"
        fa["annuity_type"] = "variable"
    if indexed:
        h["product_type"] = "indexed_annuity"
        h["performance_source"] = {"kind": "labelled_proxy", "series_ref": None, "first_date": None, "proxy_label": "client-stated crediting rate", "proxy_reason": "indexed annuity: return not modelled from data (client terms)",
                                   "distribution_data_tier": None, "data_tier_label": None}
        fa.update(annuity_type="fixed_indexed", crediting_rate=0.04, guaranteed_minimum_crediting_rate=0.01)
        fa["indexed_terms"] = {"index_name": "S&P 500", "crediting_term_years": 1, "cap": 0.07, "participation_rate": 1.0, "spread": None, "buffer": None, "floor": 0.0, "return_basis": "client_stated_crediting_rate", "return_modelled_from_data": False}
    if bonus is not None:
        fa["premium_bonus_rate"] = bonus
    if recapture is not None:
        fa["bonus_recapture"] = recapture
    return a


def ci_of(p, accounts):
    return gen.assemble_ci(p, accounts)


def w(**kw):
    return {"weights": dict(kw)}


# ------------------------------------------------------------------------------------------------ expectations
def x_cost(lo=None, hi=None):
    def f(r, v, setup):
        c = r.get("grand_total_cost")
        ok = c is not None and (lo is None or c >= lo - 0.005) and (hi is None or c <= hi + 0.005)
        rng = "between %s and %s" % ("-inf" if lo is None else "$%.2f" % lo, "+inf" if hi is None else "$%.2f" % hi)
        return "total cost is %s (got %s)" % (rng, "none" if c is None else "$%.2f" % c), ok
    return f


def x_zero():
    return x_cost(0.0, 0.0)


def x_no_trades():
    def f(r, v, setup):
        n = len((r.get("plan") or {}).get("sells") or {}) + len([1 for x in ((r.get("plan") or {}).get("buys") or {}).values() if x > 0.005])
        return "nothing is sold or bought (got %d trade(s))" % n, n == 0
    return f


def x_tax(kind):
    def f(r, v, setup):
        t = sum(x["amount_usd"] for x in r.get("ledger", []) if x["category"].startswith("tax_"))
        if kind == "zero":
            return "no tax is due (got $%.2f)" % t, abs(t) <= 0.5
        if kind == "positive":
            return "some tax is due (got $%.2f)" % t, t > 0.5
        return "the transition earns a tax REFUND (got $%.2f)" % t, t < -0.5
    return f


def x_line(cat, expected, tol=0.02):
    """an EXACT dollar expectation, worked by hand from the data tables and the tax law: the ledger total of one category"""
    def f(r, v, setup):
        t = sum(x["amount_usd"] for x in r.get("ledger", []) + (r.get("moves") or {}).get("ledger", []) if x["category"] == cat)
        return "%s is $%.2f, worked by hand (got $%.2f)" % (cat.replace("_", " "), expected, t), abs(t - expected) <= tol
    f.strength = "exact"
    return f


def x_gain_tax(rate, basis_ratio, cat="tax_federal_capital_gain", tol=0.05):
    """tax = rate x the gain on the dollars the plan sold from the single lot (long-term, inside one rate bracket)"""
    def f(r, v, setup):
        sold = sum((r.get("plan") or {}).get("sells", {}).values())
        want = rate * sold * (1.0 - basis_ratio)
        t = sum(x["amount_usd"] for x in r.get("ledger", []) if x["category"] == cat)
        return "%s = %.0f%% of the gain on the $%.2f sold = $%.2f (got $%.2f)" % (cat.replace("_", " "), 100 * rate, sold, want, t), abs(t - want) <= max(tol, 1e-6 * want)
    f.strength = "exact"
    return f


def x_state_rate(lo, hi):
    def f(r, v, setup):
        sold = sum((r.get("plan") or {}).get("sells", {}).values())
        t = sum(x["amount_usd"] for x in r.get("ledger", []) if x["category"] == "tax_state")
        gain = sold * 0.5
        return "state tax is between %.1f%% and %.1f%% of the $%.0f gain (got $%.2f = %.1f%%)" % (100 * lo, 100 * hi, gain, t, 100 * t / gain if gain else 0), lo * gain <= t <= hi * gain
    return f


def x_no_wash(loss_lot_prefix, product):
    """the wash-sale rule: if the loss lot is sold, the product is bought NOWHERE (selling it with no purchase is legal and is a harvest)"""
    def f(r, v, setup):
        sold = any(k.startswith(loss_lot_prefix) for k in (r.get("plan") or {}).get("sells", {}))
        bought = [k for k, usd in (r.get("plan") or {}).get("buys", {}).items() if k.endswith("/" + product) and usd > 0.005]
        return "if the loss lot %s is sold, %s is not bought anywhere (sold: %s, bought in: %s)" % (loss_lot_prefix, product, sold, bought or "nowhere"), (not sold) or (not bought)
    return f


def x_state_tax_zero():
    def f(r, v, setup):
        t = sum(x["amount_usd"] for x in r.get("ledger", []) if x["category"] == "tax_state")
        return "no state income tax (got $%.2f)" % t, abs(t) <= 0.01
    return f


def x_flag(text):
    def f(r, v, setup):
        ok = any(text in fl for fl in (r.get("flags") or []))
        return "the answer carries a flag mentioning '%s'" % text, ok
    return f


def x_category(cat, positive=True):
    def f(r, v, setup):
        t = sum(x["amount_usd"] for x in r.get("ledger", []) + (r.get("moves") or {}).get("ledger", []) if x["category"] == cat)
        return ("a '%s' cost is charged (got $%.2f)" if positive else "no '%s' cost is charged (got $%.2f)") % (cat, t), (t > 0.005 if positive else abs(t) <= 0.005)
    return f


def x_sells_nothing_of(prefix):
    def f(r, v, setup):
        bad = [k for k in (r.get("plan") or {}).get("sells", {}) if k.startswith(prefix)]
        return "nothing is sold from '%s' (got %d lot(s))" % (prefix, len(bad)), not bad
    return f


def x_refused(text):
    def f(r, v, setup):
        why = str(r.get("infeasible_reason") or "") + " | " + "; ".join(r.get("move_errors") or [])
        return "the request is REFUSED with a reason that mentions '%s'" % text, r.get("status") in ("infeasible", "not_priced") and text.lower() in why.lower()
    return f


def x_status(st):
    def f(r, v, setup):
        return "the status is '%s' (got '%s')" % (st, r.get("status")), r.get("status") == st
    return f


def x_kept_annuity(value):
    def f(r, v, setup):
        k = r.get("kept_annuity_value")
        return "annuities worth $%.0f stay in their contracts (got $%.2f)" % (value, k or 0.0), k is not None and abs(k - value) <= 0.5
    return f


# ================================================================================================ BASICS
@case("basics", "The proposal is the current portfolio", "A taxable account holding two funds; the proposed weights equal the current weights.",
      "Any cost here is a bug: the engine must find that doing nothing meets the proposal.", [x_zero(), x_no_trades()])
def _():
    p = persona("P17", state="TX", cash=0)
    acct = taxable("A1", [("VTI", [(60000.0, 0.5, 900)]), ("AGG", [(40000.0, 0.95, 900)])])
    return Setup(p, ci_of(p, [acct]), w(VTI=0.6, AGG=0.4))


@case("basics", "One product, 100% weight, already held", "The whole portfolio is one ETF and the proposal is that ETF alone.", "Normalising a single weight must not create trades.", [x_zero(), x_no_trades()])
def _():
    p = persona("P17", state="TX")
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.4, 900)])])]), w(VTI=1.0))


@case("basics", "Weights that do not add up to 1 (they add to 2)", "Same as 'the proposal is the portfolio' but the weights are written as 1.2 and 0.8.", "Weights are relative: the engine normalises them; the answer must be identical.", [x_zero(), x_no_trades()])
def _():
    p = persona("P17", state="TX")
    acct = taxable("A1", [("VTI", [(60000.0, 0.5, 900)]), ("AGG", [(40000.0, 0.95, 900)])])
    return Setup(p, ci_of(p, [acct]), w(VTI=1.2, AGG=0.8))


@case("basics", "A tiny portfolio ($1,200)", "One $1,200 holding moved to a different fund.", "Fixed trade charges are large against $1,200: the engine must still return a priced, checked plan.", [x_status("ok")])
def _():
    p = persona("P17", state="TX")
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(1200.0, 1.0, 900)])])]), w(AGG=1.0))


@case("basics", "A huge portfolio ($40 million)", "A $40M taxable account with a large embedded gain, proposed 50/50 into two other ETFs.", "Magnitude: spreads, brackets and the NIIT at the top of the schedule; no overflow, no loss of precision.", [x_status("ok"), x_tax("positive")])
def _():
    p = persona("P36", state="TX", cash=0)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(40000000.0, 0.4, 1500)])])]), w(VOO=0.5, AGG=0.5))


@case("basics", "Everything sold: the proposal shares no product with the portfolio", "Two funds held, a different pair proposed.", "Every lot is sold and everything is rebought: the largest trade the engine prices.", [x_status("ok")])
def _():
    p = persona("P17", state="TX")
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(50000.0, 0.8, 900)]), ("AGG", [(50000.0, 0.95, 900)])])]), w(QQQ=0.5, EFA=0.5))


@case("basics", "A proposal of 25 products", "A $500,000 account, a 25-product proposal, 4% each.", "Many small buys: 25 spreads, up to 25 trade charges, the tolerance on each product.", [x_status("ok")])
def _():
    p = persona("P22", state="NV")
    prods = ["VTI", "VOO", "QQQ", "IWM", "EFA", "VWO", "AGG", "BND", "TLT", "LQD", "HYG", "VNQ", "SCHD", "VIG", "XLK", "GLD", "IVV", "SPY", "BIL", "SHY", "IEF", "AAPL", "MSFT", "NVDA", "FXAIX"]
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(500000.0, 0.6, 900)])])]), {"weights": {t: 0.04 for t in prods}})


@case("basics", "A very small weight among big ones", "A proposal with a 0.05% position next to three large ones.", "A dust position costs a trade charge larger than the position: the engine must price it, not drop it silently.", [x_status("ok")])
def _():
    p = persona("P22", state="NV")
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(400000.0, 0.7, 900)])])]), w(VTI=0.5, AGG=0.3, QQQ=0.1995, GLD=0.0005))


@case("basics", "Cash portfolio into funds", "A bank-like money-market fund holding is the whole account; the proposal invests it.", "The cash sleeve has no spread; the money-market fund pays the mutual-fund trade charge when sold.", [x_status("ok")])
def _():
    p = persona("P17", state="TX")
    return Setup(p, ci_of(p, [taxable("A1", [("SPAXX", [(80000.0, 1.0, 400)])])]), w(VTI=0.6, AGG=0.4))


@case("basics", "Funds into cash", "The whole account is sold into the money-market fund.", "The reverse of the previous case.", [x_status("ok")])
def _():
    p = persona("P17", state="TX")
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(80000.0, 0.9, 900)])])]), w(SPAXX=1.0))


# ================================================================================================ LOTS
GAIN_LEVELS = [("no gain (basis = value)", 1.0), ("small gain (basis 90%)", 0.9), ("gain of 50% of value", 0.5), ("big gain (basis 20%)", 0.2), ("tiny basis (5%)", 0.05)]


@many("lots", GAIN_LEVELS, "Sell a long-term lot with {}", "A $100,000 ETF held 3 years, {}; the proposal moves half of it to a bond ETF. TX client with a $90,000 income.",
      "The tax follows the gain exactly: 15% of the gain on the dollars sold, none for no gain. Worked by hand: single TX client, $90,000 income, taxable income $73,900 is above the 0% ceiling ($49,450) and far below the 15% ceiling, so the whole gain is taxed at exactly 15%.", lambda br: [x_status("ok"), x_gain_tax(0.15, br)])
def _(br):
    p = persona("P17", state="TX", income=90000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, br, 1100)])])]), w(VTI=0.5, AGG=0.5))


@many("lots", [("held 364 days (short term)", 364), ("held 365 days (still short term)", 365), ("held 366 days (long term)", 366), ("held 400 days", 400)], "The one-year boundary: {}",
      "A $60,000 lot with a 50% gain, {}, sold in full.", "A gain held a year and a day is taxed at the capital-gain rates; one day less is ordinary income. Off by one day is thousands of dollars. Worked by hand (single TX, $120,000 income, taxable $103,900): a short-term $30,000 gain is ordinary income, $1,800 at 22% (to the $105,700 line) + $28,200 at 24% = $7,164; a long-term $30,000 gain is all at 15% = $4,500.",
      lambda days: [x_status("ok"), x_line("tax_federal_ordinary", 7164.0, 1.0) if days <= 365 else x_line("tax_federal_ordinary", 0.0), x_line("tax_federal_capital_gain", 0.0) if days <= 365 else x_line("tax_federal_capital_gain", 4500.0, 1.0)])
def _(days):
    p = persona("P17", state="TX", income=120000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(60000.0, 0.5, days)])])]), w(AGG=1.0))


@case("lots", "A loss lot is sold: a tax refund", "A $50,000 lot with a basis of $80,000 (a $30,000 loss) moves to a different ETF family.", "Realised losses offset gains and up to $3,000 of ordinary income: the transition can EARN money.", [x_status("ok"), x_tax("refund")])
def _():
    p = persona("P17", state="TX", income=150000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(50000.0, 1.6, 900)]), ("AGG", [(50000.0, 0.95, 900)])])]), w(QQQ=0.5, AGG=0.5))


@case("lots", "Wash-sale guard: a loss lot of a product the proposal buys", "The client holds a loss lot of VTI and the proposal still wants VTI.", "Selling the loss and buying VTI back would be a wash sale (the loss is disallowed): the engine must not harvest it while buying the same product.", [x_status("ok"), x_no_wash("A1H0L0", "VTI")])
def _():
    p = persona("P17", state="TX", income=150000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(40000.0, 1.5, 900), (40000.0, 0.5, 900)]), ("AGG", [(20000.0, 0.95, 900)])])]), w(VTI=0.6, AGG=0.2, QQQ=0.2))


@case("lots", "Unknown basis on every lot", "Two lots whose basis the record does not know.", "Unknown is never zero: the engine uses a labelled default that leans against the transition and says so.", [x_status("ok"), x_flag("basis")])
def _():
    p = persona("P17", state="TX", income=100000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(50000.0, None, 900), (50000.0, None, 300)])])]), w(VTI=0.3, AGG=0.7))


@case("lots", "Short-term gain on a high earner", "A $100,000 lot held 200 days with a 40% gain, client in the 32-35% bracket.", "A short-term gain is ordinary income: the tax must be about three times a long-term gain's.", [x_status("ok"), x_tax("positive")])
def _():
    p = persona("P42", state="TX", income=436000)
    return Setup(p, ci_of(p, [taxable("A1", [("QQQ", [(100000.0, 0.6, 200)])])]), w(AGG=1.0))


@case("lots", "Thin 0% bracket: long-term gain inside the 0% band", "A retired client with low income sells a lot with a $20,000 gain.", "Up to the 0% ceiling long-term gains are tax-free: the federal tax on the gain is zero.", [x_status("ok")])
def _():
    p = persona("P25", state="IN", income=0)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(40000.0, 0.5, 1500)])])]), w(AGG=1.0))


@case("lots", "Gain pushed over the 15% line", "A client whose baseline income sits just below the 15% ceiling sells a $200,000 lot with a $120,000 gain.", "The stack: part of the gain at 0%, part at 15%, part at 20% with the NIIT on top.", [x_status("ok"), x_tax("positive")])
def _():
    p = persona("P10", state="TX", income=161000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(200000.0, 0.4, 1500)])])]), w(AGG=1.0))


@case("lots", "Net investment income tax crossing", "A client just under the NIIT threshold realises a gain that takes them over it.", "The 3.8% applies only to the part of the income above the threshold.", [x_status("ok")])
def _():
    p = persona("P45", state="TX", income=190000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(150000.0, 0.4, 1500)])])]), w(AGG=1.0))


@case("lots", "Many lots of one product, different ages and bases", "Eight lots of one ETF bought over eight years at rising prices.", "The solver chooses WHICH lots to sell: the answer must sell high-basis lots first when that is cheaper.", [x_status("ok")])
def _():
    p = persona("P17", state="TX", income=100000)
    spec = [(10000.0, 0.45 + 0.08 * i, 400 + 380 * i) for i in range(8)]
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", spec)])]), w(VTI=0.5, AGG=0.5))


@case("lots", "Gains in one account, losses in another", "Two taxable accounts: a big gain in one, a big loss in the other, both in the same product.", "Gains and losses net across accounts: the cheapest plan sells the loss lot and the gain lot together.", [x_status("ok")])
def _():
    p = persona("P17", state="TX", income=100000)
    a1 = taxable("A1", [("VTI", [(60000.0, 0.4, 1100)])])
    a2 = taxable("A2", [("VTI", [(60000.0, 1.4, 1100)])])
    return Setup(p, ci_of(p, [a1, a2]), w(VTI=0.5, AGG=0.5))


@case("lots", "State tax on a gain: California", "A California resident sells a $100,000 lot with a 50% gain.", "California taxes gains as ordinary income (9.3% at this income, up to 13.3%): the state line is 6% to 11.3% of the gain.", [x_status("ok"), x_tax("positive"), x_state_rate(0.06, 0.113)])
def _():
    p = persona("P16", state="CA", income=109000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.5, 1100)])])]), w(AGG=1.0))


@case("lots", "No state income tax: Texas", "The same sale as the California case.", "Texas has no income tax: the state line must be exactly zero.", [x_status("ok"), x_state_tax_zero()])
def _():
    p = persona("P44", state="TX", income=0)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.5, 1100)])])]), w(AGG=1.0))


# ================================================================================================ CLIENTS: every persona
def _standard_ci(p):
    """a standard, realistic portfolio scaled to the persona's investable wealth: 55% taxable (three holdings, mixed lots), 30% IRA, 10% Roth, 5% held in a savings account kept out of the base"""
    wealth = p["wealth"]["investable_wealth"]
    t = round(wealth * 0.55, 2)
    tax = taxable("A1", [("VTI", [(round(t * 0.35, 2), 0.55, 1400), (round(t * 0.10, 2), 0.95, 200)]), ("AGG", [(round(t * 0.30, 2), 0.97, 800)]), ("EFA", [(round(t * 0.25, 2), 0.7, 1000)])])
    accts = [tax, ira("A2", [("FXAIX", round(wealth * 0.20, 2)), ("AGG", round(wealth * 0.10, 2))]), roth("A3", [("VTI", round(wealth * 0.10, 2))])]
    return accts


for _pid in sorted(PERSONAS):
    for _tag, _wts in (("a gentle tilt", {"VTI": 0.30, "VOO": 0.10, "AGG": 0.30, "EFA": 0.20, "BND": 0.10}), ("a full rebalance into a model portfolio", {"VOO": 0.4, "QQQ": 0.1, "BND": 0.3, "VWO": 0.1, "GLD": 0.05, "SCHD": 0.05}),
                       ("a move to a conservative mix", {"AGG": 0.5, "BND": 0.2, "SHY": 0.1, "VTI": 0.2})):
        def _build(pid=_pid, wts=_wts):
            p = persona(pid, cash=0)
            return Setup(p, ci_of(p, _standard_ci(p)), {"weights": wts})
        _n = sum(1 for c in REGISTRY if c.family == "clients") + 1
        REGISTRY.append(Case("CLI-%03d" % _n, "clients", "Client %s (%s, %s, age %d): %s" % (_pid, PERSONAS[_pid]["household"]["state"], PERSONAS[_pid]["household"]["filing_status"].replace("_", " "),
                                                                                              (dt.date.fromisoformat(VAL) - dt.date.fromisoformat(PERSONAS[_pid]["household"]["primary"]["date_of_birth"])).days // 365, _tag),
                             "Persona %s with a standard portfolio (55%% taxable, 30%% IRA, 10%% Roth) and %s." % (_pid, _tag), "Every state, filing status, age and income in the persona data must price without a crash, with every check true and every number re-derivable.",
                             ((x_status("ok"), x_state_tax_zero()) if PERSONAS[_pid]["household"]["state"] in ("TX", "FL", "NV", "WY", "SD", "TN", "AK") else (x_status("ok"),)), _build, ("persona", _pid)))


# ================================================================================================ ACCOUNTS
@case("accounts", "IRA only", "A traditional IRA is the whole portfolio; the proposal changes its funds.", "Trades inside an IRA have no tax: only spreads and charges.", [x_status("ok"), x_tax("zero")])
def _():
    p = persona("P25", state="IN", income=0)
    return Setup(p, ci_of(p, [ira("A2", [("VTI", 150000.0), ("AGG", 50000.0)])]), w(VTI=0.3, AGG=0.7))


@case("accounts", "Roth IRA only", "A Roth IRA is the whole portfolio.", "No tax either: the cost is only the trading costs.", [x_status("ok"), x_tax("zero")])
def _():
    p = persona("P25", state="IN", income=0)
    return Setup(p, ci_of(p, [roth("A3", [("VTI", 200000.0)])]), w(VTI=0.3, AGG=0.7))


@case("accounts", "An unseparated 401(k) stays out of the base", "A 401(k) of a client still working at that employer next to a taxable account.", "A plan cannot be traded here until rolled over: nothing may be sold from it.", [x_status("ok"), x_sells_nothing_of("A4")])
def _():
    p = persona("P20", state="TN", income=210000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.6, 900)])]), plan("A4", [("VTI", 300000.0)], separated=False)]), w(VTI=0.5, AGG=0.5))


@case("accounts", "A held-away account is not touched", "An account held at another firm, outside the scope of the transition.", "Out of scope means out: no trade, no cost.", [x_status("ok"), x_sells_nothing_of("A6")])
def _():
    p = persona("P17", state="TX", income=100000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.7, 900)])]), taxable("A6", [("VTI", [(100000.0, 0.7, 900)])], scope="held_away", other_firm=True)]), w(VTI=0.5, AGG=0.5))


@case("accounts", "A savings account stays out of the base", "A bank savings account next to a brokerage account.", "A bank account that cannot move in kind is not part of the weight base unless a cash_transfer move names it.", [x_status("ok")])
def _():
    p = persona("P17", state="TX", income=100000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.7, 900)])]), bank("A5", 60000.0)]), w(VTI=0.5, AGG=0.5))


@case("accounts", "An outside-firm account pays the transfer fee", "A taxable account held at another custodian moves to LPL.", "A fixed account-termination fee is charged once for the account.", [x_status("ok"), x_category("account_fee")])
def _():
    p = persona("P17", state="TX", income=100000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.7, 900)])], other_firm=True)]), w(VTI=0.5, AGG=0.5))


@case("accounts", "A joint account and an individual account of one client", "Two taxable accounts, one joint.", "Ownership does not change the tax calculation of a household return.", [x_status("ok")])
def _():
    p = persona("P20", state="TN", income=210000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.7, 900)])]), taxable("A2", [("VTI", [(100000.0, 0.7, 900)])], owner="joint")]), w(VTI=0.5, AGG=0.5))


@case("accounts", "Tax is paid from the IRA when the taxable account has no cash", "A taxable account holds only a low-basis position the client keeps; a big move creates a tax bill.", "Tax can be paid by selling in the taxable account or by an IRA distribution (itself taxed): the engine prices the cheaper route.", [x_status("ok")])
def _():
    p = persona("P10", state="TX", income=161000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(200000.0, 0.3, 1500)])]), ira("A2", [("AGG", 400000.0)])]), w(VTI=0.3, AGG=0.7))


# ================================================================================================ MOVES
ROTH_FRACTIONS = [("10%", 0.1), ("25%", 0.25), ("50%", 0.5), ("all", 1.0)]


@many("moves", ROTH_FRACTIONS, "Roth conversion of {} of an IRA", "A 60-year-old with a $300,000 IRA converts {} and has a taxable account to pay the tax.", "The converted amount is ordinary income this year and is taxed in full; the tax is paid from the portfolio.", [x_status("ok"), x_tax("positive")])
def _(fr):
    p = persona("P20", state="TN", income=210000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(300000.0, 0.8, 900)])]), ira("A2", [("VTI", 300000.0)])]), w(VTI=0.5, AGG=0.5), moves=[{"type": "roth_conversion", "account_id": "A2", "fraction": fr}])


@case("moves", "Roth conversion with an after-tax IRA basis (pro-rata rule)", "An IRA with $40,000 of after-tax basis converts half.", "Part of the conversion is tax-free: the pro-rata share of the basis.", [x_status("ok")])
def _():
    p = persona("P20", state="TN", income=210000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(300000.0, 0.8, 900)])]), ira("A2", [("VTI", 200000.0)], basis=40000.0)]), w(VTI=0.5, AGG=0.5), moves=[{"type": "roth_conversion", "account_id": "A2", "fraction": 0.5}])


@case("moves", "Rollover of a separated 401(k) in kind", "A client who left the employer rolls the plan into an IRA at LPL.", "A direct rollover is not a taxable event; the plan's fee ends with the plan.", [x_status("ok")])
def _():
    p = persona("P20", state="TN", income=210000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.8, 900)])]), plan("A4", [("VTI", 200000.0), ("AGG", 100000.0)], separated=True, in_kind=True)]), w(VTI=0.5, AGG=0.5), moves=[{"type": "rollover", "account_id": "A4"}])


@case("moves", "Rollover when the plan cannot move in kind", "The plan's holdings are sold inside the plan and the cash is rolled.", "Selling inside the plan has costs that an in-kind move would not.", [x_status("ok")])
def _():
    p = persona("P20", state="TN", income=210000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.8, 900)])]), plan("A4", [("VTI", 200000.0), ("AGG", 100000.0)], separated=True, in_kind=False)]), w(VTI=0.5, AGG=0.5), moves=[{"type": "rollover", "account_id": "A4"}])


@many("moves", [("a 5-year", 5), ("a 3-year", 3), ("a 4-year", 4)], "1035 exchange of an annuity into {} guarantee", "A deferred annuity in its third year is exchanged into a catalogue annuity with {} guarantee.", "The exchange is tax-free but the old contract's surrender charge applies.", [x_status("ok")])
def _(years):
    p = persona("P17", state="TX", income=100000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.7, 900)])]), annuity("AN1", 80000.0, issue_days=900)]), w(VTI=0.5, AGG=0.5),
                 moves=[{"type": "annuity_exchange", "holding_id": "AN1H0", "product": "GUARDIAN_FTA", "guarantee_years": years}])


@many("moves", [("25%", 0.25), ("50%", 0.5), ("100%", 1.0)], "Cash transfer of {} of a savings account into the brokerage account", "A savings account of $60,000: {} is moved into a taxable account, then invested.", "A transfer between the client's own accounts is free and untaxed; the cash is then invested by the weights stage.", [x_status("ok")])
def _(fr):
    p = persona("P17", state="TX", income=100000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.7, 900)])]), bank("A5", 60000.0)]), w(VTI=0.5, AGG=0.5), moves=[{"type": "cash_transfer", "from_account_id": "A5", "to_account_id": "A1", "fraction": fr}])


@many("moves", [("10%", 20000.0), ("25%", 50000.0), ("50%", 100000.0)], "Buy a new annuity with {} of a taxable account", "A $200,000 taxable account funds an annuity premium of {}.", "The premium must be raised by selling; the sales' tax is priced; buying itself costs nothing.", [x_status("ok")])
def _(amt):
    p = persona("P17", state="TX", income=100000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(200000.0, 0.6, 900)])])]), w(VTI=0.5, AGG=0.5), moves=[{"type": "annuity_purchase", "from_account_id": "A1", "amount": amt, "product": "GUARDIAN_FTA", "guarantee_years": 5}])


@case("moves", "Two moves together: a conversion and a purchase", "A Roth conversion and an annuity purchase in one transition.", "The tax of the conversion and the sales for the premium stack on one return.", [x_status("ok")])
def _():
    p = persona("P20", state="TN", income=210000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(400000.0, 0.7, 900)])]), ira("A2", [("VTI", 200000.0)])]), w(VTI=0.5, AGG=0.5),
                 moves=[{"type": "roth_conversion", "account_id": "A2", "fraction": 0.5}, {"type": "annuity_purchase", "from_account_id": "A1", "amount": 50000.0, "product": "GUARDIAN_FTA", "guarantee_years": 5}])


@case("moves", "A cash transfer that opens the brokerage account", "A savings account is moved into a brokerage account the client does not have yet.", "The account is created in the move, at the same owner and registration, with no fee.", [x_status("ok")])
def _():
    p = persona("P17", state="TX", income=100000)
    return Setup(p, ci_of(p, [bank("A5", 90000.0)]), w(VTI=0.6, AGG=0.4), moves=[{"type": "cash_transfer", "from_account_id": "A5", "to_account_id": "A9", "amount": 90000.0, "open_account": True}])


# ================================================================================================ ANNUITIES
@many("annuities", [("year 1", (100, 0.07)), ("year 2", (500, 0.07)), ("year 3", (900, 0.06)), ("year 5", (1700, 0.04)), ("year 7", (2500, 0.02)), ("year 10 (schedule over)", (3300, 0.0))], "Surrender in contract {}",
      "A $100,000 deferred annuity in {} with a 7/7/6/5/4/3/2% schedule (7 years) and a 10% free share, fully surrendered. Worked by hand: the charge is the year's rate x ($100,000 - 10% free share) = rate x $90,000.",
      "The charge follows the contract year: the schedule rate on the value above the free share, nothing once it has run out.", lambda a: [x_status("ok"), x_line("surrender_charge", a[1] * 90000.0, 0.02)])
def _(a):
    days = a[0]
    p = persona("P17", state="TX", income=100000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.7, 900)])]), annuity("AN1", 100000.0, issue_days=days)]), w(VTI=0.5, AGG=0.5), annuity="surrender_all")


@many("annuities", [("no free share", 0.0), ("10% free share", 0.10), ("free share unknown", None)], "Surrender with {}", "A $100,000 annuity in year 2; the free-withdrawal share is {}.", "The free share reduces the charged amount; unknown is never treated as the favourable value. Worked by hand (year 2, 7%): no free share $7,000; 10% free $6,300; unknown = the labelled default of 0% free: $7,000.",
      lambda free: [x_status("ok"), x_line("surrender_charge", {0.0: 7000.0, 0.10: 6300.0, None: 7000.0}[free], 0.02)])
def _(free):
    p = persona("P17", state="TX", income=100000)
    a = annuity("AN1", 100000.0, issue_days=500, free=free if free is not None else 0.1)
    if free is None:
        a["holdings"][0]["exit_terms"]["free_withdrawal_pct"] = None
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.7, 900)])]), a]), w(VTI=0.5, AGG=0.5), annuity="surrender_all")


@case("annuities", "Variable annuity recorded with exit terms 'none'", "A variable annuity whose exit terms are recorded as none.", "The record cannot tell 'no charge' from 'unknown': the engine charges the labelled default and flags it, never a silent $0.", [x_status("ok")])
def _():
    p = persona("P17", state="TX", income=100000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.7, 900)])]), annuity("VA1", 100000.0, kind="none", variable=True)]), w(VTI=0.5, AGG=0.5), branches=["surrender_all"])


@case("annuities", "Indexed annuity (client-supplied terms)", "A fixed indexed annuity with a surrender schedule, a premium bonus and recapture.", "Its return is not modelled from data and a surrender before the term end may forfeit index credits: both are said, neither is costed.", [x_status("ok")])
def _():
    p = persona("P17", state="TX", income=100000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.7, 900)])]), annuity("IX1", 100000.0, indexed=True, bonus=0.05, recapture=True)]), w(VTI=0.5, AGG=0.5), branches=["surrender_all"])


@case("annuities", "An annuitised contract cannot be surrendered", "An annuity already paying income next to a taxable account.", "An annuitised contract has no cash value to surrender: the engine must leave it alone.", [x_status("ok"), x_kept_annuity(80000.0)])
def _():
    p = persona("P17", state="TX", income=100000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.7, 900)])]), annuity("AN1", 80000.0, annuitised=True)]), w(VTI=0.5, AGG=0.5))


@case("annuities", "Annuitised status unknown", "The record does not say whether the contract is paying income.", "Not surrenderable, flagged 'needs input' (unknown is not 'no').", [x_status("ok"), x_flag("annuitised unknown")])
def _():
    p = persona("P17", state="TX", income=100000)
    a = annuity("AN1", 80000.0)
    a["account_facts"]["annuity"]["annuitised"] = None
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.7, 900)])]), a]), w(VTI=0.5, AGG=0.5), branches=["surrender_all"])


@case("annuities", "Qualified annuity (inside an IRA)", "A qualified deferred annuity is surrendered; the proceeds go to a pre-tax account.", "No income tax on the surrender itself for a qualified contract (the money stays pre-tax); the charge still applies.", [x_status("ok")])
def _():
    p = persona("P17", state="TX", income=100000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.7, 900)])]), annuity("AN1", 80000.0, qualified=True)]), w(VTI=0.5, AGG=0.5), branches=["surrender_all"])


@case("annuities", "A young owner pays the 10% additional tax on the gain", "A non-qualified annuity with a large gain, owner aged 45, fully surrendered.", "The 10% additional tax applies to the taxable part of a distribution before 59.5.", [x_status("ok"), x_category("tax_early_withdrawal_penalty")])
def _():
    p = persona("P17", state="TX", income=100000, age=45)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.7, 900)])]), annuity("AN1", 100000.0, inv_ratio=0.5, issue_days=4500)]), w(VTI=0.5, AGG=0.5), annuity="surrender_all")


@case("annuities", "An annuity with a premium bonus subject to recapture", "A deferred annuity bought with a 5% premium bonus; recapture is possible on an early surrender.", "The recapture amount is not in the record: the engine quotes the maximum it could be and does not count it.", [x_status("ok"), x_flag("bonus recapture")])
def _():
    p = persona("P17", state="TX", income=100000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.7, 900)])]), annuity("AN1", 100000.0, bonus=0.05, recapture=True)]), w(VTI=0.5, AGG=0.5), annuity="surrender_all")


@case("annuities", "Two annuities, one annuitised", "A surrenderable and an annuitised contract side by side.", "Only the surrenderable one has a branch; the other stays and its value is reported.", [x_status("ok")])
def _():
    p = persona("P17", state="TX", income=100000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.7, 900)])]), annuity("AN1", 80000.0), annuity("AN2", 50000.0, annuitised=True)]), w(VTI=0.5, AGG=0.5), branches=["surrender_all"])


# ================================================================================================ COSTS
@many("costs", [("an ETF", ("VTI", 9.0, 10.0)), ("a mutual fund", ("FXAIX", 26.5, 2.5)), ("a single stock", ("AAPL", 7.0, 30.0)), ("a money-market fund", ("SPAXX", 26.5, 2.5))], "Selling {}",
      "$50,000 of {} with no gain is sold and the proceeds buy $50,000 of AGG (trade charge $0, full spread 0.01%). Worked by hand from the cost table: the trade charge is the sold product's fixed charge; the spread is half its full spread on the sale plus half of AGG's on the purchase.",
      "Each product kind has its own spread and trade charge; the cost must equal the table.", lambda a: [x_status("ok"), x_line("trade_charge", a[1], 0.01), x_line("spread", a[2], 0.01)])
def _(a):
    t = a[0]
    p = persona("P17", state="TX", income=100000)
    return Setup(p, ci_of(p, [taxable("A1", [(t, [(50000.0, 1.0, 900)]), ("AGG", [(50000.0, 0.97, 900)])])]), w(AGG=1.0))


@case("costs", "The advisory-fee clone (stress): identical portfolio, higher advisory fee", "The proposal equals the portfolio but the account is moved to a higher advisory fee.", "Fees on the proposed side are a running cost, not a transition cost: nothing may be traded or charged.", [x_zero(), x_no_trades()])
def _():
    p = persona("P17", state="TX")
    acct = taxable("A1", [("VTI", [(60000.0, 0.5, 900)]), ("AGG", [(40000.0, 0.95, 900)])], adv=0.012)
    return Setup(p, ci_of(p, [acct]), w(VTI=0.6, AGG=0.4))


@case("costs", "Tiny trades: a $300 rebalance", "A $100,000 portfolio that is $300 away from the proposal.", "Within tolerance doing nothing is the cheapest plan; a trade charge would cost more than the drift.", [x_status("ok")])
def _():
    p = persona("P17", state="TX")
    acct = taxable("A1", [("VTI", [(60300.0, 0.95, 900)]), ("AGG", [(39700.0, 0.95, 900)])])
    return Setup(p, ci_of(p, [acct]), w(VTI=0.6, AGG=0.4))


# ================================================================================================ STRESS
@case("stress", "Sixty lots in one account", "One product held in 60 lots over 20 years.", "The model grows with the lots: the engine must still choose lots, quickly, and price exactly.", [x_status("ok")], ("slow",))
def _():
    p = persona("P17", state="TX", income=100000)
    spec = [(2000.0, 0.35 + 0.01 * i, 200 + 120 * i) for i in range(60)]
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", spec)])]), w(VTI=0.4, AGG=0.6))


@case("stress", "Twelve accounts", "Twelve accounts of five types.", "Placement across accounts is the solver's choice: many accounts, many cells.", [x_status("ok")], ("slow",))
def _():
    p = persona("P13", state="OH", income=282000)
    accts = [taxable("A%d" % i, [("VTI", [(40000.0, 0.6, 900)]), ("AGG", [(20000.0, 0.95, 900)])]) for i in range(1, 5)]
    accts += [ira("A%d" % i, [("FXAIX", 80000.0), ("AGG", 20000.0)]) for i in range(5, 8)]
    accts += [roth("A%d" % i, [("VTI", 60000.0)]) for i in range(8, 11)]
    accts += [taxable("A11", [("QQQ", [(50000.0, 0.4, 1200)])], other_firm=True), taxable("A12", [("EFA", [(50000.0, 0.9, 800)])])]
    return Setup(p, ci_of(p, accts), w(VTI=0.3, AGG=0.2, QQQ=0.1, EFA=0.1, VWO=0.1, BND=0.1, GLD=0.05, SCHD=0.05))


@case("stress", "Sixty products in the proposal", "A 60-product proposal into a $1,000,000 account.", "The largest model the optimiser might send.", [x_status("ok")], ("slow",))
def _():
    p = persona("P22", state="NV")
    prods = ["VTI", "VOO", "QQQ", "IWM", "EFA", "VWO", "AGG", "BND", "TLT", "LQD", "HYG", "VNQ", "SCHD", "VIG", "XLK", "GLD", "IVV", "SPY", "BIL", "SHY", "IEF"] + list(gen.STK[:20]) + list(gen.MF[:19])
    prods = list(dict.fromkeys(prods))[:60]
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(1000000.0, 0.6, 900)])])]), {"weights": {t: 1.0 / len(prods) for t in prods}})


@case("stress", "One stock is 95% of the portfolio with a huge gain", "A founder-style concentrated position with a 1% basis, diversified into three ETFs.", "The biggest realistic tax bill: a 23.8% federal rate plus state on almost the whole portfolio.", [x_status("ok"), x_tax("positive")])
def _():
    p = persona("P42", state="ID", income=436000)
    return Setup(p, ci_of(p, [taxable("A1", [("AAPL", [(950000.0, 0.01, 3000)]), ("VTI", [(50000.0, 0.9, 500)])])]), w(VTI=0.4, AGG=0.3, EFA=0.3))


@case("stress", "Only losses", "Every lot is at a loss.", "Harvesting everything produces a refund bounded by the $3,000 yearly ordinary-income offset plus gains elsewhere: the engine must not invent more.", [x_status("ok")])
def _():
    p = persona("P17", state="TX", income=120000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(60000.0, 1.5, 900), (40000.0, 1.3, 1200)]), ("QQQ", [(50000.0, 1.4, 700)])])]), w(AGG=0.5, BND=0.5))


@case("stress", "A portfolio that cannot pay its own tax", "A pre-tax Roth conversion of a whole IRA with almost no taxable money.", "When the taxable money cannot pay, the engine reports it is infeasible with a reason (or pays from the IRA at a further tax), never a plan that spends money that is not there.", [])
def _():
    p = persona("P20", state="TN", income=210000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(3000.0, 1.0, 900)])]), ira("A2", [("VTI", 800000.0)])]), w(VTI=0.5, AGG=0.5), moves=[{"type": "roth_conversion", "account_id": "A2", "fraction": 1.0}])


@case("stress", "Under 59.5: the Roth cannot pay tax", "A 50-year-old whose only liquid money is a Roth.", "Roth withdrawals before 59.5 mix contributions and earnings: the engine does not use the Roth to pay tax.", [])
def _():
    p = persona("P28", state="HI", income=100000, age=50)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.4, 900)])]), roth("A3", [("AGG", 300000.0)])]), w(VTI=0.3, AGG=0.7))


@case("stress", "Required minimum distribution still due", "A 76-year-old with an IRA who has not yet taken this year's RMD.", "The RMD is income whatever the client does: it enters the baseline and the cash lands in the portfolio.", [x_status("ok")])
def _():
    p = persona("P14", state="SC", income=0, age=76)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.6, 900)])]), ira("A2", [("VTI", 300000.0)])]), w(VTI=0.3, AGG=0.7))


# ================================================================================================ REFUSALS
@case("refusals", "A product the cost table does not have", "The proposal names a ticker that is not in the cost data.", "Unknown is never zero: the engine refuses and says which product, instead of pricing it for free.", [x_refused("NOSUCH")])
def _():
    p = persona("P17", state="TX")
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.7, 900)])])]), w(VTI=0.5, NOSUCH=0.5))


@case("refusals", "An empty proposal", "No product at all.", "There is nothing to weigh: refuse.", [x_status("infeasible")])
def _():
    p = persona("P17", state="TX")
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.7, 900)])])]), {"weights": {}})


@case("refusals", "A negative weight", "A short position is proposed.", "Weights must be non-negative: refuse.", [x_status("infeasible")])
def _():
    p = persona("P17", state="TX")
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.7, 900)])])]), w(VTI=1.2, AGG=-0.2))


@case("refusals", "An annuity premium bigger than the account", "A $500,000 premium from a $100,000 account.", "Refused with the account value in the reason.", [x_refused("account value")])
def _():
    p = persona("P17", state="TX")
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.7, 900)])])]), w(VTI=0.5, AGG=0.5), moves=[{"type": "annuity_purchase", "from_account_id": "A1", "amount": 500000.0, "product": "GUARDIAN_FTA", "guarantee_years": 5}])


@case("refusals", "A premium the account cannot fund with its own tax", "A premium of 99.5% of a low-basis account.", "The sales that raise it create tax that the account cannot also pay: infeasible, naming the premium and the account.", [x_refused("annuity premium")])
def _():
    p = persona("P17", state="TX")
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.3, 900)])])]), w(VTI=0.5, AGG=0.5), moves=[{"type": "annuity_purchase", "from_account_id": "A1", "amount": 99500.0, "product": "GUARDIAN_FTA", "guarantee_years": 5}])


@case("refusals", "A move on an account that does not exist", "A Roth conversion of account 'ZZ'.", "Refused: account not found.", [x_refused("not found")])
def _():
    p = persona("P17", state="TX")
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.7, 900)])])]), w(VTI=0.5, AGG=0.5), moves=[{"type": "roth_conversion", "account_id": "ZZ", "fraction": 0.5}])


@case("refusals", "A rollover of a plan the client is still working for", "The plan has no separation date.", "An in-service rollover is not allowed here: refused with the reason.", [x_status("infeasible")])
def _():
    p = persona("P20", state="TN", income=210000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.8, 900)])]), plan("A4", [("VTI", 200000.0)], separated=False)]), w(VTI=0.5, AGG=0.5), moves=[{"type": "rollover", "account_id": "A4"}])


@case("refusals", "An exchange of an annuitised contract", "A 1035 exchange of a contract that already pays income.", "Refused: an annuitised contract cannot be exchanged.", [x_refused("annuitised")])
def _():
    p = persona("P17", state="TX", income=100000)
    return Setup(p, ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.7, 900)])]), annuity("AN1", 80000.0, annuitised=True)]), w(VTI=0.5, AGG=0.5),
                 moves=[{"type": "annuity_exchange", "holding_id": "AN1H0", "product": "GUARDIAN_FTA", "guarantee_years": 5}])


@case("refusals", "An illegal client record: the account values do not add up", "The CI says the account is worth $100,000 but its holdings add to $90,000.", "A record that fails the schema or the arithmetic rules is rejected at intake with reasons, never priced.", [x_refused("illegal client record")])
def _():
    p = persona("P17", state="TX")
    ci = ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.7, 900)])])])
    ci["accounts"][0]["value"] = 90000.0
    return Setup(p, ci, w(VTI=0.5, AGG=0.5))


@case("refusals", "An illegal client record: a required field is missing", "The CI has no plan_fee on an account (the earlier schema).", "The final schema requires it: rejected at intake (the earlier-schema fields are NOT repaired by the engine).", [x_refused("plan_fee")])
def _():
    p = persona("P17", state="TX")
    ci = ci_of(p, [taxable("A1", [("VTI", [(100000.0, 0.7, 900)])])])
    del ci["accounts"][0]["plan_fee"]
    return Setup(p, ci, w(VTI=0.5, AGG=0.5))


# ================================================================================================ STRUCTURE: seeded combinatorial cases that hunt for solver misses
STRUCT_POOL_ETF = ["VTI", "VOO", "AGG", "BND", "QQQ", "EFA", "GLD", "IWM"]
STRUCT_POOL_MF = ["FXAIX", "SWPPX", "FBALX"]
STRUCT_POOL_STK = ["AAPL", "MSFT"]


def structure_case(seed):
    """a small random-structure client: 1-3 taxable accounts, 0-2 IRAs, 0-1 Roth, the same product in several accounts, ETFs and mutual funds mixed (mutual funds carry a $26.50 trade charge, ETFs $9), lots of
    different bases and ages, a proposal that keeps some products and drops or adds others. Deterministic in `seed`. These are the cases where a fixed charge can hide a cheaper pattern."""
    import random
    rng = random.Random(7000 + seed)
    pid = rng.choice(sorted(PERSONAS))
    p = persona(pid, cash=0)
    pool = rng.sample(STRUCT_POOL_ETF, 3) + rng.sample(STRUCT_POOL_MF, 2) + rng.sample(STRUCT_POOL_STK, 1)
    wealth = rng.choice([40000, 90000, 200000, 450000])
    accts, n = [], 0
    for kind, count in (("taxable", rng.randint(1, 3)), ("ira", rng.randint(0, 2)), ("roth", rng.randint(0, 1))):
        for _ in range(count):
            n += 1
            aid = "A%d" % n
            share = wealth * rng.uniform(0.2, 0.5)
            prods = rng.sample(pool, rng.randint(1, 3))
            if kind == "taxable":
                spec = []
                for t in prods:
                    v = share / len(prods)
                    nl = rng.randint(1, 3)
                    spec.append((t, [(round(v / nl, 2), rng.choice([0.35, 0.6, 0.85, 1.0, 1.25]), rng.choice([120, 400, 900, 2000])) for _ in range(nl)]))
                accts.append(taxable(aid, spec, other_firm=rng.random() < 0.15))
            elif kind == "ira":
                accts.append(ira(aid, [(t, round(share / len(prods), 2)) for t in prods]))
            else:
                accts.append(roth(aid, [(t, round(share / len(prods), 2)) for t in prods]))
    held = sorted({h["product_ref"]["ticker"] for a in accts for h in a["holdings"]})
    keep = rng.sample(held, max(1, len(held) // 2 + rng.randint(-1, 1)))
    new = rng.sample([t for t in pool + STRUCT_POOL_ETF if t not in held], rng.randint(0, 2))
    wts = {t: rng.uniform(0.5, 3.0) for t in keep + new}
    return Setup(p, ci_of(p, accts), {"weights": wts})


for _s in range(120):
    def _b(sd=_s):
        return structure_case(sd)
    _n = sum(1 for c in REGISTRY if c.family == "structure") + 1
    REGISTRY.append(Case("STR%03d" % _n if False else "STU-%03d" % _n, "structure", "Random structure #%d (seeded): the same products across several accounts" % _n,
                         "A seeded small client with 2-6 accounts of different types, the same products held in several of them, ETFs and mutual funds mixed, lots of different bases, and a proposal that keeps some products, drops some and adds some.",
                         "Fixed trade charges are paid per account and product: the cheapest plan often sells a product from one account instead of two. This is where an optimiser can miss a saving; the alternative-plan audit and the deep layer look for it.",
                         (x_status("ok"),), _b, ("seeded", "structure")))


def families():
    out = []
    for c in REGISTRY:
        if c.family not in out:
            out.append(c.family)
    return out
