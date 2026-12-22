"""A live run, in the order a reader needs it: WHO the client is, WHAT is proposed, HOW the engine got to the cheapest route (stage by stage), WHAT it costs and why (a plain-English story with the numbers),
then PROOF: the calculation verification (every number re-done a second way), the alternative-plan audit, FAST against exact, a repeat, and (on request) the maximum-accuracy layers.

Two sources of clients: a NEW random client from the optimiser team's generator (`seed`), or one hand-built case of the scenario catalogue (`case_id`, tests/catalogue.py). Both end in `price_one`.
Events: dicts {kind, stage, pi, data}. kinds: stage | client | proposal | result | audit | summary | error | done. The dashboard builds everything it shows from them."""
import datetime as dt
import random
import time

SELL_TERMS = {True: "long-term", False: "short-term"}


# ------------------------------------------------------------------------------------------ describing inputs in plain words
def describe_client(ci, persona):
    h = persona["household"]
    prim = h["primary"]
    val = ci["valuation_date"]
    age = (dt.date.fromisoformat(val) - dt.date.fromisoformat(prim["date_of_birth"])).days / 365.25
    accts = []
    for a in ci["accounts"]:
        hs = []
        for x in a["holdings"][:12]:
            lots = []
            for l in x["lots"][:8]:
                held = None
                if l.get("acquisition_date"):
                    held = (dt.date.fromisoformat(val) - dt.date.fromisoformat(l["acquisition_date"])).days
                bt = l.get("basis_total")
                lots.append({"value": round(l["market_value"] or 0.0, 2), "basis": None if bt is None else round(bt, 2), "days_held": held, "term": (None if held is None else ("long-term" if held > 365 else "short-term"))})
            hs.append({"ticker": x["product_ref"].get("ticker") or x["product_ref"].get("catalog_id"), "name": (x.get("holding_name") or "")[:50], "type": x["product_type"], "value": round(x["market_value"] or 0.0, 2), "n_lots": len(x["lots"]), "lots": lots})
        accts.append({"id": a["account_id"], "type": a["account_type"], "bucket": a["tax_bucket"], "scope": a["scope"], "value": round(a["value"], 2), "in_kind": a.get("transferable_in_kind"), "other_firm": bool(a.get("custodian_other_firm")), "holdings": hs, "n_holdings": len(a["holdings"])})
    return {"persona_id": persona.get("persona_id"), "state": h["state"], "filing_status": h["filing_status"], "age": round(age), "income": (prim.get("earned_income") or {}).get("annual_gross"),
            "dependents": len(h.get("dependents") or []), "valuation_date": val, "total_value": ci["total_value"], "accounts": accts}


def describe_move(m, ci):
    t = m.get("type")
    if t == "roth_conversion":
        return "Convert %s of IRA %s to a Roth IRA (taxed as income this year)" % ("%.0f%%" % (100 * m["fraction"]) if m.get("fraction") else "$%.0f" % m.get("amount", 0), m["account_id"])
    if t == "rollover":
        return "Roll the employer plan %s over into an IRA at LPL (not a taxable event)" % m["account_id"]
    if t == "annuity_exchange":
        return "Exchange annuity %s into %s, %s-year guarantee (a 1035 exchange: tax-free, the old contract's surrender charge applies)" % (m["holding_id"], m["product"], m["guarantee_years"])
    if t == "cash_transfer":
        return "Move %s of savings account %s into brokerage account %s (free, untaxed)" % ("%.0f%%" % (100 * m["fraction"]) if m.get("fraction") else "$%.0f" % m.get("amount", 0), m["from_account_id"], m["to_account_id"])
    if t == "annuity_purchase":
        return "Buy a new %s-year %s annuity for $%.0f from account %s (the money is raised by selling)" % (m["guarantee_years"], m["product"], m["amount"], m["from_account_id"])
    return t


# ------------------------------------------------------------------------------------------ the plain-English story of one priced result
def _m(x):
    return ("-$" if x < 0 else "$") + format(round(abs(x), 2), ",")


def story(prep, weights, r, annuity=None):
    """the numbers of a result as sentences a client could follow: what is sold, what gain that realises, what each cost is and where it comes from"""
    from transition.engine import _resolve_exit, _state_for
    from transition.model import with_fractions, with_pi
    surr, ann, fracs = _resolve_exit(prep, annuity, None)
    P = with_fractions(with_pi(_state_for(prep, prep.cfg.scenario, True) if surr else prep.state, weights), fracs)
    lots = {l.lid: l for l in P.lots}
    plan = r["plan"]
    sold = {}
    st = lt = 0.0
    loss = 0.0
    for lid, usd in (plan.get("sells") or {}).items():
        l = lots.get(lid)
        if l is None:
            continue
        acct = P.accounts[l.acct].aid
        s = sold.setdefault(acct, {"account": acct, "type": P.accounts[l.acct].typ, "sold": 0.0, "n_lots": 0, "products": {}})
        s["sold"] += usd
        s["n_lots"] += 1
        s["products"][l.sym] = s["products"].get(l.sym, 0.0) + usd
        if l.taxable:
            g = usd * (1.0 - l.basis_ratio)
            if g < 0:
                loss += -g
            if l.long_term:
                lt += g
            else:
                st += g
    bought = {}
    for cell, usd in (plan.get("buys") or {}).items():
        if usd > 0.005:
            aid, sym = cell.split("/", 1)
            b = bought.setdefault(aid, {"account": aid, "bought": 0.0, "products": {}})
            b["bought"] += usd
            b["products"][sym] = b["products"].get(sym, 0.0) + usd
    cats = {}
    for x in r["ledger"] + (r.get("moves") or {}).get("ledger", []):
        if x["category"] != "flag":
            cats[x["category"]] = cats.get(x["category"], 0.0) + x["amount_usd"]
    base_value = P.v_base - P.outflow_total
    total = r["grand_total_cost"]
    sold_total = sum(s["sold"] for s in sold.values())
    lines = []
    lines.append({"id": "what", "text": "The proposal applies to $%s: that is the money in the accounts the engine may trade (the rest stays where it is)." % format(round(base_value), ","), "n": round(base_value, 2)})
    if sold_total <= 0.005:
        lines.append({"id": "nothing", "text": "Nothing has to be sold or bought: what is held already meets the proposal within the allowed tolerance, so the cheapest route is to do nothing.", "n": 0})
    else:
        lines.append({"id": "trade", "text": "To get there the engine sells $%s from %d account(s) (%d lots) and buys $%s of the proposed products." % (format(round(sold_total), ","), len(sold), sum(s["n_lots"] for s in sold.values()), format(round(sum(b["bought"] for b in bought.values())), ",")), "n": round(sold_total, 2)})
        if abs(st) + abs(lt) > 0.5:
            parts = []
            if abs(lt) > 0.5:
                parts.append("%s long-term %s of $%s" % ("a", "gain" if lt >= 0 else "loss", format(round(abs(lt)), ",")))
            if abs(st) > 0.5:
                parts.append("%s short-term %s of $%s" % ("a", "gain" if st >= 0 else "loss", format(round(abs(st)), ",")))
            lines.append({"id": "gains", "text": "The sales in taxable accounts realise " + " and ".join(parts) + ". A gain is taxed this year; a loss can offset gains and up to $3,000 of other income.", "n": round(st + lt, 2)})
    tax = {k: v for k, v in cats.items() if k.startswith("tax_")}
    trade = cats.get("spread", 0.0) + cats.get("trade_charge", 0.0)
    if tax:
        lines.append({"id": "tax", "text": "%s: %s (%s)." % ("Tax caused by the transition" if sum(tax.values()) >= 0 else "Tax SAVED by the transition", _m(abs(sum(tax.values()))), ", ".join("%s %s" % (k[4:].replace("_", " "), _m(v)) for k, v in sorted(tax.items(), key=lambda kv: -abs(kv[1])))), "n": round(sum(tax.values()), 2)})
    if trade:
        lines.append({"id": "trade_cost", "text": "Trading costs: $%s (spreads $%s, trade charges $%s). A spread is the gap between buying and selling price; a trade charge is a fixed fee per fund or stock traded." % (format(round(trade, 2), ","), format(round(cats.get("spread", 0.0), 2), ","), format(round(cats.get("trade_charge", 0.0), 2), ",")), "n": round(trade, 2)})
    for k, label in (("surrender_charge", "Surrender charge of an annuity"), ("exit_charge", "Exit charge on sold holdings"), ("account_fee", "Account transfer or conversion fee"), ("commission", "Commission")):
        if abs(cats.get(k, 0.0)) > 0.005:
            lines.append({"id": k, "text": "%s: $%s." % (label, format(round(cats[k], 2), ",")), "n": round(cats[k], 2)})
    pct = 100.0 * total / base_value if base_value > 0 else 0.0
    lines.append({"id": "total", "text": "Total cost of the cheapest route: %s, which is %.3f%% of the $%s the proposal applies to." % (_m(total), pct, format(round(base_value), ",")), "n": round(total, 2)})
    if total < -0.005:
        lines.append({"id": "refund", "text": "The total is NEGATIVE: selling lots at a loss lowers this year's tax by more than the trading costs. It is a tax saving, not free money; the losses are used up.", "n": round(total, 2)})
    return {"lines": lines, "sold_by_account": sorted(sold.values(), key=lambda s: -s["sold"]), "bought_by_account": sorted(bought.values(), key=lambda b: -b["bought"]), "gain_short_term": round(st, 2), "gain_long_term": round(lt, 2),
            "base_value": round(base_value, 2), "pct_of_base": round(pct, 4), "categories": {k: round(v, 2) for k, v in cats.items() if abs(v) > 0.005}}


# ------------------------------------------------------------------------------------------ one priced proposal, fully audited
def price_one(run, idx, ci, persona, job, T, opts, seed):
    from dashboard import live
    from transition.engine import cost, prepare, surrenderable_annuities
    from transition.model import Config, max_accuracy
    from transition.verify import verify
    t_pi = time.perf_counter()
    mode = opts.get("mode", "exact")
    run.add("stage", "pi.start", pi=idx, label=job["label"], pi_kind=job["kind"], annuity=job.get("annuity") or "keep", moves=[describe_move(m, ci) for m in job["moves"]],
            unmapped=[u.get("why", u.get("type")) for u in job.get("unmapped", [])])

    def hook(stage, **info):
        info.pop("t", None)
        run.add("stage", stage, pi=idx, **info)
    cfg = Config(milp=(mode == "exact"), progress=hook, **job.get("cfg", {}))
    if opts.get("max_accuracy"):
        from dataclasses import replace
        cfg = replace(max_accuracy(**job.get("cfg", {})), progress=hook, milp=(mode == "exact"))
    mv = job["moves"]
    prep = prepare(ci, persona, mv, cfg, tables=T)
    if prep.error and mv and not job.get("strict"):
        run.add("info", "moves.refused", pi=idx, reason=str(prep.error.get("infeasible_reason"))[:300], move_errors=(prep.error.get("move_errors") or [])[:4])
        mv = []
        prep = prepare(ci, persona, [], cfg, tables=T)
    if prep.error:
        run.add("result", "result", pi=idx, status="not_priced" if not job.get("strict") else "infeasible", reason=str(prep.error.get("infeasible_reason"))[:400], move_errors=(prep.error.get("move_errors") or [])[:4])
        run.add("stage", "pi.end", pi=idx, seconds=round(time.perf_counter() - t_pi, 2))
        return {"ok": False, "status": "refused"}
    annuity = job.get("annuity")
    weights, fidelity = job.get("weights"), job.get("fidelity")
    if weights is None:                                                    # a generator proposal is a portfolio record: turn it into weights now that the moves are applied
        from dashboard import cases
        weights, info = cases.weights_from_pi(prep, ci, job["pi"])
        fidelity = {"priced_faithfully": bool(info["priced_faithfully"] and not job.get("unmapped")), "base_value_ratio": info["base_value_ratio"], "ci_base_value": info["ci_base_value"], "pi_base_value": info["pi_base_value"]}
        if weights is None:
            run.add("result", "result", pi=idx, status="not_priced", reason="the proposal holds nothing the engine can trade")
            run.add("stage", "pi.end", pi=idx, seconds=round(time.perf_counter() - t_pi, 2))
            return {"ok": False, "status": "not_priced"}
    wsum = sum(weights["weights"].values()) or 1.0
    run.add("proposal", "proposal", pi=idx, weights=sorted(({"product": k, "weight": round(v / wsum, 4)} for k, v in weights["weights"].items()), key=lambda x: -x["weight"])[:30], n_products=len(weights["weights"]), fidelity=fidelity)
    r = cost(prep, weights, bands=bool(opts.get("bands")), record=True, annuity=annuity)
    s = live.summarize(r)
    if r["status"] == "infeasible" and any(m["type"] == "annuity_purchase" for m in mv):
        for fr in (0.5, 0.25, 0.1):
            mv2 = [dict(m, amount=round(m["amount"] * fr, 2)) if m["type"] == "annuity_purchase" else m for m in mv]
            p2 = prepare(ci, persona, mv2, Config(milp=(mode == "exact")), tables=T)
            r2 = cost(p2, weights, bands=False) if not p2.error else {"status": "refused"}
            if r2["status"] == "ok":
                s["premium_limit"] = {"requested": [round(m["amount"], 2) for m in mv if m["type"] == "annuity_purchase"], "fundable_at_fraction": fr}
                break
    if r["status"] == "ok":
        s["story"] = story(prep, weights, r, annuity)
        s["ledger"] = [{"category": x["category"], "amount": round(x["amount_usd"], 2), "rule": x.get("rule_id"), "basis": (x.get("basis") or "")[:140], "scope": x.get("scope")} for x in (r["ledger"] + (r.get("moves") or {}).get("ledger", [])) if x["category"] != "flag"][:60]
        s["flags_full"] = [f[:260] for f in (r.get("flags") or [])[:40]]
        st = (r["plan"].get("solver_stats") or {})
        s["solver"] = {k: st.get(k) for k in ("milp_calls", "milp_seconds", "stage1_calls", "stage2_calls", "time_limit_hits", "merge_search_tried", "merge_search_improved", "lot_search_tried", "lot_search_improved", "deep_search_tried", "deep_search_improved",
                                                 "relinearize_rounds", "relinearize_improved") if st.get(k) is not None}
        s["candidate_scores"] = [list(x) for x in (r["plan"].get("candidate_scores") or [])][:14] if r["plan"].get("candidate_scores") else None
        ann = surrenderable_annuities(prep)
        if ann and not annuity:
            ra = cost(prepare(ci, persona, mv, Config(milp=(mode == "exact")), tables=T), weights, bands=False, annuity="surrender_all")
            s["annuity_surrender_all"] = {"grand_total_cost": round(ra["grand_total_cost"], 2), "extra_vs_keep": round(ra["grand_total_cost"] - r["grand_total_cost"], 2)} if ra["status"] == "ok" else {"status": ra["status"]}
    s["annuity_branch"] = annuity or "keep"
    s["moves_applied"] = [describe_move(m, ci) for m in mv]
    s["move_types"] = [m["type"] for m in mv]
    run.add("result", "result", pi=idx, **s)
    ok_all = r["status"] == "ok"
    if job.get("expect"):
        items = []
        for ex in job["expect"]:
            try:
                text, okx = ex(r, None, job.get("setup"))
            except Exception as e:
                text, okx = "expectation could not be evaluated (%s)" % e, False
            items.append({"text": text, "ok": bool(okx)})
        run.add("audit", "expectations", pi=idx, ok=all(i["ok"] for i in items), items=items)
        ok_all = ok_all and all(i["ok"] for i in items)
    if r["status"] == "ok" and opts.get("audit", True):
        run.add("stage", "audit.start", pi=idx)
        t0 = time.perf_counter()
        v = verify(prep, weights, r, annuity=annuity, baselines=True)
        run.add("audit", "verify", pi=idx, ok=v["ok"], n_ok=v["n_ok"], n_total=v["n_total"], seconds=round(time.perf_counter() - t0, 3), checks=[_compact(c) for c in v["checks"]])
        ok_all = ok_all and v["ok"]
        checks_ok = all(x for x in s["checks"].values())
        run.add("audit", "checks", pi=idx, ok=checks_ok, checks=s["checks"])
        ok_all = ok_all and checks_ok
        orc = live.oracle(prep, weights, r, random.Random(seed * 7 + idx), k=12, annuity=annuity)
        run.add("audit", "oracle", pi=idx, **orc)
        ok_all = ok_all and orc["ok"]
        fast_prep = prepare(ci, persona, mv, Config(milp=False, **job.get("cfg", {})), tables=T)
        tf = time.perf_counter()
        rf = cost(fast_prep, weights, bands=False, annuity=annuity)
        run.add("audit", "fast", pi=idx, ok=(rf["status"] == "ok"), fast_seconds=round(time.perf_counter() - tf, 3), exact_seconds=r.get("seconds"), fast_cost=round(rf["grand_total_cost"], 2) if rf["status"] == "ok" else None,
                exact_cost=round(r["grand_total_cost"], 2), difference=round(rf["grand_total_cost"] - r["grand_total_cost"], 2) if rf["status"] == "ok" else None)
        rep = prepare(ci, persona, mv, Config(**job.get("cfg", {})), tables=T)
        tr = time.perf_counter()
        rr = cost(rep, weights, bands=False, annuity=annuity)
        same = rr["status"] == "ok" and abs(rr["grand_total_cost"] - r["grand_total_cost"]) <= 0.5
        run.add("audit", "repeat", pi=idx, ok=same, first=round(r["grand_total_cost"], 2), second=round(rr["grand_total_cost"], 2) if rr["status"] == "ok" else None, seconds=round(time.perf_counter() - tr, 3))
        ok_all = ok_all and same
        if opts.get("deep_compare") and not opts.get("max_accuracy"):
            p2 = prepare(ci, persona, mv, max_accuracy(**job.get("cfg", {})), tables=T)
            td = time.perf_counter()
            r2 = cost(p2, weights, bands=False, annuity=annuity)
            if r2["status"] == "ok":
                gain = r["grand_total_cost"] - r2["grand_total_cost"]
                run.add("audit", "deep", pi=idx, ok=gain <= 0.5, default_cost=round(r["grand_total_cost"], 2), max_accuracy_cost=round(r2["grand_total_cost"], 2), gain=round(gain, 2), seconds=round(time.perf_counter() - td, 2), candidate=(r2.get("plan") or {}).get("candidate"))
                ok_all = ok_all and gain <= 0.5
    run.add("stage", "pi.end", pi=idx, seconds=round(time.perf_counter() - t_pi, 2))
    return {"ok": ok_all, "status": r["status"], "cost": r.get("grand_total_cost"), "seconds": r.get("seconds")}


def _compact(c):
    return {"id": c["id"], "title": c["title"], "formula": c["formula"], "ok": c["ok"], "tolerance": c.get("tolerance"), "note": c.get("note"), "independent": c.get("independent", True), "inputs": c.get("inputs"), "seconds": c.get("seconds"),
            "rows": [{k: v for k, v in r.items() if k in ("what", "formula", "expected", "reported", "diff", "ok")} for r in (c.get("rows") or [])[:14]]}


# ------------------------------------------------------------------------------------------ runs
def execute_case(run, params):
    """price one catalogue case live (all its branches), with the expectation it states"""
    import catalogue as C
    from dashboard import runner
    case = next((c for c in C.REGISTRY if c.id == params.get("case_id")), None)
    if case is None:
        run.add("error", "run", message="unknown case %r" % params.get("case_id"))
        return
    T = runner.tables()
    setup = case.build()
    run.add("client", "client", source="case", case={"id": case.id, "family": case.family, "title": case.title, "what": case.what, "why": case.why}, **describe_client(setup.ci, setup.persona))
    opts = {"mode": params.get("mode", "exact"), "audit": params.get("audit", True), "bands": False, "max_accuracy": bool(params.get("max_accuracy")), "deep_compare": bool(params.get("deep_compare"))}
    results = []
    for i, br in enumerate([setup.annuity] + list(setup.branches or [])):
        job = {"label": case.title + ("" if i == 0 else " (annuity branch: %s)" % br), "kind": "catalogue", "weights": setup.weights, "moves": setup.moves, "annuity": br, "unmapped": [], "cfg": setup.cfg, "strict": True, "expect": case.expect if i == 0 else None, "setup": setup}
        results.append(price_one(run, i, setup.ci, setup.persona, job, T, opts, 17))
    run.add("summary", "run", n=len(results), ok=sum(1 for r in results if r["ok"]), seconds=round(sum((r.get("seconds") or 0.0) for r in results), 2), wall_seconds=round(time.perf_counter() - run.t0, 2), case=case.id)
