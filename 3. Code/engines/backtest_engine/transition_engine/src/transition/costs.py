"""Cost lookup for the transition engine. Reads ONLY reference/costs/COST_TIERS_RULES.csv and COST_TABLE_BY_PRODUCT.csv.

Units: the cost tables are PERCENT (0.11 = 0.11%). Everything exposed here is a DECIMAL (0.0011) or US dollars.  (constraint 20)
Scenarios: 'favours' | 'base' | 'against'  (named by their effect on the verdict, as in the tables).
A published spread is a FULL spread: charge HALF per leg, both legs pay.   (D22)
The fund expense ratio is never charged here.                              (D21)
"""
import csv
import datetime as dt
import os

REF = os.path.join(os.path.dirname(__file__), "..", "..", "reference", "costs")
SCN = ("favours", "base", "against")
_CAT = {}


def catalogue_year_max():
    """per contract year, the highest rate in the fixed-MVA catalogue schedules (annuity.AnnuityCatalog.per_year_max), computed once from the data"""
    if "m" not in _CAT:
        from .annuity import AnnuityCatalog
        _CAT["m"] = AnnuityCatalog().per_year_max()
    return _CAT["m"]


def unknown_exit_rate():
    """the highest single surrender rate in the catalogue: used when neither the contract year nor its schedule is known"""
    return max(catalogue_year_max())


FLAG_SEP = " || "                                              # exit_rate returns ONE flag string; an assumption with a band returns two flags joined by this (split_flags)
CASH = "CASH"  # the cash sleeve: no trade charge, no spread (bank deposit / cash sleeve; money-market FUNDS are mutual funds and DO pay the fund charge)


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def split_flags(f):
    return [x for x in (f or "").split(FLAG_SEP) if x]


class CostBook:
    def __init__(self, ref=REF):
        self.rules = {}
        for r in csv.DictReader(open(os.path.join(ref, "COST_TIERS_RULES.csv"), encoding="utf-8")):
            self.rules[r["rule_id"]] = {"fav": _f(r["favours_transition_value"]), "base": _f(r["base_value"]), "ag": _f(r["against_transition_value"]),
                                        "status": r["status"], "basis": r["base_basis"]}
        self.prod = {}
        for r in csv.DictReader(open(os.path.join(ref, "COST_TABLE_BY_PRODUCT.csv"), encoding="utf-8")):
            self.prod[r["product_id"]] = r

    # ---------------------------------------------------------------- generic rule values
    def rule(self, rid, scn="base"):
        r = self.rules[rid]
        v = {"favours": r["fav"], "base": r["base"], "against": r["ag"]}[scn]
        return v

    # ---------------------------------------------------------------- products
    def known(self, ticker):
        return ticker == CASH or ticker in self.prod

    def tradable_in_sam(self, ticker):
        if ticker == CASH:
            return True
        p = self.prod.get(ticker)
        return bool(p) and p["can_be_held_in_lpl_sam"] == "yes"

    def kind(self, ticker):
        return "cash" if ticker == CASH else self.prod[ticker]["instrument_kind"]

    def trade_charge(self, ticker, scn="base"):
        """fixed dollars per trade inside LPL SAM (one purchase or one sale)"""
        if ticker == CASH:
            return 0.0
        v = _f(self.prod[ticker]["sam_trade_charge_usd_" + scn])
        if v is None:
            if str(self.prod[ticker].get("sam_trade_charge_rule") or "").startswith("none"):
                return 0.0          # 30 Nov 2026: the DATA says there is no SAM charge (product not held in SAM, e.g. spot crypto); flagged by flags_for
            raise KeyError("no SAM trade charge for " + ticker)
        return v

    def half_spread(self, ticker, scn="base"):
        """decimal, per leg (half of the full spread). 0 for cash and for funds priced at NAV."""
        if ticker == CASH:
            return 0.0
        v = _f(self.prod[ticker]["spread_full_percent_" + scn])
        if v is None:
            return 0.0  # mutual funds: not_applicable (priced at NAV). Crypto: flagged elsewhere (P06 not charged)
        return v / 100.0 / 2.0

    def flags_for(self, ticker):
        """cost-data flags the output must show (constraint 18)"""
        out = []
        if ticker == CASH:
            return out
        p = self.prod.get(ticker)
        if p is None:
            return ["unknown_product:" + ticker]
        if str(p.get("sam_trade_charge_rule") or "").startswith("none") and _f(p.get("sam_trade_charge_usd_base")) is None:
            out.append("unsourced_cost:%s is not held in SAM: no SAM trade charge; its own venue's fee (%s) is not charged" % (ticker, p.get("spread_rule") or "exchange fee"))
        k = p["instrument_kind"]
        if k == "crypto_spot":
            out.append("unsourced_cost:P06 crypto market spread not charged")
        if p["spread_status"] == "ASSUMPTION_no_own_figure":
            out.append("assumed_spread:P02 " + ticker)
        if k == "mutual_fund":
            out.append("assumed_fund_trade_charge:T04")
        return out

    # ---------------------------------------------------------------- sale of a holding that is sold INSIDE SAM after in-kind transfer
    # base/favours: T-row charge (fixed) + half spread. against: X02 REPLACES the T-row charge by 1.5% of the amount, minimum $30 (constraint / D25).
    def against_sell_commission(self, amount):
        mx = self.rule("X02", "against") / 100.0 if self.rule("X02", "against") is not None else 0.015
        mn = self.rule("X01", "base")  # the $30 minimum
        return max(mn, mx * amount) if amount > 0 else 0.0

    # ---------------------------------------------------------------- account-level fees
    def termination_fee(self):
        return self.rule("C03", "base")  # $125 retirement account closed / fully transferred out (PROXY for an outside custodian)

    def outgoing_transfer_fee(self):
        return self.rule("C04", "base")  # $125 non-retirement account fully transferred out

    # ---------------------------------------------------------------- exit terms of a CI holding (CI schema: exit_terms)
    @staticmethod
    def exit_rate(exit_terms, valuation_date, scn="base", deferred_annuity=False):
        """charge rate that applies to a sale/withdrawal on the valuation date, or 0.0.  Returns (rate, flag|None).
        year 1 = first year after anchor_date. If an end_date exists the charge applies up to it; with no end_date the schedule's
        last listed year is the last charged year (assumption, labelled).
        INCOMPLETE terms (R2, spec section 4): kind `surrender_charge` with a null anchor date or an empty schedule is NEVER $0 (it used to be, and leaned FOR the transition).
        base = against = a labelled default from our own annuity data; favours = 0%. Other kinds with incomplete terms stay as before: $0 and flagged `exit_terms_incomplete`
        (R1 rejects the illegal forms). `scn` is the scenario the caller prices (favours | base | against)."""
        if not exit_terms or exit_terms.get("kind") in (None, "none"):
            if deferred_annuity:                                    # R11 (D109): for a DEFERRED ANNUITY the schema cannot tell `none` from unknown, so `none` is an unknown schedule: the default, a band and a flag, never a silent $0
                return CostBook._assumed_exit_rate(None, [], None, dt.date.fromisoformat(valuation_date) if isinstance(valuation_date, str) else valuation_date, scn, recorded_none=True)
            return 0.0, None
        anchor = exit_terms.get("anchor_date")
        sched = exit_terms.get("schedule") or []
        v = dt.date.fromisoformat(valuation_date) if isinstance(valuation_date, str) else valuation_date
        end = exit_terms.get("end_date")
        if not anchor or not sched:
            if exit_terms.get("kind") != "surrender_charge":
                return 0.0, "exit_terms_incomplete: charge not costed"
            if end and v > dt.date.fromisoformat(end):
                return 0.0, None                                    # a stated end date that has passed: the schedule is over, nothing is unknown about the amount
            return CostBook._assumed_exit_rate(anchor, sched, end, v, scn)
        a = dt.date.fromisoformat(anchor)
        if v < a:
            return 0.0, "exit_anchor_after_valuation"
        year = int((v - a).days // 365.25) + 1
        if end:
            if v > dt.date.fromisoformat(end):
                return 0.0, None
        elif year > max(s["from_year"] for s in sched):
            return 0.0, None
        rate = 0.0
        for s in sorted(sched, key=lambda s: s["from_year"]):
            if s["from_year"] <= year:
                rate = s["rate"]
        return float(rate), ("exit_end_date_missing: last scheduled rate assumed to end with its year" if not end else None)

    @staticmethod
    def _assumed_exit_rate(anchor, sched, end, v, scn, recorded_none=False):
        """R2: the surrender charge of a contract whose own terms are incomplete. A labelled default from the FIXED-MVA catalogue (user 14 Nov: that is the default, whoever issued the
        contract) that leans AGAINST the transition (base = against), 0% in the favours band. Never a silent zero: a contract year past every catalogue schedule is said so."""
        band = "band:exit terms incomplete: favours 0%% / base %s / against %s of the amount above the free share"
        ymax = catalogue_year_max()
        if anchor and not sched:                                    # the year is known, the schedule is not: the catalogue's per-year maximum for that year
            a = dt.date.fromisoformat(anchor)
            if v < a:
                return 0.0, "exit_anchor_after_valuation"
            year = int((v - a).days // 365.25) + 1
            if year <= len(ymax):
                rate = ymax[year - 1]
                why = "assumed:surrender schedule missing for a surrender-charge contract: contract year %d, the highest rate any fixed-MVA catalogue schedule charges in that year, %.0f%%" % (year, 100 * rate)
            elif end:                                               # a stated end date that has not passed: the last catalogue rate holds until it
                rate = ymax[-1]
                why = "assumed:surrender schedule missing for a surrender-charge contract: contract year %d is past every catalogue schedule (%d years) but the stated end date has not passed, so the last catalogue rate %.0f%% is held until it" % (year, len(ymax), 100 * rate)
            else:                                                   # no end date and past every schedule in our data: no charge, but SAID, never silent
                return 0.0, ("assumed:surrender schedule and end date missing for a surrender-charge contract in contract year %d: no catalogue schedule runs past %d years, so NO charge is assumed "
                             "(give the schedule or an end date to confirm)" % (year, len(ymax)))
        else:                                                       # the schedule is known (or neither is), the year is not: the highest rate that can apply
            rate = max([x["rate"] for x in sched] or [unknown_exit_rate()])
            why = "assumed:anchor date missing for a surrender-charge contract: the year is unknown, so the highest rate %s (%.0f%%) is charged" % (
                "of the contract's own schedule" if sched else "in the fixed-MVA catalogue", 100 * rate)
            if recorded_none:
                why = ("assumed:the CI records exit terms `none` for a deferred annuity, which the schema cannot tell from unknown: the highest rate in the fixed-MVA catalogue (%.0f%%) is charged "
                       "on the amount above the free share (a contract that truly has no surrender charge costs less)" % (100 * rate))
        flag = why + " (leans against the transition; favours band 0%)" + FLAG_SEP + band % ("%.0f%%" % (100 * rate), "%.0f%%" % (100 * rate))
        if scn == "favours":
            return 0.0, flag
        return float(rate), flag
