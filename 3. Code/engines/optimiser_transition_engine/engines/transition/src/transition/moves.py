"""MOVES: decisions that are NOT part of the weight search and are priced ONCE per (CI, persona, moves) by prepare.

  annuity_exchange: 1035 exchange of a deferred annuity into a catalogue annuity (annuity -> annuity only; annuities are not in the optimiser)
  cash_transfer: cash from a BANK savings account into the client's taxable brokerage account (D105): free and untaxed, so the weights stage can invest it ( PIs deploy cash)
  annuity_purchase: a NEW non-qualified catalogue annuity bought with cash raised from a TAXABLE brokerage account (D113): the premium leaves the portfolio, the solver raises it by sales (their tax is priced in the weights stage)
  rollover: employer plan (with a separation date) -> rollover IRA / Roth IRA at LPL, direct, tax-free
  roth_conversion: part of a pre-tax IRA/rollover IRA -> a NEW Roth IRA (pro-rata rule); income taxed in the baseline stack
  (annuity_keep / plan_keep: retention is the default: such accounts stay outside the weight base)

A move returns: the CI AFTER the move (a modified deep copy), ledger lines (fees and charges), tax EVENTS (so the weights stage sees a baseline that already
includes them: tax does not add up across stages, advisor review 5), flags. A refused move raises MoveError with the reasons (never a silent skip).
The tax of the moves is computed from the events at the end and is a fixed cash due the weights stage must fund.
"""
import copy
import dataclasses
import datetime as dt

from . import annuity_exit as _annuity_exit
from .annuity import AnnuityCatalog
from .costs import CostBook
from .costs import CASH, split_flags
from .legacy_ci import blank_annuity_facts, blank_plan_fee, blank_qof
from . import form8606
from .model import band_text, contract_flags, unknown_basis, unknown_free
from .postrecord import _new_holding
from .rmd import apply_rmd
from .taxmodel import Events, marginal
from .retirement_exclusion import add_kinds

PLAN_TYPES = {"plan_401k_traditional", "plan_401k_roth", "plan_403b", "plan_457b_governmental", "plan_457b_nongovernmental"}
PRETAX_IRA = {"traditional_ira", "rollover_ira", "sep_ira", "simple_ira"}
ANN = {"fixed_annuity", "variable_annuity", "indexed_annuity"}


class MoveError(Exception):
    def __init__(self, reasons):
        super().__init__("; ".join(reasons))
        self.reasons = reasons


def _age(dob, on):
    return (dt.date.fromisoformat(on) - dt.date.fromisoformat(dob)).days / 365.25


def _find_account(ci, aid):
    for a in ci["accounts"]:
        if a["account_id"] == aid:
            return a
    raise MoveError(["account %s not found in the CI" % aid])


def _find_holding(ci, hid):
    for a in ci["accounts"]:
        for h in a["holdings"]:
            if h["holding_id"] == hid:
                return a, h
    raise MoveError(["holding %s not found in the CI" % hid])


def _scale_account(a, factor):
    """scale every holding and lot of an account by `factor` (basis scaled too; unknown basis stays unknown)"""
    for h in a["holdings"]:
        h["market_value"] = round(h["market_value"] * factor, 2)
        for l in h["lots"]:
            l["market_value"] = round(l["market_value"] * factor, 2)
            if l["basis_total"] is not None:
                l["basis_total"] = round(l["basis_total"] * factor, 2)
    a["holdings"] = [h for h in a["holdings"] if h["market_value"] > 0.005]          # no zero-value holdings left behind
    a["value"] = round(sum(h["market_value"] for h in a["holdings"]), 2)


class MovesResult:
    def __init__(self, ci_after):
        self.ci_after = ci_after
        self.ledger = []
        self.events = Events()
        self.flags = []
        self.new_contracts = []
        self.value_given_up = []         #  T3: values lost by exiting a contract (an income rider), REPORTED beside the cost, never added to it (D68)
        self.purchases = []             # annuity_purchase moves: {account_id (the taxable SOURCE), amount, holding_id (the new contract),...}: a fixed outflow of the weights stage (D113)
        self.applied = []
        self.tax = {"total": 0.0}
        self.nontax_cost = 0.0
        self.baseline_add = 0.0         # ordinary income due anyway (RMDs): joins the BASELINE stack of every call
        self.rmd_amount = 0.0           # RMD cash moved from in-base IRAs into the portfolio's taxable cash
        self.ratios = {}                # Form 8606 per owner {ratio, basis, line9, basis_unknown}: ONE ratio for the RMD, the funding distribution and the conversions (form8606.py)
        self.nontaxable = {}            # owner -> basis returned tax-free by the RMD and the conversions of the moves
        self.rmd_items = []             # every RMD still due this year, in or out of the base: {account_id, owner, amount, in_base} (R8: transition_events)
        self.rmd_taxable = {}           # D166 (M-071): the taxable part of those RMDs by owner

    def line(self, cat, amt, rule, basis, who):
        self.ledger.append({"category": cat, "amount_usd": round(amt, 4), "rule_id": rule, "basis": basis, "scope": who, "scenario": "base", "flag": None})
        if cat != "flag":
            self.nontax_cost += amt


def apply_moves(ci, persona, moves, cost: CostBook, tp, base, cfg, catalog: AnnuityCatalog = None):
    catalog = catalog or AnnuityCatalog()
    res = MovesResult(copy.deepcopy(ci))
    val = ci["valuation_date"]
    state = persona["household"]["state"]
    res.ratios = form8606.owner_ratios(ci, moves, res.flags)                                          # one pro-rata ratio per owner, from the CI and the move set (priced once)
    res.baseline_add = apply_rmd(res, persona, val, cost, _scale_account, _new_holding, {m.get("account_id") for m in (moves or []) if m.get("type") == "rollover"})          # an RMD is due whatever the client does: taken first, taxed in the baseline
    if res.baseline_add:
        res.events.rmd_taxable = dict(res.rmd_taxable)
        _by = res.rmd_taxable if abs(sum(res.rmd_taxable.values()) - res.baseline_add) < 0.01 else res.baseline_add                 # D166 (M-071): typed `ira` income, owner as recorded
        base = dataclasses.replace(base, ordinary=base.ordinary + res.baseline_add, ret_streams=add_kinds(base.ret_streams, {"ira": _by}))
    for mv in moves or []:
        t = mv.get("type")
        if t in ("annuity_keep", "plan_keep", "keep"):
            res.applied.append({"type": "keep", "target": mv.get("holding_id") or mv.get("account_id")})
            continue
        if t == "annuity_exchange":
            _annuity_exchange(res, mv, persona, val, state, cost, cfg, catalog, base)
        elif t == "rollover":
            _rollover(res, mv, val, cost, cfg)
        elif t == "cash_transfer":
            _cash_transfer(res, mv, val, cost, cfg)
        elif t == "annuity_purchase":
            _annuity_purchase(res, mv, persona, val, state, cost, cfg, catalog)
        elif t == "roth_conversion":
            _roth_conversion(res, mv, persona, val, cost, cfg, base)
        else:
            raise MoveError(["unknown move type: %r" % t])
    for who, nt in res.nontaxable.items():                                                            # the basis that left tax-free with the RMD and the conversions
        if who in res.ratios:
            form8606.settle_basis(res.ci_after, who, res.ratios[who]["basis"], nt)
    # tax of ALL moves together, on the baseline stack (marginal, constraint D32)
    m = marginal(tp, base, res.events)
    res.tax = m
    for k, nm in (("fed_ordinary", "tax_federal_ordinary"), ("fed_preferential", "tax_federal_capital_gain"), ("niit", "tax_niit"), ("state", "tax_state"), ("local", "tax_local"), ("early_penalty", "tax_early_withdrawal_penalty")):
        if abs(m[k]) > 1e-9:
            res.ledger.append({"category": nm, "amount_usd": round(m[k], 4), "rule_id": "tax_model", "basis": "marginal tax of the moves on the persona's baseline", "scope": "moves", "scenario": "base", "flag": None})
    return res


# ------------------------------------------------------------------------------------------------ annuity exchange (1035)
def _annuity_exchange_new(res, mv, persona, val, state, cost, cfg):
    """ T6: a 1035 exchange of a held DEFERRED annuity into a NEW income annuity or FIA / RILA (new_annuities.py). Same exit price as the catalogue exchange (the old contract's own schedule, bonus recapture,
    MVA, forfeited rider reported); the premium of the new contract is what is left; the investment in contract carries over. A contract already paying income (annuitised) cannot be exchanged (Q&A 43)."""
    from . import new_annuities
    ci = res.ci_after
    acct, h = _find_holding(ci, mv["holding_id"])
    why = []
    fa = (acct["account_facts"].get("annuity") or {})
    if h["product_type"] not in ANN:
        why.append("holding %s is not a deferred annuity" % h["holding_id"])
    if fa.get("annuitised") or h["product_type"] == "income_annuity":
        why.append("the contract is annuitised: it cannot be exchanged (Q&A 43)")
    elif fa.get("annuitised") is None and cfg.annuitised_unknown_as != "accumulating":
        why.append("needs_input: annuitised is unknown for %s, so the contract cannot be exchanged (Q&A 43)" % h["holding_id"])
    if acct["scope"] != "in_scope":
        why.append("account %s is out of scope" % acct["account_id"])
    f = float(mv.get("fraction", 1.0))
    if f != 1.0:
        why.append("a partial 1035 exchange is not offered (user 14 Nov, D89): an exchange moves the WHOLE contract")
    if why:
        raise MoveError(why)
    V = h["market_value"]
    ax = _annuity_exit.terms(cost, cfg, acct, h, fa, val, persona)
    rate, free, flags = ax["rate"], ax["free"], list(ax["flags"])
    if free is None:
        free = unknown_free(cfg)
        flags.append("assumed:free-withdrawal share unknown in the CI record, %.0f%% applied (leans against the transition)" % (100 * free))
        flags.append(band_text("free-withdrawal share unknown for %s" % h["holding_id"], cfg, cfg.free_withdrawal_favours, cfg.free_withdrawal_unknown, cfg.free_withdrawal_unknown))
    if h["exit_terms"].get("market_value_adjustment") and not ax["mva_factor"]:
        flags.append("range:market value adjustment on the old contract may add or subtract, not costed")
    inv_for_bonus = fa.get("investment_in_contract")
    bonus_rate = (ax["bonus_frac"] * ((inv_for_bonus if inv_for_bonus is not None else unknown_basis(cfg) * V) / V)) if (ax["bonus_frac"] and V > 0) else 0.0
    flags += contract_flags(fa, h["holding_id"], "exchange", counted=bool(bonus_rate), rider_reported=ax["given_up"] is not None)
    sch_charge = rate * max(0.0, V - free * V)
    bonus_amt = bonus_rate * V
    mva_cost = -ax["mva_factor"] * max(0.0, V - free * V)
    charge = sch_charge + bonus_amt + mva_cost
    premium = V - charge
    inv_old = fa.get("investment_in_contract")
    if inv_old is None:
        inv_old = unknown_basis(cfg) * V
        flags.append("range:annuity investment in contract unknown, %.0f%% of value assumed (carried over to the new contract)" % (100 * unknown_basis(cfg)))
        flags.append(band_text("investment in contract unknown for %s (it is carried to the new contract: no tax now, it decides the tax of a later surrender)" % h["holding_id"], cfg, cfg.basis_favours, cfg.unknown_basis_ratio, cfg.basis_against))
    qualified = acct["account_type"] == "annuity_qualified"
    n = len(res.new_contracts) + 1
    try:
        new_acct, nh, nflags, summary = new_annuities.build(mv, persona, val, state, acct, round(premium, 2), inv_old, "X%d" % n, "exchange_1035", exchange_date=val, qualified=qualified)
    except ValueError as e:
        raise MoveError(list(e.args[0]) if e.args and isinstance(e.args[0], list) else [str(e)])
    ci["accounts"].remove(acct)
    ci["accounts"].append(new_acct)
    new_annuities.stamp_schema(ci)
    res.line("surrender_charge", sch_charge + min(mva_cost, 0.0), "X05", "CI exit_terms schedule on the valuation date (a 1035 exchange does not waive it)%s" % ("; net of a positive market value adjustment" if mva_cost < 0 else ""), h["holding_id"])
    if bonus_amt:
        res.line("bonus_recapture", bonus_amt, "X05", "premium bonus taken back by the insurer on an early exit (synthetic vesting rule, SYNTHETIC_ANNUITY_LONGEVITY)", h["holding_id"])
    if mva_cost > 0:
        res.line("market_value_adjustment", mva_cost, "X05", "negative market value adjustment of the old contract (synthetic Treasury curve history, SYNTHETIC_ANNUITY_LONGEVITY)", h["holding_id"])
    if ax["given_up"]:
        res.value_given_up.append(ax["given_up"])
    flags += nflags + ["assumed:the 1035 exchange is tax-free; basis carries over (surrender charge reduces the gain, not the basis)"]
    res.flags += flags
    res.new_contracts.append({"account_id": new_acct["account_id"], "holding_id": nh["holding_id"], "source_holding_id": h["holding_id"], "fraction": 1.0, "product": summary.get("strategy") or "income annuity",
                              "years": None, "premium": premium, "state": state, **summary})
    res.applied.append({"type": "annuity_exchange", "holding_id": h["holding_id"], "to": summary.get("strategy") or "income annuity", "fraction": 1.0, "charge": charge, "premium": premium, **summary})


def _annuity_exchange(res, mv, persona, val, state, cost, cfg, catalog, base):
    if mv.get("kind") in ("income", "indexed"):                       #  T6: new income annuity / FIA / RILA targets
        return _annuity_exchange_new(res, mv, persona, val, state, cost, cfg)
    ci = res.ci_after
    acct, h = _find_holding(ci, mv["holding_id"])
    why = []
    fa = (acct["account_facts"].get("annuity") or {})
    if h["product_type"] not in ANN:
        why.append("holding %s is not a deferred annuity" % h["holding_id"])
    if fa.get("annuitised") or h["product_type"] == "income_annuity":
        why.append("the contract is annuitised: it cannot be exchanged (Q&A 43)")
    elif fa.get("annuitised") is None and cfg.annuitised_unknown_as != "accumulating":
        why.append("needs_input: annuitised is unknown for %s, so the contract cannot be exchanged (Q&A 43); fill account_facts.annuity.annuitised, or set Config.annuitised_unknown_as='accumulating' to run the disclosed alternative" % h["holding_id"])
    if acct["scope"] != "in_scope":                          # not `transferable_in_kind`: an annuity never moves in kind, a 1035 exchange does not need it (generated CIs: always False)
        why.append("account %s is out of scope" % acct["account_id"])
    years = int(mv["guarantee_years"])
    key = catalog.product_for(mv["product"])
    if key is None:
        why.append("unknown annuity product: %s" % mv["product"])
    f = float(mv.get("fraction", 1.0))
    if f != 1.0:
        why.append("a partial 1035 exchange is not offered (user 14 Nov, D89): an exchange moves the WHOLE contract; to take only part of the money out, surrender part of it (one action)")
    if why:
        raise MoveError(why)
    V = h["market_value"]
    exch = f * V
    ax = _annuity_exit.terms(cost, cfg, acct, h, fa, val, persona)                         #: the CI's own terms, then the synthetic package's defaults, labelled
    rate, free, flags = ax["rate"], ax["free"], ax["flags"]
    if free is None:
        free = unknown_free(cfg)
        flags.append("assumed:free-withdrawal share unknown in the CI record, %.0f%% applied (leans against the transition)" % (100 * free))
        flags.append(band_text("free-withdrawal share unknown for %s" % h["holding_id"], cfg, cfg.free_withdrawal_favours, cfg.free_withdrawal_unknown, cfg.free_withdrawal_unknown))
    else:
        flags.append("assumed:the free-withdrawal share is applied to the exchanged amount against the CURRENT contract value (prior-anniversary value not in the record)")
    if h["exit_terms"].get("market_value_adjustment") and not ax["mva_factor"]:
        flags.append("range:market value adjustment on the old contract may add or subtract, not costed")
    inv_for_bonus = fa.get("investment_in_contract")
    bonus_rate = (ax["bonus_frac"] * ((inv_for_bonus if inv_for_bonus is not None else unknown_basis(cfg) * V) / V)) if (ax["bonus_frac"] and V > 0) else 0.0
    flags += contract_flags(fa, h["holding_id"], "exchange", counted=bool(bonus_rate), rider_reported=ax["given_up"] is not None)
    if bonus_rate:
        flags.append("assumed:bonus recapture COUNTED: %.2f%% of the premium is taken back (vesting by contract year, synthetic (SYNTHETIC_ANNUITY_LONGEVITY v2.1))" % (100 * ax["bonus_frac"]))
    sch_charge = rate * max(0.0, exch - free * V)
    bonus_amt = bonus_rate * exch
    mva_cost = -ax["mva_factor"] * max(0.0, exch - free * V)                                  #  T4: a cost when > 0, a credit (limited to the surrender charge) when < 0
    charge = sch_charge + bonus_amt + mva_cost
    premium = exch - charge
    age = _age(persona["household"]["primary"]["date_of_birth"], val)
    ok, reasons = catalog.check_exchange(key, state, years, premium, age)
    if not ok:
        raise MoveError(reasons)
    sched, sched_note = catalog.schedule(key, state, years)
    base_rate, jumbo = catalog.rates[(key, state, years)]
    prod = catalog.products[key]
    inv_old = fa.get("investment_in_contract")
    if inv_old is None:
        inv_old = unknown_basis(cfg) * V
        flags.append("range:annuity investment in contract unknown, %.0f%% of value assumed (carried over to the new contract)" % (100 * unknown_basis(cfg)))
        flags.append(band_text("investment in contract unknown for %s, as a share of value (it is carried to the new contract: no tax now, it decides the tax of a later surrender)" % h["holding_id"],
                               cfg, cfg.basis_favours, cfg.unknown_basis_ratio, cfg.basis_against))
    carried = inv_old * f
    # ---- the new contract (its own account, annuity block, schedule anchored on the valuation date)
    end = (dt.date.fromisoformat(val) + dt.timedelta(days=int(round(365.25 * years)))).isoformat()
    new_aid = acct["account_id"] + "-X%d" % (len(res.new_contracts) + 1)
    new_acct = copy.deepcopy(acct)
    new_acct["account_id"] = new_aid
    nh = new_acct["holdings"][0]
    nh.update({"holding_id": h["holding_id"] + "-X", "holding_name": ("%s %d-year" % (prod["issuer"] or key, years))[:80], "market_value": round(premium, 2),
               "product_type": "fixed_annuity"})
    nh["product_ref"] = {"ticker": None, "cusip": None, "catalog_id": key}
    nh["lots"] = [dict(nh["lots"][0], lot_id=nh["lots"][0]["lot_id"] + "-X", market_value=round(premium, 2), basis_total=None, basis_status="not_applicable", acquisition_date=None, how_acquired="exchange_1035")]
    nh["exit_terms"] = {"kind": "surrender_charge", "applies_to": "both", "anchor_date": val, "end_date": end, "schedule": [{"from_year": i + 1, "rate": r} for i, r in enumerate(sched)],
                        "free_withdrawal_pct": 0.10, "market_value_adjustment": True}
    nh["performance_source"] = dict(nh["performance_source"], kind="crediting_rate", series_ref=None)
    nfa = copy.deepcopy(fa) if fa else {}
    nfa.update({"annuity_type": "fixed", "qualified": acct["account_type"] == "annuity_qualified", "investment_in_contract": round(carried, 2), "issue_date": val, "annuitised": False,
                "guarantee_period_years": years, "crediting_rate": base_rate, "earlier_1035_exchange_date": val, "state_of_issue": state,
                "bonus_recapture": None, "income_rider_value": None, "guaranteed_payout_rate": None,          # the OLD contract's bonus and rider are forfeited (flagged), never carried to the new plain MVA annuity
                "annual_charges": {"mortality_and_expense": None, "administrative": None, "rider": None, "subaccount": None}})
    nfa.update(blank_annuity_facts())                       # the old contract's bonus, income terms, rider roll-up and index terms are not carried to the new plain MVA contract
    new_acct["account_facts"]["annuity"] = nfa
    new_acct["value"] = round(premium, 2)
    new_acct["advisory_fee"] = {"rate": None, "paid_from_account_id": None}
    new_acct["plan_fee"] = blank_plan_fee()
    if f >= 1.0:
        ci["accounts"].remove(acct)
    else:
        h["market_value"] = round(V * (1 - f), 2)
        for l in h["lots"]:
            l["market_value"] = round(l["market_value"] * (1 - f), 2)
        acct["value"] = round(sum(x["market_value"] for x in acct["holdings"]), 2)
        if fa.get("investment_in_contract") is not None:
            fa["investment_in_contract"] = round(fa["investment_in_contract"] * (1 - f), 2)
        flags.append("assumed:partial 1035 exchange: the 180-day partial-exchange rule (ANN-02) is not checked")
    ci["accounts"].append(new_acct)
    res.line("surrender_charge", sch_charge + min(mva_cost, 0.0), "X05", "CI exit_terms schedule on the valuation date (a 1035 exchange does not waive it)%s" % ("; net of a positive market value adjustment" if mva_cost < 0 else ""), h["holding_id"])
    if bonus_amt:
        res.line("bonus_recapture", bonus_amt, "X05", "premium bonus taken back by the insurer on an early exit (synthetic vesting rule, SYNTHETIC_ANNUITY_LONGEVITY v2.1)", h["holding_id"])
    if mva_cost > 0:
        res.line("market_value_adjustment", mva_cost, "X05", "negative market value adjustment of the old contract (synthetic Treasury curve history, SYNTHETIC_ANNUITY_LONGEVITY v2.1)", h["holding_id"])
    if ax["given_up"]:
        res.value_given_up.append(ax["given_up"])
    flags += ["info:new contract %s %d-year, %s, guaranteed rate %.2f%% (jumbo %.2f%% not used: premium threshold not in the data), surrender schedule %s anchored %s"
              % (key, years, sched_note, 100 * base_rate, 100 * jumbo, ["%.0f%%" % (100 * r) for r in sched], val),
              "assumed:no up-front load on the new MVA fixed annuity (product page: costs are built into the rate); the insurer pays LPL's commission, not the client",
              "assumed:the 1035 exchange is tax-free; basis carries over pro-rata (surrender charge reduces the gain, not the basis)"]
    for need in (persona.get("liquidity") or {}).get("needs") or []:
        if need["years_from_now"] < years and need["amount"] > 0.10 * premium:
            flags.append("liquidity:a $%.0f need in %.0f year(s) exceeds the new contract's penalty-free 10%% inside its %d-year surrender period" % (need["amount"], need["years_from_now"], years))
    res.flags += flags
    res.new_contracts.append({"account_id": new_aid, "holding_id": nh["holding_id"], "source_holding_id": h["holding_id"], "fraction": f, "product": key, "years": years, "premium": premium, "base_rate": base_rate, "jumbo_rate": jumbo, "surrender_schedule": sched, "state": state})
    res.applied.append({"type": "annuity_exchange", "holding_id": h["holding_id"], "to": key, "years": years, "fraction": f, "charge": charge, "premium": premium})


# ------------------------------------------------------------------------------------------------ rollover (employer plan -> IRA at LPL)
def _liquidation_cost(cost, cfg, sym, val_usd, exit_rate_):
    """sale cost INSIDE the plan of one holding: the CI exit_terms charge + (stock/ETF that cannot move in kind) the $30 / 1.5% rule X01/X02. Returns (cost, flag|None).
    A NAV fund with no sourced cost is $0 here and FLAGGED (the plan's own redemption fees are not in the data): unknown is never silently zero."""
    c = exit_rate_ * val_usd
    flag = None
    if sym is not None and cost.known(sym) and cost.kind(sym) in ("us_stock", "reit_stock", "etf", "duplicate_listing_of_IVV"):
        x01 = cost.rule("X01", cfg.scenario)
        c += cost.against_sell_commission(val_usd) if cfg.scenario == "against" else (x01 if x01 is not None else cost.rule("X01", "base"))
    else:
        flag = "range:plan-side liquidation cost of %s is not in the data (NAV fund / unknown product): $0 counted" % (sym or "an unidentified holding")
    return c, flag


def _cash_transfer(res, mv, val, cost, cfg):
    """move cash from a bank SAVINGS account to a taxable brokerage account of the same owner: no cost, no tax (a transfer between the client's own accounts; a wire fee is not modelled).
    The cash arrives as a CASH holding, so it joins the weight base and the weights stage invests it (buy spreads and trade charges are priced there). A CD is refused: early withdrawal."""
    ci = res.ci_after
    src = _find_account(ci, mv.get("from_account_id"))
    opened = None
    try:
        dst = _find_account(ci, mv.get("to_account_id"))
    except MoveError:
        if not mv.get("open_account") or src["account_type"] != "bank_deposit" or not mv.get("to_account_id"):
            raise
        dst = copy.deepcopy(src)                                           # D117 (Q50): the move may OPEN a taxable brokerage account for the cash, same owner, same registration
        dst.update(account_id=mv["to_account_id"], account_type="taxable_brokerage", tax_bucket="taxable", transferable_in_kind=True, holdings=[], value=0.0)
        dst["account_facts"] = dict(dst["account_facts"], bank=None)
        dst["custodian_other_firm"] = False                                # opened at LPL: no outside-firm termination fee (C03) can apply to it
        ci["accounts"].append(dst)
        opened = dst["account_id"]
    why = []
    if src["account_type"] != "bank_deposit":
        why.append("account %s is not a bank deposit account" % src["account_id"])
    if dst["account_type"] != "taxable_brokerage":
        why.append("account %s is not a taxable brokerage account" % dst["account_id"])
    for a in (src, dst):
        if a["scope"] != "in_scope":
            why.append("account %s is out of scope" % a["account_id"])
    if src["owner"] != dst["owner"] and "joint" not in (src["owner"], dst["owner"]):
        why.append("accounts %s and %s have different owners (%s, %s): not a transfer between the client's own accounts" % (src["account_id"], dst["account_id"], src["owner"], dst["owner"]))
    if any(h["product_type"] == "cd" for h in src["holdings"]):
        why.append("account %s holds a CD: early withdrawal and its penalty are not modelled in a cash transfer" % src["account_id"])
    if any(not h["liquidity"]["sellable"] for h in src["holdings"]):
        why.append("account %s holds money that is not sellable now" % src["account_id"])
    has_amt, has_frac = mv.get("amount") is not None, mv.get("fraction") is not None
    if has_amt == has_frac:
        why.append("a cash transfer takes exactly one of amount or fraction")
    v = src["value"]
    amt = mv.get("amount") if has_amt else (mv.get("fraction") or 0.0) * v
    if not isinstance(amt, (int, float)) or isinstance(amt, bool) or not 0.0 < amt <= v + 0.005:
        why.append("transfer amount %r must be above 0 and at most the account value %.2f" % (amt, v))
    if why:
        raise MoveError(why)
    amt = round(min(float(amt), v), 2)
    _scale_account(src, 1.0 - amt / v)
    shim = type("S", (), {"cost": cost})()
    cash = next((h for h in dst["holdings"] if h["product_ref"].get("catalog_id") == "CASH"), None)
    n = sum(len(h["lots"]) for h in dst["holdings"]) + 1
    if cash is None:
        hid = "%s-XFER-CASH" % dst["account_id"]
        cash = _new_holding(shim, CASH, hid, None, [], val)
        cash["holding_name"] = ("cash transferred from %s" % src["account_id"])[:80]
        cash["market_value"] = 0.0
        cash["lots"] = []
        dst["holdings"].append(cash)
    cash["lots"].append({"lot_id": "%s-XFER%d" % (cash["holding_id"], n), "acquisition_date": val, "units": None, "market_value": amt, "basis_total": amt, "basis_status": "known", "how_acquired": "purchase",
                         "donor_basis": None, "gift_date_value": None, "date_of_death_value": None})
    cash["market_value"] = round(cash["market_value"] + amt, 2)
    dst["value"] = round(sum(h["market_value"] for h in dst["holdings"]), 2)
    if opened:
        res.flags.append("assumed:a new taxable brokerage account %s is opened for the cash (same owner and registration as %s); no fee modelled" % (opened, src["account_id"]))
    res.flags.append("assumed:cash transfer %s -> %s of $%.2f is free and untaxed (a transfer between the client's own accounts; no wire fee modelled); the cash is then invested by the weights stage" % (src["account_id"], dst["account_id"], amt))
    res.applied.append({"type": "cash_transfer", "from_account_id": src["account_id"], "to_account_id": dst["account_id"], "amount": amt, "opened_account": bool(opened)})


def _annuity_purchase(res, mv, persona, val, state, cost, cfg, catalog):
    if mv.get("kind") in ("income", "indexed"):                       #  T6: income annuity / FIA / RILA bought from a taxable account or a pre-tax IRA (new_annuities.py)
        from . import new_annuities
        return new_annuities.purchase(res, mv, persona, val, state, _find_account)
    """D113 (Q51): buy a NEW non-qualified catalogue annuity with money from a TAXABLE brokerage account. The move names the account, the product, the guarantee years and the dollar premium.
    Buying is not a taxable event and the engine charges no load (the product page builds its costs into the rate, same as the exchange target). What the move DOES change is the weights stage: the premium
    leaves the portfolio, so the solver must RAISE that cash inside the source account by selling (its spread, trade charges and the tax on any gain are priced there, not here). This move's own cost is
    therefore $0. Refused with a reason: any other source account, a premium above the account value, an unknown or ineligible product (minimum premium, issue age, state), a variable annuity."""
    ci = res.ci_after
    why = []
    src = _find_account(ci, mv.get("from_account_id"))
    if src["account_type"] != "taxable_brokerage":
        why.append("account %s is not a taxable brokerage account: a new non-qualified annuity is funded from taxable money here (an IRA or a plan would be a distribution or a rollover, not a purchase)" % src["account_id"])
    if src["scope"] != "in_scope":
        why.append("account %s is out of scope" % src["account_id"])
    amt = mv.get("amount")
    if not isinstance(amt, (int, float)) or isinstance(amt, bool) or not 0.0 < amt <= src["value"] + 0.005:
        why.append("premium %r must be above 0 and at most the account value %.2f" % (amt, src["value"]))
    years = mv.get("guarantee_years")
    if not isinstance(years, int) or isinstance(years, bool):
        why.append("guarantee_years must be a whole number of years")
    key = catalog.product_for(mv.get("product")) if mv.get("product") else None
    if key is None:
        why.append("unknown annuity product: %s (only the catalogue's fixed MVA annuities can be bought)" % mv.get("product"))
    if why:
        raise MoveError(why)
    amt = round(min(float(amt), src["value"]), 2)
    age = _age(persona["household"]["primary"]["date_of_birth"], val)
    ok, reasons = catalog.check_exchange(key, state, years, amt, age)
    if not ok:
        raise MoveError(reasons)
    sched, sched_note = catalog.schedule(key, state, years)
    base_rate, jumbo = catalog.rates[(key, state, years)]
    prod = catalog.products[key]
    end = (dt.date.fromisoformat(val) + dt.timedelta(days=int(round(365.25 * years)))).isoformat()
    n = len(res.purchases) + 1
    new_aid = "%s-P%d" % (src["account_id"], n)
    hid = "%s-PH" % new_aid
    new_acct = {"account_id": new_aid, "account_type": "annuity_nonqualified", "tax_bucket": "after_tax_deferred_growth", "owner": src["owner"], "registration": src["registration"], "scope": "in_scope",
                "custodian_other_firm": False, "transferable_in_kind": False, "advisory_fee": {"rate": None, "paid_from_account_id": None}, "plan_fee": blank_plan_fee(), "value": amt,
                "account_facts": {"retirement": None, "roth": None, "hsa": None, "bank": None, "education_or_custodial": None, "inherited_ira": None, "equity_compensation": None,
                                  "annuity": {"annuity_type": "fixed", "qualified": False, "investment_in_contract": amt, "issue_date": val, "annuitised": False, "income_start_date": None,
                                              "exclusion_ratio_expected_return": None, "guaranteed_payout_rate": None, "income_rider_value": None, "bonus_recapture": None, "guarantee_period_years": years,
                                              "crediting_rate": base_rate, "annual_charges": {"mortality_and_expense": None, "administrative": None, "rider": None, "subaccount": None},
                                              "owner_annuitant_beneficiary_differ": False, "spousal_continuation": None, "state_of_issue": state, "earlier_1035_exchange_date": None,
                                              "partial_1035_dates": [], "death_benefit": None, **blank_annuity_facts()}}}
    h = {"holding_id": hid, "holding_name": ("%s %d-year" % (prod["issuer"] or key, years))[:80], "product_type": "fixed_annuity", "exposure_class": "annuity", "data_domain": "annuities",
         "product_ref": {"ticker": None, "cusip": None, "catalog_id": key}, "market_value": amt, "units": None,
         "performance_source": {"kind": "crediting_rate", "series_ref": None, "first_date": None, "proxy_label": None, "proxy_reason": None, "distribution_data_tier": None, "data_tier_label": None},
         "costs": {"expense_ratio_gross": None, "expense_ratio_net": None, "fee_12b1": 0.0, "front_load": 0.0, "cost_to_sell_per_trade": 0.0, "cost_to_sell_pct": 0.0, "expense_source": "issuer_page"},
         "exit_terms": {"kind": "surrender_charge", "applies_to": "both", "anchor_date": val, "end_date": end, "schedule": [{"from_year": i + 1, "rate": r} for i, r in enumerate(sched)],
                        "free_withdrawal_pct": 0.10, "market_value_adjustment": True},
         "income": {"trailing_yield": None, "ordinary_interest": None, "ordinary_dividend": None, "qualified_dividend": None, "tax_exempt_interest": None, "tax_exempt_issuer_state": None,
                    "treasury_interest": None, "reit_dividend": None, "capital_gain_distribution": None, "return_of_capital": None, "character_source": "unknown"},
         "liquidity": {"sellable": True, "days_to_sell": 7, "lockup_end_date": None, "redemption_frequency": "other"},
         "tax_flags": {"qsbs": {"flag": False, "issue_date": None, "issuer_gross_assets_at_issue": None}, "qof": blank_qof(), "k1_reporting": False, "collectible": False, "foreign_tax_paid": 0.0, "purchased_within_30_days": False},
         "lots": [{"lot_id": hid + "-L1", "acquisition_date": val, "units": None, "market_value": amt, "basis_total": None, "basis_status": "not_applicable", "how_acquired": "purchase",
                   "donor_basis": None, "gift_date_value": None, "date_of_death_value": None}]}
    new_acct["holdings"] = [h]
    ci["accounts"].append(new_acct)
    flags = ["info:new contract %s %d-year bought from %s, %s, guaranteed rate %.2f%%, surrender schedule %s anchored %s" % (key, years, src["account_id"], sched_note, 100 * base_rate, ["%.0f%%" % (100 * r) for r in sched], val),
             "assumed:no up-front load on the new MVA fixed annuity (product page: costs are built into the rate); the insurer pays the commission, not the client",
             "assumed:buying the annuity is not a taxable event; the $%.2f premium is raised by SALES in %s and the tax on their gains is priced in the weights stage (this move's own cost is $0)" % (amt, src["account_id"]),
             "assumed:investment in contract of the new annuity = the premium; owner and registration follow the source account"]
    for need in (persona.get("liquidity") or {}).get("needs") or []:
        if need["years_from_now"] < years and need["amount"] > 0.10 * amt:
            flags.append("liquidity:a $%.0f need in %.0f year(s) exceeds the new contract's penalty-free 10%% inside its %d-year surrender period" % (need["amount"], need["years_from_now"], years))
    res.flags += flags
    res.purchases.append({"account_id": src["account_id"], "new_account_id": new_aid, "holding_id": hid, "amount": amt, "product": key, "years": years, "base_rate": base_rate})
    res.applied.append({"type": "annuity_purchase", "from_account_id": src["account_id"], "to": key, "years": years, "premium": amt, "holding_id": hid})


def _rollover(res, mv, val, cost, cfg):
    """in kind when the plan is transferable_in_kind, else LIQUIDATE-AND-ROLL: every holding is sold inside the plan (no tax: pre-tax to pre-tax), the cash is rolled
    to a rollover IRA at LPL and the weights stage invests it. Both need a separation date (constraint 5) and refuse employer stock (net unrealised appreciation decision)."""
    ci = res.ci_after
    a = _find_account(ci, mv["account_id"])
    why = []
    if a["account_type"] not in PLAN_TYPES:
        why.append("account %s is not an employer plan" % a["account_id"])
    if a["scope"] != "in_scope":
        why.append("account %s is out of scope" % a["account_id"])
    ret = a["account_facts"].get("retirement") or {}
    if not ret.get("separation_date") and a["account_type"] != "plan_401k_roth":
        why.append("no separation date in the record: a rollover out of an employer plan is not permitted (constraint 5)")
    if a["account_type"] == "plan_401k_roth":
        rf = a["account_facts"].get("roth") or {}
        if not rf:
            why.append("Roth 401(k) without a roth fact block")
    es = ret.get("employer_stock")
    if es and (es.get("value") or 0) > 0:
        why.append("the plan holds employer stock: the net-unrealised-appreciation choice is not modelled, no rollover costed")
    for h in a["holdings"]:
        if not h["liquidity"]["sellable"] or (h["liquidity"]["lockup_end_date"] and h["liquidity"]["lockup_end_date"] > val):
            why.append("holding %s is not sellable / locked: the plan cannot be rolled over now" % h["holding_id"])
    if why:
        raise MoveError(why)
    roth = a["account_type"] == "plan_401k_roth"
    in_kind = a.get("transferable_in_kind") is not False
    a["account_type"] = "roth_ira" if roth else "rollover_ira"
    a["tax_bucket"] = "tax_free" if roth else "tax_deferred"
    a["plan_fee"] = blank_plan_fee()                 # the IRA at LPL has no workplace-plan fee (the plan's own yearly fee ends with the plan; it is an ongoing cost, not a transition cost)
    if not in_kind:
        total_cost, flags = 0.0, set()
        for h in a["holdings"]:
            sym = h["product_ref"]["ticker"]
            rate, rf_ = cost.exit_rate(h["exit_terms"], val, cfg.scenario)
            c, fl = _liquidation_cost(cost, cfg, sym, h["market_value"], rate)
            total_cost += c
            if fl:
                flags.add(fl)
            flags.update(split_flags(rf_))
        proceeds = max(a["value"] - total_cost, 0.0)
        res.line("trade_charge", total_cost, "X01/X02+exit_terms", "liquidate-and-roll: every holding of the plan sold inside the plan (stocks/ETFs that cannot move in kind: $30 or 1.5%)", a["account_id"])
        res.flags += sorted(flags)
        res.flags.append("assumed:liquidate-and-roll: the plan is not transferable in kind, so it is sold inside the plan (untaxed) and the cash is rolled to a rollover IRA at LPL; the weights stage invests it")
        shim = type("S", (), {"cost": cost})()
        hid = "%s-CASH" % a["account_id"]
        h = _new_holding(shim, CASH, hid, None, [], val)
        h["holding_name"] = ("cash from the sale of %s" % a["account_id"])[:80]
        h["market_value"] = round(proceeds, 2)
        h["lots"] = [{"lot_id": hid + "-L1", "acquisition_date": None, "units": None, "market_value": round(proceeds, 2), "basis_total": None, "basis_status": "not_applicable", "how_acquired": "other",
                      "donor_basis": None, "gift_date_value": None, "date_of_death_value": None}]
        a["holdings"] = [h]
        a["value"] = round(proceeds, 2)
    if a.get("custodian_other_firm"):
        fee = cost.termination_fee()
        res.line("account_fee", fee, "C03", "outside-firm retirement account moved to LPL (PROXY schedule)", a["account_id"])
        _scale_account(a, 1 - fee / max(a["value"], 1e-9))
        a["custodian_other_firm"] = False
    a["transferable_in_kind"] = True
    res.flags.append("assumed:direct rollover (no 20% withholding, no 60-day risk); plan menus not modelled")
    res.applied.append({"type": "rollover", "account_id": a["account_id"], "route": "in_kind" if in_kind else "liquidate_and_roll"})


# ------------------------------------------------------------------------------------------------ Roth conversion (pro-rata rule)
def _roth_conversion(res, mv, persona, val, cost, cfg, base):
    ci = res.ci_after
    a = _find_account(ci, mv["account_id"])
    why = []
    if a["account_type"] not in PRETAX_IRA:
        why.append("account %s is %s: a conversion needs a pre-tax IRA (roll an employer plan over first)" % (a["account_id"], a["account_type"]))
    if a["scope"] != "in_scope":
        why.append("account is out of scope")
    amount = float(mv.get("amount", mv.get("fraction", 0) * a["value"]))
    if not (0 < amount <= a["value"]):                                      # D141: written so that NaN fails too (`amount <= 0 or amount > value` is False for NaN: stress round 3 pilot, seed 30000693, priced a Roth conversion of NaN)
        why.append("conversion amount %s is outside (0, account value %.2f]" % (("%.2f" % amount) if amount == amount else "nan", a["value"]))
    if why:
        raise MoveError(why)
    who = form8606.owner_of(a)
    ratio_ = (res.ratios.get(who) or {}).get("ratio", 0.0)                                            # Form 8606: the owner's ONE ratio (see form8606.py); the prior-year balance is never used
    nontaxable = amount * ratio_
    res.nontaxable[who] = res.nontaxable.get(who, 0.0) + nontaxable
    taxable = amount - nontaxable
    fee = cost.rule("C05", "base")
    res.line("account_fee", fee, "C05", "Roth conversion fee (LPL schedule)", a["account_id"])
    # the converted value moves IN KIND (pro-rata slice of every holding) into a NEW Roth IRA, net of the fee taken from the source account
    new = copy.deepcopy(a)
    share = amount / a["value"]
    n_roth = sum(1 for x in ci["accounts"] if x["account_id"].startswith(a["account_id"] + "-R")) + 1
    new["account_id"] = "%s-R%d" % (a["account_id"], n_roth)
    for h in new["holdings"]:                          # ids must stay unique in the record (the source account keeps its own holdings after a partial conversion)
        h["holding_id"] = "%s-R%d" % (h["holding_id"], n_roth)
        for l in h["lots"]:
            l["lot_id"] = "%s-R%d" % (l["lot_id"], n_roth)
    new["account_type"], new["tax_bucket"] = "roth_ira", "tax_free"
    new["account_facts"] = dict(new["account_facts"], retirement=None,
                                roth={"first_contribution_year": int(val[:4]), "conversions": [{"year": int(val[:4]), "amount": round(amount, 2)}], "distributions_this_year": {"amount": None, "taxable_part": None}})
    _scale_account(new, share)
    new["advisory_fee"] = {"rate": None, "paid_from_account_id": None}
    new["plan_fee"] = blank_plan_fee()
    new["custodian_other_firm"] = False              # the Roth is created at LPL: an outside-firm transfer fee is charged ONCE, on the source account
    new["transferable_in_kind"] = True
    outside = bool(a.get("custodian_other_firm"))
    if share >= 1 - 1e-9:
        # the whole account is converted: the source disappears; the fee (and the outside-firm transfer fee, charged here because the weights stage will not see the source) come out of the Roth
        extra = fee + (cost.termination_fee() if outside else 0.0)
        if outside:
            res.line("account_fee", cost.termination_fee(), "C03", "outside-firm retirement account fully converted and moved to LPL (PROXY schedule)", a["account_id"])
        _scale_account(new, 1 - extra / max(new["value"], 1e-9))
        ci["accounts"].remove(a)
    else:
        _scale_account(a, 1 - share)
        if a["value"] > fee:
            _scale_account(a, 1 - fee / a["value"])
    ci["accounts"].append(new)
    res.events.ordinary += taxable
    res.events.ret_kinds.setdefault("roth_conversion", {})[who] = res.events.ret_kinds.get("roth_conversion", {}).get(who, 0.0) + taxable      # D166 (M-071): a conversion is its own kind (IL, MS, PA name it), owner known
    res.flags.append("assumed:the conversion tax is a fixed cash due that the weights stage pays out of the portfolio, in the order taxable account, pre-tax distribution (with its own tax), Roth only from 59.5 and only when nothing else can pay (D63; `Config.roth_last_price` sets how strict); the conversion itself is not reduced by withholding")
    res.flags.append("assumed:the converted amount starts a new 5-year clock; the conversion is added to the baseline income stack")
    res.applied.append({"type": "roth_conversion", "account_id": a["account_id"], "amount": amount, "taxable": taxable, "pro_rata_ratio": ratio_})
