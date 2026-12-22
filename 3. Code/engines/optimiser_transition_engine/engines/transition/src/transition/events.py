"""`transition_events`: what the transition did, written in the VOCABULARY of the annual tax engine's event ledger (R8, spec section 8.2-8.3).

FOR AUDIT AND CROSS-CHECK ONLY. The annual tax engine counts NONE of the transition's income (user, 14 Nov, D75): this engine counts it once, in its own one-off tax. Never feed these events
into an annual run next to the snapshot, or the same income is counted twice. They exist so (a) the tax-engine owner can replay the transition on their event path and compare, and (b) the
integrator can see which amount belongs to whom (the RMD's tax is the annual engine's, D66; the funding distribution's and the conversion's is ours).

Grammar: read on 14 Nov 2026 from `tax_engine_v1.zip` (annual_tax/transactions.py, retirement.py, annuity.py: interface team1-v1.2). It was NOT run. Its ledger REJECTS unknown keys, so an event
dict holds only keys that grammar accepts; every label and every extra figure lives in `audit[event_id]`. Fields marked proxy below are my reading, not verified against it.

  ira_distribution  ONE per owner per year, aggregated over the owner's traditional IRAs: distributions (RMD + the pre-tax distribution that funded tax), conversions (Roth conversions),
                    year_end_value (PROXY: the post-transition value of those IRAs on the valuation date, not 31 December), basis (after-tax basis before the transition; unknown = 0, flagged)
  roth_distribution gross_amount, taxable_part: a Roth account that funded tax (only from 59.5): taxable_part 0 (qualified assumed; the 5-year clock is not checked)
  annuity_surrender / annuity_withdrawal (partial: income first) / annuity_exchange (whole contract only: the engine refuses a partial exchange, D89)
  sale              asset_id, units, gross_proceeds, eligible_selling_cost. The tax engine sells FIFO only; this engine chooses lots, so the lot allocation is in `audit` and `units` is None unless
                    the CI lots carry units (`audit[...]["emittable"]` says whether the event is complete enough to emit)
"""
PRETAX_IRA = {"traditional_ira", "rollover_ira", "sep_ira", "simple_ira"}
UNVERIFIED = "unverified_handover_draft"


def _owner_of(ci, aid):
    for a in ci["accounts"]:
        if a["account_id"] == aid:
            return a["owner"] if a["owner"] in ("primary", "spouse") else "primary"
    return "primary"


def _acct(ci, aid):
    return next((a for a in ci["accounts"] if a["account_id"] == aid), None)


def build_transition_events(prep, P, plan, out):
    """-> {"status", "purpose", "interface", "events": [...], "audit": {event_id: {...}}, "flags": [...]}"""
    mr = prep.moves_result
    ci0, ci1 = prep.ci, mr.ci_after
    val = P.valuation_date
    year = int(val[:4])
    tag = "TRANS:%s" % (P.ci_id or "CI")
    events, audit, flags = [], {}, []

    def add(ev, meta):
        ev.update(effective_date=val, provenance="transition_engine", note=meta.pop("note", ""))
        events.append(ev)
        audit[ev["event_id"]] = meta

    # ----------------------------------------------------------------- one ira_distribution per owner (RMD + funding distribution + Roth conversions)
    own = {}

    def slot(o):
        return own.setdefault(o, {"rmd": [], "funding": [], "conversions": [], "roth_funding": []})

    for it in mr.rmd_items:
        a0 = _acct(ci0, it["account_id"])                                       # keyed on the account type in the ORIGINAL CI: a plan's RMD is a plan distribution, not an IRA one
        if a0 is None or a0["account_type"] not in PRETAX_IRA:
            flags.append("not_listed:the RMD of %.2f from %s (%s) is a plan distribution: the tax engine's ira_distribution covers traditional IRAs only; its tax stays the annual engine's baseline (D66)" %
                         (it["amount"], it["account_id"], a0["account_type"] if a0 else "unknown account"))
            continue
        slot(it["owner"])["rmd"].append({"account_id": it["account_id"], "amount": it["amount"], "in_base": it["in_base"]})
    fund = (plan.meta.get("funding") or {}).get("accounts", {})
    for ai, acc in enumerate(P.accounts):
        d = fund.get(acc.aid, 0.0)
        if d <= 0.005:
            continue
        o = acc.owner if acc.owner in ("primary", "spouse") else "primary"
        if acc.bucket == "tax_deferred" and acc.typ in PRETAX_IRA:
            slot(o)["funding"].append({"account_id": acc.aid, "amount": round(d, 2)})
        elif acc.bucket == "tax_free":
            slot(o)["roth_funding"].append({"account_id": acc.aid, "amount": round(d, 2)})
        elif acc.bucket == "tax_deferred":
            flags.append("not_listed:a pre-tax distribution of %.2f from %s (%s) funded tax: only traditional IRAs are in the ira_distribution grammar" % (d, acc.aid, acc.typ))
    for ap in mr.applied:
        if ap["type"] == "roth_conversion":
            slot(_owner_of(ci0, ap["account_id"]))["conversions"].append({"account_id": ap["account_id"], "amount": round(ap["amount"], 2), "taxable": round(ap["taxable"], 2)})
    pp = out["post_positions"]
    for o, s in sorted(own.items()):
        dist = round(sum(x["amount"] for x in s["rmd"]) + sum(x["amount"] for x in s["funding"]), 2)
        conv = round(sum(x["amount"] for x in s["conversions"]), 2)
        if dist > 0 or conv > 0:
            trad = [a for a in ci1["accounts"] if a["account_type"] in PRETAX_IRA and (a["owner"] if a["owner"] in ("primary", "spouse") else "primary") == o]
            ye = 0.0
            for a in trad:
                base_idx = next((i for i, x in enumerate(P.accounts) if x.aid == a["account_id"]), None)
                if base_idx is None:
                    ye += a["value"]                                              # an IRA outside the weight base is unchanged
                else:
                    in_lots = sum(l.v for l in P.lots if l.acct == base_idx)
                    ye += sum(v for k, v in pp.items() if k.startswith(a["account_id"] + "/")) + (a["value"] - in_lots)       # + holdings the solver never saw
            basis, unknown_basis = 0.0, False
            for a in ci0["accounts"]:
                if (a["owner"] if a["owner"] in ("primary", "spouse") else "primary") != o:
                    continue
                if a["account_type"] in PRETAX_IRA or (a["account_type"] in ("plan_401k_traditional", "plan_403b", "plan_457b_governmental", "plan_457b_nongovernmental") and
                                                       any(m.get("account_id") == a["account_id"] and m.get("type") == "rollover" for m in prep.moves)):
                    b = (a["account_facts"].get("retirement") or {}).get("after_tax_basis")
                    if b is None:
                        unknown_basis = True
                    else:
                        basis += b
            eid = "%s:ira_distribution:%s:%d" % (tag, o, year)
            ids = [a["account_id"] for a in trad] or sorted({x["account_id"] for k in ("rmd", "funding", "conversions") for x in s[k]})
            comp = ([{"label": "rmd", "tax_owner": "the annual tax engine (D66): due whatever the client does", **x} for x in s["rmd"]] +
                    [{"label": "tax_funding_distribution", "tax_owner": "this engine (D75): priced in total_one_off_cost", **x} for x in s["funding"]])
            add({"event_id": eid, "event_type": "ira_distribution", "owner_id": o, "account_id": ids[0], "distributions": dist, "conversions": conv,
                 "year_end_value": round(ye, 2), "basis": round(basis, 2)},
                {"status": UNVERIFIED, "pro_rata_ratio": (getattr(mr, "ratios", {}).get(o) or {}).get("ratio", 0.0), "components_of_distributions": comp,
                 "roth_conversions": [{"label": "roth_conversion", "tax_owner": "this engine (D75): priced in moves_cost", **x} for x in s["conversions"]],
                 "traditional_ira_accounts_aggregated": ids, "emittable": True,
                 "proxies": ["year_end_value is the post-transition value on the valuation date, not on 31 December"] + (["after_tax_basis unknown on at least one IRA: counted as 0 (the conversion is priced the same way here)"] if unknown_basis else []),
                 "note": "RMD %.2f + funding distribution %.2f + conversions %.2f (labelled in audit)" % (sum(x["amount"] for x in s["rmd"]), sum(x["amount"] for x in s["funding"]), conv)})
        for x in s["roth_funding"]:
            add({"event_id": "%s:roth_distribution:%s:%d" % (tag, x["account_id"], year), "event_type": "roth_distribution", "owner_id": o, "account_id": x["account_id"],
                 "gross_amount": x["amount"], "taxable_part": 0.0},
                {"status": UNVERIFIED, "emittable": True, "proxies": ["taxable_part 0: a Roth distribution at 59.5+ is assumed qualified; the 5-year clock is not checked (limitation)"],
                 "label": "tax_funding_distribution", "tax_owner": "this engine (D75)", "note": "Roth account used as a last resort to fund tax"})
    # ----------------------------------------------------------------- annuity events: exits of this branch and the exchanges of the moves
    for ap in mr.applied:
        if ap["type"] != "annuity_exchange":
            continue
        nc = next((c for c in mr.new_contracts if c["source_holding_id"] == ap["holding_id"]), None)
        src = next((a for a in ci0["accounts"] for h in a["holdings"] if h["holding_id"] == ap["holding_id"]), None)
        fa = (src["account_facts"].get("annuity") or {}) if src else {}
        if src is None or src["account_type"] == "annuity_qualified":
            flags.append("not_listed:the exchange of %s is inside a qualified wrapper (no annuity income event)" % ap["holding_id"])
            continue
        inv = fa.get("investment_in_contract")
        add({"event_id": "%s:annuity_exchange:%s" % (tag, ap["holding_id"]), "event_type": "annuity_exchange", "owner_id": _owner_of(ci0, src["account_id"]), "account_id": src["account_id"],
             "to_account_id": nc["account_id"] if nc else None, "investment_in_contract_before": None if inv is None else round(inv * ap["fraction"], 2), "direct_exchange": True,
             "partial": ap["fraction"] < 1.0 - 1e-12},
            {"status": UNVERIFIED, "emittable": inv is not None and ap["fraction"] >= 1.0 - 1e-12, "fraction": ap["fraction"], "surrender_charge_of_the_old_contract": ap["charge"],
             "proxies": ([] if inv is not None else ["investment in contract unknown: the event cannot be completed"]) +
                        (["a PARTIAL 1035 exchange is not supported by the tax engine (refused there as annuity_partial_exchange_not_supported)"] if ap["fraction"] < 1.0 - 1e-12 else []),
             "note": "tax-free direct 1035 exchange; the old contract's charge is a cost here, not an event"})
    for an, ex in zip(P.annuities, plan.ann_exit):
        if not ex:
            continue
        acct = _acct(ci1, an.aid)
        o = _owner_of(ci1, an.aid)
        if an.qualified:
            flags.append("not_listed:the exit of the qualified annuity %s is a transfer to a rollover IRA (untaxed), not an annuity income event" % an.hid)
            continue
        recv = round(an.v - an.charge, 2)
        meta = {"status": UNVERIFIED, "emittable": an.inv_known, "amount_withdrawn_gross": round(an.v, 2), "surrender_charge": round(an.charge, 2), "fraction": an.frac,
                "taxable_here": round(an.gain_after_charge, 2),
                "proxies": [] if an.inv_known else ["investment in contract unknown: the scenario default %.2f is used here and in the cost; the event cannot be completed" % an.basis]}
        if an.frac >= 1.0:
            add({"event_id": "%s:annuity_surrender:%s" % (tag, an.hid), "event_type": "annuity_surrender", "owner_id": o, "account_id": an.aid, "amount_received": recv,
                 "investment_in_contract_before": round(an.basis, 2)}, dict(meta, note="full surrender: taxable = received less investment in contract"))
        else:
            add({"event_id": "%s:annuity_withdrawal:%s" % (tag, an.hid), "event_type": "annuity_withdrawal", "owner_id": o, "account_id": an.aid, "kind": "withdrawal",
                 "amount_received": recv, "contract_value_before": round(an.full_v, 2), "investment_in_contract_before": round(an.basis, 2)},
                dict(meta, note="partial surrender, income first: taxable = min(received, value less investment in contract)"))
    # ----------------------------------------------------------------- sales in taxable accounts (aggregated per account and product; the lot allocation is in audit)
    cells = {}
    for i, s in plan.sells.items():
        l = P.lots[i]
        if s <= 0.005 or not P.accounts[l.acct].taxable or l.sym == "CASH":
            continue
        c = cells.setdefault((l.acct, l.sym), {"gross": 0.0, "lots": [], "units": 0.0, "units_known": True})
        c["gross"] += s
        u = l.src[2].get("units") if l.src else None
        if u is None:
            c["units_known"] = False
        else:
            c["units"] += u * s / l.v
        c["lots"].append({"lot_id": l.lid, "holding_id": l.hid, "amount": round(s, 2), "basis": round(s * l.basis_ratio, 2), "gain": round(s * (1.0 - l.basis_ratio), 2),
                          "term": "long_term" if l.long_term else "short_term", "basis_unknown": any(f.startswith("range:basis unknown") for f in l.flags)})
    led = out["ledger"]
    for (ai, sym), c in sorted(cells.items()):
        aid = P.accounts[ai].aid
        cost_parts = {"trade_charge": sum(x["amount_usd"] for x in led if x["category"] == "trade_charge" and x["scope"] == "%s/%s sell" % (aid, sym))}
        for cat in ("spread", "exit_charge"):
            cost_parts[cat] = sum(x["amount_usd"] for x in led if x["category"] == cat and any(x["scope"] == "%s/%s" % (aid, l["lot_id"]) for l in c["lots"]))
        sc = round(sum(cost_parts.values()), 2)
        add({"event_id": "%s:sale:%s:%s" % (tag, aid, sym), "event_type": "sale", "owner_id": P.accounts[ai].owner if P.accounts[ai].owner in ("primary", "spouse") else "primary", "account_id": aid,
             "asset_id": sym, "units": round(c["units"], 6) if c["units_known"] else None, "gross_proceeds": round(c["gross"], 2), "eligible_selling_cost": sc},
            {"status": UNVERIFIED, "emittable": c["units_known"] and not any(x["basis_unknown"] for x in c["lots"]), "lot_allocation_chosen_by_this_engine": c["lots"], "selling_cost_parts": {k: round(v, 2) for k, v in cost_parts.items()},
             "proxies": ["the tax engine sells FIFO only: the lots chosen here cannot be expressed to it, its gain can differ from ours"] +
                        ([] if c["units_known"] else ["units are not in the CI lots: the event cannot be completed"]) +
                        (["a lot's basis is unknown: the cost here uses the scenario default"] if any(x["basis_unknown"] for x in c["lots"]) else []),
             "note": "sale chosen by the minimum-cost plan"})
    if not events:
        flags.append("info:the plan creates no income event: no RMD, no distribution that funds tax, no conversion, no annuity exit, no sale in a taxable account")
    flags.append("info:amounts are JSON numbers; the tax engine's ledger refuses Python floats and bools in amount fields: parse the JSON with parse_float=Decimal (or send strings) before emitting; `sequence` is left out on purpose (its same-day rule is all-or-none)")
    flags.append("info:RMD ownership: the tax on the RMD is the annual engine's (D66). If the persona's income streams already hold the RMD, listing it here must not be emitted a second time (limitation 52, open question Q41a)")
    return {"status": UNVERIFIED, "purpose": "audit and cross-check ONLY: the annual tax engine counts none of this income (D75); never emit these events next to the snapshot in an annual run",
            "interface": "tax_engine_v1 event grammar team1-v1.2, read 14 Nov 2026, not run", "year": year, "events": events, "audit": audit, "flags": flags}
