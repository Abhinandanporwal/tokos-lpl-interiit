"""Retirement projection engine: one public call, project.

Design: PLAN.md, WITHDRAWAL_PLAN.md, INTERFACES.md. Every rule has an ID in ASSUMPTIONS.md (RE-n).
All money is in 2026 dollars (RE-12); results also carry labelled nominal figures (RE-74).
Built so far: build stages 1 to 5 (inputs, yearly loop on a fixed-rate path, working years, the static
withdrawal plan with the forced rules, the excluded-wealth pool) and the link to the real tax engine (tax_real.py).
Tax comes only from that engine (RE-93); "none" exists solely so that hand-checkable tests can switch tax off.
"""
import calendar
import copy
import datetime
import hashlib
import importlib.util
import json
import math
import pathlib

from . import flag_summary, fastcopy, annuity_model, fund_layer, horizon_rule as _hr, price_models, rebalance, state_fund_tax as SFT, synth_link as _sl, taxdata

ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE_VERSION = "retirement-engine (3 Dec 2026)"
PENALISED_KINDS = ("annuity_nonqualified", "tax_deferred", "roth")
CONTRIBUTION_TARGET = {  # persona contribution line -> (account type, reduces taxable wages?)
    "traditional_401k": ("plan_401k_traditional", True), "roth_401k": ("plan_401k_roth", False),
    "traditional_ira": ("traditional_ira", True), "roth_ira": ("roth_ira", False), "taxable_savings": ("taxable_brokerage", False),
    "employer_match": ("plan_401k_traditional", None), "sep_or_solo_401k": ("sep_ira", True), "simple_ira": ("simple_ira", True),
    "hsa": ("hsa", True),
}
INTEREST_CLASSES = ("bonds_nominal", "tips", "cash_and_t_bills", "bank_deposit_cd")


# ----------------------------------------------------------------------------------------------- inputs
def load_json(path):
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))


def load_settings(overrides=None):
    s = {k: v for k, v in load_json(ROOT / "config" / "settings.json").items() if not k.startswith("_")}
    over = dict(overrides or {})
    if isinstance(over.get("rebalancing"), dict) and isinstance(s.get("rebalancing"), dict):    # a partial override keeps the other rebalancing values
        over["rebalancing"] = rebalance.deep_merge(s["rebalancing"], over["rebalancing"])
    s.update(over)
    return s


def validate(persona, portfolio):
    """Problems found by the supplied schemas and the supplied CI rules. Empty list = valid."""
    from jsonschema import Draft202012Validator
    out = []
    for label, record, schema_path in (("persona", persona, ROOT / "inputs/PERSONAS_FINAL/schema/persona.schema.json"),
                                       ("portfolio", portfolio, ROOT / "inputs/CI_FINAL/schema/ci.schema.json")):
        v = Draft202012Validator(load_json(schema_path), format_checker=Draft202012Validator.FORMAT_CHECKER)
        out += ["%s /%s: %s" % (label, "/".join(str(p) for p in e.path), e.message[:140]) for e in v.iter_errors(record)]
    spec = importlib.util.spec_from_file_location("ci_rules", ROOT / "inputs/CI_FINAL/validators/rules.py")
    rules = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rules)
    if not out:
        out += ["portfolio rule: " + p for p in rules.check(portfolio, persona)]
    return out


SPENDING_MODES = ("withdrawal_rate", "income_need")      #  (RE-172): two independent ways to set the yearly amount


def missing_inputs(persona, spending_mode="withdrawal_rate"):
    """Fields the projection cannot run without. Unknown is never zero: a missing one stops the run."""
    ret = persona["retirement"]
    need = [("/household/filing_status", persona["household"].get("filing_status")),
            ("/household/primary/date_of_birth", persona["household"]["primary"].get("date_of_birth")),
            ("/retirement/income_need/annual_amount", (ret.get("income_need") or {}).get("annual_amount")) if spending_mode == "income_need" else
            ("/retirement/withdrawal_rate", ret.get("withdrawal_rate")),
            ("/retirement/withdrawal_start_age", persona["retirement"].get("withdrawal_start_age"))]
    if persona["household"].get("spouse"):
        need.append(("/household/spouse/date_of_birth", persona["household"]["spouse"].get("date_of_birth")))
    return [path for path, value in need if value is None]


def _date(s):
    return datetime.date.fromisoformat(s) if s else None


def _hash(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode("utf-8")).hexdigest()[:16]


# ----------------------------------------------------------------------------------------------- state
def _account_kind(a):
    if a["tax_bucket"] == "taxable":
        return "taxable"
    if a["account_type"] == "annuity_nonqualified":
        return "annuity_nonqualified"
    if a["tax_bucket"] == "tax_deferred":
        return "tax_deferred"
    if a["account_type"] in ("roth_ira", "plan_401k_roth"):
        return "roth"
    return "other_tax_free"            # health savings, education accounts, inherited Roth: never drawn (RE-42, RE-26)


def build_state(persona, ci, fee_for_unstated=None):
    people = {}
    for who in ("primary", "spouse"):
        p = persona["household"].get(who)
        if p:
            people[who] = {"dob": _date(p["date_of_birth"]), "retirement_age": p.get("retirement_age"),
                           "employment_status": p.get("employment_status"), "earned": p.get("earned_income") or {},
                           "social_security": p.get("social_security") or {}, "contributions": p.get("contributions") or {}}
    accounts = []
    fee_eligible = {"taxable_brokerage", "traditional_ira", "rollover_ira", "sep_ira", "simple_ira", "roth_ira", "inherited_ira", "inherited_roth_ira", "utma_ugma"}
    for a in ci["accounts"]:
        kind = _account_kind(a)
        ann = a["account_facts"].get("annuity")
        ret = a["account_facts"].get("retirement") or {}
        roth = a["account_facts"].get("roth") or {}
        holdings = []
        for h in a["holdings"]:
            costs = h["costs"]
            er = costs["expense_ratio_net"] if costs["expense_ratio_net"] is not None else costs["expense_ratio_gross"]
            lots = None
            if kind == "taxable":
                lots = [{"value": float(l["market_value"]), "basis": float(l["basis_total"]) if l["basis_total"] is not None else 0.0,
                         "basis_known": l["basis_status"] == "known", "acquired": _date(l["acquisition_date"])} for l in h["lots"]]
            holdings.append({"id": h["holding_id"], "cls": h["exposure_class"], "product_type": h["product_type"], "value": float(h["market_value"]),
                             "ticker": (h.get("product_ref") or {}).get("ticker"),
                             "collectible": bool(h["product_type"] == "gold_spot" or (h.get("tax_flags") or {}).get("collectible") or _ticker_collectible((h.get("product_ref") or {}).get("ticker"))),
                             "cost_to_sell_per_trade": costs.get("cost_to_sell_per_trade"),
                             "product_key": ((h.get("product_ref") or {}).get("ticker") or (h.get("product_ref") or {}).get("cusip")
                                             or (h.get("product_ref") or {}).get("catalog_id") or ("name:" + str(h.get("holding_name") or h["holding_id"]))),   #: the same product in two portfolios = the same own-risk shocks
                             "cost_to_sell_pct": costs.get("cost_to_sell_pct"),
                             "lots": lots, "expense_ratio": er, "income_yield": h["income"].get("trailing_yield"),
                             "income_shares": {k: h["income"].get(k) for k in ("ordinary_interest", "ordinary_dividend", "qualified_dividend",
                                                                             "tax_exempt_interest", "treasury_interest", "reit_dividend", "capital_gain_distribution")},
                             "exit": h["exit_terms"],
                             "synth": annuity_model.terms_for(a, h, persona.get("valuation_date"), persona) if ann else None})       #: completed contract terms (synthetic package)
        scheduled = bool(ann and (ann.get("income_start_age") is not None or ann.get("income_start_date") or ann.get("annuitised")))
        advisory_rate = a["advisory_fee"]["rate"]
        if advisory_rate is None and fee_for_unstated is not None and a.get("scope", "in_scope") == "in_scope" and a["account_type"] in fee_eligible:
            advisory_rate = float(fee_for_unstated)
        accounts.append({
            "id": a["account_id"], "type": a["account_type"], "kind": kind, "owner": a["owner"], "scope": a["scope"], "holdings": holdings,
            "advisory_rate": advisory_rate, "advisory_paid_from": a["advisory_fee"]["paid_from_account_id"],
            "plan_fee_rate": a["plan_fee"]["rate"], "plan_fee_amount": a["plan_fee"]["annual_amount"],
            "annuity": ann, "annuity_scheduled": scheduled, "annuity_paying": None,
            "investment": float(ann["investment_in_contract"]) if ann and ann.get("investment_in_contract") is not None else None,
            "after_tax_basis": float(ret.get("after_tax_basis") or 0.0), "prior_year_end_balance": ret.get("prior_year_end_balance"),
            "roth_first_year": roth.get("first_contribution_year"),
        })
    for acc in accounts:                                            #: a deferred income contract with no stated amount is priced on the valuation date
        acc["deferred_income_nominal"] = _deferred_income(acc, people, persona)
    for acc in accounts:                                            #  R4: the guaranteed lifetime income of an income rider, paid once the account is empty
        acc["glwb"] = _glwb(acc, people, persona)
    return {"people": people, "accounts": accounts, "excluded": float(ci["wealth_reconciliation"]["excluded_value"])}


def _ticker_collectible(ticker):
    if not ticker:
        return False
    try:
        import sys
        ep = str(ROOT / "tax_engine")
        if ep not in sys.path:
            sys.path.insert(0, ep)
        from annual_tax.collectibles_tags import is_collectible
        return is_collectible(ticker, levels=("documented", "product_type_only"))
    except Exception:
        return False


def _deferred_income(acc, people, persona):
    """: the yearly income (level in dollars) of a held DEFERRED income contract whose income amount is not stated: its value on the valuation date is
    the present value of that income; income = value x the payout rate of a NEW deferred contract on that date (its premium load included, so the held
    contract is never valued above what the market would pay for the same income). The synthetic
    package prices the factor (interest curve of the day, annuitant mortality, the deferral and a joint life when the payout is joint). None otherwise."""
    ann = acc.get("annuity") or {}
    if ann.get("annuity_type") != "deferred_income" or ann.get("annual_income_amount") is not None or ann.get("annuitised") or ann.get("income_start_age") is None or not _sl.available():
        return None
    who = ann.get("annuitant") if ann.get("annuitant") in people else "primary"
    vd = _date(persona["valuation_date"])
    age0 = _years_between(people[who]["dob"], vd)
    defer = max(0, int(round(float(ann["income_start_age"]) - age0)))
    value = sum(float(h["value"]) for h in acc["holdings"])
    if value <= 0:
        return None
    try:
        joint = None
        if ann.get("payout_option") == "joint_and_survivor":
            other = "spouse" if who == "primary" else "primary"
            joint = _years_between(people[other]["dob"], vd) if other in people else None
        rate = _sl.synth().income.payout_rate(persona["valuation_date"], age0, joint_age=joint, survivor_pct=float(ann.get("survivor_percent") or 1.0), defer_years=defer)
        return float(value) * float(rate) if rate and 0 < rate < 1 else None       # the NEW-contract rate (with the premium load): never above what the market pays
    except Exception:
        return None


def _glwb(acc, people, persona):
    """ R4: a held variable or indexed annuity with a guaranteed lifetime withdrawal benefit (income rider) keeps paying after its account value is exhausted.
    -> {'first_age', 'income_nominal', 'who',...} or None (no rider, or no package). income = benefit base at the first withdrawal age x the rider's payout rate at that age
    (the contract's own table first, else the package's family table, less the joint reduction for a joint payout). The benefit base is the stated income_rider_value (else the account
    value) rolled up simply at the stated rate (else the family's) until the first withdrawal age or the end of the roll-up. LEVEL dollars (a rider does not index). The benefit base
    is NOT reduced by the household's own withdrawals above the rider's limit (the engine does not model the rider's excess-withdrawal rule): a simplification, flagged."""
    ann = acc.get("annuity") or {}
    if acc.get("annuity_scheduled") or ann.get("annuity_type") not in ("variable", "fixed_indexed", "index_linked") or not _sl.available():
        return None
    ch = (ann.get("annual_charges") or {}).get("rider")
    bb0 = ann.get("income_rider_value")
    if not ((bb0 or 0) > 0 or (ch or 0) > 0):
        return None
    try:
        S = _sl.synth()
        who = ann.get("annuitant") if ann.get("annuitant") in people else "primary"
        vd = _date(persona["valuation_date"])
        age0 = _years_between(people[who]["dob"], vd)
        fam = S.glwb.family_of(ann.get("annuity_type"))
        f = S.cfg.c["glwb_families"][fam]
        value = sum(float(h["value"]) for h in acc["holdings"])
        bb0 = float(bb0) if (bb0 or 0) > 0 else value
        first_age = max(float(ann.get("income_start_age") or age0), float(f["earliest_age"]), age0)
        iss = _date(ann.get("issue_date"))
        left = max(0.0, float(f["rollup_years"]) - (_years_between(iss, vd) if iss else 0.0))
        if ann.get("rider_rollup_end_age") is not None:
            left = max(0.0, float(ann["rider_rollup_end_age"]) - age0)
        rate_up = float(ann["rider_rollup_rate"]) if ann.get("rider_rollup_rate") is not None else float(f["rollup_simple"])
        bb = bb0 * (1.0 + rate_up * min(max(first_age - age0, 0.0), left))
        joint = None
        if ann.get("payout_option") == "joint_and_survivor":
            other = "spouse" if who == "primary" else "primary"
            joint = _years_between(people[other]["dob"], vd) if other in people else None
        wr = S.glwb.withdrawal_rate(first_age, joint is not None, fam, ann.get("payout_rate_by_age") or None)
        if wr is None or not (0.0 < float(wr) <= 0.15):
            return None
        return {"who": who, "first_age": first_age, "income_nominal": float(bb) * float(wr), "benefit_base": float(bb), "rate": float(wr), "family": fam}
    except Exception:
        return None


def _value(acc):
    return sum(h["value"] for h in acc["holdings"])


def _drawable(acc):
    return acc["scope"] != "restricted" and acc["kind"] in ("taxable", "annuity_nonqualified", "tax_deferred", "roth") \
        and not acc["annuity_scheduled"] and acc["type"] not in ("inherited_ira", "inherited_roth_ira")


def _owner_person(st, owner):
    return st["people"].get(owner) or st["people"]["primary"]         # joint and trust accounts follow the primary person's age


def _years_between(d0, d1):
    return (d1 - d0).days / 365.25


# ----------------------------------------------------------------------------------------------- moving money
def _sell_lots(h, amount, ctx, tax_treatment, sale_date, lot_order="oldest_first"):
    """Sells `amount` of one taxable holding lot by lot and records the gain in ctx['facts'] (long or short term by the SALE date).
    lot_order: 'oldest_first' (RE-28) or 'highest_basis_first' (lowest gain per dollar first, RE-146). Used by withdrawals and by rebalancing.
    The holding's own value is changed by the caller."""
    f = ctx["facts"]
    if lot_order == "highest_basis_first":
        key = lambda l: -(l["basis"] / l["value"] if l["value"] > 0 else 0.0)
    elif lot_order == "oldest_first":
        key = lambda l: (l["acquired"] is None, l["acquired"] or datetime.date.max)
    else:
        raise ValueError("lot order %r is not known (oldest_first or highest_basis_first)" % lot_order)
    left = amount
    for lot in sorted(h["lots"], key=key):
        if left <= 1e-9:
            break
        sold = min(left, lot["value"])
        if lot["value"] <= 0:
            continue
        basis_sold = lot["basis"] * sold / lot["value"]
        if tax_treatment:
            gain = sold - basis_sold
            long_term = lot["acquired"] is None or (sale_date - lot["acquired"]).days > 365
            if long_term and h.get("collectible"):
                f["collectibles_gain"] += gain
            else:
                f["long_term_gain" if long_term else "short_term_gain"] += gain
            if not lot["basis_known"]:
                ctx["flags"].add("a lot with unknown cost basis was sold: its basis was taken as nothing, which overstates the gain")
            if lot["acquired"] is None:
                ctx["flags"].add("a lot with no purchase date was sold: treated as held more than a year")
        lot["value"] -= sold
        lot["basis"] -= basis_sold
        left -= sold


def _take_from_account(acc, amount, ctx, tax_treatment=True):
    """Removes `amount` from the account, each holding in proportion to its value, oldest lot first (RE-28).
    Records the tax facts of the withdrawal in ctx['facts'] when tax_treatment is True. Returns what was taken."""
    total = _value(acc)
    amount = min(amount, total)
    if amount <= 0 or total <= 0:
        return 0.0
    f, jan1 = ctx["facts"], ctx["jan1"]
    split = rebalance.sell_split(ctx["state"], acc, amount, ctx["steer_targets"]) if ctx.get("steer_targets") and rebalance.tradable(acc) else None
    for h in acc["holdings"]:
        x = split[h["id"]] if split is not None else amount * h["value"] / total
        if acc["kind"] == "taxable":
            _sell_lots(h, x, ctx, tax_treatment, jan1, ctx.get("withdrawal_lot_order", "oldest_first"))
        h["value"] -= x
    if not tax_treatment:
        return amount
    person = _owner_person(ctx["state"], acc["owner"])
    early = _years_between(person["dob"], jan1) < taxdata.early_withdrawal()["age"]

    def penalised(kind, base):
        f["early_withdrawal_base"] += base
        f["early_events"].append({"kind": kind, "birth_date": person["dob"].isoformat(), "amount": base})

    if acc["kind"] == "tax_deferred":
        share = min(acc["after_tax_basis"] / total, 1.0) if total > 0 else 0.0
        taxable = amount * (1 - share)
        acc["after_tax_basis"] -= amount * share
        f["tax_deferred_withdrawals_taxable"] += taxable
        _stream(f, "ira" if "ira" in acc["type"] else "employer_plan", acc["owner"], taxable)          #: an IRA type is `ira`; a 401(k), 403(b) or 457 draw is `employer_plan` (the rules treat it like an IRA, and like a pension in Connecticut)
        if early:
            penalised("ira_distribution", taxable)
            ctx["flags"].add("a tax-deferred account was drawn before age 59 and a half: the 10% additional tax was applied, no exception modelled (RE-43)")
    elif acc["kind"] == "roth":
        five_years = acc["roth_first_year"] is None or ctx["year"] - acc["roth_first_year"] >= 5
        if acc["roth_first_year"] is None:
            ctx["flags"].add("a Roth account has no first-contribution year: the five-year condition was taken as met")
        if early or not five_years:
            f["roth_withdrawals_taxable"] += amount
            if early:
                penalised("roth_distribution", amount)
            ctx["flags"].add("a Roth account was drawn before its withdrawals qualify: the whole amount was taxed and penalised, which overstates (RE-44)")
    elif acc["kind"] == "annuity_nonqualified":
        gain_available = max(total - (acc["investment"] or 0.0), 0.0)
        if acc["investment"] is None:
            ctx["flags"].add("a non-qualified annuity has no investment figure: the whole withdrawal was taxed as income")
        taxable = min(amount, gain_available)                       # gain comes out first
        acc["investment"] = max((acc["investment"] or 0.0) - (amount - taxable), 0.0)
        f["annuity_income_taxable"] += taxable
        if early:
            penalised("annuity_withdrawal", taxable)
        charge = _surrender_charge(acc, amount, total, jan1)
        if charge > 0:
            _take_from_account(acc, charge, ctx, tax_treatment=False)
            ctx["costs"] += charge
            ctx["flags"].add("a holding inside its surrender period was drawn: the surrender charge was applied (RE-29)")
    return amount


def _in_surrender(acc, jan1):
    return any(h["exit"]["kind"] == "surrender_charge" and h["exit"]["end_date"] and _date(h["exit"]["end_date"]) > jan1 for h in acc["holdings"])


def _surrender_charge(acc, amount, total, jan1):
    for h in acc["holdings"]:
        ex = h["exit"]
        if ex["kind"] == "surrender_charge" and ex["end_date"] and _date(ex["end_date"]) > jan1 and ex["anchor_date"]:
            contract_year = int(_years_between(_date(ex["anchor_date"]), jan1)) + 1
            rate = 0.0
            for step in ex["schedule"]:
                if step["from_year"] <= contract_year:
                    rate = step["rate"]
            free = (ex["free_withdrawal_pct"] or 0.0) * total
            return rate * max(amount - free, 0.0)
    return 0.0


def _add_to_account(acc, amount, jan1, steer=None):
    """Puts money into an account, spread over its holdings in proportion to their value (steer = (state, targets): underweight classes first, RE-141)."""
    total = _value(acc)
    n = len(acc["holdings"])
    split = rebalance.buy_split(steer[0], acc, amount, steer[1]) if steer and rebalance.tradable(acc) else None
    for h in acc["holdings"]:
        x = split[h["id"]] if split is not None else amount * (h["value"] / total if total > 0 else 1.0 / n)
        h["value"] += x
        if acc["kind"] == "taxable":
            h["lots"].append({"value": x, "basis": x, "basis_known": True, "acquired": jan1})


def _withdrawal_groups(st, ctx, settings):
    """The fixed order in which pools are drawn this year (RE-40), as groups; a group is drawn in proportion to size.
    The plan sees balances, ages and contract dates only: never prices or returns (RE-27, RE-38)."""
    order, jan1 = settings["pool_order"], ctx["jan1"]
    sources = []
    if st["excluded"] > 0:
        sources.append(((False, order.index("excluded") if settings["withdrawal_plan"] == "ordered" else 0, False), "excluded", None))
    for acc in st["accounts"]:
        if not _drawable(acc) or _value(acc) <= 0:
            continue
        person = _owner_person(st, acc["owner"])
        penalised = acc["kind"] in PENALISED_KINDS and _years_between(person["dob"], jan1) < taxdata.early_withdrawal()["age"]   # RE-43
        rank = order.index(acc["kind"]) if settings["withdrawal_plan"] == "ordered" else 0
        sources.append(((penalised, rank, _in_surrender(acc, jan1)), acc["kind"], acc))
    groups = {}
    for key, kind, acc in sources:
        groups.setdefault(key, []).append((kind, acc))
    return [groups[k] for k in sorted(groups)]


def _draw(st, need, ctx, settings):
    """Draws `need` from the pools. Returns (delivered, {pool: amount})."""
    by_pool, delivered = {}, 0.0
    for group in _withdrawal_groups(st, ctx, settings):
        left = need - delivered
        if left <= 1e-6:
            break
        balances = [st["excluded"] if acc is None else _value(acc) for _, acc in group]
        total = sum(balances)
        take = min(left, total)
        for (kind, acc), bal in zip(group, balances):
            x = take * bal / total
            if acc is None:
                st["excluded"] -= x
                ctx["facts"]["excluded_wealth_withdrawals"] += x          # whole amount ordinary income (RE-5)
                ctx["flags"].add("excluded wealth was withdrawn: taxed in full as ordinary income, an assumption that overstates tax (RE-5)")
            else:
                x = _take_from_account(acc, x, ctx)
            by_pool[kind] = by_pool.get(kind, 0.0) + x
            delivered += x
    return delivered, by_pool


def _grow(st, scen, returns, infl, settings, ctx, frac, income_date, deflate):
    """Grows every holding by one period's returns (the price model's real returns; the engine never asks how they were made). Returns the investment income paid
    in taxable accounts. frac = the part of a year the period covers (1.0 = a whole year: the original single step; 1/12 = a month): fund fee and income yield are
    scaled by it. deflate: lose the year's inflation from cost bases now (a whole-year step) or later at year end (monthly steps, RE-151)."""
    income_total = 0.0
    f = ctx["facts"]
    for acc in st["accounts"]:
        ann = acc["annuity"]
        for h in acc["holdings"]:
            if h["value"] <= 0:
                continue
            rate = None
            g = annuity_model.growth(acc, h, returns, infl, frac, ctx, ctx.get("fl_step", 0)) if ann is not None else None     #: fixed / indexed / variable contracts
            if g is not None and not isinstance(g, tuple):
                h["value"] *= 1 + g
                continue
            va_drag = g[1] if isinstance(g, tuple) else 0.0
            if ann is not None:
                rate = ann.get("crediting_rate") if ann.get("crediting_rate") is not None else ann.get("guaranteed_minimum_crediting_rate")
            #  (21 Nov 2026): a contract without a rate is not always an error: a VARIABLE annuity grows with the asset classes of its sub-accounts; an income contract (immediate or deferred income) does not grow
            variable_by_class = ann is not None and rate is None and ann.get("annuity_type") == "variable" and h["cls"] in returns
            if ann is not None and not variable_by_class:
                if rate is None and ann.get("annuity_type") in ("immediate_income", "deferred_income"):
                    rate = 0.0
                    ctx["flags"].add("income annuity contract %s does not grow: its value was held level (nominal) until its income starts (V9)" % acc["id"])
                if rate is None:
                    raise ValueError("annuity account %s (type %s) has no crediting rate and no guaranteed minimum crediting rate: its growth cannot be computed. Give crediting_rate or guaranteed_minimum_crediting_rate in the annuity block of the CI (a variable annuity needs neither when its holdings have an asset class; an income contract does not grow)" % (acc["id"], ann.get("annuity_type")))
                r = (1 + float(rate)) / (1 + infl) - 1 if frac == 1.0 else ((1 + float(rate)) / (1 + infl)) ** frac - 1
            elif h["cls"] in returns:
                if variable_by_class:
                    ctx["flags"].add("variable annuity %s: its sub-accounts grow with their asset classes; the contract's own charges (mortality and expense, rider fees) are not modelled (V9)" % acc["id"])
                r = returns[h["cls"]]
                if settings.get("fund_layer", True) and ctx.get("fl") is not None:        #: the holding's own beta and own risk (RE-36 resolved)
                    r = fund_layer.holding_return(h, r, returns, scen["excluded_wealth_class"], ctx["fl"], ctx.get("fl_step", 0), frac)
                if settings["subtract_fund_fee_from_borrowed_average"] and h["expense_ratio"] and not scen.get("fees_already_in_returns"):
                    r -= float(h["expense_ratio"]) * frac          # RE-52
                r -= va_drag * frac                                #: a variable annuity's contract charges
            else:
                raise ValueError("the price model gives no return for asset class '%s'" % h["cls"])
            y = h["income_yield"] if h["income_yield"] is not None else scen["income_yield"].get(h["cls"])
            if y is None and acc["kind"] == "taxable":
                ctx["flags"].add("no income yield is set for some taxable holdings: their whole return was treated as price growth, so yearly tax on dividends and interest is missing")
            y = float(y or 0.0) * frac
            if acc["kind"] == "taxable" and ann is None:
                income = y * h["value"]
                for lot in h["lots"]:
                    lot["value"] *= 1 + r - y
                h["value"] *= 1 + r - y
                if income > 0:
                    shares = {k: v for k, v in h["income_shares"].items() if v}
                    if shares:
                        known = sum(shares.values())
                        f["interest"] += income * (shares.get("ordinary_interest", 0) + shares.get("treasury_interest", 0))
                        f["ordinary_dividends"] += income * (shares.get("ordinary_dividend", 0) + shares.get("reit_dividend", 0) + max(1 - known, 0))
                        f["qualified_dividends"] += income * shares.get("qualified_dividend", 0)
                        f["tax_exempt_interest"] += income * shares.get("tax_exempt_interest", 0)
                        f["capital_gain_distributions"] += income * shares.get("capital_gain_distribution", 0)
                    elif h["cls"] in INTEREST_CLASSES:
                        f["interest"] += income
                    else:
                        f["ordinary_dividends"] += income        # unknown character is taxed as ordinary: never understates
                    _sh = shares if shares else {}                                  # M-072 (D171): the state tax of the income of the fund, from the documents of its sponsors
                    f["state_exempt_income"] += SFT.exempt_usgo(h["ticker"], f.get("state"), income * max(0.0, 1.0 - _sh.get("tax_exempt_interest", 0) - _sh.get("capital_gain_distribution", 0)))
                    _add, _unk = SFT.muni_added(h["ticker"], f.get("state"), income * _sh.get("tax_exempt_interest", 0))
                    f["state_added_income"] += _add
                    if _unk:
                        ctx["flags"].add("tax-exempt interest of %s is left state-exempt: the data holds no split by state for this fund (most states tax the interest of bonds of other states) (M-072)" % h["ticker"])
                    h["value"] += income
                    h["lots"].append({"value": income, "basis": income, "basis_known": True, "acquired": income_date})
                    income_total += income
            else:
                h["value"] *= 1 + r
            if h["lots"]:
                if deflate:
                    for lot in h["lots"]:
                        lot["basis"] /= 1 + infl                 # cost basis is a fixed dollar figure: it loses value in 2026 dollars
                h["lots"] = [l for l in h["lots"] if l["value"] > 1e-6]
        if deflate:
            acc["after_tax_basis"] /= 1 + infl
            if acc["investment"] is not None:
                acc["investment"] /= 1 + infl
    return income_total


def _month_returns(scen, path, t, month):
    """The real return of each class for one month: the price model's monthly array, or (when it gives only yearly returns) the year's return split evenly."""
    if scen.get("class_return_monthly") is not None:
        return scen["class_return_monthly"][path][t][month]
    return {c: (1 + r) ** (1.0 / 12) - 1 for c, r in scen["class_return"][path][t].items()}


def _run_months(st, scen, path, t, infl, settings, ctx, year, rb, rb_targets, month_counter):
    """One year in twelve monthly steps (used when rebalancing is on, RE-141, RE-144). Each month: growth, then the rebalancing check if it is due.
    Cost bases lose the year's inflation once, at the year's end. Returns the year's investment income in taxable accounts."""
    income_total = 0.0
    cash_class = scen["excluded_wealth_class"]
    for m in range(12):
        r = _month_returns(scen, path, t, m)
        if cash_class not in r:
            raise ValueError("the price model gives no return for the excluded-wealth class '%s'" % cash_class)
        day = datetime.date(year, m + 1, calendar.monthrange(year, m + 1)[1])
        ctx["fl_step"] = 12 * t + m
        income_total += _grow(st, scen, r, infl, settings, ctx, 1.0 / 12, day, False)
        st["excluded"] *= 1 + r[cash_class]                          # RE-4
        if rebalance.check_due(rb, month_counter + m + 1):
            rep = rebalance.run_step(st, ctx, rb, rb_targets, day, _sell_lots)
            if rep:
                for k, ctxk in (("traded", "traded"), ("costs", "costs"), ("gain_short", "gain_short"), ("gain_long", "gain_long")):
                    ctx["rebalance"][ctxk] += rep[k]
                ctx["rebalance"]["events"] += 1
    infl_factor = 1 + infl
    for acc in st["accounts"]:
        for h in acc["holdings"]:
            for lot in h["lots"] or []:
                lot["basis"] /= infl_factor                          # a fixed dollar basis loses value in 2026 dollars (same rule as the yearly step)
        acc["after_tax_basis"] /= infl_factor
        if acc["investment"] is not None:
            acc["investment"] /= infl_factor
    return income_total


# ----------------------------------------------------------------------------------------------- one path
#  (21 Nov 2026): the typed retirement income of the year, by kind and owner (taxable amounts), for the state's retirement-income exclusion
def _stream(f, kind, owner, amount):
    if kind is None or amount <= 0.0:
        return
    who = owner if owner in ("primary", "spouse") else "household"
    d = f.setdefault("retirement_streams", {}).setdefault(kind, {})
    d[who] = d.get(who, 0.0) + amount


def _other_income_kind(o):
    if o.get("type") == "annuity":
        return None                                      # a persona annuity stream is not told apart (qualified or commercial; a commercial annuity gain is taxed by IL, MS and PA): not typed, so nothing is excluded (conservative)
    if o.get("type") == "pension":
        sponsor = o.get("sponsor_type")
        if sponsor == "railroad":
            return None                                      # Railroad Retirement Tier II: its own state rules, not modelled
        return {"federal": "government_pension", "state_local_government": "government_pension", "military": "military_pension"}.get(sponsor, "private_pension")
    return None


def _blank_facts(persona, ages, carry, year):
    return {"filing_status": persona["household"]["filing_status"], "state": persona["household"].get("state"), "ages": ages,
            "year": year, "early_events": [],
            "wages": 0.0, "pre_tax_contributions": 0.0, "social_security": 0.0, "other_income_taxable": 0.0,
            "interest": 0.0, "ordinary_dividends": 0.0, "qualified_dividends": 0.0, "tax_exempt_interest": 0.0, "capital_gain_distributions": 0.0,
            "short_term_gain": 0.0, "long_term_gain": 0.0, "collectibles_gain": 0.0, "tax_deferred_withdrawals_taxable": 0.0, "roth_withdrawals_taxable": 0.0,
            "annuity_income_taxable": 0.0, "excluded_wealth_withdrawals": 0.0, "early_withdrawal_base": 0.0,
            "carry_short_loss": carry[0], "carry_long_loss": carry[1], "self_employment_profit": 0.0,
            "retirement_streams": {}, "ss_people": {}, "pension_without_ss": False, "state_exempt_income": 0.0, "state_added_income": 0.0}


def _balances(st):
    b = {"taxable": 0.0, "tax_deferred": 0.0, "roth": 0.0, "annuity_nonqualified": 0.0, "other_tax_free": 0.0}
    for acc in st["accounts"]:
        b[acc["kind"]] += _value(acc)
    b["excluded"] = st["excluded"]
    b["total"] = sum(b.values())
    return b


DOLLAR_FACTS = ("wages", "pre_tax_contributions", "social_security", "other_income_taxable", "interest", "ordinary_dividends", "qualified_dividends",
                "tax_exempt_interest", "capital_gain_distributions", "short_term_gain", "long_term_gain", "collectibles_gain", "tax_deferred_withdrawals_taxable",
                "roth_withdrawals_taxable", "annuity_income_taxable", "excluded_wealth_withdrawals", "early_withdrawal_base", "carry_short_loss", "carry_long_loss", "self_employment_profit")
TAX_MONEY = ("federal_income_tax", "additional_tax_early_withdrawal", "self_employment_tax", "total", "carry_short_loss", "carry_long_loss")


def _tax_in_nominal_dollars(tax_fn, f, level):
    """Frozen thresholds (RE-101): the engine works in 2026 dollars, the tax law's amounts are fixed in the dollars of 2026.
    So the year's facts are turned into the dollars of that year (x level), taxed under the unchanged 2026 amounts, and the tax
    is turned back into 2026 dollars (/ level). With level 1 nothing changes; later, the same real income falls in higher brackets."""
    n = dict(f)
    for k in DOLLAR_FACTS:
        n[k] = f.get(k, 0.0) * level
    n["early_events"] = [dict(e, amount=e["amount"] * level) for e in f["early_events"]]
    n["state_exempt_income"] = (f.get("state_exempt_income") or 0.0) * level
    n["state_added_income"] = (f.get("state_added_income") or 0.0) * level
    n["retirement_streams"] = {k: {o: v * level for o, v in d.items()} for k, d in (f.get("retirement_streams") or {}).items()}
    out = tax_fn(n)
    res = dict(out)
    for k in TAX_MONEY:
        if out.get(k) is not None:
            res[k] = out[k] / level
    if out["state_tax"] is not None:
        res["state_tax"] = out["state_tax"] / level
    res["detail"] = {k: (v / level if isinstance(v, float) else v) for k, v in out["detail"].items()}
    return res


def _run_path(persona, ci, scen, path, settings, tax_fn):
    st = build_state(persona, ci, settings.get("fee_for_unstated"))
    ret = persona["retirement"]
    valuation_year = _date(persona["valuation_date"]).year
    primary = st["people"]["primary"]
    ti = persona.get("tax_inputs") or {}
    carry = (float(ti.get("capital_loss_carryover_short_term") or 0.0), float(ti.get("capital_loss_carryover_long_term") or 0.0))
    prior_deferred = {}
    for acc in st["accounts"]:
        if acc["kind"] == "tax_deferred" and not acc["annuity_scheduled"] and acc["scope"] != "restricted":
            bal = acc["prior_year_end_balance"] if acc["prior_year_end_balance"] is not None else _value(acc)
            prior_deferred[acc["owner"]] = prior_deferred.get(acc["owner"], 0.0) + float(bal)
    amount, index, rows, surplus_account = None, 1.0, [], None
    by_need = settings["spending_mode"] == "income_need"                      #  (RE-172)
    need_pre_tax = by_need and (ret.get("income_need") or {}).get("basis") == "pre_tax"   # the amount is withdrawn before tax, not left after it
    needs = (persona.get("liquidity") or {}).get("needs") or []
    cash_class = scen["excluded_wealth_class"]
    frozen = settings["tax_thresholds"] == "frozen_2026"

    by_law = settings["tax_thresholds"] == "indexed_by_law" and getattr(tax_fn, "by_law", False)

    def tax_call(facts):                                        # reads the current price level (index) when called
        if by_law:
            return tax_fn(dict(facts, price_level=float(index)))            # RE-154: amounts fixed by statute shrink in 2026 dollars, indexed ones stay
        return _tax_in_nominal_dollars(tax_fn, facts, index) if frozen else tax_fn(facts)

    rb = rebalance.config(settings)                             # RE-141 to RE-151
    rb_on = rebalance.active(rb)
    rb_targets = rebalance.targets(st, rb) if rb_on else None
    steer = (st, rb_targets) if rb_on and rb["via_cash_flows"] and rb_targets else None
    month_counter = 0                                           # months since the first projected month, never reset at a year end
    shocks = fund_layer.PathShocks(scen, path, scen["years"]) if settings.get("fund_layer", True) else None      #  (RE-36 resolved)

    for t in range(scen["years"]):
        year = valuation_year + 1 + t
        jan1 = datetime.date(year, 1, 1)
        infl = scen["inflation"][path][t]
        returns = scen["class_return"][path][t]
        age = {who: year - p["dob"].year for who, p in st["people"].items()}       # age reached during the year
        ctx = {"state": st, "facts": _blank_facts(persona, list(age.values()), carry, year), "flags": set(), "jan1": jan1, "year": year, "costs": 0.0,
               "withdrawal_lot_order": settings["withdrawal_lot_order"], "steer_targets": rb_targets if steer else None,
               "rebalance": {"events": 0, "traded": 0.0, "costs": 0.0, "gain_short": 0.0, "gain_long": 0.0},
               "fl": shocks, "fl_step": 12 * t}
        if shocks is not None and "missing" in fund_layer.table():
            ctx["flags"].add("per-fund layer OFF (%s): every fund earned its class return" % fund_layer.table()["missing"])
        f = ctx["facts"]
        row = {"path": path, "year": year, "age_primary": age["primary"], "age_spouse": age.get("spouse")}

        # ---- the yearly amount is fixed in the first withdrawal year (RE-2, RE-21, RE-39)
        withdrawing = age["primary"] >= ret["withdrawal_start_age"]
        if withdrawing and amount is None:
            amount = float(ret["income_need"]["annual_amount"]) if by_need else ret["withdrawal_rate"] * _balances(st)["total"]
        one_off = sum(float(n["amount"]) for n in needs if n.get("amount") is not None and max(int(math.floor(n["years_from_now"])), 1) == t + 1)   # RE-50
        target = (amount if withdrawing else 0.0) + one_off

        # ---- money in: wages and contributions while working; outside income (RE-37: on top of the amount)
        wages = contributions = employee_contributions = 0.0
        for who, p in st["people"].items():
            working = p["employment_status"] != "retired" and (p["retirement_age"] is None or age[who] < p["retirement_age"])
            if working and p["earned"].get("annual_gross") is not None:
                earned = float(p["earned"]["annual_gross"]) * (1 + float(p["earned"].get("real_growth_rate") or 0.0)) ** t
                wages += earned
                if p["earned"].get("self_employed"):
                    f["self_employment_profit"] += earned              # RE-113: gross earned income is taken as net profit
                for line, value in p["contributions"].items():
                    if not value:
                        continue
                    if line not in CONTRIBUTION_TARGET:
                        ctx["flags"].add("contribution line '%s' is not modelled: ignored" % line)
                        continue
                    acc_type, pre_tax = CONTRIBUTION_TARGET[line]
                    target_acc = next((a for a in st["accounts"] if a["type"] == acc_type and a["owner"] in (who, "joint")), None)
                    if target_acc is None:
                        ctx["flags"].add("a contribution to '%s' has no account of that type in the portfolio: not invested" % acc_type)
                        continue
                    _add_to_account(target_acc, float(value), jan1, steer)
                    contributions += float(value)
                    if pre_tax is not None:
                        employee_contributions += float(value)
                    if pre_tax:
                        f["pre_tax_contributions"] += float(value)
            ss = p["social_security"]
            if ss.get("annual_benefit_at_claim_age") is not None and ss.get("claim_age") is not None and age[who] >= ss["claim_age"]:
                f["social_security"] += float(ss["annual_benefit_at_claim_age"])
                f["ss_people"][who] = f["ss_people"].get(who, 0.0) + float(ss["annual_benefit_at_claim_age"])            # M-071: Rhode Island attributes the benefits to the person at full retirement age by their real amounts
        f["wages"] = wages
        other_income = 0.0
        for o in ret.get("other_income") or []:
            a = age.get(o.get("owner"), age["primary"])
            if o.get("annual_amount") and (o.get("start_age") is None or a >= o["start_age"]) and (o.get("end_age") is None or a < o["end_age"]):
                x = float(o["annual_amount"]) if o.get("inflation_indexed") else float(o["annual_amount"]) / index
                other_income += x
                if o.get("taxable_fraction") is None:
                    ctx["flags"].add("an outside income has no taxable fraction: taxed in full")
                f["other_income_taxable"] += x * (o["taxable_fraction"] if o.get("taxable_fraction") is not None else 1.0)
                _kind_o = _other_income_kind(o)
                if _kind_o == "government_pension" and o.get("covered_by_social_security") is False:      # M-072: the statement belongs to THIS stream (persona 0.14.0 `covered_by_social_security` false: Vermont, Minnesota)
                    _kind_o += ":service_without_social_security"
                _stream(f, _kind_o, o.get("owner"), x * (o["taxable_fraction"] if o.get("taxable_fraction") is not None else 1.0))
                if o.get("type") in ("interest", "ordinary_dividends") and o.get("state_exempt") is True:        # M-071: interest the client says the state exempts (US obligations)
                    f["state_exempt_income"] += x * (o["taxable_fraction"] if o.get("taxable_fraction") is not None else 1.0)

        # ---- the household's facts before any money leaves the portfolio: the tax on these is not the withdrawal's tax
        facts_before = fastcopy.deepcopy(f)

        # ---- forced withdrawals: annuity payments and required distributions (they count toward the amount, RE-37)
        annuity_income = 0.0
        for acc in st["accounts"]:
            ann = acc["annuity"]
            if not acc["annuity_scheduled"]:
                continue
            who = ann.get("annuitant") if ann.get("annuitant") in age else acc["owner"] if acc["owner"] in age else "primary"
            if acc["annuity_paying"] is None:
                start_date = _date(ann.get("income_start_date"))
                started = bool(ann.get("annuitised")) or (ann.get("income_start_age") is not None and age[who] >= ann["income_start_age"]) \
                    or (start_date is not None and year >= start_date.year)
                if started:
                    value = _value(acc)
                    gain_share = 1.0 if acc["kind"] != "annuity_nonqualified" else (max(1 - (acc["investment"] or 0.0) / value, 0.0) if value > 0 else 1.0)
                    acc["annuity_paying"] = {"index_at_start": index, "years": 0, "taxable_share": gain_share,
                                             "estimated": (None if ann.get("annual_income_amount") is not None else
                                                           (float(value) * float(ann["guaranteed_payout_rate"]) if 0.0 < float(ann.get("guaranteed_payout_rate") or 0.0) <= 0.15 else      #: the contract's own (a plausible rate only)
                                                            (acc["deferred_income_nominal"] / index if acc.get("deferred_income_nominal") else          #: a deferred income contract, priced today
                                                             _income_estimate(value, age[who], persona))))}                                             # guaranteed rate (GLWB) wins
                    for h in acc["holdings"]:
                        h["value"] = 0.0                             # the contract value becomes the income stream
                    ctx["flags"].add("an annuity started paying: its value left the wealth figures and became income; the taxable share is simplified")
            pay = acc["annuity_paying"]
            if pay is not None and acc.get("deferred_income_nominal") and ann.get("annual_income_amount") is None:
                ctx["flags"].add("deferred income annuity %s: income %.0f a year (level in dollars) = its value on the valuation date x the deferred payout rate of that date (interest and mortality credits of the deferral, %s)" % (acc["id"], acc["deferred_income_nominal"], _hr.LABEL))
            if pay is not None and ann.get("annual_income_amount") is None and pay.get("estimated") and not acc.get("deferred_income_nominal"):
                ctx["flags"].add("V15 R3: an annuity with no stated income amount pays an ESTIMATE (its value at the start x the synthetic single-life level payout rate, %s), not nothing" % _hr.LABEL)
            if pay is not None and (ann.get("annual_income_amount") is not None or pay.get("estimated")):
                cola = (ann.get("income_cola") or {}).get("kind") if ann.get("annual_income_amount") is not None else None
                nominal = float(ann["annual_income_amount"]) if ann.get("annual_income_amount") is not None else float(pay["estimated"]) * pay["index_at_start"]
                if cola == "cpi_linked":
                    x = nominal / pay["index_at_start"]
                elif cola == "fixed_rate":
                    x = nominal * (1 + float(ann["income_cola"]["fixed_rate"])) ** pay["years"] / index
                else:
                    x = nominal / index                              # a level payment loses buying power each year
                pay["years"] += 1
                annuity_income += x
                f["annuity_income_taxable"] += x * pay["taxable_share"]
                _stream(f, "ira" if acc["kind"] == "tax_deferred" else None, who, x * pay["taxable_share"])      # a qualified annuity is taxed like an IRA; a commercial one is not typed
        for acc in st["accounts"]:                                  #  R4: an income rider keeps paying when its account is empty
            g = acc.get("glwb")
            if g is None or _value(acc) > 1.0 or age.get(g["who"], 0.0) < g["first_age"]:
                continue
            x = g["income_nominal"] / index
            annuity_income += x
            f["annuity_income_taxable"] += x                          # taxed as ordinary income (the basis of a deferred annuity is spent first by the gain-first rule)
            _stream(f, "ira" if acc["kind"] == "tax_deferred" else None, g["who"], x)
            ctx["flags"].add("V19 R4: the income rider of annuity %s pays $%.0f a year (benefit base $%.0f x %.2f%% at age %.0f, level in dollars) for life now that its account is empty; "
                             "the benefit base is not reduced by the household's own withdrawals (simplification) [%s]" % (acc["id"], g["income_nominal"], g["benefit_base"], 100 * g["rate"], g["first_age"], _hr.LABEL))
        rmd = 0.0
        for who, p in st["people"].items():
            if age[who] >= taxdata.rmd_start_age(p["dob"]) and prior_deferred.get(who, 0.0) > 0:      # RE-45
                divisor = taxdata.rmd_factor(age[who])
                joint = taxdata.joint_rmd_factor_for_household(persona, who, year)
                if joint is not None:
                    divisor = joint
                due = prior_deferred[who] / divisor
                mine = [a for a in st["accounts"] if a["kind"] == "tax_deferred" and a["owner"] == who and not a["annuity_scheduled"] and a["scope"] != "restricted"]
                total = sum(_value(a) for a in mine)
                for a in mine:
                    rmd += _take_from_account(a, min(due, total) * _value(a) / total, ctx) if total > 0 else 0.0
        forced = rmd + annuity_income

        # ---- the amount is AFTER TAX (RE-84): find the gross withdrawal whose own tax leaves exactly the target.
        # A withdrawal's own tax is the year's tax with it, less the tax on the household's other income without it (RE-85).
        delivered, by_pool, own_tax, shortfall, surplus = 0.0, {}, 0.0, 0.0, 0.0
        if forced > 0 or target > 0:
            tax_before = tax_call(facts_before)["total"]
            own_tax = max(tax_call(f)["total"] - tax_before, 0.0)
            net = forced - own_tax
            gross_mode = need_pre_tax and withdrawing
            if gross_mode:                                  #: withdraw the stated amount before tax; its tax is paid out of it
                delivered, by_pool = _draw(st, max(target - forced, 0.0), ctx, settings)
                own_tax = max(tax_call(f)["total"] - tax_before, 0.0)
                net = forced + delivered - own_tax - ctx["costs"]
                shortfall = target - forced - delivered if target - forced - delivered > 0.5 else 0.0
            elif net < target:
                gross = target - net
                for _ in range(25):
                    trial_state = fastcopy.deepcopy(st)
                    trial = {"state": trial_state, "facts": fastcopy.deepcopy(f), "flags": set(), "jan1": jan1, "year": year, "costs": 0.0,
                             "withdrawal_lot_order": settings["withdrawal_lot_order"], "steer_targets": rb_targets if steer else None}
                    got, _pools = _draw(trial_state, gross, trial, settings)
                    trial_own = max(tax_call(trial["facts"])["total"] - tax_before, 0.0)
                    net = forced + got - trial_own - trial["costs"]
                    if abs(target - net) < 0.01 or got < gross - 1e-6:      # close enough, or the pools are empty
                        break
                    gross += target - net
                delivered, by_pool = _draw(st, gross, ctx, settings)
                own_tax = max(tax_call(f)["total"] - tax_before, 0.0)
                net = forced + delivered - own_tax - ctx["costs"]
                shortfall = max(target - net, 0.0) if target - net > 0.5 else 0.0
            over = (forced + delivered - target) if gross_mode else (net - target)      # pre-tax: only forced money above the amount is left over
            surplus = max(over, 0.0) if over > 0.5 else 0.0
        draw_costs = ctx["costs"]                                    # surrender charges met while drawing
        if surplus > 0:                                             # RE-24, RE-46, RE-47: what is left after its own tax is reinvested
            if surplus_account is None:
                surplus_account = next((a for a in st["accounts"] if a["type"] == "taxable_brokerage" and a["scope"] != "restricted"), None)
            if surplus_account is None:
                surplus_account = {"id": "AUTO_TAXABLE", "type": "taxable_brokerage", "kind": "taxable", "owner": "primary", "scope": "in_scope",
                                   "holdings": [{"id": "AUTO_CASH", "cls": cash_class, "product_type": "money_market_fund", "value": 0.0, "lots": [],
                                                 "expense_ratio": None, "income_yield": None, "income_shares": {}, "exit": {"kind": "none"}}],
                                   "advisory_rate": None, "advisory_paid_from": None, "plan_fee_rate": None, "plan_fee_amount": None, "annuity": None,
                                   "annuity_scheduled": False, "annuity_paying": None, "investment": None, "after_tax_basis": 0.0,
                                   "prior_year_end_balance": None, "roth_first_year": None}
                st["accounts"].append(surplus_account)
                ctx["flags"].add("a forced withdrawal above the amount had no taxable account to go to: a cash holding was opened for it")
            _add_to_account(surplus_account, surplus, jan1, steer)

        # ---- markets: the price model's returns for the year (the engine never asks how they were made)
        if rb_on:
            income_total = _run_months(st, scen, path, t, infl, settings, ctx, year, rb, rb_targets, month_counter)
            month_counter += 12
        else:
            income_total = _grow(st, scen, returns, infl, settings, ctx, 1.0, datetime.date(year, 7, 1), True)
        if not rb_on:
            if cash_class not in returns:
                raise ValueError("the price model gives no return for the excluded-wealth class '%s'" % cash_class)
            st["excluded"] *= 1 + returns[cash_class]                # RE-4

        # ---- costs: advisory and plan fees
        by_id = {a["id"]: a for a in st["accounts"]}
        for acc in st["accounts"]:
            fee = (acc["advisory_rate"] or 0.0) * _value(acc) + (acc["plan_fee_rate"] or 0.0) * _value(acc) + (acc["plan_fee_amount"] or 0.0) / (index * (1 + infl))
            if fee > 0:
                payer = by_id.get(acc["advisory_paid_from"], acc) if acc["advisory_paid_from"] else acc
                ctx["costs"] += _take_from_account(payer, fee, ctx, tax_treatment=False)

        # ---- tax for the year (2026 law every year, RE-1)
        tax = tax_call(f)
        carry = (tax["carry_short_loss"], tax["carry_long_loss"])
        if frozen:                                                  # a carried loss is a fixed nominal sum: worth less in 2026 dollars next year
            carry = (carry[0] / (1 + infl), carry[1] / (1 + infl))
        if tax["state_tax"] is None:
            ctx["flags"].add("state tax is missing from this year's tax")
        from_portfolio = forced + delivered                          # gross: before tax, including any surplus reinvested
        net_from_portfolio = from_portfolio - own_tax - surplus - draw_costs      # what the client receives from the portfolio after its own tax
        outside = f["social_security"] + other_income + wages - employee_contributions
        tax_on_rest = tax["total"] - own_tax                         # tax on wages, Social Security, other income and the year's investment income
        # RE-96: that tax is paid from the household's other income first; any excess is taken from the portfolio so wealth stays honest
        paid_from_portfolio = 0.0
        deficit = max(tax_on_rest - outside, 0.0)
        if deficit > 0.005:
            for acc in [a for a in st["accounts"] if a["kind"] == "taxable" and a["scope"] != "restricted"]:
                paid_from_portfolio += _take_from_account(acc, min(deficit - paid_from_portfolio, _value(acc)), ctx, tax_treatment=False)
            if deficit - paid_from_portfolio > 0.005:
                x = min(deficit - paid_from_portfolio, st["excluded"])
                st["excluded"] -= x
                paid_from_portfolio += x
            ctx["flags"].add("tax on the year's investment income was larger than the household's other income: the difference was taken from the portfolio (its own tax is not recomputed)")
            if deficit - paid_from_portfolio > 0.005:
                ctx["flags"].add("the portfolio could not cover the tax on the year's investment income")
        gross_cash = from_portfolio - surplus + outside
        bal = _balances(st)
        end_index = index * (1 + infl)
        row.update({
            "phase": "withdrawing" if withdrawing else "accumulating", "inflation_index": end_index,
            "wages": wages, "contributions": contributions, "social_security": f["social_security"], "other_income": other_income,
            "annuity_income": annuity_income, "required_distribution": rmd,
            "target_amount_after_tax": target, "one_off_needs": one_off, "withdrawn_from_portfolio_gross": from_portfolio,
            "tax_on_withdrawal": own_tax, "withdrawn_from_portfolio_net": net_from_portfolio, "withdrawn_by_pool": by_pool,
            "forced_surplus_reinvested": surplus, "shortfall": shortfall, "tax_on_other_income": tax_on_rest,
            "income_in_taxable_accounts": income_total,
            "rebalance_events": ctx["rebalance"]["events"], "rebalance_traded": ctx["rebalance"]["traded"], "rebalance_costs": ctx["rebalance"]["costs"],
            "rebalance_gain_short": ctx["rebalance"]["gain_short"], "rebalance_gain_long": ctx["rebalance"]["gain_long"],
            "rebalance_drift_end": rebalance.max_drift(st, rb_targets) if rb_on else None, "realised_gain_short": f["short_term_gain"], "realised_gain_long": f["long_term_gain"] + f["collectibles_gain"],
            "costs": ctx["costs"], "tax_federal": tax["federal_income_tax"], "tax_early_withdrawal": tax["additional_tax_early_withdrawal"], "tax_self_employment": tax.get("self_employment_tax", 0.0),
            "tax_state": tax["state_tax"], "tax_total": tax["total"],
            "gross_cash": gross_cash, "tax_paid_from_portfolio_beyond_amount": paid_from_portfolio,
            "net_spendable_after_tax": net_from_portfolio + outside - tax_on_rest + paid_from_portfolio,
            "balance_taxable": bal["taxable"], "balance_tax_deferred": bal["tax_deferred"], "balance_roth": bal["roth"],
            "balance_annuity_nonqualified": bal["annuity_nonqualified"], "balance_other_tax_free": bal["other_tax_free"],
            "balance_excluded": bal["excluded"], "wealth_end": bal["total"],
            "nominal": {k: v * end_index for k, v in (("withdrawn_from_portfolio_gross", from_portfolio), ("withdrawn_from_portfolio_net", net_from_portfolio),
                                                      ("net_spendable_after_tax", net_from_portfolio + outside - tax_on_rest + paid_from_portfolio),
                                                      ("tax_total", tax["total"]), ("wealth_end", bal["total"]))},
            "flags": sorted(ctx["flags"]),
        })
        rows.append(row)
        prior_deferred = {}
        for acc in st["accounts"]:
            if acc["kind"] == "tax_deferred" and not acc["annuity_scheduled"] and acc["scope"] != "restricted":
                prior_deferred[acc["owner"]] = prior_deferred.get(acc["owner"], 0.0) + _value(acc)
        index = end_index
    return rows


def _no_tax(f):
    """Tax switched off. For hand-checkable tests only (a flat market with no tax has a closed-form answer)."""
    return {"federal_income_tax": 0.0, "additional_tax_early_withdrawal": 0.0, "self_employment_tax": 0.0, "state_tax": None, "total": 0.0,
            "carry_short_loss": 0.0, "carry_long_loss": 0.0, "detail": {}, "tax_part": "none (test only)"}


# ----------------------------------------------------------------------------------------------- the public call
def _primary_age(persona):
    return (_date(persona["valuation_date"]) - _date(persona["household"]["primary"]["date_of_birth"])).days / 365.25


def _checkpoints_for(persona, H):
    """the ages to report (60, 70, 80, 90 and H; 100 only when H < 100). Without H (no package) the  behaviour: only what the persona states, i.e. nothing."""
    return [] if H is None else _hr.checkpoints(H)


def _income_estimate(value, age, persona):
    """ R3: a started annuity with no stated income amount: today's value x the synthetic payout rate (single life, unisex, level) at the annuitant's age; None without the package"""
    if not _sl.available() or value <= 0:
        return None
    try:
        rate = _sl.synth().income.payout_rate(persona["valuation_date"], max(55.0, min(float(age), 95.0)))
        return float(value) * float(rate)
    except Exception:
        return None


def project(persona, portfolio, settings=None, scenario_set=None, check_inputs=True):
    """Projects one persona and one CI-shaped portfolio, year by year, to settings['last_age'].

    settings: overrides for config/settings.json (for example {"last_age": 95, "pool_order": [...]}).
    scenario_set: a set made by a price model. Pass the SAME set for every portfolio you want to compare (RE-16).
    Returns a dict: status, path (one row per path and year), summary, run_record."""
    settings = load_settings(settings)
    problems = validate(persona, portfolio) if check_inputs else []
    if problems:
        return {"status": "invalid_input", "problems": problems}
    fee_value = settings.get("fee_for_unstated")
    if fee_value is not None and (not isinstance(fee_value, (int, float)) or not 0 <= fee_value <= 0.20):
        return {"status": "stopped", "reason": "fee_for_unstated must be a yearly rate from 0 to 0.20 or None"}
    if settings.get("spending_mode") not in SPENDING_MODES:
        return {"status": "stopped", "reason": "spending_mode must be one of %s, got %r" % (SPENDING_MODES, settings.get("spending_mode"))}
    missing = missing_inputs(persona, settings["spending_mode"])
    if missing:
        return {"status": "needs_input", "missing": missing}
    primary_birth = _date(persona["household"]["primary"]["date_of_birth"]).year
    first_year = _date(persona["valuation_date"]).year + 1
    #  R1 (the lead's rule of 29 Nov 2026): last_age "auto" (the new default) = the later of 100 and the client's MORTALITY horizon H (synthetic package, annuitant basis, 10% household survival);
    # without the package it is 100, exactly as. A number given by the caller is kept.
    horizon_H = None
    if settings.get("last_age") in (None, "auto"):
        try:
            horizon_H = _hr.horizon(_sl.synth(), persona)
        except Exception:
            horizon_H = None
        settings["last_age"] = _hr.last_age(horizon_H) if horizon_H is not None else 100
        settings["last_age_source"] = ("mortality horizon %s (%s)" % (horizon_H, _hr.LABEL)) if horizon_H is not None else "default 100 (package not configured)"
    else:
        horizon_H = _hr.horizon(_sl.synth(), persona) if _sl.available() else None
    years = settings["last_age"] - (first_year - primary_birth) + 1
    if years <= 0:
        return {"status": "stopped", "reason": "the primary person is already older than last_age (%s)" % settings["last_age"]}
    client_rate = (persona.get("profile") or {}).get("client_inflation_rate")     # RE-114: the client's own rate overrides the default, constant every year
    if scenario_set is None:
        try:
            scenario_set = price_models.fixed_rate(years, settings["inflation_case"], table=settings["return_table"],
                                                   inflation=None if client_rate is None else float(client_rate))
        except ValueError as exc:                                   # an unknown inflation case, or a run longer than the inflation path
            return {"status": "stopped", "reason": str(exc)}
    scenario_orig = scenario_set                                    #: the loss stop's risk model is read from the set as given (a monthly set before it is cut into years)
    if scenario_set is not None and scenario_set.get("frequency") == "monthly":     # RE-155: the path generator  writes months; compound them into the calendar years the engine runs on
        from . import monthly_adapter
        try:
            scenario_set = monthly_adapter.monthly_to_yearly(scenario_set)
        except ValueError as exc:
            return {"status": "stopped", "reason": str(exc)}
        if scenario_set["first_year"] != first_year:
            return {"status": "stopped", "reason": "the monthly set starts its first full year in %d but the projection starts in %d (valuation date)" % (scenario_set["first_year"], first_year)}
    if scenario_set["years"] < years:
        return {"status": "stopped", "reason": "the scenario set covers %d years, %d are needed" % (scenario_set["years"], years)}
    scenario_set = dict(scenario_set, years=years)
    try:
        price_models.check_monthly(scenario_set)                    # RE-144: an optional monthly return array; monthly is authoritative
        rb_cfg = rebalance.config(settings)
    except ValueError as exc:
        return {"status": "stopped", "reason": str(exc)}
    rb_model = None                                                 #: the loss stop of the shared rebalancing rule (SR-2): a risk model and the client's loss limit
    if rebalance.active(rb_cfg) and rb_cfg["loss_stop"]:
        if isinstance(rb_cfg["loss_stop"], dict):
            rb_model = rb_cfg["loss_stop"]
        else:
            rb_limit = (persona.get("risk") or {}).get("max_tolerable_loss")
            if rb_limit is not None:
                rb_model = rebalance.risk_model(scenario_orig, float(rb_limit))
    if client_rate is not None:
        scenario_set["inflation"] = [[float(client_rate)] * years for _ in range(scenario_set["paths"])]
        scenario_set["notes"] = [n for n in scenario_set.get("notes", []) if not n.startswith("inflation:")] + [
            "inflation: the client's own rate, a constant %.2f%% a year, replaces the default inflation path in every year (RE-114)" % (100 * float(client_rate))]
    try:
        if settings["tax_part"] == "real":
            from . import tax_real
            tax_fn = tax_real.RealTax(persona, settings)
        else:
            tax_fn = {"none": _no_tax}[settings["tax_part"]]
        rebalance.set_risk_model(rb_model)
        try:
            rows = [r for p in range(scenario_set["paths"]) for r in _run_path(persona, portfolio, scenario_set, p, settings, tax_fn)]
        finally:
            rebalance.set_risk_model(None)
    except (ValueError, LookupError) as exc:
        return {"status": "stopped", "reason": str(exc)}

    paths = scenario_set["paths"]
    ages = sorted({r["age_primary"] for r in rows})
    first_short = {}
    for r in rows:
        if r["shortfall"] > 0.5 and r["path"] not in first_short:
            first_short[r["path"]] = r["age_primary"]
    last = {r["path"]: r for r in rows}
    wealth_end = sorted(r["wealth_end"] for r in last.values())

    def spread(values):
        """values sorted ascending. Quantiles by linear interpolation between neighbours, so a few paths do not bias them down."""
        n = len(values)

        def q(share):
            pos = share * (n - 1)
            lo = int(math.floor(pos))
            hi = min(lo + 1, n - 1)
            return values[lo] + (values[hi] - values[lo]) * (pos - lo)
        avg = sum(values) / n
        se = math.sqrt(sum((v - avg) ** 2 for v in values) / (n - 1) / n) if n > 1 else None      # of the average only: a few paths can move it
        return {"lowest_tenth": q(0.1), "middle": q(0.5), "highest_tenth": q(0.9), "average": avg, "average_standard_error": se}

    tips_rate = price_models.table_values("equilibrium")["tips"]       #  (RE-170): real risk-free rate, from the equilibrium table whatever scenario table a run uses
    totals = {p: {"tax": 0.0, "costs": 0.0, "shortfall_years": 0, "unfunded": 0.0, "unfunded_carried": 0.0, "rb_events": 0, "rb_traded": 0.0, "rb_costs": 0.0, "rb_gain_short": 0.0, "rb_gain_long": 0.0} for p in range(paths)}
    for r in rows:
        totals[r["path"]]["rb_events"] += r["rebalance_events"]
        totals[r["path"]]["rb_traded"] += r["rebalance_traded"]
        totals[r["path"]]["rb_costs"] += r["rebalance_costs"]
        totals[r["path"]]["rb_gain_short"] += r["rebalance_gain_short"]
        totals[r["path"]]["rb_gain_long"] += r["rebalance_gain_long"]
        totals[r["path"]]["tax"] += r["tax_total"]
        totals[r["path"]]["costs"] += r["costs"]
        totals[r["path"]]["shortfall_years"] += r["shortfall"] > 0.5
        totals[r["path"]]["unfunded"] += r["shortfall"]                    # real dollars of spending the plan could not pay (zero when within 50 cents)
        totals[r["path"]]["unfunded_carried"] += r["shortfall"] * (1 + tips_rate) ** (last[r["path"]]["year"] - r["year"])   #: worth at the last age
    flags, latency = flag_summary.at_source(sorted({fl for r in rows for fl in r["flags"]})), None          #: a family of 20 or more near-identical messages becomes one
    fee_eligible = {"taxable_brokerage", "traditional_ira", "rollover_ira", "sep_ira", "simple_ira", "roth_ira", "inherited_ira", "inherited_roth_ira", "utma_ugma"}
    fee_count = sum(1 for a in portfolio["accounts"] if a["advisory_fee"].get("rate") is None and a.get("scope", "in_scope") == "in_scope" and a["account_type"] in fee_eligible) if settings.get("fee_for_unstated") is not None else 0
    if settings.get("fee_for_unstated") is not None:
        flags.append("unstated advisory fee %.2f%% applied to %d in-scope advisory-eligible account(s) without a stated rate" % (100 * settings["fee_for_unstated"], fee_count))
    if any(v["assumption"] and v["age"] == 73 and str(who) in ("primary", "spouse") for who, v in ((w, taxdata.rmd_rule(p["date_of_birth"])) for w, p in persona["household"].items() if w in ("primary", "spouse") and p)):
        flags.append("RMD start age 73 for a person born in 1959 is an assumption because the final rule is reserved; proposed rule says 73 (shared RMD-1 rule)")
    if any(a["account_type"] in ("traditional_ira", "rollover_ira", "sep_ira", "simple_ira", "plan_401k_traditional", "plan_403b", "plan_457b_governmental", "plan_457b_nongovernmental") and
           (a.get("account_facts", {}).get("retirement") or {}).get("prior_year_end_balance") is None for a in portfolio["accounts"]):
        flags.append("first-year required withdrawal uses the valuation-date account balance where prior_year_end_balance is absent (R5)")
    if persona.get("life_events"):
        flags.append("the persona lists life events: they are ignored for now (RE-51)")
    hh = persona["household"]
    if any(((hh.get(w) or {}).get("earned_income") or {}).get("self_employed") and ((hh.get(w) or {}).get("earned_income") or {}).get("annual_gross")
           for w in ("primary", "spouse")):
        flags.append("self-employed income: the persona gives GROSS earned income and the engine takes it as net profit (no business expenses), so the self-employment "
                     "tax (computed by the tax engine) is somewhat overstated in the working years (RE-113)")
    if any(a["account_type"] in ("inherited_ira", "inherited_roth_ira") for a in portfolio["accounts"]):
        flags.append("an inherited IRA is carried and counted in wealth but never drawn: the ten-year emptying rule and the yearly required distributions of an "
                     "inherited account are not modelled, so its tax is missing (RE-110)")
    if any(a["account_type"] in ("education_529", "able", "utma_ugma", "hsa") for a in portfolio["accounts"]):
        flags.append("health-savings, 529, ABLE or custodial accounts are carried and counted in wealth but never drawn (RE-42, RE-26): the wealth shown includes them")
    if any(a["account_type"] == "bank_deposit" or h["product_type"] == "cd" for a in portfolio["accounts"] for h in a["holdings"]):
        flags.append("a bank certificate's maturity date and early-withdrawal penalty are not modelled: it is sold like any other taxable holding (RE-110)")
    if any(h.get("collectible") for a in build_state(persona, portfolio)["accounts"] if a["kind"] == "taxable" for h in a["holdings"]):
        flags.append("collectibles rate applied: long-term gains on flagged holdings use the tax engine's collectibles rate, capped at 28% (RE-107)")
    if settings["tax_part"] == "real":
        flags.append("tax comes from the real tax engine (branch tax-engine-v3) on a persona converted from 0.12.0 to 0.9.0, a temporary arrangement (RE-86); "
                     "its results are provisional by its own definition, and it was called %d times" % tax_fn.calls)
        flags += sorted(tax_fn.notes)
        latency = tax_fn.latency()
    else:
        flags.append("TAX IS SWITCHED OFF (tax_part = none): a test setting, never a result")
    flags.append("tax thresholds are frozen at their 2026 amounts in nominal dollars, as the team's inflation note assumes: later years show bracket creep (O-36)"
                 if settings["tax_thresholds"] == "frozen_2026" else
                 "tax thresholds (RE-154, indexed_by_law): thresholds the law indexes (brackets, standard and senior deduction, capital-gain breakpoints, ...) are inflation-adjusted, i.e. constant in 2026 dollars; federal amounts fixed by statute "
                 "(Social Security base amounts, net investment income tax threshold, capital-loss limit, additional Medicare threshold) stay fixed in nominal dollars and shrink in 2026 dollars; state amounts are not split (limitation)"
                 if settings["tax_thresholds"] == "indexed_by_law" else
                 "tax thresholds: the 2026 rules are applied to income in 2026 dollars, so their dollar amounts rise with prices; `frozen_2026` (amounts fixed in nominal dollars) is the sensitivity case (RE-112, O-36)")
    if rebalance.active(rb_cfg):
        flags.append("REBALANCING IS ON (RE-141 to RE-151): trades go back to the target weights by the settings' rule, using the calendar and the current weights only, never a forecast. "
                     "Taxable sales are in the year's tax; trading cost per trade is the cost table's figure with assumed floors and one programme's per-trade charge (RE-147, RE-150); "
                     "rebalancing controls risk and does not reliably raise return")
        if rb_cfg["calendar_months"] is None and not rebalance.SR.bands_on(rb_cfg):
            flags.append("rebalancing is on but both the calendar and the bands are off: nothing triggers")
        if rb_cfg["loss_stop"]:
            if rb_model is None or rb_model.get("limit") is None:
                flags.append(rebalance.SR.STOP_NOT_APPLIED_FLAG)
            else:
                flags.append("rebalancing loss stop applied: also trade when drift alone pushes the 1-year risk estimate (normal-approximation CVaR95) past the client's loss limit of %.1f%% (only for a client whose estimate at the target mix was within it)" % (100 * rb_model["limit"]))
    elif rb_cfg["enabled"]:
        flags.append("rebalancing is switched on but both the calendar and the bands are off: nothing triggers, no trade was made")
    if paths > 1 and spread(wealth_end)["middle"] <= 0.5:
        flags.append("the middle (median) wealth at the last age is zero: at least half of the paths ran out of money, so wealth_at_last_age cannot tell portfolios apart; "
                     "read wealth_net_of_unfunded and lifetime_unfunded_spending")
    flags.append("wash sales are not modelled in the projection: the tax engine is told that no wash sale happened and the yearly sales are pooled; the engine sells and rebalances at least a quarter apart and the day-0 switch is priced by the transition engine, "
                 "but a tax-loss-harvesting saving must not be taken from this projection (TAX-05, V27)")
    flags.append("the yearly amount is after tax: the gross withdrawal is whatever leaves that amount after the withdrawal's own tax (RE-84, RE-85)")
    flags += scenario_set.get("notes", [])
    summary = {
        "dollar_basis": "investable wealth (all accounts plus excluded investable money; never net worth: home, mortgage and other debts are not projected), 2026 dollars unless a field is under 'nominal'",
        "paths": paths, "last_age": settings["last_age"],
        "how_to_read_this": ("ONE PATH: every asset class earns one fixed return every year, so 'wealth at the last age' is what happens IF that assumption holds. "
                             "It is not a forecast and has no spread: the lowest-tenth, middle and highest-tenth figures below are the same single number."
                             if paths == 1 else
                             "%d simulated paths from the %s price model: each figure is a spread across paths, not one outcome. Read the middle (the median path) and the tenths; "
                             "'average' is the plain mean over paths, pulled up by a few very good paths, and is shown with its standard error only for completeness. "
                             "'wealth_net_of_unfunded' is wealth at the last age minus the spending the plan could not pay, each unpaid amount carried forward to the last age at the real "
                             "risk-free rate (TIPS, %.2f%% a year, RE-170); it goes below zero, so paths that ran out are ranked by how badly (and an early shortfall counts more "
                             "than a late one), which 'wealth_at_last_age' (floored at zero) cannot do." % (paths, scenario_set["model"], 100 * tips_rate)),
        "share_of_paths_with_money_left_by_age": {a: sum(1 for p in range(paths) if p not in first_short or first_short[p] > a) / paths for a in ages},
        "depletion_age_by_path": {p: first_short.get(p) for p in range(paths)},
        "share_of_paths_with_any_shortfall": len(first_short) / paths,
        "wealth_at_last_age": spread(wealth_end),
        "wealth_net_of_unfunded": spread(sorted(last[p]["wealth_end"] - totals[p]["unfunded_carried"] for p in range(paths))),
        "lifetime_unfunded_spending": spread(sorted(v["unfunded"] for v in totals.values())),
        "lifetime_tax": spread(sorted(v["tax"] for v in totals.values())),
        "lifetime_costs": spread(sorted(v["costs"] for v in totals.values())),
        "years_of_shortfall": spread(sorted(v["shortfall_years"] for v in totals.values())),
        "rebalancing": ({"rule": "off"} if not rebalance.active(rb_cfg) else {
            "rule": rebalance.describe(rb_cfg),
            "number_of_rebalancing_dates": spread(sorted(v["rb_events"] for v in totals.values())),
            "dollars_sold_and_rebought": spread(sorted(v["rb_traded"] for v in totals.values())),
            "trading_costs": spread(sorted(v["rb_costs"] for v in totals.values())),
            "short_term_gain_from_rebalancing": spread(sorted(v["rb_gain_short"] for v in totals.values())),
            "long_term_gain_from_rebalancing": spread(sorted(v["rb_gain_long"] for v in totals.values()))}),
        "report_ages": {a: [r["wealth_end"] for r in rows if r["age_primary"] == a] for a in (persona["retirement"].get("checkpoint_ages") or _checkpoints_for(persona, horizon_H))},
        "horizon": {"H": horizon_H, "last_age": settings["last_age"], "source": settings.get("last_age_source", "caller"), "checkpoints": _checkpoints_for(persona, horizon_H),
                    "not_applicable": [a for a in _checkpoints_for(persona, horizon_H) if a <= _primary_age(persona)], "label": _hr.LABEL if horizon_H is not None else None},
    }
    #  (OUTPUT_PARAMETERS.md, 1 Dec 2026): the agreed output list, one implementation shared with the comparison engine (retirement/outputs.py).
    # Added beside the old keys, never over them, so every reader of  still finds what it read.
    from . import outputs as _outputs
    _ret = persona["retirement"]
    _by_need = settings["spending_mode"] == "income_need"
    _pp = _outputs.per_path(rows, _ret["withdrawal_start_age"], tips_rate, _ret.get("essential_spending_share"),
                            ((_ret.get("income_need") or {}).get("basis") if _by_need else "after_tax"))
    for _k, _v in _outputs.summary(_pp, rows, settings["last_age"], _ret.get("legacy_goal_amount"), _by_need).items():
        summary.setdefault(_k, _v)
    #  (R2 and R4 of the retirement fixes note, 2 Dec 2026), outputs only, added beside the old keys: whether the state tax could be computed in every simulated year, and that wash sales are not modelled.
    # The numbers are as before: a year without a state tax figure still counts as zero state tax in the total (the product side's decision); these fields only say so in a structured way.
    _real_tax = settings["tax_part"] == "real"
    _miss = [r for r in rows if r.get("tax_state") is None] if _real_tax else []
    summary.setdefault("state_tax_complete", (not _miss) if _real_tax else None)
    summary.setdefault("state_tax_missing_years", sorted({r["year"] for r in _miss}))
    summary.setdefault("state_tax_missing_share", (len(_miss) / len(rows)) if (_real_tax and rows) else 0.0)
    summary.setdefault("state_tax_missing_reason", next((n for n in sorted(tax_fn.notes) if " is not computed" in n), None) if (_real_tax and _miss) else None)
    summary.setdefault("wash_sales_modelled", False)
    summary.setdefault("state_tax_approximated", bool(_real_tax and any("federal AGI was used as the start" in n for n in getattr(tax_fn, "notes", []))))
    summary.setdefault("state_tax_approximation", next((n for n in sorted(getattr(tax_fn, "notes", [])) if "federal AGI was used as the start" in n), None))
    summary.setdefault("rmd_rule", {who: taxdata.rmd_rule(p["date_of_birth"]) for who, p in persona["household"].items() if who in ("primary", "spouse") and p})
    summary.setdefault("advisory_fee_policy", {"fee_for_unstated": settings.get("fee_for_unstated"), "accounts_charged": fee_count})
    need = persona["retirement"].get("income_need") or {}
    first_w = next((r for r in rows if r["phase"] == "withdrawing"), None)
    checks = {"income_need_per_year": need.get("annual_amount"), "income_need_basis": need.get("basis"),
              "first_withdrawal_year_gross_from_portfolio": first_w["withdrawn_from_portfolio_gross"] if first_w else None,
              "first_withdrawal_year_net_from_portfolio": first_w["withdrawn_from_portfolio_net"] if first_w else None,
              "first_withdrawal_year_net_spendable": first_w["net_spendable_after_tax"] if first_w else None,
              "legacy_goal": persona["retirement"].get("legacy_goal_amount")}
    if first_w and need.get("annual_amount"):
        # the persona's stated need against what the first withdrawal year delivers, on the persona's own basis (RE-108)
        if need.get("basis") == "after_tax":
            delivered = first_w["net_spendable_after_tax"] - first_w["one_off_needs"]
        else:
            delivered = (first_w["withdrawn_from_portfolio_gross"] + first_w["social_security"] + first_w["other_income"] + first_w["annuity_income"]
                         - first_w["one_off_needs"])               # a one-off need is not part of the yearly income
        checks["need_covered_share"] = delivered / need["annual_amount"]
        if delivered < 0.9 * need["annual_amount"]:
            flags.append("the persona's stated income need (%.0f a year, %s) is %.0f%% covered in the first withdrawal year (%.0f): the withdrawal rate, not the need, "
                         "sets the withdrawals (RE-108)" % (need["annual_amount"], need.get("basis"), 100 * delivered / need["annual_amount"], delivered))
    return {
        "status": "ok", "path": rows, "summary": summary, "checks": checks,
        "run_record": {"engine_version": ENGINE_VERSION, "persona_id": persona.get("persona_id"), "persona_hash": _hash(persona), "portfolio_hash": _hash(portfolio),
                       "comparison_key": _hash({k: scenario_set[k] for k in ("model", "paths", "years", "seed", "class_return", "inflation", "class_return_monthly") if k in scenario_set}),
                       "rebalancing": rb_cfg,
                       "settings": settings, "fee_for_unstated": settings.get("fee_for_unstated"), "price_model": scenario_set["model"], "flags": flags, "tax_engine_latency": latency,
                       "tax_table_rows_used": sorted(taxdata.USED.values(), key=lambda x: str(x.get("param")))},
    }


