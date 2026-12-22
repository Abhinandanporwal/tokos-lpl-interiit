"""PI writer (step 7, PROMPT section 5): one final book + its safe placement (core/placement.py, D6) -> a post-transition
record in the CI schema 0.1.0 (a PI is "CI-shaped", CI_SCHEMA.md section 8).

- Kept side: every CI lot is scaled by the share the book keeps (`sells` by lot_id); units and basis scale with it.
- New side: the buys placed in each real account. A ticker already held in that account grows (outside a taxable account
  the single lot grows: rules.py; in a taxable account a new lot dated the valuation date, basis = cost); otherwise a new
  holding is built from the package's own data (product master, prices, SEC fees, CostModel), never from the generator.
- Accounts that cannot hold a fund or cash sweep (bank deposits; annuity contracts are handled by placement, D4) pass their
  placed buys to a fund-capable account of the same owner and tax pot (owner question OQ1; flagged on the PI).
- Tax and cost are paid inside (owner decision 14 Nov 2026, testbench export): total_value = CI + cash for taxes - tax - cost;
  wealth_reconciliation.difference shows the gap and the tolerance covers it.
- The proposed side's advisory fee is never written into the record (CI_SCHEMA.md: a backend assumption): the CI's own fee
  stays. Lineage (CI_SCHEMA section 8) has no schema field: it goes to `_actions.json` and the provenance.
Gap-fillers are written to `synthetic` (labelled SYNTHETIC) and to the record's `unknown_fields`.
"""
from __future__ import annotations

import copy
import re

import pandas as pd

from .. import sleeves as SLV
from ..core.solver import is_cash

# copied from generator  (DATA_DOMAIN, DOMAIN_FOLDER)
DATA_DOMAIN = {"01": "equities_and_indices", "02": "etfs_and_mutual_funds", "03": "bonds_nominal_treasuries", "04": "tips",
               "05": "cash_and_t_bills", "06": "gold_and_commodities", "07": "bitcoin_ethereum", "08": "real_estate_listed"}
DOMAIN_FOLDER = {"01": "01_Equities_and_indices", "02": "02_ETFs_and_mutual_funds", "03": "03_Bonds_and_nominal_Treasuries",
                 "04": "04_TIPS", "05": "05_Cash_and_T-bills", "06": "06_Gold_and_commodities", "07": "07_Bitcoin_and_Ethereum",
                 "08": "08_Real_estate_listed_REIT_or_fund"}
# owner G2 (16 Nov): the sleeve -> exposure_class map lives in optengine/sleeves.py (one table for the whole engine)
from ..core.placement import holds_funds  # noqa: E402  (G1 account-type table; OQ1)
VAL_TOL = 1.0
# owner Q-O3 (16 Nov): a new fund with no 12-month split in the master gets its income character from its sleeve (SYNTHETIC,
# source "sleeve rule"); a sleeve not listed here stays unknown. Shares: (key, foreign tax paid: 0.0 = none expected, None = unknown)
_BOND = ("treasury_short", "treasury_intermediate", "treasury_long", "us_aggregate", "us_short_bond", "us_high_yield",
         "us_corporate_ig", "cash", "tips")
_US_EQ = ("us_large_blend", "us_large_value", "us_factor_dividend", "us_large_growth", "us_total_market", "us_mid_cap", "us_small_cap")
_INTL_EQ = ("intl_developed", "intl_emerging", "intl_total")
SLEEVE_CHARACTER = {**{k: ("ordinary_dividend", 0.0) for k in _BOND}, "intl_bonds": ("ordinary_dividend", None),
                    "muni_bonds": ("tax_exempt_interest", 0.0), **{k: ("qualified_dividend", 0.0) for k in _US_EQ},
                    **{k: ("qualified_dividend", None) for k in _INTL_EQ}, "us_real_estate": ("reit_dividend", 0.0),
                    "intl_real_estate": ("reit_dividend", None)}
_SHARES = ("ordinary_interest", "ordinary_dividend", "qualified_dividend", "tax_exempt_interest", "treasury_interest",
           "reit_dividend", "capital_gain_distribution", "return_of_capital")


def sleeve_character(sleeve: str) -> tuple[dict, dict] | None:
    """(income fields, tax_flags fields) a plain fund of this sleeve is assumed to have; None = cannot be inferred."""
    s_ = str(sleeve or "")
    r = ("qualified_dividend", 0.0) if s_.startswith("sector_") else SLEEVE_CHARACTER.get(s_)
    if r is None:
        return None
    key, foreign = r
    inc = {k: (1.0 if k == key else 0.0) for k in _SHARES}
    inc.update({"character_source": "assumption"})
    return inc, {"k1_reporting": False, "collectible": False, "foreign_tax_paid": foreign, "qof": {"flag": False}}


class PIWriteError(ValueError):
    """The book cannot be written as a CI-shaped record (the reason says why); the candidate keeps its row and actions.
    `status` names the case for candidates.csv (placement_status)."""

    def __init__(self, msg: str, status: str = "not_writable"):
        super().__init__(msg)
        self.status = status


def exposure_of(sleeve: str, domain: str | None = None) -> tuple[str, bool]:
    """(exposure_class, from the domain fallback) from the one sleeve table (G2); none -> not writable (OQ6)."""
    e, fb = SLV.exposure(sleeve, domain)
    if e is None:
        raise PIWriteError(f"sleeve {sleeve!r} has no exposure_class (owner OQ6)", "no_exposure_class")
    return e, fb


def _r2(x) -> float:
    return round(float(x) + 0.0, 2)


def _scale_lot(l: dict, keep: float) -> dict:
    l = copy.deepcopy(l)
    l["market_value"] = _r2(l["market_value"] * keep)
    if l.get("units") is not None:
        l["units"] = round(l["units"] * keep, 6)
    if l.get("basis_total") is not None:
        l["basis_total"] = _r2(l["basis_total"] * keep)
    return l


def _refresh(acc: dict) -> None:
    for h in acc["holdings"]:
        h["market_value"] = _r2(sum(l["market_value"] for l in h["lots"]))
        if h["units"] is not None:
            h["units"] = round(sum(l["units"] or 0 for l in h["lots"]), 6)
    acc["holdings"] = [h for h in acc["holdings"] if h["lots"] and h["market_value"] > 0.009]
    acc["value"] = _r2(sum(h["market_value"] for h in acc["holdings"]))


def safe_name(label: str) -> str:
    return re.sub(r"_+", "_", re.sub(r"[^A-Za-z0-9]", "_", label.replace("λ", "lam"))).strip("_")


_TICKER_ROWS: dict = {}


def _ticker_rows(prices) -> dict:
    """ticker -> positions of its rows in the price table (ascending, so the original row order is kept); built once per table. The table is read-only in the engine."""
    key = id(prices)
    hit = _TICKER_ROWS.get(key)
    if hit is None or hit[0] is not prices or hit[1] != len(prices):
        hit = (prices, len(prices), prices.groupby("product_id", sort=False).indices)
        _TICKER_ROWS.clear()
        _TICKER_ROWS[key] = hit
    return hit[2]


class _Builder:
    """New holdings from the package's data (ctx.data): name, kind, sleeve, expense ratio, yield (product master), price on
    the valuation date (prices), 12b-1 and front load (SEC table), selling costs (CostModel)."""

    def __init__(self, ctx, ci: dict):
        self.ctx, self.md, self.costs = ctx, ctx.data, ctx.models.costs
        self.master = ctx.data.master.set_index("instrument")
        self.vd = pd.Timestamp(ci["valuation_date"])
        tpl = next(h for a in ci["accounts"] for h in a["holdings"])
        self.tpl_hold, self.tpl_lot = tpl, tpl["lots"][0]
        ids = [int(h["holding_id"][1:]) for a in ci["accounts"] for h in a["holdings"]
               if h["holding_id"][:1] == "H" and h["holding_id"][1:].isdigit()]
        self.n = max(ids, default=0)
        self.synthetic, self.unknown, self.clamps = [], [], []

    def _null(self, d: dict) -> dict:
        return {k: (self._null(v) if isinstance(v, dict) else ([] if isinstance(v, list) else None)) for k, v in d.items()}

    def price(self, t: str) -> tuple[float, str, str]:
        p = self.md.prices
        rows = _ticker_rows(p).get(t)                          #: the rows of this ticker, found through a one-time index (the same rows in the same order as `p.product_id == t`, without scanning two million rows for every holding)
        s = p.iloc[rows] if rows is not None else p.iloc[0:0]
        s = s[s.date <= self.vd]
        if s.empty:
            raise PIWriteError(f"{t}: no price on or before the valuation date")
        last = s.loc[s.date.idxmax()]
        return float(last.close), str(last.date.date()), str(s.date.min().date())

    def holding(self, t: str, value: float, account: dict) -> dict:
        self.n += 1
        hid = f"H{self.n:03d}"
        h = self._null(self.tpl_hold)
        h.update({"holding_id": hid, "lots": []})
        taxable = account["tax_bucket"] == "taxable"
        if t == "CASH_SWEEP":
            # SYNTHETIC: cash left by the settlement (C1) has no product in the data; a ticker-less money-market sweep reads
            # back as CASH_SWEEP (m0 instrument_id) and is modelled on the T-bill proxy, as in the core (owner question OQ3)
            h.update({"holding_name": "Cash sweep (money market)", "product_type": "money_market_fund",
                      "exposure_class": "cash_and_t_bills", "data_domain": "cash_and_t_bills",
                      "product_ref": {"ticker": None, "cusip": None, "catalog_id": None}, "units": None})
            h["performance_source"].update({"kind": "labelled_proxy", "proxy_label": "3-month T-bill (cash sweep)",
                                            "proxy_reason": "a cash sweep has no own price series; the engine models it on "
                                                            "the T-bill proxy (SYNTHETIC)", "data_tier_label": "C"})
            h["costs"].update({"expense_ratio_gross": 0.0, "expense_ratio_net": 0.0, "fee_12b1": 0.0, "front_load": 0.0,
                               "cost_to_sell_per_trade": 0.0, "cost_to_sell_pct": 0.0, "expense_source": "team_assumption"})
            h["income"]["character_source"] = "unknown"
            self.synthetic.append({"hid": hid, "suffix": "", "value": "cash sweep holding",
                                   "why": "settlement cash (C1) has no product; T-bill proxy as in the core"})
            lot_units, price = None, None
        else:
            if t not in self.master.index:
                raise PIWriteError(f"{t}: not in the product master")
            u = self.master.loc[t]
            price, pdate, first = self.price(t)
            sec = self.md.reference["sec"]
            etf = t in self.md.reference["fd_etf"].index
            if u.kind == "stock":
                ptype, expo = "stock", "individual_stock"
            elif u.kind == "crypto":
                ptype, expo = "crypto_spot", "crypto"
            else:
                mmf = u.sleeve == "cash" and "money market" in str(u["name"]).lower()
                ptype = "money_market_fund" if mmf else ("etf" if etf else "mutual_fund")
                expo, fb = exposure_of(str(u.sleeve), str(u.domain))
                if fb:
                    self.synthetic.append({"hid": hid, "suffix": "/exposure_class", "value": expo,
                                           "why": f"sleeve {u.sleeve!r} is not in the sleeve table: class from data domain {u.domain} (G2)"})
                if not mmf and not etf:
                    self.synthetic.append({"hid": hid, "suffix": "/product_type", "value": "mutual_fund",
                                           "why": f"{t} is not in the FinanceDatabase ETF list (OQ5)"})
            name = str(u["name"]) if u["name"] else t
            h.update({"holding_name": f"{name} ({t})"[:80], "product_type": ptype, "exposure_class": expo,
                      "data_domain": DATA_DOMAIN[str(u.domain)], "product_ref": {"ticker": t, "cusip": None, "catalog_id": None}})
            h["performance_source"].update({"kind": "price_series", "first_date": first, "data_tier_label": "A",
                                            "series_ref": f"ASSET_DATA_V2/{DOMAIN_FOLDER[str(u.domain)]}/prices.csv:{t}"})
            fee = lambda k: (float(sec.loc[t, k]) if t in sec.index and pd.notna(pd.to_numeric(sec.loc[t, k], errors="coerce"))
                             else None)
            plan = account["account_type"].startswith("plan_")
            h["costs"].update({"expense_ratio_gross": float(u.expense_ratio), "expense_ratio_net": float(u.expense_ratio),
                               "fee_12b1": 0.0 if u.kind == "stock" else fee("fee_12b1"),
                               "front_load": 0.0 if u.kind == "stock" else fee("front_load"),
                               # employer plans: not in LPL SAM, selling costs from the client record (generator rule)
                               "cost_to_sell_per_trade": None if plan else float(self.costs.ticket(t)),
                               "cost_to_sell_pct": None if plan else float(self.costs.per_dollar(t)),
                               "expense_source": ("team_assumption" if u.kind == "stock" else
                                                  "sec_fund_metadata" if str(u.er_source).startswith("SEC") else
                                                  "cost_dataset" if str(u.er_source).startswith("COSTS") else "unknown")})
            for k in ("fee_12b1", "front_load", "cost_to_sell_per_trade", "cost_to_sell_pct"):
                if h["costs"][k] is None:
                    self.unknown.append((hid, f"/costs/{k}"))
            h["income"].update(self.income(u))
            if h["income"].get("character_source") == "unknown" and u.kind not in ("stock", "crypto"):
                inf = sleeve_character(u.sleeve)
                if inf:
                    h["income"].update(inf[0])
                    h["tax_flags"]["qof"].update(inf[1]["qof"])
                    h["tax_flags"].update({k: v for k, v in inf[1].items() if k != "qof"})
                    self.synthetic.append({"hid": hid, "suffix": "/income", "value": f"income character and tax flags of a plain "
                                           f"{u.sleeve} fund", "why": f"no 12-month split in the product master for {t}: character "
                                           "inferred from its sleeve (sleeve rule, owner Q-O3), not from fund data"})
            lot_units = round(value / price, 6)
        h["exit_terms"].update({"kind": "none", "schedule": []})
        h["liquidity"].update({"sellable": True, "days_to_sell": 1, "redemption_frequency": "daily"})
        h["tax_flags"]["purchased_within_30_days"] = True
        h["lots"] = [self.lot(f"{hid}-L1", value, lot_units, taxable, account)]
        h["units"] = lot_units
        h["market_value"] = _r2(value)
        if h["income"].get("character_source") == "unknown":
            self.unknown.append((hid, "/income"))
        return h

    def lot(self, lid: str, value: float, units, taxable: bool, account: dict) -> dict:
        l = self._null(self.tpl_lot)
        l.update({"lot_id": lid, "acquisition_date": self.vd.date().isoformat(), "units": units, "market_value": _r2(value),
                  "basis_total": _r2(value) if taxable else None, "basis_status": "known" if taxable else "not_applicable",
                  "how_acquired": "rollover" if account["account_type"] == "rollover_ira" else "purchase"})
        return l

    def income(self, u) -> dict:
        """Character shares from the master's 12-month split (income / qualified / st_gain / lt_gain yields; OQ4)."""
        inc = {"trailing_yield": float(u.dist_yield) if pd.notna(u.dist_yield) else None}
        sp = u.dist_split if isinstance(u.dist_split, dict) else {}
        tot = sum(float(sp.get(k, 0.0)) for k in ("income", "st_gain", "lt_gain"))
        if not sp or tot <= 0 or u.kind == "stock":
            inc["character_source"] = "unknown"
            return inc
        q, income, st = (float(sp.get(k, 0.0)) for k in ("qualified", "income", "st_gain"))
        if q > income + 1e-12:                   # qualified is part of income: never a negative ordinary share
            self.clamps.append(f"{u.name}: qualified yield {q:.5f} above income yield {income:.5f}; qualified capped at income, "
                               "ordinary share 0")
            q = income
        rest = income - q                        # non-qualified income: ordinary (muni funds: tax-exempt interest)
        muni = u.sleeve == "muni_bonds"
        # short-term gain distributions are taxed as ordinary dividends, also from a muni fund
        inc.update({"qualified_dividend": round(q / tot, 4), "ordinary_dividend": round(((0.0 if muni else rest) + st) / tot, 4),
                    "tax_exempt_interest": round(rest / tot, 4) if muni else 0.0, "ordinary_interest": 0.0,
                    "treasury_interest": None, "reit_dividend": None, "return_of_capital": None,
                    "capital_gain_distribution": round(float(sp.get("lt_gain", 0.0)) / tot, 4),
                    "character_source": "annual_fund_percentages"})
        return inc


def build(ctx, cand, placement: dict, label_id: str) -> tuple[dict, dict]:
    """(PI record, writer log {notes, synthetic, unknown, lineage, moved}). Raises PIWriteError when the book cannot be
    written (the caller keeps the candidate's row and actions)."""
    ci = ctx.book.raw_ci
    if not placement["feasible"]:
        bad = [f for f in placement["flags"] if f.startswith("placement_infeasible")]
        raise PIWriteError("placement infeasible: " + "; ".join(bad),
                           "no_fund_capable_account" if all("no_fund_capable_account" in f for f in bad) else "placement_infeasible")
    if any(str(d).startswith("NEW_") for d in placement["annuity_to"].values()):
        raise PIWriteError("a new taxable account is needed for a surrendered annuity (owner question OQ2)",
                           "needs_new_taxable_account")
    pi = copy.deepcopy(ci)
    old = {(a["account_id"], h["holding_id"]): (i, j) for i, a in enumerate(ci["accounts"]) for j, h in enumerate(a["holdings"])}
    old_acct = {a["account_id"]: i for i, a in enumerate(ci["accounts"])}
    b = _Builder(ctx, ci)
    notes, lineage, moved = [], [], []
    sells = cand.sells

    # kept side
    for a in pi["accounts"]:
        for h in a["holdings"]:
            kept = []
            for l in h["lots"]:
                mv, s = float(l["market_value"]), float(sells.get(l["lot_id"], 0.0))
                keep = max(mv - s, 0.0) / mv if mv > 0 else 0.0
                if keep > 1e-9:
                    kept.append(_scale_lot(l, keep) if keep < 0.999999 else l)
            h["lots"] = [l for l in kept if l["market_value"] > 0.009]
        _refresh(a)

    # new side: placed buys (accounts that cannot hold funds were already passed on by core.placement, OQ1)
    by_id = {a["account_id"]: a for a in pi["accounts"]}
    moved = list(placement.get("moved") or [])
    notes += [f for f in placement["flags"] if "cannot hold funds" in f]
    placed = {}
    for aid, x in placement["accounts"].items():
        if not holds_funds(ctx.config["core"]["account_types"], by_id[aid]["account_type"])[0] and x["buys"]:
            raise PIWriteError(f"{aid} ({by_id[aid]['account_type']}) was given buys it cannot hold (placement bug)",
                               "no_fund_capable_account")
        for t, v in x["buys"].items():
            placed[(aid, t)] = placed.get((aid, t), 0.0) + float(v)
    for (aid, t), v in sorted(placed.items()):
        if v < 0.005:
            continue
        a = by_id[aid]
        tick = None if t == "CASH_SWEEP" else t
        ex = next((h for h in a["holdings"] if (h["product_ref"] or {}).get("ticker") == tick
                   and (tick or (h["product_type"] == "money_market_fund" and h["exposure_class"] == "cash_and_t_bills"))), None)
        if ex is not None and ex["lots"]:
            units = None if ex["units"] is None or t == "CASH_SWEEP" else round(v / b.price(t)[0], 6)
            if a["tax_bucket"] != "taxable":              # rules.py: one lot outside a taxable account -> it grows
                l0 = ex["lots"][0]
                l0["market_value"] = _r2(l0["market_value"] + v)
                if l0.get("units") is not None and units is not None:
                    l0["units"] = round(l0["units"] + units, 6)
                ex["tax_flags"]["purchased_within_30_days"] = True   # as the taxable branch: the buy is recent (IRC 1091 / Rev. Rul. 2008-5)
            else:
                k = len(ex["lots"]) + 1
                while any(l["lot_id"] == f"{ex['holding_id']}-L{k}" for l in ex["lots"]):
                    k += 1
                ex["lots"].append(b.lot(f"{ex['holding_id']}-L{k}", v, units, True, a))
                ex["tax_flags"]["purchased_within_30_days"] = True
            lineage.append({"account_id": aid, "instrument": t, "holding_id": ex["holding_id"], "dollars": _r2(v), "added_to": True})
        else:
            h = b.holding(t, v, a)
            a["holdings"].append(h)
            lineage.append({"account_id": aid, "instrument": t, "holding_id": h["holding_id"], "dollars": _r2(v), "added_to": False})
        _refresh(a)

    # totals, reconciliation, ids, provenance
    gone = [a["account_id"] for a in pi["accounts"] if not a["holdings"]]
    if gone:
        notes.append("accounts emptied by the transition and left out (the schema needs holdings): " + ", ".join(gone))
    pi["accounts"] = [a for a in pi["accounts"] if a["holdings"]]
    for a in pi["accounts"]:                     # rules.py: a fee is paid from an account that exists
        if a["advisory_fee"].get("paid_from_account_id") in gone:
            notes.append(f"{a['account_id']}: its advisory fee was paid from {a['advisory_fee']['paid_from_account_id']}, "
                         "emptied by the transition; now paid from the account itself")
            a["advisory_fee"]["paid_from_account_id"] = a["account_id"]
    pi["total_value"] = _r2(sum(a["value"] for a in pi["accounts"]))
    pi["value_by_scope"] = {k: _r2(sum(a["value"] for a in pi["accounts"] if a["scope"] == k))
                            for k in ("in_scope", "held_away", "restricted")}
    wr = pi["wealth_reconciliation"]
    diff = _r2(pi["total_value"] + wr["excluded_value"] - wr["persona_investable_wealth"])
    wr["difference"] = diff
    # the gap must be exactly what the book paid (cash for taxes in, tax and cost out), never self-certified
    ci_diff = float(ci["wealth_reconciliation"]["difference"])
    expected = cand.cash_for_taxes_used - cand.tax - cand.cost
    got = pi["total_value"] - float(ci["total_value"])
    wcheck = {"ci_total": float(ci["total_value"]), "pi_total": pi["total_value"], "change": round(got, 2),
              "expected_change": round(expected, 2), "ci_difference": ci_diff, "difference": diff,
              "ok": abs(got - expected) <= VAL_TOL}
    if not wcheck["ok"]:
        raise PIWriteError(f"wealth check: the record changes by {got:,.2f} but the book pays {expected:,.2f} (cash for taxes "
                           f"- tax - cost); difference {got - expected:+,.2f}", "wealth_check_failed")
    wr["tolerance"] = _r2(max(float(wr.get("tolerance") or 0.0), abs(diff)))
    wr["pass"] = abs(diff) <= wr["tolerance"] + 1e-9
    pi["ci_id"] = re.sub(r"[^A-Za-z0-9_-]", "_", f"PI_{ci['persona_id']}_{label_id}")[:40]
    pi["variant_id"] = label_id[:40]
    from .. import __version__
    pi["generation"] = {**pi["generation"], "generator_version": f"optengine {__version__} PI writer"[:80]}
    pi["derived"] = {k: None for k in pi["derived"]}                # derived values of the CI no longer hold
    new = {h["holding_id"]: (i, j) for i, a in enumerate(pi["accounts"]) for j, h in enumerate(a["holdings"])}
    new_acct = {a["account_id"]: i for i, a in enumerate(pi["accounts"])}
    hmap = {f"/accounts/{oi}/holdings/{oj}": (f"/accounts/{new[h][0]}/holdings/{new[h][1]}" if h in new else None)
            for (aid, h), (oi, oj) in old.items()}
    amap = {f"/accounts/{oi}": (f"/accounts/{new_acct[aid]}" if aid in new_acct else None) for aid, oi in old_acct.items()}
    ptr = lambda hid, suf: f"/accounts/{new[hid][0]}/holdings/{new[hid][1]}{suf}"
    pi["unknown_fields"] = sorted({q for q in (remap(p, hmap, amap) for p in pi["unknown_fields"]) if q}
                                  | {ptr(h, suf) for h, suf in b.unknown if h in new})
    for x in b.synthetic:
        h, suf = x.pop("hid"), x.pop("suffix")
        x["field"] = ptr(h, suf) if h in new else None
    prov = []
    for p in pi["provenance"]:
        q = remap(p["field"], hmap, amap)
        if q:
            prov.append({**p, "field": q})
    pi["provenance"] = prov + [
        {"field": "/accounts", "source_type": "derived", "confidence": "medium", "source": f"optengine {__version__} step 7",
         "note": (f"post-transition record of candidate '{cand.label}' ({cand.strategy}): kept lots = CI lots scaled by the "
                  "share kept; buys placed in real accounts by the safe placement (D6); new holdings built from the data "
                  "package (product master, prices, SEC fees, COSTS); lineage in the _actions file")[:600]},
        {"field": "/wealth_reconciliation/tolerance", "source_type": "derived", "confidence": "high", "source": "optengine step 7",
         "note": (f"tolerance {wr['tolerance']:,.2f} = |difference|, and only because the difference is checked: the record's "
                  f"total changed by {got:,.2f} = cash for taxes {cand.cash_for_taxes_used:,.2f} - transition tax {cand.tax:,.2f} "
                  f"- transition cost {cand.cost:,.2f} (within $1; CI difference {ci_diff:,.2f}), paid inside the portfolio "
                  "(owner decision 14 Nov 2026). It is not a data-quality tolerance")[:600]},
    ] + [{"field": s["field"], "source_type": "synthetic", "confidence": "low", "source": "optengine step 7 (SYNTHETIC)",
          "note": f"SYNTHETIC {s['value']}: {s['why']}"[:600]} for s in b.synthetic if s["field"]]
    notes += [f"income character: {c}" for c in b.clamps]
    return pi, {"notes": notes, "wealth_check": wcheck, "clamps": b.clamps, "synthetic": b.synthetic, "unknown": [ptr(h, suf) for h, suf in b.unknown if h in new],
                "lineage": lineage, "moved": moved}


def remap(p: str, hmap: dict, amap: dict) -> str | None:
    """A CI pointer after holdings / accounts were removed: re-indexed, or None when what it named is gone. Pointers that do
    not start at an account (or use a wildcard) are kept as they are."""
    # shortcut: a /lots/<k> pointer keeps k although fully sold lots before it were dropped; re-index lots if a CI carries
    # lot-level pointers
    m = re.match(r"^(/accounts/\d+/holdings/\d+)(.*)$", p)
    if m:
        q = hmap.get(m.group(1))
        return None if q is None else q + m.group(2)
    m = re.match(r"^(/accounts/\d+)(.*)$", p)
    if m:
        q = amap.get(m.group(1))
        return None if q is None else q + m.group(2)
    return p
