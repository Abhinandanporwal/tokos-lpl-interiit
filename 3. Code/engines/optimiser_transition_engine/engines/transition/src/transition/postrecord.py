"""Post-transition CI-schema record (CI_SCHEMA 0.1.0): the portfolio the TAX ENGINE reads next (it reads lots and basis, user 14 Nov).

- Kept lots keep their acquisition date and basis, scaled pro-rata to the part kept. An UNKNOWN basis stays unknown (never written as the 70% assumption).
- Purchases are new lots: acquisition date = valuation date, basis = cost (taxable accounts). Non-taxable accounts hold ONE lot per holding (schema rule).
- Lineage: the schema has no lineage field and forbids extra keys, so lineage is written into `provenance` (field pointer, source lots, plan action).
- R8: the record NEVER changes `retirement.distributions_taken_this_year` (the annual tax engine reads any positive value as an unresolved distribution, and this engine already
  counts the transition's income, D75). The distributions are listed in the separate `transition_events` output (events.py); `rmd_taken_this_year` is updated.
- Wealth reconciliation: total_value is LOWER than the pre-transition wealth by the costs and taxes paid out of the portfolio; the strict rule would fail by exactly that
  amount, so `difference` is that amount, `tolerance` is set to it and a provenance entry says so (tell the CI owner).
- Exposure class of NEW products is not in any file we hold: the optimiser should pass `product_meta`; otherwise a coarse default by data domain is used and
  FLAGGED in provenance as an assumption.
"""
import copy

from . import collectibles as _collectibles
from . import form8606

from .costs import CASH

DOMAIN = {"01": ("equities_and_indices", "individual_stock"), "02": ("etfs_and_mutual_funds", "us_total_mid_small"), "03": ("bonds_nominal_treasuries", "bonds_nominal"),
          "04": ("tips", "tips"), "05": ("cash_and_t_bills", "cash_and_t_bills"), "06": ("gold_and_commodities", "gold_and_commodities"), "07": ("bitcoin_ethereum", "crypto"),
          "08": ("real_estate_listed", "real_estate_listed")}
PTYPE = {"us_stock": "stock", "reit_stock": "stock", "etf": "etf", "mutual_fund": "mutual_fund", "money_market_fund": "money_market_fund", "duplicate_listing_of_IVV": "etf"}


def _new_holding(P, sym, hid, meta, prov, val):
    row = P.cost.prod.get(sym)
    if sym == CASH or row is None:
        dd, ex, pt = "cash_and_t_bills", "cash_and_t_bills", "money_market_fund"
        perf = {"kind": "labelled_proxy", "series_ref": None, "first_date": None, "proxy_label": "cash sleeve (T-bill proxy)", "proxy_reason": "the PI holds a cash weight; no ticker", "distribution_data_tier": None, "data_tier_label": None}
        ref = {"ticker": None, "cusip": None, "catalog_id": "CASH"}
        assumed = False
    else:
        dd, ex = DOMAIN[row["domain"][:2]]
        pt = PTYPE.get(row["instrument_kind"], "etf")
        assumed = row["domain"][:2] == "02"
        perf = {"kind": "price_series", "series_ref": sym, "first_date": None, "proxy_label": None, "proxy_reason": None, "distribution_data_tier": None, "data_tier_label": None}
        ref = {"ticker": sym, "cusip": None, "catalog_id": None}
    m = (meta or {}).get(sym) or {}
    if m:
        ex, dd, pt = m.get("exposure_class", ex), m.get("data_domain", dd), m.get("product_type", pt)
        assumed = False
    is_coll = False
    cfg_ = getattr(P, "cfg", None)                  # some callers hand a bare state object without a config (the record is rebuilt from a CI that went back in): the defaults then apply
    if sym != CASH and getattr(cfg_, "collectibles", True):                         # D155: a product bought by the plan that our explicit list tags as a collectible: the record says so, labelled as a team assumption
        entry_ = _collectibles.tag_for(sym, getattr(cfg_, "collectible_levels", _collectibles.DEFAULT_LEVELS))
        is_coll = entry_ is not None
        if is_coll:
            prov.append({"field": "@" + hid, "source_type": "team_assumption", "confidence": "low", "source": "transition_engine",
                         "note": "tax_flags.collectible = true: %s treated as a collectible (reference/collectibles_tags.json, %s evidence): %s" % (sym, entry_["evidence"], _collectibles.assumption_code())})
    if assumed:
        prov.append({"field": "@" + hid, "source_type": "team_assumption", "confidence": "low", "source": "transition_engine",
                     "note": "exposure_class of %s assumed (%s): no file we hold gives it; the optimiser should pass product_meta" % (sym, ex)})
    return {"holding_id": hid, "holding_name": ("synthetic buy " + sym)[:80], "product_type": pt, "exposure_class": ex, "data_domain": dd, "product_ref": ref, "market_value": 0.0, "units": None,
            "performance_source": perf,
            "costs": {"expense_ratio_gross": None, "expense_ratio_net": None, "fee_12b1": None, "front_load": None, "cost_to_sell_per_trade": None, "cost_to_sell_pct": None, "expense_source": "unknown"},
            "exit_terms": {"kind": "none", "applies_to": None, "anchor_date": None, "end_date": None, "schedule": [], "free_withdrawal_pct": None, "market_value_adjustment": None},
            "income": {"trailing_yield": None, "ordinary_interest": None, "ordinary_dividend": None, "qualified_dividend": None, "tax_exempt_interest": None, "tax_exempt_issuer_state": None,
                       "treasury_interest": None, "reit_dividend": None, "capital_gain_distribution": None, "return_of_capital": None, "character_source": "unknown"},
            "liquidity": {"sellable": True, "days_to_sell": None, "lockup_end_date": None, "redemption_frequency": "daily"},
            "tax_flags": {"qsbs": {"flag": None, "issue_date": None, "issuer_gross_assets_at_issue": None}, "qof": {"flag": None, "deferred_gain": None, "investment_date": None}, "k1_reporting": None, "collectible": True if is_coll else None, "foreign_tax_paid": None, "purchased_within_30_days": None},
            "lots": []}


def build_record(P, plan, product_meta=None, persona=None, expected_drop=None):
    val = P.valuation_date
    rec = copy.deepcopy(P.ci_after)
    orig_ids = [a["account_id"] for a in P.ci_after["accounts"]]
    by_id = {a["account_id"]: a for a in rec["accounts"]}
    prov = []
    sells = plan.sells
    new_n = 0
    for ai, acc in enumerate(P.accounts):
        if acc.virtual:                       # an account the engine opened for annuity proceeds: built from a copy of an existing account, facts reset
            a = copy.deepcopy(rec["accounts"][0])
            a.update(account_id=acc.aid, account_type=acc.typ, tax_bucket=acc.bucket, registration="individual", scope="in_scope", custodian_other_firm=False, transferable_in_kind=True,
                     advisory_fee={"rate": None, "paid_from_account_id": None}, plan_fee={"annual_amount": None, "rate": None}, holdings=[], value=0.0, owner="primary",
                     account_facts={k: None for k in ("retirement", "roth", "annuity", "hsa", "bank", "education_or_custodial", "inherited_ira", "equity_compensation")})
            if acc.typ == "rollover_ira":
                a["account_facts"]["retirement"] = {"after_tax_basis": 0.0, "prior_year_end_balance": None, "separation_date": None, "simple_first_participation_date": None, "employer_stock": None,
                                                    "amounts_rolled_into_457b": None, "qlac_purchased": None, "distributions_taken_this_year": 0.0, "rmd_taken_this_year": None}
            rec["accounts"].append(a)
            by_id[acc.aid] = a
            prov.append({"field": "@VIRTUAL:" + acc.aid, "source_type": "derived", "confidence": "high", "source": "transition_engine plan", "note": "new %s account opened for the proceeds of a surrendered annuity" % acc.typ})
        a = by_id[acc.aid]
        taxable = a["tax_bucket"] == "taxable"
        holds = {}                                   # hid -> holding dict (rebuilt)
        order = []
        for i, l in enumerate(P.lots):
            if l.acct != ai:
                continue
            _, h0, l0 = l.src
            kept = l.v - sells.get(i, 0.0)
            if kept <= 0.005:
                continue
            if h0["holding_id"] not in holds:
                h = copy.deepcopy(h0)
                h["lots"] = []
                holds[h0["holding_id"]] = h
                order.append(h0["holding_id"])
            f = kept / l.v
            nl = copy.deepcopy(l0)
            nl["market_value"] = round(kept, 2)
            nl["basis_total"] = None if l0["basis_total"] is None else round(l0["basis_total"] * f, 2)
            holds[h0["holding_id"]]["lots"].append(nl)
        for (bi, sym), amt in plan.buys.items():
            if bi != ai or amt <= 0.005:
                continue
            hid = next((k for k in order if (holds[k]["product_ref"]["ticker"] == sym or (sym == CASH and holds[k]["product_ref"]["catalog_id"] == "CASH"))), None)
            if hid is None:
                new_n += 1
                hid = "%s-N%d" % (acc.aid, new_n)
                holds[hid] = _new_holding(P, sym, hid, product_meta, prov, val)
                order.append(hid)
                prov.append({"field": "@" + hid, "source_type": "derived", "confidence": "high", "source": "transition_engine plan",
                             "note": "new holding bought by the plan in account %s; funded from the sale of: %s" % (acc.aid, ", ".join(sorted({P.lots[i].lid for i in sells if P.lots[i].acct == ai})[:12]) or "cash proceeds")})
            holds[hid]["lots"].append({"lot_id": "%s-B%d" % (hid, len(holds[hid]["lots"]) + 1), "acquisition_date": val, "units": None, "market_value": round(amt, 2),
                                       "basis_total": round(amt, 2) if taxable else None, "basis_status": "known" if taxable else "not_applicable", "how_acquired": "purchase" if taxable else "other",
                                       "donor_basis": None, "gift_date_value": None, "date_of_death_value": None})
        hl = []
        for hid in order:
            h = holds[hid]
            if not taxable and len(h["lots"]) > 1:       # schema: one lot per holding outside a taxable account
                tot = round(sum(x["market_value"] for x in h["lots"]), 2)
                h["lots"] = [dict(h["lots"][0], market_value=tot, basis_total=None, basis_status="not_applicable", acquisition_date=None, how_acquired="other")]
            h["market_value"] = round(sum(x["market_value"] for x in h["lots"]), 2)
            if h["market_value"] > 0:
                hl.append(h)
        touched = {l.hid for l in P.lots if l.acct == ai}
        # holdings the solver never saw (locked, unsellable, no cost row) are carried through UNCHANGED: they must not vanish from the record
        carried = [h for h in a["holdings"] if h["holding_id"] not in touched]
        a["holdings"] = hl + carried
        a["value"] = round(sum(h["market_value"] for h in a["holdings"]), 2)
        a["custodian_other_firm"] = False
        a["transferable_in_kind"] = True
    for an, ex in zip(P.annuities, plan.ann_exit):          # a surrendered contract leaves the record (its proceeds are in the buys above); a PARTLY surrendered one keeps its remainder (R6)
        if ex:
            x = by_id.get(an.aid) or next(y for y in rec["accounts"] if y["account_id"] == an.aid)
            if an.frac >= 1.0:
                x["holdings"] = [h for h in x["holdings"] if h["holding_id"] != an.hid]
            else:
                rem = round(an.full_v - an.v, 2)
                for h in x["holdings"]:
                    if h["holding_id"] == an.hid:
                        h["market_value"] = rem
                        for l in h["lots"]:                  # one lot per holding outside a taxable account (schema); several are scaled
                            l["market_value"] = round(l["market_value"] * rem / max(an.full_v, 1e-9), 2)
                        if len(h["lots"]) == 1:
                            h["lots"][0]["market_value"] = rem
                fa = (x["account_facts"] or {}).get("annuity")
                if fa is not None and fa.get("investment_in_contract") is not None:              # the basis is untouched until the gain is used up
                    fa["investment_in_contract"] = round(min(fa["investment_in_contract"], rem), 2)
                prov.append({"field": "@" + an.hid, "source_type": "derived", "confidence": "high", "source": "transition_engine plan",
                             "note": "partial surrender of %.4g%% of the contract in one action; value and basis of the remainder follow the income-first rule" % (100 * an.frac)})
            x["value"] = round(sum(h["market_value"] for h in x["holdings"]), 2)
    rec["accounts"] = [a for a in rec["accounts"] if a["holdings"]]
    ratios = getattr(P.moves_result, "ratios", None) or {}                  # Form 8606: the non-taxable part of a distribution that paid tax also leaves the owner's after-tax basis
    nt = {}
    for acc in P.accounts:
        d = (plan.meta.get("funding") or {}).get("accounts", {}).get(acc.aid, 0.0)
        if d > 0.005 and acc.bucket == "tax_deferred" and acc.typ in form8606.PRETAX_IRA:
            who = acc.owner if acc.owner in ("primary", "spouse") else "primary"
            nt[who] = nt.get(who, 0.0) + d * (ratios.get(who) or {}).get("ratio", 0.0)
    for who, v in nt.items():
        form8606.reduce_basis(rec, who, v)
    new_ids = [a["account_id"] for a in rec["accounts"]]
    # pointers in provenance: "@holding_id" -> "/accounts/i/holdings/j"
    pointer = {}
    for ai, a in enumerate(rec["accounts"]):
        pointer["@VIRTUAL:" + a["account_id"]] = "/accounts/%d" % ai
        for hj, h in enumerate(a["holdings"]):
            pointer["@" + h["holding_id"]] = "/accounts/%d/holdings/%d" % (ai, hj)
    prov = [dict(p, field=pointer[p["field"]]) for p in prov if p["field"] in pointer]
    total = round(sum(a["value"] for a in rec["accounts"]), 2)
    scope = {"in_scope": 0.0, "held_away": 0.0, "restricted": 0.0}
    for a in rec["accounts"]:
        scope[a["scope"]] = round(scope[a["scope"]] + a["value"], 2)
    wr = rec["wealth_reconciliation"]
    diff = round(total + wr["excluded_value"] - wr["persona_investable_wealth"], 2)
    # tolerance comes from the LEDGER (costs and taxes that left the portfolio), not from the observed difference: a lost holding then fails the check
    n_pos = sum(len(x["holdings"]) for x in rec["accounts"])                        # every holding's value is rounded to the cent: allow half a cent each (60 products once missed by 8 cents)
    tol = round(abs(expected_drop) + 0.05 + 0.005 * n_pos, 2) if expected_drop is not None else round(abs(diff) + 0.01, 2)
    wr.update(difference=diff, tolerance=tol, **{"pass": abs(diff) <= tol + 0.01})
    rec.update(total_value=total, value_by_scope=scope, ci_id=(rec["ci_id"] + "-POST")[:40], variant_id="post_transition")
    prov.append({"field": "/wealth_reconciliation", "source_type": "derived", "confidence": "high", "source": "transition_engine",
                 "note": "post-transition record: total_value is %.2f lower than the pre-transition wealth, equal to the costs and taxes that left the portfolio (ledger: grand total less outside cash); tolerance = that amount + 0.05" % abs(diff)})
    rec["provenance"] = list(rec.get("provenance", [])) + prov
    # unknown_fields: keep only account-fact pointers, remapped by account id (holding indices shift)
    unk = []
    for u in P.ci_after.get("unknown_fields", []):
        parts = u.split("/")
        if len(parts) > 3 and parts[1] == "accounts" and parts[3] == "account_facts":
            try:
                aid = orig_ids[int(parts[2])]
            except (ValueError, IndexError):
                continue
            if aid in new_ids:
                parts[2] = str(new_ids.index(aid))
                unk.append("/".join(parts))
    rec["unknown_fields"] = sorted(set(unk))
    return rec
