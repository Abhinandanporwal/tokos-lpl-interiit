"""The candidates: the CI (kept as it is) and every proposal, each turned into a CI-schema record the two engines read.

A proposal is one of
  {"label": "Optimiser PI", "record": <CI-schema record, e.g. the optimiser's PI writer output>, "plan": <optional transition plan>}
  {"label": "Advisor PI", "weights": {ticker: weight}}          -> priced by the transition gateway (record=true)
  {"label": "Advisor PI", "advisor_model": true}                  -> the illustrative risk-based model below, then priced
  {"label": "Advisor PI", "kind": "advisor", "record": <CI-schema record>}
       (1 Dec 2026): a record with no `plan` whose kind is "advisor", or any record with "price": "gateway", is priced by the
      transition gateway AS A RECORD (`accounts`): the tradeable accounts follow the record's own holdings (tax, spreads, charges
      priced) and every employer plan the record changes is rebalanced inside itself (untaxed; a held-away plan as trades the client
      makes, transition). The decider then evaluates the gateway's post-transition record. "price": "record" keeps the  rule.
      Why: a typed advisor record is not net of costs, so "CI value - PI value" made the switch look free (WEB-17), and the app's
      workaround (one ticker map over every account) dropped the advisor's 401(k) changes and leaked the plans' funds into the IRAs.
The Day-0 cost of a record PI is read from its plan when given (ledger by category), else CI value - PI value (a gateway record is
net of every transition cost; the back-test's rule, B-compare).
"""
from __future__ import annotations

import copy

from . import paths, rider_value

KEEP_LABEL = "Current (CI)"


def _gateway():
    paths.backtest()
    from btengine import te          # the back-test engine's bridge to the transition engine (same repository)
    return te.gateway


def advisor_model_weights(persona: dict, facts: dict | None = None) -> tuple[dict, dict]:
    """An ILLUSTRATIVE advisor proposal when no advisor PI is supplied: a classic risk-based strategic mix of four broad,
    low-cost funds with full history in the data (VTI, VXUS, BND, BIL).
    Stock share = loss tolerance / 0.50 (a severe equity bear market of about -50% should cost no more than the client's
    stated limit), capped by the (110 - age) rule plus 10 points, kept within 20% to 90%. 70/30 US/international inside stocks,
    5% cash, the rest core bonds. This is a stand-in for the advisor's own proposal, labelled as such; it is not advice."""
    from .persona import client_facts
    f = facts or client_facts(persona, None)
    L = f["loss_limit"]
    e = L / 0.50
    cap = (110.0 - f["age"]) / 100.0 + 0.10
    direction = {"less": -0.05, "more": 0.05}.get(f["risk_direction"], 0.0) if f.get("loss_limit_source") == "persona" else 0.0
    e = max(0.20, min(0.90, min(e, cap) + direction))
    w = {"VTI": round(0.70 * e, 4), "VXUS": round(0.30 * e, 4), "BIL": 0.05}
    w["BND"] = round(1.0 - sum(w.values()), 4)
    source_note = "derived from the current portfolio" if f.get("loss_limit_source") == "derived_from_current_portfolio" else "client's stated limit"
    rule = {"stock_share": round(e, 4), "loss_limit": L, "loss_limit_source": f.get("loss_limit_source"), "age": f["age"], "age_cap": round(cap, 4), "risk_direction": f["risk_direction"],
            "text": f"illustrative advisor model: stock share {e:.0%} based on loss limit {L:.0%} ({source_note}) / 50%, capped by (110 - age {f['age']:.0f})/100 + 10%"
                    f"{' adjusted for the risk-direction answer' if direction else ''}; 70/30 US/international, 5% cash, rest core bonds"}
    return w, rule


def _cost_from_gateway(res: dict, summary: dict | None = None) -> dict:
    """: the SUMMARY's total when there is one: the gateway adds an in-plan swap's cost (employer plans) to the summary only,
    so `result.grand_total_cost` alone read an in-plan swap as free."""
    s = summary or {}
    if s.get("grand_total_cost") is not None:
        cat = {k: v for k, v in (s.get("cost_by_category") or {}).items() if k not in ("flag", "note", "info") and isinstance(v, (int, float))}
        return {"amount": float(s["grand_total_cost"]), "by_category": {k: round(float(v), 2) for k, v in cat.items()},
                "source": "transition engine (gateway, exact mode; in-plan swaps included)"}
    cat = res.get("by_category") or {}
    cat = {k: v for k, v in cat.items() if k not in ("flag", "note", "info") and isinstance(v, (int, float))} if isinstance(cat, dict) else {}
    return {"amount": float(res.get("grand_total_cost") or 0.0), "by_category": {k: round(float(v), 2) for k, v in cat.items()},
            "source": "transition engine (gateway, exact mode)"}


def _cost_from_plan(plan: dict | None, ci_value: float, pi_value: float) -> dict:
    if plan and isinstance(plan.get("ledger"), list):
        cats: dict = {}
        for row in plan["ledger"]:
            if (row.get("scenario") or "base") != "base" or row.get("category") in ("flag", "note", "info"):
                continue
            cats[row.get("category", "other")] = cats.get(row.get("category", "other"), 0.0) + float(row.get("amount_usd") or 0.0)
        return {"amount": round(sum(cats.values()), 2), "by_category": {k: round(v, 2) for k, v in cats.items()},
                "source": "transition plan supplied with the PI (ledger, base scenario)"}
    return {"amount": round(max(0.0, ci_value - pi_value), 2), "by_category": {},
            "source": "CI value minus PI value (the PI record is net of every transition cost)"}


ADVISOR_RECORD_CONFIG = {"placement": "follow_record", "pi_tolerance_usd": 5.0, "pi_tolerance_weight": 0.0}
ADVISOR_RECORD_LADDER = (5.0, 25.0, None)       # dollars per product: tried in this order when the plan cannot be found at the tighter one (whole shares of dear funds in a small account); None = the engine's own default
#   the transition engine lets every product of a record deviate by $100 (or 0.02%) so that rounding dust does not trigger a trade; over the 5 to 12 products of a small account this adds up past its
#   own trust limit (the larger of $100 and 1% of the base) and a correct advisor record was marked untrusted. A typed record is followed to the dollar instead ($5 per product: whole shares and prices).


def _dropped_annuities(ci: dict, rec: dict) -> list:
    """the holding ids of the in-scope annuity contracts the record no longer has (the advisor surrenders them): a record cannot say where the cash goes, the transition engine moves no money between accounts"""
    kept = {a.get("account_id") for a in rec.get("accounts") or []}
    return [h.get("holding_id") for a in ci.get("accounts") or [] if a.get("scope") == "in_scope" and str(a.get("account_type", "")).startswith("annuity") and a.get("account_id") not in kept
            for h in a.get("holdings") or [] if h.get("holding_id")]


def _record_weights(rec: dict) -> dict:
    """the record's in-scope fund holdings as {ticker: share of their value}"""
    w: dict = {}
    for a in rec.get("accounts") or []:
        if a.get("scope") != "in_scope" or str(a.get("account_type", "")).startswith("annuity"):
            continue
        for h in a.get("holdings") or []:
            t = (h.get("product_ref") or {}).get("ticker")
            if t and float(h.get("market_value") or 0.0) > 0:
                w[t] = w.get(t, 0.0) + float(h["market_value"])
    tot = sum(w.values())
    return {t: v / tot for t, v in w.items()} if tot > 0 else {}


def build(persona: dict, ci: dict, proposals: list[dict], facts: dict | None = None) -> list[dict]:
    """-> [{"label", "kind", "record", "day0_cost", "status", "notes",...}], the CI first."""
    ci_value = float(ci.get("total_value") or 0.0)
    out = [{"label": KEEP_LABEL, "kind": "current", "record": ci, "status": "ok", "notes": [],
            "day0_cost": {"amount": 0.0, "by_category": {}, "source": "no transition"}}]
    seen = {KEEP_LABEL}
    for i, p in enumerate(proposals or []):
        label = p.get("label") or f"PI {i + 1}"
        while label in seen:
            label += "'"
        seen.add(label)
        c = {"label": label, "kind": p.get("kind") or ("advisor" if "advisor" in label.lower() else "optimiser" if "optim" in label.lower() else "proposal"),
             "notes": list(p.get("notes") or []), "status": "ok"}
        weights = p.get("weights")
        if p.get("advisor_model"):
            weights, rule = advisor_model_weights(persona, facts)
            c["notes"].append(rule["text"])
            c["model_rule"] = rule
        rec_in = p.get("record")
        route = p.get("price") or ("gateway" if rec_in is not None and p.get("plan") is None and c["kind"] == "advisor" else "record")
        if route not in ("gateway", "record"):
            c.update(status="failed", record=None, day0_cost=None, error="`price` must be 'gateway' or 'record', got %r" % (route,))
            out.append(c)
            continue
        annuity_arg = p.get("annuity")
        gone = _dropped_annuities(ci, rec_in) if (weights is None and rec_in is not None and route == "gateway") else []
        if gone and _record_weights(rec_in):                                  # the advisor surrenders an annuity: the surrender cash has to go somewhere, which a record cannot say
            weights = _record_weights(rec_in)                                  # so the record is priced as its weights plus the surrender; the engine chooses the placement
            annuity_arg = gone
            c["priced_as"] = "record through the transition gateway as weights plus the surrender of the annuity it drops (the engine chooses the placement)"
            c["notes"].append("the record drops an in-scope annuity: it is priced as its fund weights plus the surrender of that contract, and the transition engine chooses the placement of the money")
            pi_req = {"weights": weights}
        elif weights is None and rec_in is not None and route == "gateway":
            pi_req = {"accounts": copy.deepcopy(rec_in.get("accounts") or [])}
            c["priced_as"] = "record through the transition gateway (accounts)"
        elif weights is not None:
            pi_req = {"weights": weights}
        else:
            pi_req = None
        if pi_req is not None:
            for tol in (ADVISOR_RECORD_LADDER if "accounts" in pi_req else (None,)):
                opts = {"record": True}
                if "accounts" in pi_req:                                         # a typed record (an advisor's proposal) is priced where the record puts the money: without this the transition engine prices the cheapest
                    opts["config"] = dict(ADVISOR_RECORD_CONFIG)                 # route to the household mix, flags `pi_placement_differs` and marks the price untrusted, and the gate then blocks the proposal
                    if tol is None:
                        opts["config"].pop("pi_tolerance_usd"), opts["config"].pop("pi_tolerance_weight")
                    else:
                        opts["config"]["pi_tolerance_usd"] = tol
                req = {"ci": ci, "persona": persona, "pi": pi_req, "options": opts}
                if annuity_arg is not None:                                       #: the contracts this proposal surrenders (a list of holding ids, 'surrender_all' or 'keep'): the interim check re-prices with it
                    req["annuity"] = annuity_arg
                ans = _gateway().price(req)
                r = (ans.get("results") or [{}])[0]
                res = r.get("result") or {}
                rec = res.get("post_transition_record")
                if ans.get("status") == "ok" and r.get("status") == "ok" and rec is not None:
                    if tol != ADVISOR_RECORD_LADDER[0]:
                        c["notes"].append("the plan could not be found within $%g per product of the record; priced within %s" % (ADVISOR_RECORD_LADDER[0], "$%g per product" % tol if tol is not None else "the engine's default tolerance"))
                    break
            if weights is not None:
                c["weights"] = weights
            if ans.get("status") != "ok" or r.get("status") != "ok" or rec is None:
                err = r.get("error") or ans.get("error") or {}
                why = (err.get("message") if isinstance(err, dict) else err) or r.get("status") or ans.get("status")
                if "accounts" in pi_req:                                       #: a record the gateway cannot price is still compared, on the  rule, and says so
                    rec = copy.deepcopy(rec_in)
                    dc = _cost_from_plan(None, ci_value, float(rec.get("total_value") or 0.0))
                    dc["source"] += "; the transition engine could not price this record (%s), so the cost may be understated" % str(why)[:200]
                    c.update(record=rec, day0_cost=dc, trusted=False, priced_as="record as sent (gateway refused)", transition_warnings=["record_not_priced"])
                    c["notes"].append("the transition engine could not price this record (%s): its day-0 cost is the CI value minus the record's value, which is $0 for a record that is not net of costs" % str(why)[:200])
                else:
                    c.update(status="failed", record=None, day0_cost=None, error=f"transition engine: {why}")
            else:
                ws = [w for w in (r.get("warnings") or []) if isinstance(w, dict) and w.get("code") != "persona_schema_other"]
                c.update(record=rec, day0_cost=_cost_from_gateway(res, r.get("summary")), trusted=bool(r.get("trusted")),
                         transition_warnings=[w.get("code") for w in ws])           #: the codes, so a reader can tell an information note from a problem
                c["notes"] += [w.get("message") for w in ws][:6]
                fid = r.get("pi_record_fidelity") or {}
                if fid.get("placement_gap_usd") is not None:
                    c["placement_gap_usd"] = fid["placement_gap_usd"]
        elif rec_in is not None:
            rec = copy.deepcopy(rec_in)
            c.update(record=rec, day0_cost=_cost_from_plan(p.get("plan"), ci_value, float(rec.get("total_value") or 0.0)))
            if p.get("plan") is None and c["kind"] != "current":          #  (PIP-01, decided by the lead 2 Dec: label and leave): no saved exact plan, the cost is read from the record
                c["priced_without_plan"] = True
                c["notes"].append("no saved exact transition plan for this proposal: its Day-0 cost is read from its record (current value minus proposal value), so it can differ from an exact plan's cost")
        else:
            c.update(status="failed", record=None, day0_cost=None, error="a proposal needs `record`, `weights` or `advisor_model`")
        try:                                                                  #  C3: the income rider a proposal gives up, beside (not inside) its cost
            c["value_given_up"] = rider_value.given_up(persona, ci, c.get("record"))
        except Exception:                                                      # never let a side figure stop a comparison
            c["value_given_up"] = []
        if c.get("day0_cost"):
            c["day0_cost"]["share_of_value"] = round(c["day0_cost"]["amount"] / ci_value, 6) if ci_value else None
        out.append(c)
    return out
