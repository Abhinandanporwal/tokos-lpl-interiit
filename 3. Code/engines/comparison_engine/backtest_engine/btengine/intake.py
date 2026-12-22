"""I layer: any CI-schema record (a CI, or a PI as the gateway's post_transition_record) + the household -> a Book.

Nothing about a client is hard-coded: the household comes from a persona record, a tax profile, or the reference persona
matched by the record's persona_id (the transition engine's rules). A holding whose return source cannot be read is a
needs_input; nothing is invented.

Lot rule at the window start (ME, the user may veto; ARCHITECTURE section 4): every window starts with the record's
dollar values; each taxable lot keeps today's basis-to-value ratio and today's holding period (long-term if acquired
more than a year before the valuation date).

Unknown basis of a taxable lot (B40): estimated from the product's own price history, basis = value x price(acquired) /
price(latest), from the lot's acquisition date, or from the first month of the data when no date is given; flagged, and
the other end of a band (basis = value: no gain) is kept on the lot (alt_basis) so every result shows both ends.
Simple format with no basis: bought today (basis = value), unless `acquired` or `unrealized_gain` is given; the band's
other end is the same holding held since the first month of the data.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from . import taxes, te
from .data.build import DEPOSIT_SERIES

BUCKET_TAXABLE = "taxable"
BUCKET_DEFERRED = "tax_deferred"
BUCKET_FREE = "tax_free"
BUCKET_NQ = "after_tax_deferred_growth"
DEPOSIT_BY_NAME = {v.lower(): k for k, v in DEPOSIT_SERIES.items()}
CD_TERM = {3: "cd_3m", 6: "cd_6m", 12: "cd_12m", 24: "cd_24m", 36: "cd_36m", 48: "cd_48m", 60: "cd_60m"}


@dataclass
class Lot:
    value: float
    basis: float | None          # None = unknown (taxable only); non-taxable lots carry None and it is not used
    age_months: int              # months held on the valuation date
    alt_basis: float | None = None   # the other end of the basis band when the basis was not given (B40); None = basis given
    alt_age: int | None = None
    basis_rule: str = ""             # how the basis (and the alternative) were set, when not given


@dataclass
class Position:
    pid: str                     # holding id
    account_id: str
    bucket: str
    source: tuple                # ("panel", ticker) | ("rf",) | ("deposit", key) | ("rate", annual) | ("missing", why)
    ticker: str | None           # for trade costs
    value: float
    lots: list
    annuity_charge: float = 0.0  # yearly contract charges not inside any price (variable annuity M&E etc.)
    exit_terms: dict | None = None
    label: str = ""
    exposure_class: str = ""
    product_type: str = ""
    managed: bool = True         # False for held-away / restricted accounts: kept as they are, never rebalanced
    cost_to_sell_per_trade: float | None = None   # a trading cost the record states for this holding (SR-1 uses it first)
    cost_to_sell_pct: float | None = None
    series: object = None        #: the monthly return series of an annuity built from the synthetic package (source = ("series", label)), one value per panel month


@dataclass
class Account:
    account_id: str
    account_type: str
    bucket: str
    scope: str
    fee_rate: float              # advisory + plan fee rate a year, on the account value
    positions: list = field(default_factory=list)


@dataclass
class Book:
    record_id: str
    persona_id: str | None
    valuation_date: str
    total_value: float
    accounts: list
    persona: dict
    household_source: str
    baseline: object             # transition.taxmodel.Baseline
    risk_answer: dict | None
    needs_input: list
    flags: list
    transition_cost: float | None   # PI records: cost already taken out (from provenance), else None
    deferred_rule: object = None    # taxes.DeferredRule: how tax-deferred money is valued after tax
    client: dict = field(default_factory=dict)   # engine-only client facts actually used, each with its source

    def positions(self):
        return [p for a in self.accounts for p in a.positions]

    def basis_assumed(self):
        return [(p.pid, l.basis_rule) for p in self.positions() for l in p.lots if l.alt_basis is not None]

    def with_alt_basis(self):
        """a copy with every assumed basis replaced by the other end of its band"""
        import copy
        b = copy.deepcopy(self)
        for p in b.positions():
            for l in p.lots:
                if l.alt_basis is not None:
                    l.basis, l.age_months = l.alt_basis, (l.alt_age if l.alt_age is not None else l.age_months)
        return b


def _months_between(d0: str, d1: str) -> int:
    a, b = dt.date.fromisoformat(d0), dt.date.fromisoformat(d1)
    return max(0, (b.year - a.year) * 12 + (b.month - a.month) - (1 if b.day < a.day else 0))


def _estimate_lot(h, source, panel, mv, acq, age, flags, needs):
    """a taxable CI lot with an unknown basis -> an estimated Lot (B40), or None (left unknown: after-tax refused)"""
    hid = h["holding_id"]
    if source[0] in ("rf", "deposit", "rate"):
        flags.append(f"{hid}: unknown basis of a cash-like holding taken as its value (no gain)")
        return Lot(mv, mv, age)
    t = source[1] if source[0] in ("panel", "splice") else None
    ratio, held, note = price_ratio(panel, t, acq)
    if ratio is None:
        needs.append(f"{hid}: a taxable lot has an unknown basis and no price history to estimate it (after-tax value refused)")
        return None
    rule = (f"basis estimated from {t}'s price since {'acquisition ' + str(acq)[:7] if acq else 'the first month of the data'} "
            f"({ratio:.2f} x value); band end: basis = value (no gain)")
    flags.append(f"{hid}: unknown basis; {rule}" + (f"; {note}" if note else ""))
    return Lot(mv, mv * ratio, age if acq else held, alt_basis=mv, alt_age=age if acq else 0, basis_rule=rule)


def price_ratio(panel, ticker, acquired=None):
    """price(acquired month) / price(latest month) of a panel product, price only (no distributions) -> (ratio, months
    held, note). acquired None or before the data: the first price in the data (the longest holding the data can see)."""
    if not ticker or not panel.has(ticker):
        return None, None, "no price series"
    import numpy as np
    pr = panel.price[panel.idx[ticker]]
    labels = ["2016-11"] + list(panel.months)
    ok = np.where(~np.isnan(pr) & (pr > 0))[0]
    if not len(ok):
        return None, None, "no price"
    last = int(ok[-1])
    note = ""
    j = int(ok[0])
    if acquired:
        m = str(acquired)[:7]
        later = [int(i) for i in ok if labels[int(i)] >= m]
        if m < labels[int(ok[0])]:
            note = f"acquired {m}, before the data starts: basis from the first price ({labels[int(ok[0])]}), so the gain is understated"
        elif later:
            j = later[0]
        else:
            j = last
    held = (int(labels[last][:4]) - int(labels[j][:4])) * 12 + int(labels[last][5:7]) - int(labels[j][5:7])
    return float(pr[j] / pr[last]), held, note


_VAL = None          #: the record's valuation date, set by read for the synthetic fixed-annuity rate
_PERSONA = None      #: the household persona of the record being read (the annuitant's age for the synthetic income series)
_PENDING = {}        #: holding id -> (series, annuity charge override) built by _source for read


def _synth_fixed_rate(h, acct):
    """ B1-lite: the rate of a FIXED annuity from the synthetic package when the record states none, or when the contract is past its guarantee period (the client's stated rate then no longer holds): the package's renewal rule on the valuation date's curve. None without the package."""
    try:
        from . import synth_link
        if not synth_link.available() or _VAL is None:
            return None
        cc = synth_link.complete(acct, h, _VAL, None, "base")
        return None if cc.get("crediting_rate") is None else (float(cc["crediting_rate"]), (cc.get("sources") or {}).get("crediting_rate"))
    except Exception:
        return None


def _synth_series(h, acct, panel, flags):
    """ B1-B4: a held annuity's series from the synthetic package (annuity_series), or None (the old rule decides). Variable, indexed, income and (past-guarantee / no-rate) fixed annuities only."""
    try:
        from . import annuity_series
        from . import synth_link
        if panel is None or not synth_link.available() or _VAL is None:
            return None
        ann = (acct.get("account_facts") or {}).get("annuity") or {}
        pt = h.get("product_type")
        if pt == "fixed_annuity":                                            # a fixed contract inside its guarantee keeps the stated rate ( rule)
            gp, iss, rate = ann.get("guarantee_period_years"), ann.get("issue_date"), ann.get("crediting_rate")
            past = False
            try:
                past = bool(gp and iss and (int((dt.date.fromisoformat(str(_VAL)[:10]) - dt.date.fromisoformat(str(iss)[:10])).days // 365.25) + 1) > gp)
            except Exception:
                past = False
            if rate is not None and not past:
                return None
        r = annuity_series.build(acct, h, panel, _VAL, _PERSONA, flags)
        if r is None:
            return None
        ser, note, ch = r
        flags.append(note)
        _PENDING[h["holding_id"]] = (ser, ch)
        return ("series", "synthetic:" + str(pt))
    except Exception as e:                                                   # never break the read: the old rule applies
        flags.append(f"{h.get('holding_id')}: synthetic annuity series failed ({type(e).__name__}: {str(e)[:100]}); the old rule applies")
        return None


def _source(h, acct, panel, flags, needs):
    if h.get("product_type") in ("variable_annuity", "indexed_annuity", "income_annuity", "fixed_annuity") or ((acct.get("account_facts") or {}).get("annuity") or {}).get("annuitised"):
        sx = _synth_series(h, acct, panel, flags)
        if sx is not None:
            return sx
    ps = h.get("performance_source") or {}
    kind = ps.get("kind")
    ref = ps.get("series_ref")
    ticker = (h.get("product_ref") or {}).get("ticker")
    hid = h.get("holding_id")
    if kind == "price_series":
        if ref and panel.has(ref):
            return ("panel", ref)
        if ticker and panel.has(ticker):
            flags.append(f"{hid}: series_ref {ref!r} not in the panel, its ticker {ticker} used")
            return ("panel", ticker)
        needs.append(f"{hid}: price series {ref!r} is not in the data panel")
        return ("missing", "series not in panel")
    if kind == "labelled_proxy":
        label = (ps.get("proxy_label") or "")
        if ref and panel.has(ref):
            flags.append(f"{hid}: labelled proxy {ref} ({ps.get('proxy_reason') or 'no reason given'})")
            return ("panel", ref)
        tok = label.split()[0].strip("(),") if label else ""
        if tok and panel.has(tok):
            flags.append(f"{hid}: labelled proxy {tok} ({ps.get('proxy_reason') or label})")
            return ("panel", tok)
        if "t-bill" in label.lower() or "cash" in label.lower():
            flags.append(f"{hid}: cash sleeve earns the 13-week T-bill rate ({label})")
            return ("rf",)
        needs.append(f"{hid}: labelled proxy {label!r} names no series in the data panel")
        return ("missing", "proxy not in panel")
    if kind == "deposit_rate":
        key = DEPOSIT_BY_NAME.get((ref or "").lower())
        if key is None:
            if h.get("product_type") == "cd":
                term = (h.get("cd_terms") or {}).get("term_months") if isinstance(h.get("cd_terms"), dict) else None
                key = CD_TERM.get(term, "cd_12m")
            else:
                key = "savings"
            flags.append(f"{hid}: deposit earns the FDIC national {key} rate (series {ref!r} not named exactly; a labelled proxy for the client's bank)")
        return ("deposit", key)
    if kind == "crediting_rate":
        ann = (acct.get("account_facts") or {}).get("annuity") or {}
        rate = ann.get("crediting_rate")
        if rate is None:
            rate = ann.get("guaranteed_minimum_crediting_rate")
            if rate is not None:
                flags.append(f"{hid}: no crediting rate stated, the contract's guaranteed minimum {rate:.4f} used")
        gp, iss = ann.get("guarantee_period_years"), ann.get("issue_date")
        past = False
        try:
            past = bool(gp and iss and _VAL and (int((dt.date.fromisoformat(str(_VAL)[:10]) - dt.date.fromisoformat(str(iss)[:10])).days // 365.25) + 1) > gp)
        except Exception:
            past = False
        if rate is None or past:                                             #  B1-lite (the lead's decision of 29 Nov 2026): synthetic renewal rule, labelled;  behaviour without the package
            sx = _synth_fixed_rate(h, acct) if (ann.get("annuity_type") in (None, "fixed")) else None
            if sx is not None:
                flags.append(f"{hid}: fixed annuity {'past its guarantee period' if past else 'with no crediting rate'}: the synthetic renewal rate {sx[0]:.4f} a year is used in every window [{sx[1]}; synthetic (SYNTHETIC_ANNUITY_LONGEVITY v2.1)]")
                return ("rate", sx[0])
        if rate is None:
            needs.append(f"{hid}: crediting rate unknown")
            return ("missing", "crediting rate unknown")
        if rate is None:
            needs.append(f"{hid}: crediting rate unknown")
            return ("missing", "crediting rate unknown")
        flags.append(f"{hid}: fixed annuity grows at its credited rate {rate:.4f} a year in every window")
        return ("rate", float(rate))
    needs.append(f"{hid}: performance_source kind {kind!r} not readable")
    return ("missing", "unknown kind")


def _annuity_charge(acct):
    ann = (acct.get("account_facts") or {}).get("annuity") or {}
    ch = ann.get("annual_charges") or {}
    vals = [ch.get(k) for k in ("mortality_and_expense", "administrative", "rider", "subaccount")]
    known = [v for v in vals if isinstance(v, (int, float))]
    return float(sum(known)), any(v is None for v in vals) and bool(ann)


# accounts an LPL advisory fee can apply to (not bank deposits, employer plans, annuity contracts, 529/ABLE, HSA, equity compensation)
FEE_ELIGIBLE = {"taxable_brokerage", "traditional_ira", "rollover_ira", "sep_ira", "simple_ira", "roth_ira", "inherited_ira", "inherited_roth_ira", "utma_ugma"}


def read(record: dict, panel, persona=None, tax_profile=None, upgrade_legacy=False, fee_for_unstated=None, client=None):
    """-> (Book | None, error | None). error = {'code', 'message', 'details'}.
    fee_for_unstated: yearly advisory fee rate charged on an in-scope, fee-eligible account whose record states none
    (a PI from the gateway carries no fee: the proposed side's fee is a backend figure, cost rule A01). None = charge 0 and flag.
    client: engine-only facts {plan_until_age, withdrawal_start_age, risk_answer}; each falls back to the persona, then a flagged default.
    A record with "format": "simple" is read by read_simple (tickers and values or weights, no CI schema)."""
    if isinstance(record, dict) and record.get("format") == "simple":
        return read_simple(record, panel, persona, tax_profile, fee_for_unstated, client)
    if not isinstance(record, dict) or "accounts" not in record:
        return None, {"code": "bad_record", "message": "the portfolio must be a CI-schema record with accounts"}
    if upgrade_legacy:                     # same option as the gateway: missing required fields of the earlier schema become legal nulls
        from transition.legacy_ci import upgrade_ci
        record = upgrade_ci(record)
    p, src, warns, err = te.resolve_household(record, persona, tax_profile)
    if err:
        return None, err
    errors, notes = te.validate_ci(record, p)
    if errors:
        return None, {"code": "record_invalid", "message": "the record fails the CI schema or its rules", "details": errors[:40]}
    flags = [w.get("message", str(w)) for w in warns] + list(notes)
    needs = []
    val = record["valuation_date"]
    global _VAL, _PERSONA
    _VAL = val
    _PERSONA = p if isinstance(p, dict) else None
    _PENDING.clear()
    accounts = []
    for a in record["accounts"]:
        bucket = a["tax_bucket"]
        fee = (a.get("advisory_fee") or {}).get("rate")
        if fee is None:
            if fee_for_unstated is not None and a.get("scope", "in_scope") == "in_scope" and a["account_type"] in FEE_ELIGIBLE:
                fee = float(fee_for_unstated)
                flags.append(f"{a['account_id']}: no advisory fee in the record; {fee:.2%} a year is charged (setting fee_for_unstated: the proposed LPL fee, A01)")
            elif a.get("scope", "in_scope") != "in_scope" or a["account_type"] not in FEE_ELIGIBLE:
                flags.append(f"{a['account_id']}: held away or not an advisory account; no advisory fee charged")
                fee = 0.0
            else:
                flags.append(f"fee_unknown: {a['account_id']}: no advisory fee stated (charged 0)")
                fee = 0.0
        plan = (a.get("plan_fee") or {}).get("rate")
        if plan:
            fee += plan
        if (a.get("plan_fee") or {}).get("annual_amount"):
            flags.append(f"{a['account_id']}: plan fee given as a dollar amount, converted to a rate of today's value")
            fee += a["plan_fee"]["annual_amount"] / max(a["value"], 1.0)
        acc = Account(a["account_id"], a["account_type"], bucket, a.get("scope", "in_scope"), float(fee))
        ch, ch_unknown = _annuity_charge(a)
        if ch_unknown:
            flags.append(f"{a['account_id']}: some annuity charges unknown (not charged)")
        for h in a["holdings"]:
            source = _source(h, a, panel, flags, needs)
            lots = []
            for lot in h.get("lots") or []:
                basis = lot.get("basis_total") if lot.get("basis_status") == "known" else None
                acq = lot.get("acquisition_date")
                age = _months_between(acq, val) if acq else 0
                mv = float(lot["market_value"])
                if bucket == BUCKET_TAXABLE and basis is None:
                    lt = _estimate_lot(h, source, panel, mv, acq, age, flags, needs)
                    if lt is not None:
                        lots.append(lt)
                        continue
                if not acq and bucket == BUCKET_TAXABLE:
                    flags.append(f"{h['holding_id']}: a taxable lot has no acquisition date; held 0 months at the start (short-term, leans against it)")
                lots.append(Lot(mv, None if basis is None else float(basis), age))
            if not lots:
                lots = [Lot(float(h["market_value"]), None, 0)]
            if bucket == BUCKET_NQ:          # investment in the contract is the basis of a non-qualified annuity
                inv = ((a.get("account_facts") or {}).get("annuity") or {}).get("investment_in_contract")
                tot = sum(l.value for l in lots)
                if inv is None:
                    needs.append(f"{h['holding_id']}: non-qualified annuity without investment_in_contract (after-tax value refused)")
                for l in lots:
                    l.basis = None if inv is None else float(inv) * l.value / max(tot, 1e-9)
            et = h.get("exit_terms")
            pend = _PENDING.pop(h["holding_id"], None) if source[0] == "series" else None
            acc.positions.append(Position(h["holding_id"], a["account_id"], bucket, source,
                                          (h.get("product_ref") or {}).get("ticker"), float(h["market_value"]), lots,
                                          (ch if (pend is None or pend[1] is None) else pend[1]) if h.get("product_type", "").endswith("annuity") else 0.0,
                                          et if et and et.get("kind") not in (None, "none") else None,
                                          h.get("holding_name", ""), h.get("exposure_class") or "", h.get("product_type") or "",
                                          a.get("scope", "in_scope") == "in_scope"))
            hc = h.get("costs") or {}
            acc.positions[-1].series = pend[0] if pend else None
            acc.positions[-1].cost_to_sell_per_trade = hc.get("cost_to_sell_per_trade")
            acc.positions[-1].cost_to_sell_pct = hc.get("cost_to_sell_pct")
        accounts.append(acc)
    tc = None
    for pv in record.get("provenance") or []:
        if isinstance(pv, dict) and "wealth" in str(pv.get("field", "")).lower():
            tc = (record.get("wealth_reconciliation") or {}).get("difference")
    try:
        base = te.baseline(p)
    except Exception as e:  # a persona the tax model cannot read
        return None, {"code": "household_unreadable", "message": f"the tax model could not read the household: {e}"}
    flags += [f"tax baseline: {f}" for f in base.flags]
    rule, risk, cl = client_facts(p, base, client, flags)
    return Book(record.get("ci_id") or "portfolio", record.get("persona_id"), val, float(record["total_value"]), accounts, p, src,
                base, risk, needs, flags, tc, rule, cl), None


# ---------------------------------------------------------------------- client facts (engine-only parameters)
RISK_ANSWERS = ("less", "same", "more")


def _synth_last_age(p):
    """ B5: the last age of the shared horizon rule for this household, or None without the package (then the old default applies)"""
    try:
        from . import horizon_rule, synth_link
        if not synth_link.available() or not isinstance(p, dict) or _VAL is None:
            return None
        return horizon_rule.last_age(horizon_rule.horizon(synth_link.synth(), p, _VAL))
    except Exception:
        return None


def client_facts(p, base, client, flags):
    """-> (DeferredRule, risk answer | None, facts used with sources). The household is a list of parameters: each fact
    comes from `client` (settings), else from the persona record if it has one, else an engine default that is flagged."""
    client = dict(client or {})
    ret = ((p or {}).get("retirement") or {}) if isinstance(p, dict) else {}
    used = {}

    def pick(key, persona_val, default):
        if client.get(key) is not None:
            used[key] = {"value": client[key], "source": "settings.client"}
        elif persona_val is not None:
            used[key] = {"value": persona_val, "source": "persona record"}
        elif default is not None:
            used[key] = {"value": default, "source": "engine default"}
            flags.append(f"client: {key} not given; engine default {default:g} used (settings.client.{key} sets it)")
        else:
            used[key] = {"value": None, "source": "not given"}
        return used[key]["value"]
    h_last = _synth_last_age(p)                                                   #  B5: the shared horizon rule's last age (max(100, H)) when the package is there; else 100
    explicit_terminal = client.get("terminal_age")
    if client.get("plan_until_age") is None and explicit_terminal is not None:
        pu = float(explicit_terminal)
        used["plan_until_age"] = {"value": pu, "source": "settings.terminal_age"}
    else:
        pu = pick("plan_until_age", ret.get("horizon_age"), h_last if h_last is not None else taxes.DEFAULT_PLAN_UNTIL_AGE)
    if h_last is not None and used["plan_until_age"]["source"] == "engine default":
        used["plan_until_age"]["source"] = "mortality horizon (the shared horizon rule, synthetic annuity package)"
        flags[-1:] = [f"client: plan_until_age not given; the later of 100 and the mortality horizon, {h_last:g}, used (synthetic annuity package; settings.terminal_age or settings.client.plan_until_age sets it)"]
    elif h_last is None and used["plan_until_age"]["source"] == "engine default":
        used["plan_until_age"]["source"] = "shared horizon rule default (100; synthetic annuity package unavailable)"
        flags[-1:] = [f"client: plan_until_age not given; shared default {taxes.DEFAULT_PLAN_UNTIL_AGE:g} used because the synthetic annuity package is unavailable (settings.terminal_age or settings.client.plan_until_age sets it)"]
    sa = pick("withdrawal_start_age", ret.get("withdrawal_start_age"), round(max(base.age, taxes.DEFAULT_WITHDRAWAL_START_AGE), 2))
    srcs = {used[k]["source"] for k in ("plan_until_age", "withdrawal_start_age")}
    rule = taxes.deferred_rule(base.age, pu, sa, "/".join(sorted(srcs)))
    prisk = (p or {}).get("risk") if isinstance(p, dict) else None
    prisk = prisk if isinstance(prisk, dict) and prisk.get("change_vs_current") else None
    risk = pick("risk_answer", prisk, None)
    if risk is not None and (not isinstance(risk, dict) or risk.get("change_vs_current") not in RISK_ANSWERS):
        flags.append(f"client: risk_answer {risk!r} unreadable (needs change_vs_current in {RISK_ANSWERS}); ignored")
        risk = None
        used["risk_answer"] = {"value": None, "source": "unreadable"}
    used["deferred_rule"] = rule.describe()
    used["age"] = round(base.age, 2)
    return rule, risk, used


# ---------------------------------------------------------------------- simple portfolios (trial PIs, any weights)
SIMPLE_BUCKETS = {"taxable": BUCKET_TAXABLE, "tax_deferred": BUCKET_DEFERRED, "tax_free": BUCKET_FREE}


_FOLDER_CLASS = {"01": "individual_stock", "02": "us_total_mid_small", "03": "bonds_nominal", "04": "tips", "05": "cash_and_t_bills",
                 "06": "gold_and_commodities", "07": "crypto", "08": "real_estate_listed"}   # the transition engine's default by data domain (postrecord.DOMAIN)


def _simple_class(t, source):
    """asset class of a simple-format holding with none given: cash, else the transition engine's default for its data domain"""
    if source[0] in ("rf", "deposit") or t == "CASH":
        return "cash_and_t_bills"
    try:
        from . import te
        row = te.cost_book().prod.get(t)
        return _FOLDER_CLASS.get(str(row["domain"])[:2], "unknown") if row else "unknown"
    except Exception:  # noqa: BLE001 - no cost data: the class stays unknown (flagged by the caller)
        return "unknown"


def _simple_lot(h, hid, t, source, v, bucket, panel, val, flags):
    """one lot of a simple-format holding. Taxable basis, in order: `basis`; value - `unrealized_gain`; estimated from
    the price history since `acquired` (B40); else bought today (basis = value), with the band's other end = held since
    the first month of the data. Non-taxable: no basis."""
    months = int(h.get("months_held", 0))
    if months < 0:
        raise ValueError(f"{hid}: months_held below zero")
    for k in ("basis",):
        if h.get(k) is not None and float(h[k]) < 0:
            raise ValueError(f"{hid}: {k} below zero")
    if h.get("unrealized_gain") is not None and float(h["unrealized_gain"]) > v:
        raise ValueError(f"{hid}: unrealized_gain is larger than the value (the basis would be below zero)")
    if bucket != BUCKET_TAXABLE:
        return Lot(v, None, months)
    if h.get("basis") is not None:
        return Lot(v, float(h["basis"]), months)
    if h.get("unrealized_gain") is not None:
        return Lot(v, v - float(h["unrealized_gain"]), months)
    acq = h.get("acquired")
    if acq:
        acq = str(acq)
        try:
            d = dt.date.fromisoformat(acq if len(acq) > 7 else acq + "-01")
        except ValueError:
            d = None
        if d is None or d.isoformat() > val:
            flags.append(f"{hid}: acquisition date {acq!r} is " + ("not a date" if d is None else "after the valuation date") + "; ignored")
            acq = None
    if acq:
        held = _months_between(acq if len(acq) > 7 else acq + "-01", val)
        if source[0] == "panel":
            ratio, _, note = price_ratio(panel, t, acq)
            if ratio is not None:
                rule = f"basis estimated from {t}'s price since {acq[:7]} ({ratio:.2f} x value); band end: basis = value"
                flags.append(f"{hid}: no basis given; {rule}" + (f"; {note}" if note else ""))
                return Lot(v, v * ratio, held, alt_basis=v, alt_age=held, basis_rule=rule)
        flags.append(f"{hid}: no basis given and none can be estimated; basis = value")
        return Lot(v, v, held)
    if source[0] == "panel":
        ratio, held, _ = price_ratio(panel, t, None)
        if ratio is not None:
            rule = f"no basis given: bought today (basis = value); band end: held since the first month of the data ({ratio:.2f} x value)"
            flags.append(f"{hid}: {rule}")
            return Lot(v, v, months, alt_basis=v * ratio, alt_age=held, basis_rule=rule)
    flags.append(f"{hid}: no basis given; bought today (basis = value)")
    return Lot(v, v, months)


def read_simple(spec, panel, persona=None, tax_profile=None, fee_for_unstated=None, client=None):
    """A portfolio given as tickers and dollars (or weights), with no CI schema: for the optimiser's trial PIs or any
    hand-made portfolio.
      {"format": "simple", "portfolio_id", "valuation_date", "persona_id"?, "total_value"? (needed with weights),
       "accounts": [{"account_id", "tax_bucket": taxable | tax_deferred | tax_free, "fee_rate"?,
                     "holdings": [{"ticker" (or "CASH"), "value" | "weight", "basis"? | "unrealized_gain"? | "acquired"?, "months_held"?}]}]}
    A taxable holding without basis, gain or acquisition date is a purchase made today (basis = value), as after a
    transition; its band's other end is the holding held since the first month of the data (B40).
    A ticker not in the panel is a needs_input. The household comes from persona / tax_profile / persona_id as for a CI."""
    flags, needs = [], []
    if not isinstance(spec.get("accounts"), list) or not spec["accounts"]:
        return None, {"code": "bad_record", "message": "a simple portfolio needs a non-empty `accounts` list"}
    val = spec.get("valuation_date")
    try:
        dt.date.fromisoformat(val)
    except (TypeError, ValueError):
        return None, {"code": "bad_record", "message": "a simple portfolio needs valuation_date YYYY-MM-DD"}
    p, src, warns, err = te.resolve_household({"persona_id": spec.get("persona_id"), "valuation_date": val}, persona, tax_profile)
    if err:
        return None, err
    flags += [w.get("message", str(w)) for w in warns]
    tv = spec.get("total_value")
    accounts, total = [], 0.0
    for i, a in enumerate(spec["accounts"]):
        aid = a.get("account_id") or f"ACC{i + 1}"
        bucket = SIMPLE_BUCKETS.get(a.get("tax_bucket"))
        if bucket is None:
            return None, {"code": "bad_record", "message": f"{aid}: tax_bucket must be one of {sorted(SIMPLE_BUCKETS)}"}
        fee = a.get("fee_rate")
        if fee is not None and (not isinstance(fee, (int, float)) or fee < 0 or fee > 0.2):
            return None, {"code": "bad_record", "message": f"{aid}: fee_rate must be a number from 0 to 0.20 a year, got {fee!r}"}
        if fee is None:
            if fee_for_unstated is not None:
                fee = float(fee_for_unstated)
                flags.append(f"{aid}: no advisory fee in the record; {fee:.2%} a year is charged (setting fee_for_unstated: the proposed LPL fee, A01)")
            else:
                fee = 0.0
                flags.append(f"fee_unknown: {aid}: no advisory fee stated (charged 0)")
        acc = Account(aid, a.get("account_type") or a["tax_bucket"], bucket, a.get("scope", "in_scope"), float(fee))
        for j, h in enumerate(a.get("holdings") or []):
            t = h.get("ticker")
            hid = h.get("holding_id") or f"{aid}H{j + 1}"
            if "value" in h:
                v = float(h["value"])
            elif "weight" in h and tv:
                v = float(h["weight"]) * float(tv)
            else:
                return None, {"code": "bad_record", "message": f"{hid}: give `value`, or `weight` with the portfolio's total_value"}
            if v < 0:
                return None, {"code": "bad_record", "message": f"{hid}: negative value"}
            if v == 0:
                continue
            if t == "CASH":
                source = ("rf",)
                flags.append(f"{hid}: CASH earns the 13-week T-bill rate")
            elif t and panel.has(t):
                source = ("panel", t)
            else:
                needs.append(f"{hid}: ticker {t!r} is not in the data panel")
                source = ("missing", "ticker not in panel")
            lots = [_simple_lot(h, hid, t, source, v, bucket, panel, val, flags)]
            ex = h.get("exposure_class") or _simple_class(t, source)
            if not h.get("exposure_class") and source[0] == "panel":
                flags.append(f"{hid}: asset class of {t} taken as {ex} from its data folder (assumed; give exposure_class for the shared rebalancing rule)")
            acc.positions.append(Position(hid, aid, bucket, source, t if source[0] == "panel" else None, v, lots, label=t or "",
                                          exposure_class=ex, managed=a.get("scope", "in_scope") == "in_scope"))
            total += v
        accounts.append(acc)
    if total <= 0:
        return None, {"code": "bad_record", "message": "the portfolio holds nothing"}
    if tv and abs(total - float(tv)) > 0.01 * float(tv):
        flags.append(f"holdings add to {total:.2f}, total_value says {float(tv):.2f}; the holdings are used")
    try:
        base = te.baseline(p)
    except Exception as e:
        return None, {"code": "household_unreadable", "message": f"the tax model could not read the household: {e}"}
    flags += [f"tax baseline: {f}" for f in base.flags]
    rule, risk, cl = client_facts(p, base, client, flags)
    return Book(spec.get("portfolio_id") or "portfolio", spec.get("persona_id"), val, total, accounts, p, src, base, risk, needs, flags,
                None, rule, cl), None
